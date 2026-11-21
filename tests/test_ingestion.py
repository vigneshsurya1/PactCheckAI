from io import BytesIO

import pymupdf
import pytest
from PIL import Image

from pactcheck.ingestion import IngestionError, ingest_text, ingest_upload


def pdf_bytes(*pages):
    with pymupdf.open() as document:
        for text in pages:
            page = document.new_page()
            if text:
                page.insert_text((24, 24), text)
            else:
                image = BytesIO()
                Image.new("RGB", (32, 32), "white").save(image, format="PNG")
                page.insert_image(pymupdf.Rect(24, 24, 120, 120), stream=image.getvalue())
        return document.tobytes()


def test_pasted_text_preserves_source_and_identity():
    text = "  முதல் மாதம் ₹499  "
    first = ingest_text("case", text).evidence
    second = ingest_text("case", text).evidence
    assert first.raw_text == text
    assert first.case_id == "case"
    assert first.ingested_at.tzinfo is not None
    assert first.evidence_id != second.evidence_id


def test_text_pdf_retains_filename_and_searchable_text():
    prepared = ingest_upload("case", r"C:\temp\invoice.PDF", pdf_bytes("Monthly plan 499 INR before GST"))
    assert prepared.evidence.source_filename == "invoice.PDF"
    assert "Monthly plan 499 INR" in prepared.evidence.extracted_text
    assert prepared.evidence.provenance == "original"
    assert prepared.vision_images == ()


def test_mixed_pdf_sends_only_scanned_pages_as_images():
    prepared = ingest_upload("case", "invoice.pdf", pdf_bytes("Monthly plan 499 INR before GST", None))
    assert "Monthly plan 499 INR" in prepared.evidence.extracted_text
    assert prepared.evidence.provenance == "image_derived"
    assert len(prepared.vision_images) == 1
    with Image.open(BytesIO(prepared.vision_images[0])) as image:
        assert image.format == "JPEG"
        assert max(image.size) <= 1600


@pytest.mark.parametrize(("suffix", "image_format"), [("png", "PNG"), ("jpeg", "JPEG")])
def test_screenshot_is_bounded_and_normalized(suffix, image_format):
    raw = BytesIO()
    Image.new("RGB", (2400, 600)).save(raw, format=image_format)
    prepared = ingest_upload("case", f"shot.{suffix}", raw.getvalue())
    assert prepared.evidence.raw_text is None
    assert prepared.evidence.provenance == "image_derived"
    with Image.open(BytesIO(prepared.vision_images[0])) as image:
        assert image.size == (1600, 400)


@pytest.mark.parametrize(("filename", "data", "match"), [
    ("file.txt", b"hi", "PDF, PNG, or JPEG"),
    ("file.pdf", b"", "nonempty"),
    ("file.pdf", b"wrong signature", "readable PDF"),
    ("file.pdf", b"%PDF-broken", "could not be read"),
    ("file.png", b"not an image", "could not be read"),
    ("file.jpg", b"\x89PNG\r\n\x1a\n", "could not be read"),
])
def test_invalid_upload_offers_paste_fallback(filename, data, match):
    with pytest.raises(IngestionError, match=match) as error:
        ingest_upload("case", filename, data)
    assert "paste" in str(error.value).lower()


def test_upload_limits_are_enforced_before_processing():
    with pytest.raises(IngestionError, match="8 MiB"):
        ingest_upload("case", "file.pdf", bytes(8 * 1024 * 1024 + 1))
    with pytest.raises(IngestionError, match="1–3 pages"):
        ingest_upload("case", "file.pdf", pdf_bytes("first", "second", "third", "fourth"))
    with pytest.raises(IngestionError, match="20,000"):
        ingest_text("case", "x" * 20_001)


def test_image_pixel_limit_is_enforced():
    raw = BytesIO()
    Image.new("1", (5000, 4100)).save(raw, format="PNG")
    with pytest.raises(IngestionError, match="20 megapixels"):
        ingest_upload("case", "too-large.png", raw.getvalue())
