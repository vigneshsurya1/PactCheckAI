"""Prepare bounded, in-memory text and image inputs for evidence extraction."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from io import BytesIO
from pathlib import PureWindowsPath
from uuid import uuid4

import pymupdf
from PIL import Image, ImageOps, UnidentifiedImageError

from pactcheck.schemas import Evidence


MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_PDF_PAGES = 3
MAX_TEXT_CHARS = 20_000
MAX_INPUT_PIXELS = 20_000_000
MAX_IMAGE_SIDE = 1600


class IngestionError(ValueError):
    """A safe message describing an input the user can replace or paste."""


@dataclass(frozen=True)
class PreparedEvidence:
    evidence: Evidence
    vision_images: tuple[bytes, ...] = field(default=(), repr=False)


def _text_within_limit(text: str) -> str:
    if len(text) > MAX_TEXT_CHARS:
        raise IngestionError("Use at most 20,000 characters per evidence item. Paste only the relevant excerpt.")
    return text


def _evidence(case_id: str, kind: str, **metadata) -> Evidence:
    return Evidence(
        case_id=case_id, evidence_id=uuid4().hex, kind=kind,
        ingested_at=datetime.now(timezone.utc), **metadata,
    )


def ingest_text(case_id: str, text: str) -> PreparedEvidence:
    if not _text_within_limit(text).strip():
        raise IngestionError("Paste the relevant evidence or select a file.")
    return PreparedEvidence(_evidence(case_id, "text", raw_text=text))


def _prepare_image(data: bytes, expected_format: str) -> bytes:
    with Image.open(BytesIO(data), formats=[expected_format]) as original:
        if original.width * original.height > MAX_INPUT_PIXELS:
            raise IngestionError("Use an image under 20 megapixels or paste the relevant text.")
        if getattr(original, "n_frames", 1) != 1:
            raise IngestionError("Use a single-frame image or paste the relevant text.")
        image = ImageOps.exif_transpose(original)
        image.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
        # Render onto white so transparent screenshots retain legible text.
        rgba = image.convert("RGBA")
        rgb = Image.new("RGB", rgba.size, "white")
        rgb.paste(rgba, mask=rgba.getchannel("A"))
        encoded = BytesIO()
        rgb.save(encoded, format="JPEG", quality=90)
        return encoded.getvalue()


def _prepare_pdf(data: bytes) -> tuple[str, tuple[bytes, ...]]:
    text_parts = []
    images = []
    with pymupdf.open(stream=data, filetype="pdf") as document:
        if document.needs_pass:
            raise IngestionError("This PDF is password protected. Paste its relevant text.")
        if not 1 <= document.page_count <= MAX_PDF_PAGES:
            raise IngestionError("Upload a PDF with 1–3 pages or paste the relevant text.")
        text_chars = 0
        for page in document:
            page_text = page.get_text()
            text_chars += len(page_text) + bool(text_parts)
            if text_chars > MAX_TEXT_CHARS:
                raise IngestionError("The PDF contains too much text. Paste only the relevant excerpt.")
            text_parts.append(page_text)
            meaningful_chars = sum(character.isalnum() for character in page_text)
            if meaningful_chars < 12 or page_text.count("\ufffd") > meaningful_chars / 4:
                width, height = page.rect.width, page.rect.height
                if min(width, height) <= 0:
                    raise IngestionError("This PDF page cannot be rendered. Paste the relevant text.")
                zoom = min(2, MAX_IMAGE_SIDE / max(width, height))
                pixmap = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
                images.append(pixmap.tobytes("jpeg", jpg_quality=90))
    return "\n".join(text_parts), tuple(images)


def ingest_upload(case_id: str, filename: str, data: bytes) -> PreparedEvidence:
    name = PureWindowsPath(filename).name
    suffix = PureWindowsPath(name).suffix.lower()
    if suffix not in {".pdf", ".png", ".jpg", ".jpeg"}:
        raise IngestionError("Use a PDF, PNG, or JPEG file, or paste the relevant text.")
    if not data or len(data) > MAX_FILE_BYTES:
        raise IngestionError("Use a nonempty file of up to 8 MiB, or paste the relevant text.")

    if suffix == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise IngestionError("This file does not contain a readable PDF. Paste the relevant text.")
        try:
            text, images = _prepare_pdf(data)
        except (RuntimeError, ValueError, OverflowError) as error:
            if isinstance(error, IngestionError):
                raise
            raise IngestionError("This PDF could not be read. Paste the relevant text.") from None
        record = _evidence(
            case_id, "pdf", source_filename=name, extracted_text=text if text.strip() else None,
            provenance="image_derived" if images else "original",
        )
        return PreparedEvidence(record, images)

    image_format = "PNG" if suffix == ".png" else "JPEG"
    try:
        jpeg = _prepare_image(data, image_format)
    except Image.DecompressionBombError:
        raise IngestionError("Use an image under 20 megapixels or paste the relevant text.") from None
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as error:
        if isinstance(error, IngestionError):
            raise
        raise IngestionError("This image does not match its file type or could not be read. Paste the relevant text.") from None
    record = _evidence(case_id, "image", source_filename=name, provenance="image_derived")
    return PreparedEvidence(record, (jpeg,))
