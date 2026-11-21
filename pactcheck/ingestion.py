"""Evidence intake: pasted text, PDF, PNG and JPEG, validated before any AI call."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_PDF_PAGES = 3
MAX_TEXT_CHARS = 20_000
MIN_PAGE_TEXT = 20  # fewer characters than this means a scanned page

IMAGE_TYPES = {b"\x89PNG\r\n\x1a\n": "image/png", b"\xff\xd8\xff": "image/jpeg"}


class EvidenceError(ValueError):
    """A user-facing reason the evidence was rejected."""


@dataclass
class Evidence:
    role: str  # "offer" or "outcome"
    kind: str  # "text", "pdf_text", "pdf_scan", "image"
    text: str = ""  # retained text used to check quotes (empty for images/scans)
    data: bytes | None = None  # raw bytes sent to the model for images/scans
    media_type: str | None = None
    filename: str | None = None
    confidence: float = 1.0  # OCR confidence 0-1; 1.0 for typed or digital text
    table: object | None = None  # pdftables.TableDoc for itemised digital PDFs
    reader: str = "local"  # "local" OCR/rules, or "aws" (Amazon Textract)
    note: str = ""  # e.g. why AWS reading fell back to local
    evidence_id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    ingested_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))

    @property
    def image_derived(self) -> bool:
        return self.kind in ("image", "pdf_scan")


def ingest_text(role: str, text: str) -> Evidence:
    text = text.strip()
    if not text:
        raise EvidenceError("The text box is empty.")
    if len(text) > MAX_TEXT_CHARS:
        raise EvidenceError(f"Text is limited to {MAX_TEXT_CHARS:,} characters. Paste only the relevant part.")
    return Evidence(role=role, kind="text", text=text)


def ingest_file(role: str, filename: str, data: bytes, *, use_aws: bool = False) -> Evidence:
    if len(data) > MAX_FILE_BYTES:
        raise EvidenceError("Files are limited to 8 MB.")
    if not data:
        raise EvidenceError("The file is empty.")
    if data.startswith(b"%PDF"):
        return _ingest_pdf(role, filename, data, use_aws=use_aws)
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":  # phone screenshots and WhatsApp images are often WebP
        data = _to_png(data)
    for magic, media_type in IMAGE_TYPES.items():
        if data.startswith(magic):
            _check_image(data)
            if use_aws:
                evidence = _read_with_aws(role, filename, [data], kind="image", media_type=media_type)
                if evidence is not None:
                    return evidence
            from .ocr import image_to_text

            text, confidence = image_to_text(data)
            if not text.strip():
                raise EvidenceError("No text could be read from this image. Try a clearer photo, or type the details.")
            return Evidence(role=role, kind="image", text=text, data=data, media_type=media_type,
                            filename=filename, confidence=confidence, note=_LAST_AWS_ERROR.pop() if _LAST_AWS_ERROR else "")
    raise EvidenceError("Unsupported file. Upload a PDF, PNG, JPEG or WebP, or paste the text instead.")


_LAST_AWS_ERROR: list[str] = []


def _read_with_aws(role: str, filename: str, pages: list[bytes], *, kind: str, media_type: str,
                   pdf: bytes | None = None) -> Evidence | None:
    """Amazon Textract: text for every document, plus invoice items/GST/totals for bills.

    Returns None (and records why) so the caller can fall back to local OCR.
    """
    from . import cloud

    try:
        texts, scores, table = [], [], None
        for page in pages:
            text, score = cloud.read_text(page)
            texts.append(text)
            scores.append(score)
            # Bills always; quotes only when laid out as a table (an estimate with Qty / Rate columns).
            # Chats and notes skip this: an invoice reader would invent rows from them.
            if role == "outcome" or _looks_tabular(text):
                page_table = cloud.read_expense(page)
                if page_table is not None:
                    if table is None:
                        table = page_table
                    else:
                        table.items += page_table.items
                        table.total = page_table.total or table.total
        text = "\n".join(t for t in texts if t).strip()
        if not text:
            raise cloud.CloudError("Textract found no text in this file.")
        return Evidence(role=role, kind=kind, text=text[:MAX_TEXT_CHARS], data=pdf or pages[0], media_type=media_type,
                        filename=filename, confidence=sum(scores) / len(scores), table=table, reader="aws")
    except cloud.CloudError as exc:
        _LAST_AWS_ERROR[:] = [f"AWS reading unavailable ({exc}) Read on this computer instead."]
        return None


def _looks_tabular(text: str) -> bool:
    low = text.lower()
    return bool(re.search(r"\b(?:qty|quantity|nos)\b", low) and re.search(r"\b(?:rate|price|amount)\b", low))


def _to_png(data: bytes) -> bytes:
    from io import BytesIO

    from PIL import Image

    try:
        with Image.open(BytesIO(data)) as image:
            out = BytesIO()
            image.convert("RGB").save(out, "PNG")
            return out.getvalue()
    except Exception as exc:
        raise EvidenceError("The image could not be read. Paste the text or enter details manually.") from exc


def _check_image(data: bytes) -> None:
    from io import BytesIO

    from PIL import Image

    try:
        with Image.open(BytesIO(data)) as image:
            image.verify()
            width, height = image.size
    except Exception as exc:  # Pillow raises many types for bad images
        raise EvidenceError("The image could not be read. Paste the text or enter details manually.") from exc
    if width * height > 20_000_000:
        raise EvidenceError("The image is too large (over 20 megapixels).")


def _ingest_pdf(role: str, filename: str, data: bytes, *, use_aws: bool = False) -> Evidence:
    import pymupdf

    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise EvidenceError("The PDF could not be opened. Paste the text or enter details manually.") from exc
    with document:
        if document.needs_pass:
            raise EvidenceError("The PDF is password-protected.")
        if document.page_count > MAX_PDF_PAGES:
            raise EvidenceError(f"PDFs are limited to {MAX_PDF_PAGES} pages. Upload only the relevant pages.")
        pages = [layout_text(page) for page in document]
    text = "\n".join(pages).strip()
    if all(len(page) >= MIN_PAGE_TEXT for page in pages) and text:
        from .pdftables import fill_summary_from_text, read_pdf_tables

        from .pdftables import read_text_table

        table, text_table = read_pdf_tables(data, text), read_text_table(text)
        for candidate in (table, text_table):
            if candidate is not None:
                fill_summary_from_text(candidate, text)
        # The grid reader can mis-split headers ("AMOUNT" above "(₹)"); prefer the numbered-row reading
        # when it finds more rows or its rows add up to the totals and the grid's don't.
        if text_table is not None and (table is None or len(text_table.items) > len(table.items)
                                       or (table.gst[0] == "unknown" and text_table.gst[0] != "unknown")):
            table = text_table
        return Evidence(role=role, kind="pdf_text", text=text[:MAX_TEXT_CHARS], filename=filename, table=table)
    # Some or all pages are scans: read them (AWS if chosen, else local OCR) and label results image-derived.
    if use_aws:
        import pymupdf

        with pymupdf.open(stream=data, filetype="pdf") as document:
            images = [page.get_pixmap(dpi=200).tobytes("png") for page in document]
        evidence = _read_with_aws(role, filename, images, kind="pdf_scan", media_type="application/pdf", pdf=data)
        if evidence is not None:
            return evidence
    from .ocr import pdf_pages_to_text

    ocr_text, confidence = pdf_pages_to_text(data)
    if not ocr_text.strip():
        raise EvidenceError("No text could be read from this PDF. Try a clearer copy, or type the details.")
    return Evidence(role=role, kind="pdf_scan", text=ocr_text, data=data, media_type="application/pdf",
                    filename=filename, confidence=confidence)


def layout_text(page) -> str:
    """Page text with words that sit on the same visual row joined into one line.

    Plain PDF text puts every table cell on its own line ("LG AC", "8415", "1", "38,500.00"),
    which loses which amount belongs to which item. Grouping words by their position keeps
    each table row together: "1 LG AC 8415 1 38,500.00 38,500.00".
    """
    words = page.get_text("words")  # x0, y0, x1, y1, word, block, line, word_no
    if not words:
        return ""
    words.sort(key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    rows: list[list] = []
    for w in words:
        middle, height = (w[1] + w[3]) / 2, w[3] - w[1]
        if rows and abs(middle - rows[-1][0]) <= max(height, 4) * 0.45:
            rows[-1][1].append(w)
        else:
            rows.append([middle, [w]])
    return "\n".join(" ".join(w[4] for w in sorted(row, key=lambda w: w[0])) for _, row in rows).strip()


def _normalize(text: str) -> str:
    text = text.replace("–", "-").replace("—", "-").replace("₹", "₹")
    return re.sub(r"\s+", " ", text).strip().casefold()


def excerpt_status(excerpt: str, source_text: str, *, image_derived: bool) -> str:
    """'verified' only when the excerpt appears in the retained source text."""
    if image_derived:
        return "image_derived"
    if excerpt.strip() and _normalize(excerpt) in _normalize(source_text):
        return "verified"
    return "unverified"
