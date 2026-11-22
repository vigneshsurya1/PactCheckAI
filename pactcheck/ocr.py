"""Local OCR for screenshots and scanned PDFs. Runs on this computer; nothing is uploaded."""

from __future__ import annotations

from functools import lru_cache

MAX_SIDE = 2000  # downscale very large photos for speed
MIN_SIDE = 1800  # upscale small ones so thin or handwritten strokes are read


@lru_cache(maxsize=1)
def _engine():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR()


def _prepare(data: bytes) -> bytes:
    from io import BytesIO

    from PIL import Image, ImageOps

    with Image.open(BytesIO(data)) as image:
        image = ImageOps.exif_transpose(image).convert("RGB")
        if max(image.size) > MAX_SIDE:
            image.thumbnail((MAX_SIDE, MAX_SIDE))
        elif max(image.size) < MIN_SIDE:
            # Small phone photos and screenshots read better enlarged (handwriting especially).
            scale = min(MIN_SIDE / max(image.size), 1.6)  # big jumps blur tiny receipts instead of helping
            image = image.resize((round(image.width * scale), round(image.height * scale)), Image.LANCZOS)
        out = BytesIO()
        image.save(out, "PNG")
        return out.getvalue()


def unglue(text: str) -> str:
    """OCR often drops spaces: 'ProductRs699' -> 'Product Rs 699', '20Nov' -> '20 Nov'."""
    import re

    text = text.replace("：", ":").replace("，", ",")  # full-width punctuation
    # A space inside an amount: "4, 720.00" -> "4,720.00" (only when the rest looks like money).
    text = re.sub(r"(?<=\d),\s+(?=\d{3}(?:\.\d{2}\b|,\d{3}))|(?<=\d),\s+(?=\d{2},\d{3})", ",", text)
    # Letter O read for a zero inside an amount: "4,72O.O0" -> "4,720.00", "2,399.OO" -> "2,399.00".
    previous = None
    while previous != text:
        previous = text
        text = re.sub(r"(?<=\d[,.])[Oo]|(?<=\d)[Oo](?=[\d,.Oo])|(?<=\.\d)[Oo]|(?<=[\d][,.]\d)[Oo]|(?<=\d\.)[Oo]", "0", text)
    # A comma read as a full stop inside an amount: "27.726.46" -> "27,726.46", "1.23.456.00" -> "1,23,456.00".
    text = re.sub(r"(?<![\d.,])(\d{1,2})\.(\d{2})\.(\d{3})\.(\d{2})(?![\d.,])", r"\1,\2,\3.\4", text)
    text = re.sub(r"(?<![\d.,])(\d{1,3})\.(\d{3})\.(\d{2})(?![\d.,])", r"\1,\2.\3", text)
    # ₹ read as a capital R stuck to an amount: "R2,199.00" -> "₹2,199.00" (not "R2D2" or model codes).
    text = re.sub(r"(?<![A-Za-z0-9])R(?=\d{1,3}(?:,\d{2,3})+(?:\.\d{2})?\b)", "₹", text)
    # A handwritten ₹ read as F, only before a full amount with paise: "F4,999.00" -> "₹4,999.00".
    text = re.sub(r"(?<![A-Za-z0-9])F(?=\d{1,3}(?:,\d{2,3})+\.\d{2}\b)", "₹", text)
    # Letter o for zero before a unit: "2o L" -> "20 L", "1o kg" -> "10 kg".
    text = re.sub(r"(?<=\d)[oO](?=\s?(?:l|ltr|litres?|kg|gb|tb|w)\b)", "0", text, flags=re.I)
    # A handwritten 9 read as q after "Size": "Size q" -> "Size 9".
    text = re.sub(r"(?i)(\bsize\s*:?\s*)q\b", r"\g<1>9", text)
    # A rupee sign the OCR model doesn't know comes out as some other symbol ("天48,000/-").
    text = re.sub(r"(?<![A-Za-z0-9])[^\x00-\x7F₹](?=\s?\d)", "₹", text)
    text = re.sub(r"\b[Gg]\s?[Ss]\s?[Tt]\b", "GST", text)  # OCR reads GST as 'GsT' / 'Gs T'
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)
    text = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z]{2,})", " ", text)  # '4KSmart' -> '4K Smart'
    text = re.sub(r"(?<=[A-Za-z]{2})(?=\d)", " ", text)
    text = re.sub(r"(?<=\d)(?=[A-Z][a-z])", " ", text)
    # the camel-case split above breaks "mAh" into "m Ah" ("20,000 m Ah", "20,000m Ah")
    text = re.sub(r"(?<=\d)\s*m\s+Ah\b", " mAh", text)
    text = re.sub(r"\bm\s+Ah\b", "mAh", text)
    return text


def image_to_text(data: bytes) -> tuple[str, float]:
    """Return the recognised text (top-to-bottom lines) and the mean confidence 0-1."""
    result, _ = _engine()(_prepare(data))
    if not result:
        return "", 0.0
    boxes = []
    for box, text, score in result:
        top = min(point[1] for point in box)
        left = min(point[0] for point in box)
        height = max(point[1] for point in box) - top
        boxes.append((top, left, height, text, float(score)))
    boxes.sort()
    lines: list[list[tuple]] = []
    for item in boxes:  # merge boxes on the same visual row
        if lines and abs(item[0] - lines[-1][0][0]) < max(item[2], 8) * 0.6:
            lines[-1].append(item)
        else:
            lines.append([item])
    text = "\n".join(" ".join(b[3] for b in sorted(line, key=lambda b: b[1])) for line in lines)
    text = unglue(text)
    confidence = sum(b[4] for b in boxes) / len(boxes)
    return text, confidence


def pdf_pages_to_text(data: bytes) -> tuple[str, float]:
    import pymupdf

    texts, scores = [], []
    with pymupdf.open(stream=data, filetype="pdf") as document:
        for page in document:
            png = page.get_pixmap(dpi=200).tobytes("png")
            text, score = image_to_text(png)
            texts.append(text)
            if text:
                scores.append(score)
    return "\n".join(t for t in texts if t), (sum(scores) / len(scores) if scores else 0.0)
