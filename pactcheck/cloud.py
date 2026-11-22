"""Optional reading with Amazon Textract (no Bedrock, no GPU). Off unless the user turns it on.

Textract only reads: text from photos and scans, and invoice line items, GST and totals from
bills. Every amount and verdict is still worked out by the Python checker.

Credentials come from the standard AWS chain (~/.aws/credentials or environment variables);
they are never stored or shown by the app. Region: AWS_REGION, the profile's region, or us-west-2.
"""

from __future__ import annotations

import os
import re
from decimal import Decimal
from functools import lru_cache
from io import BytesIO

from .pdftables import TableDoc, TableItem, money

DEFAULT_REGION = "us-west-2"


class CloudError(RuntimeError):
    """Textract could not be used; the caller falls back to local reading."""


@lru_cache(maxsize=1)
def _client():
    import boto3
    from botocore.config import Config

    session = boto3.Session()
    if session.get_credentials() is None:
        raise CloudError("No AWS credentials found on this computer.")
    region = os.environ.get("AWS_REGION") or session.region_name or DEFAULT_REGION
    return session.client("textract", region_name=region,
                          config=Config(connect_timeout=10, read_timeout=40,
                                        # "standard" retries also cover dropped connections on flaky networks
                                        retries={"max_attempts": 4, "mode": "standard"}))


def available() -> bool:
    try:
        import boto3

        return boto3.Session().get_credentials() is not None
    except Exception:
        return False


def reset() -> None:
    _client.cache_clear()


def _png(data: bytes) -> bytes:
    """Textract takes PNG or JPEG up to 10 MB; convert anything else (WebP) and shrink huge photos."""
    from PIL import Image, ImageOps

    with Image.open(BytesIO(data)) as image:
        if image.format in ("PNG", "JPEG") and len(data) < 9_000_000:
            return data
        image = ImageOps.exif_transpose(image).convert("RGB")
        image.thumbnail((3000, 3000))
        out = BytesIO()
        image.save(out, "PNG")
        return out.getvalue()


def _call(name: str, data: bytes) -> dict:
    from botocore.exceptions import BotoCoreError, ClientError

    try:
        return getattr(_client(), name)(Document={"Bytes": _png(data)})
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code in ("ExpiredTokenException", "UnrecognizedClientException", "InvalidSignatureException"):
            reset()
            raise CloudError("The AWS credentials have expired. Get fresh ones from the event page.") from exc
        if code in ("AccessDeniedException",):
            raise CloudError("This AWS account is not allowed to use Textract.") from exc
        raise CloudError(f"Textract error: {code or 'unknown'}.") from exc
    except BotoCoreError as exc:
        raise CloudError("Could not reach AWS. Check the internet connection.") from exc


def read_text(image: bytes) -> tuple[str, float]:
    """Lines of text, top to bottom, and the mean confidence (0-1)."""
    blocks = [b for b in _call("detect_document_text", image).get("Blocks", []) if b["BlockType"] == "LINE"]
    if not blocks:
        return "", 0.0
    from .ocr import unglue

    text = unglue("\n".join(b["Text"] for b in blocks))  # same clean-up as local OCR ("4,72O.00" -> "4,720.00")
    return text, sum(b.get("Confidence", 0) for b in blocks) / len(blocks) / 100


def _value(field: dict) -> str:
    return (field.get("ValueDetection") or {}).get("Text", "").strip()


def _amount(text: str) -> Decimal | None:
    found = re.findall(r"-?\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|-?\d+(?:\.\d{1,2})?", text.replace(" ", ""))
    return money(found[-1]) if found else None


def read_expense(image: bytes) -> TableDoc | None:
    """Invoice line items plus subtotal, tax and total, as the table reader's TableDoc."""
    response = _call("analyze_expense", image)
    doc = TableDoc()
    taxes: list[Decimal] = []
    for expense in response.get("ExpenseDocuments", []):
        for group in expense.get("LineItemGroups", []):
            for line in group.get("LineItems", []):
                fields = {f["Type"]["Text"]: _value(f) for f in line.get("LineItemExpenseFields", [])}
                item = fields.get("ITEM") or fields.get("EXPENSE_ROW", "")
                amount = _amount(fields.get("PRICE", ""))
                if not item or amount is None:
                    continue
                if re.search(r"\b(?:sub\s*-?\s*total|total|c?gst|sgst|igst|tax)\b", item.lower()) and not re.search(
                        r"[a-z]{4,}", re.sub(r"total|gst|tax|amount|before|after|add|inr", "", item.lower())):
                    continue  # a totals or GST row that Textract listed as an item
                if re.search(r"discount|coupon", item.lower()) and amount > 0:
                    amount = -amount
                qty = re.match(r"\s*(\d+(?:\.\d+)?)\s*(.*)", fields.get("QUANTITY", ""))
                lines = [ln.strip() for ln in item.splitlines() if ln.strip()]
                doc.items.append(TableItem(
                    title=" ".join(lines[:2]) if len(lines) > 1 and len(lines[0].split()) <= 4 else lines[0],
                    detail=" ".join(lines), amount=amount, rate=_amount(fields.get("UNIT_PRICE", "")),
                    quantity=Decimal(qty.group(1)) if qty else None, unit=qty.group(2).strip() if qty else "",
                    text=" ".join(lines)))
        for field in expense.get("SummaryFields", []):
            kind, value = field.get("Type", {}).get("Text"), _value(field)
            amount = _amount(value) if re.search(r"\d", value) else None
            if amount is None:
                continue
            if kind == "SUBTOTAL" and doc.subtotal is None:
                doc.subtotal = amount
            elif kind == "TOTAL" and doc.total is None:
                doc.total = amount
            elif kind == "TAX":
                taxes.append(amount)
            elif kind in ("SHIPPING_HANDLING_CHARGE", "SERVICE_CHARGE", "GRATUITY") and amount > 0:
                label = ((field.get("LabelDetection") or {}).get("Text") or kind.replace("_", " ").title()).strip(" :")
                doc.items.append(TableItem(title=label, detail=label, amount=amount, text=f"{label} {value}"))
            elif kind == "DISCOUNT" and doc.discount is None:
                doc.discount, doc.discount_text = abs(amount), f"Discount {value}"
    if taxes:
        doc.summary.append(("Tax lines", sum(taxes, Decimal(0))))
    doc.source = "textract"
    return doc if doc.items else None
