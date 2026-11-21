"""Itemised tables read from digital PDFs (quotes, proposals, tax invoices, receipts).

PyMuPDF finds the table grid; each cell is then read with normal text extraction so that
numbers like "3,60,000.00" stay intact. The result is a list of line items plus the
document's subtotal and total, which tell us whether line amounts include GST.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

DESC_HEAD = r"descr|particular|item|component|service|profile|billing head|head|product|work"
AMOUNT_HEAD = r"amount|amt|total|taxable|billed|value"
QTY_HEAD = r"qty|quantity|pax|area|^units?$|^units?\s*\(|nos"  # not "Unit Rate"
RATE_HEAD = r"rate|mrp|unit price|price"
INDEX_HEAD = r"^(?:#|sl\.?|s\.?\s*no\.?|no\.?|sr\.?)$"


@dataclass
class TableItem:
    title: str  # first line of the description cell
    detail: str  # the whole description cell
    amount: Decimal  # signed line amount (discounts are negative)
    quantity: Decimal | None = None
    unit: str = ""
    rate: Decimal | None = None
    text: str = ""  # everything on the row, for quoting as proof


@dataclass
class TableDoc:
    items: list[TableItem] = field(default_factory=list)
    subtotal: Decimal | None = None
    total: Decimal | None = None
    discount: Decimal | None = None  # a discount printed under the table, not as an item row
    discount_text: str = ""
    summary: list[tuple[str, Decimal]] = field(default_factory=list)  # (label, amount) rows under the items
    source: str = "pdf"  # "pdf" (digital table) or "textract" (Amazon Textract invoice reader)

    @property
    def gst(self) -> tuple[str, Decimal | None]:
        """('exclusive', rate%) when GST is added on the subtotal; ('inclusive', None) when lines are final."""
        lines = sum((i.amount for i in self.items), Decimal(0)) - (self.discount or 0)
        if self.total is not None and abs(lines - self.total) < 1:
            return "inclusive", None
        base = self.subtotal if self.subtotal is not None else lines
        if self.total is not None and base and abs(base - lines) < 1 and self.total > base:
            rate = ((self.total - base) / base * 100).quantize(Decimal("0.01"))
            for standard in (Decimal(5), Decimal(12), Decimal(18), Decimal(28), Decimal(3)):
                if abs(rate - standard) <= Decimal("0.05"):
                    return "exclusive", standard
        return "unknown", None


def money(text: str | None) -> Decimal | None:
    if not text:
        return None
    cleaned = text.replace("₹", "").replace("INR", "").replace(",", "").replace(" ", "").strip()
    m = re.fullmatch(r"\(?(-?\d+(?:\.\d{1,2})?)\)?", cleaned)
    if not m:
        return None
    try:
        return Decimal(m.group(1))
    except InvalidOperation:
        return None


def _cell_text(page, cell) -> str:
    import pymupdf

    if not cell:
        return ""
    return page.get_textbox(pymupdf.Rect(cell)).strip()


def _flat(text: str) -> str:
    return " ".join(text.split())


def _header_columns(cells: list[str]) -> dict[str, int] | None:
    low = [_flat(c).lower() for c in cells]
    cols: dict[str, int] = {}
    for i, c in enumerate(low):
        if not c:
            continue
        if re.match(INDEX_HEAD, c):
            cols.setdefault("index", i)
        elif re.search(DESC_HEAD, c) and "desc" not in cols:
            cols["desc"] = i
        elif re.search(QTY_HEAD, c) and "qty" not in cols:
            cols["qty"] = i
        elif re.search(RATE_HEAD, c) and "rate" not in cols and not re.search(r"amount|amt|total", c):
            cols["rate"] = i
        if re.search(AMOUNT_HEAD, c):
            cols["amount"] = i  # rightmost amount-like column wins
    return cols if "desc" in cols and "amount" in cols else None


def read_pdf_tables(data: bytes, text: str = "") -> TableDoc | None:
    """Ruled tables first (PyMuPDF grid detection); otherwise numbered rows in the page text."""
    import pymupdf

    with pymupdf.open(stream=data, filetype="pdf") as document:
        for page in document:
            try:
                tables = page.find_tables().tables
            except Exception:  # table detection is best effort
                continue
            for table in tables:
                rows = [[_cell_text(page, c) for c in row.cells] for row in table.rows]
                doc = _read_rows(rows)
                if doc and doc.items:
                    return doc
    return read_text_table(text) if text else None


UNIT_WORDS = (r"rooms?|pkgs?|packages?|pax|nos?|pcs?|units?|sq\.?\s*ft|sqft|lots?|jobs?|halls?|sets?|kgs?|ltrs?|"
              r"nights?|days?|months?|years?|seats?|users?|licen[cs]es?|visits?|tests?|hrs?|hours?")


def read_text_table(text: str) -> TableDoc | None:
    """Tables without grid lines: numbered rows like '1 Resort Stay 1 Room 1,15,000.00 1,15,000.00'.

    The last money figure is the line amount and the one before it the unit rate. Lines between
    numbered rows are the description's details. Needs a header row and at least one numbered row.
    """
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    start = next((n for n, ln in enumerate(lines)
                  if re.search(r"(?:^#|\bsl\.?|\bs\.?\s*no)", ln.lower()) and re.search(r"amount|total|rate|price|inr", ln.lower())), None)
    if start is None:
        return None
    doc = TableDoc()
    expected = 1
    for line in lines[start + 1:]:
        low = line.lower()
        if re.search(r"sub\s*-?\s*total|taxable|grand\s*total|\btotal\b|payable|in words", low):
            break
        m = re.match(rf"^{expected}[.)]?\s+(.*)$", line)
        found = re.findall(MONEY_RE, line)
        if m and found:
            body = m.group(1)
            first_money = body.find(found[0].lstrip("-"))
            head = body[:first_money].strip() if first_money >= 0 else body
            qm = re.search(rf"(?:\s|^)(\d+(?:\.\d+)?)\s*({UNIT_WORDS})\.?\s*$", head, flags=re.I) or \
                re.search(r"(?:\s)(\d{1,3})()\s*$", head)  # a bare quantity column: "Burger 1"
            title = head[:qm.start()].strip() if qm else re.sub(r"\s+\d{4,8}\s*$", "", head).strip()
            amount = money(found[-1])
            rate = money(found[-2]) if len(found) >= 2 else None
            doc.items.append(TableItem(
                title=title, detail=title, amount=amount if amount is not None else Decimal(0),
                quantity=Decimal(qm.group(1)) if qm else None, unit=qm.group(2) if qm else "", rate=rate, text=line))
            expected += 1
        elif doc.items and not re.fullmatch(r"\(?inr\)?|amount|\(inr\)", low):
            doc.items[-1].detail = _flat(doc.items[-1].detail + " " + line)
            doc.items[-1].text = _flat(doc.items[-1].text + " " + line)
    return doc if doc.items else None


def _read_rows(rows: list[list[str]]) -> TableDoc | None:
    cols = None
    doc = TableDoc()
    for cells in rows:
        if cols is None:
            cols = _header_columns(cells)
            continue
        if _header_columns(cells):
            continue  # a repeated header row
        get = lambda key: cells[cols[key]] if key in cols and cols[key] < len(cells) else ""  # noqa: E731
        index, desc, amount = _flat(get("index")), get("desc"), money(_flat(get("amount")))
        if amount is None:  # amount may sit in another trailing cell
            amount = next((money(_flat(c)) for c in reversed(cells) if money(_flat(c)) is not None), None)
        numbered = bool(re.fullmatch(r"\d{1,3}\.?", index)) if "index" in cols else bool(_flat(desc))
        if numbered and _flat(desc) and amount is not None:
            qty_text = _flat(get("qty"))
            qm = re.match(r"(\d+(?:\.\d+)?)\s*(.*)", qty_text)
            doc.items.append(TableItem(
                title=_flat(desc.splitlines()[0]), detail=_flat(desc), amount=amount,
                quantity=Decimal(qm.group(1)) if qm else None, unit=qm.group(2).strip() if qm else "",
                rate=money(_flat(get("rate"))), text=_flat(" ".join(c for c in cells if c))))
            continue
        label = _flat(" ".join(c for c in cells if c and money(_flat(c)) is None))
        if doc.items and not index and _flat(desc) and amount is None and not label.lower().startswith(("total", "sub")):
            doc.items[-1].detail = _flat(doc.items[-1].detail + " " + desc)  # wrapped description line
            doc.items[-1].text = _flat(doc.items[-1].text + " " + desc)
            continue
        if amount is not None and label:
            _add_summary(doc, label, amount)
    doc.items = [i for i in doc.items if not re.match(r"(?:grand\s*)?(?:sub\s*-?\s*)?total|net\s*payable", i.title.lower())]
    return doc


def _add_summary(doc: TableDoc, label: str, amount: Decimal) -> None:
    doc.summary.append((label, amount))
    low = label.lower()
    if re.search(r"discount|coupon|savings", low):
        doc.discount, doc.discount_text = abs(amount), label
    elif re.search(r"sub\s*-?\s*total|taxable", low):
        doc.subtotal = amount
    elif re.search(r"\btotal\b|payable", low):
        doc.total = amount


SUMMARY_LINE = r"sub\s*-?\s*total|taxable value|grand\s*total|\btotal\b|payable"
MONEY_RE = r"-?\d{1,3}(?:,\d{2,3})+(?:\.\d{2})?|-?\d+\.\d{2}"


def fill_summary_from_text(doc: TableDoc, text: str) -> None:
    """Subtotal and total printed outside the table grid ('Quoted Subtotal (Excl. GST) 3,60,000.00')."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for n, line in enumerate(lines):
        low = line.lower()
        if doc.discount is None and re.search(r"discount|coupon|savings", low) and not re.search(r"\d\s*%|applies|note", low):
            found = re.findall(MONEY_RE, line)
            if found and not any(i.title.lower() in low for i in doc.items):
                doc.discount, doc.discount_text = abs(money(found[-1]) or 0), line
            continue
        if not re.search(SUMMARY_LINE, low) or re.search(r"in words|salesperson|commitment|note|assurance", low):
            continue
        found = re.findall(MONEY_RE, line)
        if not found and n + 1 < len(lines) and re.fullmatch(r"(?:₹|rs\.?|inr)?\s*(" + MONEY_RE + r")", lines[n + 1], re.I):
            found = re.findall(MONEY_RE, lines[n + 1])  # amount on the next line
        if not found:
            continue
        amount = money(found[-1])
        if amount is None:
            continue
        if re.search(r"sub\s*-?\s*total|taxable", low):
            doc.subtotal = doc.subtotal if doc.subtotal is not None else amount
        elif doc.total is None or not any(lbl for lbl, _ in doc.summary if re.search(r"total|payable", lbl.lower())):
            doc.total = amount  # the last total-like line wins, unless the table itself had one
