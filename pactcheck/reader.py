"""Local, rule-based reader: turns offer and bill text into structured facts.

No AI and no internet. It recognises common Indian broadband and shopping wording
(English plus a little Tanglish/Tamil). Anything it cannot read stays blank for the
user to fill in during review; it never invents a value.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from .schemas import CaseFacts, Commitment, ObservedCharge, SourceRef

MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8,
          "sep": 9, "oct": 10, "nov": 11, "dec": 12}
MON = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b\.?"
WORD_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
                "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
NUM = r"(\d{1,2}|" + "|".join(WORD_NUMBERS) + r")"

ITEM_WORDS = {
    "installation": r"install|set[- ]?up\b|fitting",
    "delivery": r"deliver|shipping|courier",
    "discount": r"discount|coupon|\boff\b|savings",
    "plan": r"\bplan\b|broadband|internet|wifi|wi-fi|fib(?:re|er)|rental|recurring|subscription|\bpack\b(?!\s*of\s*\d)|monthly charge",  # "data pack", not "Pack of 4"
    "product": r"product|\bitem\b|\bmrp\b",
}
FREE = (r"\bfree\b|waived?|no charges?|no .{0,20}charge|ilavasam|இலவசம்|complimentary"
        r"|\b(?:zero|no|nil)\b.{0,30}\bdeposit\b|\bzero\b.{0,30}\b(?:charges?|fees?|cost)\b")  # "Zero Router Security Deposit"
MONTHLY = r"/\s*m(?:on)?th|per month|monthly|a month|\bp\.?m\.?\b|months?|maasam|masam|மாதம்"
# No GST at all: the price is final. "NO GST (GST Exempt / Not charged)", "non-GST bill"
NO_GST = (r"\bno\s*gst\b(?!\s*(?:no\b|number|in\b))|gst\s*(?:exempt(?:ed)?|not\s*(?:charged|applicable)|nil)\b"
          r"|tax\s*(?:exempt|free)\b|non[- ]gst")
EXCLUSIVE = r"\+\s*(?:\d+\s*%\s*)?(?:gst|tax)|plus\s+(?:\d+\s*%\s*)?(?:gst|tax)|before\s+(?:gst|tax)|excl|exclusive of|without (?:gst|tax)|gst extra|tax extra"
INCLUSIVE = (r"incl(?:usive|uding|\.)?|\binc\.?\s*(?:of\s*)?(?:all\s*)?(?:gst|tax)|gst included|tax included|with (?:gst|tax(?:es)?)\b|all[- ]in|no (?:separate|additional|extra) (?:gst|tax)|no tax"
             r"|" + NO_GST)


def _norm(text: str) -> str:
    # PDFs often carry odd dashes: soft hyphen (U+00AD), hyphen (U+2010), non-breaking hyphen (U+2011).
    for dash in ("–", "—", "−", "­", "‐", "‑"):
        text = text.replace(dash, "-")
    return text


@dataclass
class _Date:
    start: int
    end: int
    value: date | None  # None when the year is unknown
    last: date | None = None  # end of a range
    month_only: bool = False
    year_assumed: bool = False


def _month(token: str) -> int:
    return MONTHS[token[:3].lower()]


def _last_day(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def find_dates(text: str, default_year: int | None = None) -> list[_Date]:
    low = _norm(text).lower()
    found: list[_Date] = []
    taken: list[tuple[int, int]] = []

    def free(a: int, b: int) -> bool:
        return all(b <= s or a >= e for s, e in taken)

    def safe(y: int, m: int, d: int) -> date | None:
        try:
            return date(y, m, d)
        except ValueError:
            return None

    patterns = [
        ("iso", r"\b(\d{4})-(\d{2})-(\d{2})\b"),
        ("dmy", r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b"),  # 01/10/2026, 01.10.2026, 01-10-2026
        ("dmy2", r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{2})\b"),
        ("garbled", r"\b\d{1,2}\s*/\s*[a-z0-9]{1,3}\s*/\s*\d{2,4}\b"),  # OCR-damaged date like 21/m/26
        ("drange", r"\b(\d{1,2})\s*(?:-|to)\s*(\d{1,2})(?:st|nd|rd|th)?\s+" + MON + r",?\s*(\d{4})?"),
        ("mrange", r"\b" + MON + r"\s*(?:-|to)\s*" + MON + r",?\s*(\d{4})"),
        ("day", r"\b(\d{1,2})(?:st|nd|rd|th)?(?:\s+|-)(?:of\s+)?" + MON + r"[,-]?\s*(\d{4})?"),
        ("monthyear", r"\b" + MON + r",?\s+(\d{4})\b"),
        ("time", r"\b\d{1,2}[:.]\d{2}\s*(?:am|pm)?\b"),
    ]
    for kind, pattern in patterns:
        for m in re.finditer(pattern, low):
            if not free(m.start(), m.end()):
                continue
            g = m.groups()
            item: _Date | None = None
            if kind == "iso":
                item = _Date(m.start(), m.end(), safe(int(g[0]), int(g[1]), int(g[2])))
            elif kind == "dmy":
                item = _Date(m.start(), m.end(), safe(int(g[2]), int(g[1]), int(g[0])))
            elif kind == "dmy2":
                item = _Date(m.start(), m.end(), safe(2000 + int(g[2]), int(g[1]), int(g[0])))
            elif kind in ("garbled", "time"):
                if kind == "time" and not re.search(r"am|pm|:", m.group(0)):
                    continue  # "107.82" is money, not a time
                item = _Date(m.start(), m.end(), None)  # recognised only so its digits aren't read as money
            elif kind == "drange":
                year = int(g[3]) if g[3] else default_year
                month = _month(g[2])
                item = _Date(m.start(), m.end(), safe(year, month, int(g[0])) if year else None,
                             safe(year, month, int(g[1])) if year else None, year_assumed=not g[3] and year is not None)
            elif kind == "mrange":
                year = int(g[2])
                item = _Date(m.start(), m.end(), date(year, _month(g[0]), 1), _last_day(year, _month(g[1])), month_only=True)
            elif kind == "day":
                year = int(g[2]) if g[2] else default_year
                item = _Date(m.start(), m.end(), safe(year, _month(g[1]), int(g[0])) if year else None,
                             year_assumed=not g[2] and year is not None)
            elif kind == "monthyear":
                year, month = int(g[1]), _month(g[0])
                item = _Date(m.start(), m.end(), date(year, month, 1), _last_day(year, month), month_only=True)
            if item:
                found.append(item)
                taken.append((m.start(), m.end()))
    found.sort(key=lambda d: d.start)
    # Two full dates joined by "to" / "-" / "till" are one period: "01/10/2026 to 31/10/2026".
    merged: list[_Date] = []
    for d in found:
        prev = merged[-1] if merged else None
        if (prev is not None and prev.value and d.value and prev.last is None and d.last is None
                and not prev.month_only and not d.month_only and d.value > prev.value
                and re.fullmatch(r"\s*(?:-|to|till|until|through|thru)\s*", low[prev.end:d.start])):
            merged[-1] = _Date(prev.start, d.end, prev.value, d.value,
                               year_assumed=prev.year_assumed or d.year_assumed)
        else:
            merged.append(d)
    return merged


def first_year(text: str) -> int | None:
    match = re.search(r"\b(20\d{2})\b", text)
    return int(match.group(1)) if match else None


@dataclass
class _Amount:
    value: Decimal
    start: int
    end: int
    currency: bool  # ₹ / Rs / INR, or written like money (42,000/- or 3,500.00)


# A number followed by one of these is a measurement ("20,000 mAh", "5 kg", "1.5 L"), not money.
MEASURE_UNIT = (r"^\s*(?:mah|ah|kgs?|gms?|grams?|g|gb|tb|mb|mbps|gbps|w|watts?|l|ltrs?|litres?|liters?|ml|mm|cm"
                r"|inch(?:es)?|ft|feet|tons?)\b")
PRICE_AFTER = r"^\s*(?:/-?|only|mattum|matum|per\b|/\s*m|a month|monthly|off\b|\+|plus|gst|incl|excl|before|each|rupees)"
PRICE_BEFORE = (r"(?:price|rate|cost|pay|plan|offer|just|at|for|rs|mrp|charge|fee)\s*[:\-]?\s*$"
                r"|[a-z)]\s+[-–:=]\s*$|[a-z)][:=]\s*$")  # a price list: "Burger - 250", "Coke: 60"


def find_amounts(text: str, dates: list[_Date], *, need_context: bool = False) -> list[_Amount]:
    """Money amounts in a line. Ignores dates, times, sizes (55-inch, 4K), codes (GSTIN), PIN codes and phones.

    With need_context, a bare number counts only when written like a price (Sir 499 mattum, 42,000/-).
    """
    low = _norm(text).lower()
    out = []
    pattern = r"(₹|rs\.?|inr|rupees?)?\s*(\d[\d,]*(?:\.\d{1,2})?)(\s*(?:%|percent|months?|mon\b|days?|maasam|masam|மாதம்|years?|yrs?))?"
    for m in re.finditer(pattern, low):
        number_start, number_end = m.start(2), m.end(2)
        if any(d.start <= number_start < d.end for d in dates):
            continue
        if m.group(3):  # a percentage or a duration, not money
            continue
        raw = m.group(2).replace(",", "")
        if raw.count(".") > 1 or raw.endswith(".") or not raw.replace(".", "").isdigit():
            continue
        currency = bool(m.group(1))
        before, after = low[max(0, number_start - 1):number_start], low[number_end:number_end + 12]
        if not currency and "," not in m.group(2) and "." not in m.group(2) and re.search(r"[a-z]+-\s*$", low[max(0, number_start - 12):number_start]):
            continue  # part of a code: SL-OFFER-025, SL-1029
        if not currency and re.match(MEASURE_UNIT, after):
            continue  # "20,000 mAh", "150 Ah", "5 kg": a measurement, never a price
        if not currency and (before.isalpha() or re.match(r"-?[a-z]", after)):
            continue  # glued to letters: 55-inch, 4k, 33aaacc, gst18
        if not currency and re.fullmatch(r"(19|20)\d{2}", raw):
            continue  # a year
        if not currency and len(raw.split(".")[0]) >= 6 and "," not in m.group(2):
            continue  # PIN code, phone or account number
        if not currency and re.search(r"(first|initial|for|next|of)\s*$", low[max(0, m.start() - 8):m.start()]):
            continue
        money_like = currency or "," in m.group(2) or bool(re.match(r"\.\d{2}\b", low[number_end - 3:number_end])) or after.startswith("/")
        if need_context and not money_like and not (re.match(PRICE_AFTER, after) or re.search(PRICE_BEFORE, low[max(0, number_start - 14):number_start])):
            continue
        out.append(_Amount(Decimal(raw), number_start, number_end, money_like))
    return out


NOISE = (r"gstin|gst\s*(?:no|number|reg)|\bpan\s*(?:no)?\s*:|\bcin\b|invoice\s*(?:no|number|#)|bill\s*(?:no|number|#)|receipt\s*no"
         r"|order\s*(?:id|no)|\bdate\s*[:\-]|\btime\s*:|cashier|customer\s*(?:name|id)?\s*:|\bph(?:one)?\s*(?:no)?\s*[:.]|mob(?:ile)?\s*[:.]"
         r"|e-?mail|www\.|\.com\b|address|\broad\b|street|nagar|\bpin\s*(?:code)?\s*[:\-]|mode of payment|payment mode|card no"
         r"|thank|visit again|signature|^estimate\b|reference\s*:|\bref\s*(?:no)?\s*[:.]|^issued\b|/\s*issued\b|prepared by"
         r"|synthetic|fictional|sample document"
         r"|shop\s*no\b|\bapt\.?\s*\d|\bflat\s*no|bill(?:ed)?\s*to\b|ship(?:ped)?\s*to\b|-\s*\d{6}\s*$"  # addresses
         # How the bill is paid, not what it costs: EMI and finance split lines.
         r"|down\s*-?\s*payment|finance\s*amount|balance\s*(?:for|to\s*be)?\s*finance|loan\s*amount|\bemi\b"
         r"|amount\s*financed|advance\s*(?:paid|received)|tenure")


def is_noise(line: str) -> bool:
    """Header/footer lines that never hold a promise or a charge: address, GSTIN, invoice no, date, cashier…"""
    return bool(re.search(NOISE, line.lower()))


def find_rate(text: str) -> Decimal | None:
    m = re.search(r"(\d{1,2}(?:\.\d+)?)\s*%", text)
    return Decimal(m.group(1)) if m else None


def find_tax_mode(low: str) -> str:
    if re.search(EXCLUSIVE, low):
        return "exclusive"
    if re.search(INCLUSIVE, low):
        return "inclusive"
    return "unknown"


DEVICES = (r"\b(?:router|modem|ont|extender|mesh|set[- ]?top|tv|television|phone|mobile|laptop|tablet|fridge|refrigerator"
           r"|washing machine|\bac\b|air conditioner|soundbar|speaker|bracket|lamp|camera|watch|charger|cable)\b")


def find_item(low: str) -> str | None:
    if re.search(DEVICES, low) and not re.search(r"install|deliver|shipping|discount|coupon|\boff\b|per month|/\s*m(?:on)?th|monthly", low):
        return "product"  # a Wi-Fi router is a product, not a broadband plan
    for item, words in ITEM_WORDS.items():
        if re.search(words, low):
            return item
    return None


def find_duration(low: str) -> int | None:
    m = re.search(r"(?:first|initial|for|next)\s+" + NUM + r"\s*(?:months?|maasam|masam)", low) or re.search(
        r"\b" + NUM + r"\s*(?:months?|maasam|masam)", low)
    if not m:
        return None
    token = m.group(1)
    return int(token) if token.isdigit() else WORD_NUMBERS[token]


def _clauses(text: str, *, split_commas: bool) -> list[str]:
    text = _norm(text)
    # Split sentences on full stops, but not inside "₹107.82" or after "Rs." / "incl." / "excl.".
    no_abbrev = r"(?<![Rr][Ss])(?<![Ii][Nn][Cc])(?<![Ii][Nn][Cc][Ll])(?<![Ee][Xx][Cc][Ll])(?<![Nn][Oo])"
    parts = re.split(no_abbrev + r"(?<!\d)\.(?=\s|$)|(?<=\d)\.(?=\s+[A-Za-z]|$)|[\n;]", text)
    out = []
    for part in parts:
        pieces = re.split(r",\s+(?![\d₹])", part) if split_commas else [part]
        for piece in pieces:
            piece = piece.strip(" ,:-\t")
            if piece:
                out.append(piece)
    return out


def item_name(clause: str, amount_start: int | None) -> str:
    """A short product name: '55-inch 4K Smart TV' from '55-inch 4KSmart TV-42,000/'."""
    text = clause[:amount_start] if amount_start is not None else clause
    text = re.sub(r"(₹|\brs\.?|\binr)\s*$", "", text, flags=re.I)
    text = re.sub(r"\b(free|complimentary|waived?|ilavasam|only|mattum|inclusive|including|incl|of gst|with gst|"
                  r"plus gst|\+ ?gst|gst|price|offer|special|just|at|for|is|the|a|an|quoted|product|item|cost|rate|mrp|amount|inr|rs|unit|units|one|final|net|selling|per|each|total"
                  r"|rough|estimate[ds]?|around|approx(?:imately|\.)?|about|roughly|will|be|with this|this|it|comes? to|included|includes)\b", " ", text, flags=re.I)
    # Chat phrasing around a product name: "Hi sir, yes! We have the Samsung TV" -> "Samsung TV"
    text = re.sub(r"^.*?\b(?:we have|we've got|available|i can (?:give|offer)|we (?:can|will) (?:give|offer|provide))\b\s*", "",
                  text, flags=re.I)
    text = re.sub(r"[+()\[\]:;!*@#=]", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" -–,./")
    return text[:60] if re.search(r"[A-Za-z]{2,}", text) else ""


def _ref(evidence: str, excerpt: str) -> list[SourceRef]:
    return [SourceRef(evidence=evidence, excerpt=excerpt)]  # type: ignore[arg-type]


# ---------------------------------------------------------------- offer

def read_offer_table(text: str) -> list[Commitment] | None:
    """Quotations laid out as a table: one promise per row. A ₹0 or 'complimentary' row is a free item."""
    rows = table_rows(text)
    if not rows:
        return None
    low_all = _norm(text).lower()
    year = first_year(text)
    valid_until = None
    for d in find_dates(text, year):
        if d.value and re.search(r"valid\s*(?:until|till|upto|up to|through)\s*:?\s*$", low_all[max(0, d.start - 25):d.start]):
            valid_until = d.value
    everything_inclusive = bool(re.search(
        r"all[- ]inclusive|(?:gst|tax(?:es)?)\s*(?:inclusive|included)"
        r"|incl(?:usive|uding|\.)?\s*(?:of\s*)?(?:all\s*)?(?:gst|taxes|tax|cgst)|" + NO_GST, low_all))
    everything_exclusive = bool(re.search(
        r"(?:\+|plus|excluding|exclusive of|excl\.?|before)\s*(?:all\s*)?(?:gst|taxes|tax)|(?:gst|tax)\s*extra", low_all))
    commitments = []
    for n, row in enumerate(rows, start=1):
        row_text = " ".join(row["lines"]).lower()
        name = re.sub(r"\s+", " ", row["name"])[:70]
        item = find_item(name.lower()) or find_item(row_text) or "product"
        free = row["amount"] == 0 or bool(re.search(FREE, row_text))
        tax_mode = find_tax_mode(row_text)
        if tax_mode == "unknown" and everything_inclusive != everything_exclusive:
            tax_mode = "inclusive" if everything_inclusive else "exclusive"
        commitments.append(Commitment(
            promise_id=f"p{n}", kind="waived_fee" if free else "fixed_price",  # type: ignore[arg-type]
            item=item if item in ("installation", "delivery", "plan") or not free else "product",  # type: ignore[arg-type]
            description=name, amount=None if free else row["amount"], tax_mode=tax_mode,  # type: ignore[arg-type]
            unit="order" if item == "delivery" else "once", effective_end=valid_until,
            sources=[SourceRef(evidence="offer", excerpt="\n".join(row["lines"]))]))
    table_lines = {line for row in rows for line in row["lines"]}
    discount = offer_discount(text, table_lines, year, valid_until)
    if discount:
        discount.promise_id = f"p{len(commitments) + 1}"
        commitments.append(discount)
    return commitments


MIN_ORDER = (r"(?:sub\s*-?\s*totals?|orders?|purchases?|bills?|cart(?:\s*value)?)\s*(?:value\s*)?(?:of|above|over|worth)?\s*"
             r"(?:₹|rs\.?|inr)?\s*([\d,]+(?:\.\d{1,2})?)\s*(?:or more|or above|and above|\+(?!\s*(?:\d+\s*%\s*)?(?:c|s|i)?gst|\s*tax))"
             r"|(?:minimum|min\.?)\s*(?:order|purchase|cart|sub\s*-?\s*total)?\s*(?:value\s*)?(?:of\s*)?(?:₹|rs\.?|inr)?\s*([\d,]+(?:\.\d{1,2})?)")


def offer_discount(text: str, table_lines: set[str], year: int | None, valid_until: date | None) -> Commitment | None:
    """A fixed ₹ discount promised outside the item table: a summary line or a salesperson note."""
    best: Commitment | None = None
    for clause in _clauses(text, split_commas=False):
        low = clause.lower()
        if clause in table_lines or not re.search(r"\bdiscount\b|\boff\b|cashback", low) or re.search(r"\d\s*%", low):
            continue
        if re.search(r"cashback", low):
            continue
        dates = find_dates(clause, year)
        min_match = re.search(MIN_ORDER, low)
        min_subtotal = Decimal((min_match.group(1) or min_match.group(2)).replace(",", "")) if min_match else None
        amounts = [a for a in find_amounts(clause, dates)
                   if a.value > 0 and not (min_match and min_match.start() <= a.start < min_match.end())]
        if not amounts:
            continue
        end = valid_until
        for d in dates:
            if d.value and re.search(r"(?:valid|till|until|through|upto|by)\s*\w*\s*$", low[max(0, d.start - 20):d.start]):
                end = d.last or d.value
        candidate = Commitment(
            promise_id="", kind="absolute_discount", item="discount", description="Discount",
            amount=amounts[0].value, unit="order", min_subtotal=min_subtotal, effective_end=end,
            sources=[SourceRef(evidence="offer", excerpt=clause)])
        if best is None:
            best = candidate
        elif best.amount == candidate.amount:
            # The same discount mentioned again (e.g. in the salesperson note): keep its conditions too.
            best.min_subtotal = best.min_subtotal or candidate.min_subtotal
            best.effective_end = candidate.effective_end or best.effective_end
            best.sources.extend(candidate.sources)
    return best


CHAT_TIME = r"^\s*\d{1,2}[:.]\d{2}\s*(?:am|pm)\w*(?:\s+\S{0,3})?\s*$"  # "11:30 AM", OCR "11:30 AMV ✓✓"


def join_chat(text: str) -> str:
    """WhatsApp/SMS screenshots: one line per message instead of one per wrapped screen line.

    Messages end at their timestamp. The phone status bar (clock, battery %) is dropped. Text that
    isn't a chat (fewer than two message timestamps) is returned unchanged.
    """
    lines = text.splitlines()
    if sum(bool(re.match(CHAT_TIME, ln, re.I)) for ln in lines) < 2:
        return text
    messages, current = [], []
    for line in lines:
        s = line.strip()
        if re.match(CHAT_TIME, s, re.I):
            if current:
                messages.append(" ".join(current))
                current = []
            continue
        if not s or re.match(r"^\d{1,2}:\d{2}(?!\s*(?:am|pm))", s, re.I) or (len(s) < 25 and re.search(r"\d{1,3}\s*%\s*$", s)):
            continue  # status bar: clock, signal, battery
        current.append(s)
    if current:
        messages.append(" ".join(current))
    return "\n".join(messages)


def join_label_values(text: str) -> str:
    """Form-style quotes read one cell per line ("Home Delivery:" / "Free") become "Home Delivery: Free".

    Only a short label ending in ':' followed by a short value line without its own ':' is joined,
    so headings above a list ("Complimentary offers:") keep the rest of the list on separate lines.
    """
    text = re.sub(r":\s*:", ":", text)  # "Mobile Insurance : : Not Included"
    raw = text.splitlines()
    lines: list[str] = []
    for line in raw:  # a colon on a line of its own belongs to the label above: "Home Delivery" / ":" / "Free"
        if line.strip() == ":" and lines:
            lines[-1] = lines[-1].rstrip() + ":"
        elif lines and re.fullmatch(FORM_LABEL, lines[-1].strip(), flags=re.I) and line.strip() and ":" not in line:
            lines[-1] = lines[-1].strip() + ":"  # a known label with no colon at all: "Variant" / "16GB RAM / 512GB SSD"
            lines.append(line)
        else:
            lines.append(line)
    out: list[str] = []
    n = 0
    while n < len(lines):
        line = lines[n].rstrip()
        nxt = lines[n + 1].strip() if n + 1 < len(lines) else ""
        if (re.fullmatch(r"\s*[A-Za-z][\w ()'/.&-]{1,30}\s*[:'’]+\s*", line) and nxt and ":" not in nxt
                and len(nxt) <= 45 and not re.match(r"[-•*–]", nxt)):  # a bulleted list stays a list
            out.append(f"{line.strip().rstrip(':’' + chr(39)).rstrip()}: {nxt}")
            n += 2
            continue
        if (re.fullmatch(r"\s*[A-Za-z][\w ()'/.&-]{1,30}", line) and re.match(r":\s*\S", nxt) and len(nxt) <= 46
                and ":" not in nxt[1:]):
            out.append(f"{line.strip()}: {nxt[1:].strip()}")  # "Item" / ": Xnova Note 14 5G"
            n += 2
            continue
        out.append(line)
        n += 1
    return "\n".join(out)


# Lines that state what the whole quote comes to: "Final Price : ₹21,999", "Net Amount Payable".
TOTAL_LABEL = r"final\s+(?:price|amount|cost|payable)|net\s+(?:amount|payable)|amount\s+payable|total\s+(?:price|cost)"
# A quote that says its price is all-in: no tax or charge will be added on top.
ALL_IN = r"no\s+(?:extra|hidden|additional|other|service)\s+(?:charges?|costs?|fees?)|all[- ]?inclusive|all[- ]in\s+price"
GENERIC_PRICE_NAMES = {"handset", "device", "product", "unit", "item", "base", "phone", "mobile", "model", "selling",
                       "list", "ex-showroom", "ex showroom", "price", "cost"}
NOT_INCLUDED = r"^\s*([A-Za-z][A-Za-z /&.-]{2,30}?)\s*[.:\-]*\s*(?:not\s+(?:included|applicable|opted|required|needed)|excluded|nil)\s*\.?$"


def _split_free_items(clause: str) -> list[str]:
    """'a FREE wall mount and FREE installation' is two promises."""
    # also "Installation is FREE (worth 1500), and there is Zero Router Security Deposit required"
    parts = re.split(r",?\s+(?:and|&|,|plus)\s+(?=(?:a\s+|there\s+is\s+|there's\s+)?(?:free|complimentary|zero|no)\b)",
                     clause, flags=re.I)
    return [p for p in parts if p.strip()]


# Field names on a form-style estimate, when the reader drops the colon after them.
FORM_LABEL = (r"(?:product|item|model|variant|colou?r|shade|finish|size|pack(?:\s*size)?|configuration|specs?"
              r"|specification|capacity|storage|warranty|edition|material|fabric|weight|battery|customer)")
DETAIL_LABEL = (r"^(?:variant|colou?r|shade|finish|size|pack(?:\s*size)?|configuration|config|specs?|specification"
                r"|jars?|capacity|storage|memory|ram|warranty|edition|material|fabric|weight|battery"
                r"|model\s*no\.?)\b\s*[:\-]?\s*\S")


def _attach_details(commitments: list[Commitment], lines: list[str], headline: str) -> None:
    """Put the estimate's variant lines on the product they describe, so features like RAM, colour or size
    are compared with the bill line ("AeroBook 14 Laptop (8GB RAM / 512GB SSD)")."""
    if not lines:
        return
    products = [c for c in commitments if c.kind in ("fixed_price", "promotional_price") and c.item == "product"]
    if not products:
        return
    target = next((c for c in products if headline and c.description == headline), products[0])
    target.detail = " ".join([target.detail, *lines]).strip()
    target.sources.extend(SourceRef(evidence="offer", excerpt=line) for line in lines)


def _percent_discounts(pending: list[tuple[Decimal, str, date | None]], commitments: list[Commitment]) -> list[Commitment]:
    """'10% discount' / 'Flat 15% off' become a ₹ discount on the quoted one-time prices (worked out in Python).

    Only when the quote names prices to apply it to; percentages without a price stay unpriced (skipped).
    """
    base = sum((c.amount for c in commitments if c.kind in ("fixed_price", "promotional_price")
                and c.unit != "monthly" and c.amount), Decimal(0))
    if not base:
        return []
    modes = {c.tax_mode for c in commitments if c.kind in ("fixed_price", "promotional_price") and c.amount}
    out = []
    for percent, clause, until in pending:
        out.append(Commitment(
            promise_id="", kind="absolute_discount", item="discount", unit="order",
            amount=(base * percent / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
            tax_mode=modes.pop() if len(modes) == 1 else "unknown",  # type: ignore[arg-type]
            description=f"{percent.normalize()}% discount", effective_end=until,
            sources=[SourceRef(evidence="offer", excerpt=clause)]))
    return out


def read_offer(text: str, warnings: list[str]) -> list[Commitment]:
    table = read_offer_table(text)
    if table:
        return table
    text = join_label_values(join_chat(text))
    year = first_year(text)
    clauses = [part for c in _clauses(text, split_commas=False) for part in _split_free_items(c)]
    full_low = _norm(text).lower()
    # "No GST" anywhere on the quote, even on a heading that is otherwise skipped
    # ("Estimate from Vasant Kirana (NO GST)"), means its prices are final.
    global_tax = "inclusive" if re.search(NO_GST + "|" + ALL_IN, full_low) else "unknown"
    activation: date | None = None
    for clause in clauses:  # before noise is dropped: "Activation date: 01/10/2026" looks like a header line
        low = clause.lower()
        if re.search(r"activ|connection (?:date|from)|installed on", low):
            for d in find_dates(clause, year):
                if d.value and not d.month_only:
                    activation = activation or d.value
    clauses = [c for c in clauses if not is_noise(c)]
    for clause in clauses:
        low = clause.lower()
        dates = find_dates(clause, year)
        if not find_amounts(clause, dates, need_context=True):
            mode = find_tax_mode(low)
            if mode != "unknown" and re.search(r"gst|tax", low):
                global_tax = mode
    commitments: list[Commitment] = []
    previous_duration: int | None = None
    last_name = ""  # a product name on its own line, for a price on the next line
    headline_name = ""  # "Regarding: …" line naming what the quote is for
    pending_min: Decimal | None = None
    pending_percent: list[tuple[Decimal, str, date | None]] = []  # "10% discount" lines, priced after the loop
    after_total_label = False
    detail_lines: list[str] = []  # "Variant: …", "Colour: …" lines describing the product
    for clause in clauses:
        low = clause.lower()
        dates = find_dates(clause, year)
        # The amount of a total printed on its own line under its label ("Final Price" / "₹21,999.00").
        amount_only = bool(re.fullmatch(r"(?:₹|rs\.?|inr)?\s*[\d,]+(?:\.\d{1,2})?\s*(?:/-)?", clause.strip(), flags=re.I))
        if amount_only and after_total_label:
            after_total_label = False
            continue
        after_total_label = False
        # Totals and conditions restate the deal; they are not separate promises.
        if re.match(r"(?:final\s+|grand\s+|net\s+|agreed\s+|estimated\s+|offer\s+|deal\s+)?(?:quoted\s+)?(?:product\s+)?(?:sub\s*-?\s*)?total\b|(?:product\s+)?subtotal\b|"
                    + TOTAL_LABEL, low):
            after_total_label = not find_amounts(clause, dates)
            mode = find_tax_mode(low)  # "Total for one unit: INR 1,299 with GST" still says how GST is treated
            target = next((c for c in reversed(commitments) if c.kind in ("fixed_price", "promotional_price")), None)
            if mode != "unknown" and re.search(r"gst|tax", low) and target is not None and target.tax_mode == "unknown":
                target.tax_mode = mode  # type: ignore[assignment]
                target.sources.append(SourceRef(evidence="offer", excerpt=clause))
            continue
        m_min = re.match(r"(?:minimum|min\.?)\s*(?:order|subtotal|cart|purchase)?\s*(?:value)?\s*:?\s*(?:₹|rs\.?|inr)?\s*([\d,]+(?:\.\d{1,2})?)", low)
        if m_min:
            pending_min = Decimal(m_min.group(1).replace(",", ""))
            continue
        m_subject = re.match(r"(?:re\w{0,5}d\w{0,3}ng|subject|product|item|model)\s*:\s*(.{3,60})$", low)
        if m_subject and not find_amounts(clause, dates, need_context=True):  # "Regarding: 6-Seater Dining Table Set", "Item: Xnova Note 14 5G"
            headline_name = item_name(clause[m_subject.start(1):], None) or headline_name
            continue
        m_detail = re.match(DETAIL_LABEL, low)
        if m_detail and not any(a.currency for a in find_amounts(clause, dates, need_context=True)):
            # (a bare count like "Variant : 3 Jars" is a detail, not a ₹3 price)
            # "Variant: 16GB RAM / 512GB SSD", "Colour: Ocean Blue", "Warranty: 2 Years" describe the product above
            detail_lines.append(clause.strip())
            continue
        if clause.rstrip().endswith(":") and not find_amounts(clause, dates):
            continue  # a heading such as "Complimentary Offers:"
        if any(d.year_assumed for d in dates):
            warnings.append(f"Year missing in “{clause}”. Assumed {year}.")
        amounts = find_amounts(clause, dates, need_context=True)
        # "(MRP ₹3,200)" is the list price, not what was promised.
        priced = [a for a in amounts if not re.search(r"\bmrp\b\s*:?\s*(?:of\s*)?(?:₹|rs\.?|inr)?\s*$", low[max(0, a.start - 14):a.start])]
        amounts = priced or amounts
        # "Installation is FREE (worth ₹1500)": the worth is a value, not a price.
        worth = [a for a in amounts if re.search(r"\b(?:worth|valued?\s*at)\s*(?:of\s*)?(?:₹|rs\.?|inr)?\s*$",
                                                 low[max(0, a.start - 16):a.start])]
        if worth and re.search(FREE, low):
            amounts = [a for a in amounts if a not in worth]
        final_price = bool(re.search(r"after\s+(?:the\s+|a\s+)?(?:\d+(?:\.\d+)?\s*%\s*)?(?:discount|off|offer)|discounted\s+price"
                                     r"|net\s+price|offer\s+price|special\s+price", low))
        pct = re.search(r"(\d{1,2}(?:\.\d+)?)\s*%\s*(?:off|discount)|discount\s*(?:of\s*)?(\d{1,2}(?:\.\d+)?)\s*%", low)
        if pct and not final_price and not re.search(r"cashback", low):
            # "Flat 15% off on this fan", "10% discount": worked out once the prices are known (below).
            pct_until = next((d.last or d.value for d in dates if re.search(
                r"(?:till|until|upto|up to|valid|by|before|through)\s*\w*\s*$", low[max(0, d.start - 20):d.start])), None)
            pending_percent.append((Decimal(pct.group(1) or pct.group(2)), clause, pct_until))
            if not amounts:
                continue
            amounts = [a for a in amounts if not (pct.start() <= a.start < pct.end())]
            if not amounts:
                continue
        is_free = bool(re.search(FREE, low)) and not re.search(r"\bfree (?:speed|data|ott)", low)
        general = bool(re.search(r"no (?:extra|hidden|additional|other|separate|service) (?:tax |gst )?(?:charges?|cost)|all[- ]?inclusive|best price", low))
        item = find_item(low)
        name = item_name(clause, amounts[0].start if amounts else None) or ((headline_name or last_name) if amounts else "")
        if amounts and headline_name and name.lower().strip(" :-") in GENERIC_PRICE_NAMES:
            name = headline_name  # "Handset Price: ₹18,500" under "Item: Nova X1 Pro Smartphone"
        promise = dict(sources=_ref("offer", clause), description=clause[:80])
        excluded = re.match(NOT_INCLUDED, clause, flags=re.I)
        if excluded and not amounts:
            # "Insurance: Not Included" — not part of the deal, so charging for it is an extra charge.
            label = excluded.group(1).strip(" .:-")
            commitments.append(Commitment(
                promise_id="", kind="waived_fee", item=find_item(label.lower()) or "product",  # type: ignore[arg-type]
                unit="once", sources=_ref("offer", clause), description=f"{label} (not included)"))
            continue
        if not amounts and not is_free:
            mode = find_tax_mode(low)  # "(Inclusive of GST)" on its own line belongs to the price above it
            if mode != "unknown" and re.search(r"gst|tax", low) and commitments and commitments[-1].tax_mode == "unknown":
                commitments[-1].tax_mode = mode  # type: ignore[assignment]
                commitments[-1].sources.append(SourceRef(evidence="offer", excerpt=clause))
            elif (mode == "unknown" and not dates and len(clause) <= 60
                  and not re.search(r"promis|what i|terms|note|prepared|sales desk|quotation|order|date|customer|valid", low)):
                last_name = item_name(clause, None) or last_name
            continue

        # Minimum order value for discounts (taken out of the amount candidates).
        min_subtotal = None
        m = re.search(r"(?:orders?\s+(?:of|above|over)|minimum(?:\s+order|\s+cart)?(?:\s+value)?(?:\s+of)?|min\.?|above|over)\s*(?:₹|rs\.?|inr)?\s*([\d,]+)", low)
        if m:
            min_subtotal = Decimal(m.group(1).replace(",", ""))
            amounts = [a for a in amounts if not (a.start >= m.start(1) and a.end <= m.end(1))]
        # "₹2,000+" / "₹2,000 or more" is a minimum order, but "₹50,000 + GST" is a price plus tax.
        m2 = re.search(r"(?:₹|rs\.?)\s*([\d,]+)\s*(?:or more|\+(?!\s*(?:\d+\s*%\s*)?(?:c|s|i)?gst|\s*tax)|and above)", low)
        if m2 and min_subtotal is None:
            min_subtotal = Decimal(m2.group(1).replace(",", ""))
            amounts = [a for a in amounts if a.start != m2.start(1)]

        # Validity window.
        start = end = None
        for d in dates:
            before = low[max(0, d.start - 25):d.start]
            if re.search(r"activ", before) or (activation and d.value == activation and re.search(r"activ", low)):
                continue
            if re.search(r"(?:by|till|until|through|thru|upto|up to|before|valid(?:ity)?(?: till| until)?|ends?|expires?)\s*$", before.strip()) or re.search(r"(?:by|till|until|through|upto|before)\s+$", before):
                end = d.last or d.value
            elif re.search(r"(?:from|starting|wef|w\.e\.f\.?|effective)\s*$", before.strip()) or (start is None and d.value and not d.month_only and dates.index(d) == 0 and re.search(r"from", low[:d.start])):
                start = d.value
                if d.last and not d.month_only:
                    end = end or d.last  # "from 01/11/2026 till 30/11/2026" is read as one range
        listed = [m3 for m3 in re.finditer(r"\b" + MON, low) if not any(d.start <= m3.start() < d.end for d in dates)]
        if len(listed) >= 2 and year:
            months = [_month(x.group(1)) for x in listed]
            start = start or date(year, months[0], 1)
            end = end or _last_day(year, months[-1])

        if re.search(r"cashback", low):
            commitments.append(Commitment(promise_id="", kind="cashback", item="other",
                                          amount=amounts[0].value if amounts else None, **promise))
            continue
        if is_free and not amounts and not general:
            free_item = item if item in ("installation", "delivery", "plan") else "product"
            if free_item == "product" and (not name or re.fullmatch(
                    r"(?:offers?|items?|benefits?|freebies|inclusions?|extras?|gifts?|complimentary|add-?ons?)",
                    name.lower().strip(" :-"))):
                continue  # a heading such as "Complimentary offers:", not a free item
            if free_item == "product":
                after_free = (re.search(r".*\b(?:free|complimentary)\s+(.+)$", clause, flags=re.I)  # the last "free …"
                              or re.search(r".*\b(?:zero|nil)\s+(.+?)(?:\s+(?:required|needed|charged))?[.!]?$", clause,
                                           flags=re.I))
                promise["description"] = (item_name(after_free.group(1), None) if after_free else "") or name
            commitments.append(Commitment(
                promise_id="", kind="waived_fee", item=free_item,  # type: ignore[arg-type]
                unit="order" if free_item == "delivery" else "once",
                effective_start=start, effective_end=end, min_subtotal=min_subtotal, **promise))
            continue
        if not amounts or general and not item:
            continue
        if re.search(r"\b(?:off|discount)\b", low) and not re.search(r"\d\s*%\s*off", low) and not final_price:
            off = next((a for a in amounts if re.match(r"\s*(?:off|discount)", low[a.end:])), amounts[0])
            commitments.append(Commitment(
                promise_id="", kind="absolute_discount", item="discount", amount=off.value, unit="order",
                tax_mode="unknown", min_subtotal=min_subtotal, effective_start=start, effective_end=end, **promise))
            continue
        money = next((a for a in amounts if a.currency), amounts[0])
        if money.value == 0:
            # "Processing Fee : ₹0.00" promises that fee is free ("Delivery fee: INR 0.00" after "Free delivery"
            # is the same promise again).
            twin = next((c for c in commitments if c.kind == "waived_fee" and item in ("delivery", "installation")
                         and c.item == item), None)
            if twin is not None:
                twin.sources.extend(promise["sources"])
                continue
            commitments.append(Commitment(
                promise_id="", kind="waived_fee", item=item if item in ("installation", "delivery") else "product",  # type: ignore[arg-type]
                unit="order" if item == "delivery" else "once", **{**promise, "description": name or clause[:40]}))
            continue
        # "6:40 PM" in a chat timestamp is a time, not "p.m." (per month).
        monthly = bool(re.search(MONTHLY, re.sub(r"\b\d{1,2}[:.]\d{2}\s*(?:am|pm)\b", " ", low)))
        duration = find_duration(low)
        then = bool(re.match(r"(?:then|after that|afterwards|thereafter)\b", low))
        relative = bool(duration and re.search(r"first|initial|activ|from now", low)) or (then and previous_duration is not None)
        tax_mode = find_tax_mode(low)
        if tax_mode == "unknown":
            tax_mode = global_tax
        rate = find_rate(clause) if re.search(r"%\s*(?:gst|tax)|(?:gst|tax)\s*(?:@|of|at)?\s*\d", low) else None
        promo = bool(duration or then is False and re.search(r"promo|intro|offer|special", low) or len(listed) >= 2)
        if re.search(r"regular|standard|normal|after that|then", low):
            promo = False if not duration else promo
        price_item = item if item in ("plan", "installation", "delivery", "product") else ("plan" if monthly else "product")
        if price_item == "product" and name:
            promise["description"] = name
        same = next((c for c in commitments if c.kind in ("fixed_price", "promotional_price") and c.item == price_item
                     and c.description == promise["description"] and c.amount == money.value), None)
        if same is not None:  # the same price written again ("Quoted unit price…", "One unit at…, GST included")
            same.sources.extend(promise["sources"])
            if same.tax_mode == "unknown" and tax_mode != "unknown":
                same.tax_mode = tax_mode  # type: ignore[assignment]
            continue
        commitments.append(Commitment(
            promise_id="", kind="promotional_price" if promo else "fixed_price",
            item=price_item,  # type: ignore[arg-type]
            amount=money.value, unit="monthly" if monthly else "once", tax_mode=tax_mode, tax_rate=rate,
            relative_to_activation=relative, activation_date=activation if relative else None,
            start_offset_months=previous_duration if then and previous_duration else None,
            duration_months=duration if not then else None,
            effective_start=None if relative else start, effective_end=None if relative else end, **promise))
        if duration:
            previous_duration = duration
    commitments += _percent_discounts(pending_percent, commitments)
    _attach_details(commitments, detail_lines, headline_name)
    for c in commitments:
        if c.kind == "absolute_discount" and c.min_subtotal is None and pending_min is not None:
            c.min_subtotal = pending_min
    unique: list[Commitment] = []
    for c in commitments:  # the same line written twice ("Free 6 Cushion Covers" listed again)
        key = (c.kind, c.item, c.amount, re.sub(r"[^a-z0-9]", "", c.description.lower()))
        twin = next((u for u in unique if (u.kind, u.item, u.amount, re.sub(r"[^a-z0-9]", "", u.description.lower())) == key), None)
        if twin is None:
            unique.append(c)
        else:
            twin.sources.extend(c.sources)
    commitments = unique
    for n, c in enumerate(commitments, start=1):
        c.promise_id = f"p{n}"
    if "gst" in full_low and any(c.tax_mode == "unknown" and c.kind in ("fixed_price", "promotional_price") for c in commitments):
        warnings.append("Check if prices include GST.")
    return commitments


# ---------------------------------------------------------------- bill

TABLE_HEADER = (r"\b(?:qty|quantity|hsn)\b.*\b(?:amount|amt|total|price|rate|value)\b"
                r"|\b(?:item|description|particulars|product)s?\b.*\b(?:amount|amt|price|total)\b")
TABLE_END = r"sub\s*-?\s*total|\btotal\b|in words|chargeable|bank details|^\s*(?:c|s|i)?gst\b|^\s*tax\b|grand|payable|round\s*off|mode of payment|net amount|amount in words|savings"
MONEY = r"\d{1,3}(?:,\d{2,3})+(?:\.\d{2})?|\d+\.\d{2}"


def _tax_for_all_lines(charges: list[ObservedCharge], rate: Decimal | None, tax_amount: Decimal | None,
                       half: str, shared: dict[int, set[str]]) -> bool:
    """One GST line printed under several charges: "Plan 799 / Installation 1,000 / GST 18% 323.82".

    Applied to every untaxed line only when the printed tax equals rate x their sum (within ₹1);
    otherwise the caller attaches it to the line just above, as before. CGST and SGST halves add up.
    """
    if rate is None or tax_amount is None:
        return False
    group = [c for c in charges if c.item != "discount" and c.amount is not None and c.amount > 0
             and (c.tax_mode == "unknown" or id(c) in shared)]
    if len(group) < 2 or abs(sum((c.amount for c in group), Decimal(0)) * rate / 100 - tax_amount) > 1:
        return False
    for c in group:
        halves = shared.setdefault(id(c), set())
        adding = bool(half and halves and half not in halves)
        c.tax_rate = (c.tax_rate or Decimal(0)) + rate if adding else rate
        c.tax_amount = (c.amount * c.tax_rate / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        c.tax_mode = "exclusive"
        if half:
            halves.add(half)
    return True


MAX_GST_FACTOR = Decimal("1.30")  # GST is at most 28%, so a grand total is never far above its subtotal


def _bill_total(lines: list[str]) -> Decimal | None:
    total = subtotal = None
    for line in lines:
        low = line.lower()
        if re.search(r"before\s*tax|taxable|sub\s*-?\s*total", low) and not re.search(r"in\s*words", low):
            found = re.findall(MONEY, line)
            if found:
                subtotal = Decimal(found[-1].replace(",", ""))
            continue  # "Total Amount Before Tax" is the subtotal, not what you pay
        if re.search(r"in\s*words", low) or re.search(r"\b(?:cgst|sgst|igst|utgst)\b", low):
            continue  # "Total CGST: 5,670" is a tax line, not the total
        if re.search(r"grand\s*total|total\s*payable|net\s*payable|amount\s*payable|after\s*tax|^\s*total", low):
            found = re.findall(MONEY, line)
            if found:
                total = Decimal(found[-1].replace(",", ""))
    return _rupee_misread_fix(total, subtotal)


def _rupee_misread_fix(total: Decimal | None, subtotal: Decimal | None) -> Decimal | None:
    """OCR sometimes reads '₹' as a leading 7 or 2: '₹3,61,840' -> '73,61,840'.

    Only corrected when the printed subtotal proves it: the read total is impossible (more than
    subtotal + 30%) and dropping the first digit gives a total within subtotal..subtotal + 30%.
    """
    if total is None or not subtotal or subtotal <= total <= subtotal * MAX_GST_FACTOR:
        return total
    digits = format(total, "f")
    if digits[0] in "72" and len(digits.split(".")[0]) > 1:
        fixed = Decimal(digits[1:])
        if subtotal <= fixed <= subtotal * MAX_GST_FACTOR:
            return fixed
    return total


def _stacked_total(lines: list[str]) -> Decimal | None:
    for prev, line in zip(lines, lines[1:]):
        if re.search(r"before\s*tax|taxable|sub\s*-?\s*total", prev.lower()):
            continue  # "Total Amount Before Tax" is the subtotal
        if re.search(r"grand\s*total|total\s*payable|net\s*payable|amount\s*payable|^total$|^total\s+(?:invoice\s+)?amount"
                     r"|^invoice\s+total", prev.lower()):
            m = re.match(r"^\s*(?:₹|rs\.?|inr)?\s*(" + MONEY + r")\s*$", line, flags=re.I)
            if m:
                return Decimal(m.group(1).replace(",", ""))
    return None


def table_rows(text: str) -> list[dict] | None:
    """Rows of an itemised table (receipt, tax invoice or quotation): name, amount and source lines.

    The row's last money figure is its amount. Wrapped name lines are joined; HSN codes,
    quantities, row numbers and tax notes like "(14%)" or "GST @ 18%" are left out of the name.
    """
    lines = [line.strip() for line in _norm(text).splitlines() if line.strip()]
    header = next((i for i, line in enumerate(lines) if re.search(TABLE_HEADER, line.lower())), None)
    if header is None:
        return None
    rows: list[dict] = []
    pending: tuple[str, str] | None = None  # "1. Nova X1 Pro Smartphone" whose amounts are on the next line
    for line in lines[header + 1:]:
        low = line.lower()
        if re.search(TABLE_END, low):
            break
        money = [m for m in re.finditer(MONEY, line)  # not "10,000 mAh": a size, not an amount
                 if not re.match(MEASURE_UNIT, line[m.end():m.end() + 10].lower())]
        if money and not re.match(r"\s*(?:base|hsn|incl|note|\(?amount)", low):
            name = line[:money[0].start()]
            for _ in range(2):  # trailing quantity and HSN/SAC code columns, in either order
                name = re.sub(r"\s+\d{1,3}\s*(?:nos?|pcs?|x)?\s*$", "", name, flags=re.I)
                name = re.sub(r"\s+\d{4,8}\s*$", "", name)
            name = re.sub(r"^\s*\d{1,2}[.)]?\s+", "", name)  # row number
            if (rows and rows[-1]["open"] and pending is None and not re.search(r"[a-z]", line.lower())
                    and len(rows[-1]["lines"]) == 1):
                # "Swift Book 14 Laptop ₹42,500.00" then "42,500.00" alone: the row's Amount column, not a new row
                rows[-1]["amount"] = Decimal(money[-1].group().replace(",", ""))
                rows[-1]["lines"].append(line)
                continue
            source = [line]
            if pending is not None and not re.search(r"[a-z]{3,}", name.lower()):
                name, source = pending[0], [pending[1], line]  # the amounts belong to the name line above
            pending = None
            rows.append({"name": name.strip(" -:"), "amount": Decimal(money[-1].group().replace(",", "")),
                         "lines": source, "open": True,
                         # "2. One-time Charges:" is a heading; the next line names the charge
                         "heading": name.strip().endswith(":")})
        elif re.match(r"^\d{1,2}[.)]\s+[A-Za-z]", line):
            pending = (re.sub(r"^\d{1,2}[.)]\s+", "", line).strip(), line)  # a new numbered row, amounts to follow
            if rows:
                rows[-1]["open"] = False
        elif rows:
            rows[-1]["lines"].append(line)
            extra = re.sub(r"\(\s*\d+(?:\.\d+)?\s*%\s*\)", " ", line).strip()
            if rows[-1].get("heading") and re.search(r"[a-z]{3,}", extra.lower()):
                # "One-time Charges:" + "Installation Fee (Fiber Connection) One-Time"
                rows[-1]["heading"] = False
                rows[-1]["name"] = rows[-1]["name"] + ": " + re.sub(r"\s+one[- ]time\s*$", "", extra, flags=re.I)
                continue
            # Only the short wrapped part of the name ("Split AC", "Stabilizer"); stop at details
            # such as "Model: …", "Serial: … | GST @ 18%" or a sentence about the offer.
            if (rows[-1]["open"] and extra and len(extra.split()) <= 4 and not re.search(r"[:|]", extra)
                    and not re.search(r"\bbase\b|hsn|gst|tax|^\(?inclusive|^\(?exclusive", extra.lower())):
                rows[-1]["name"] = (rows[-1]["name"] + " " + extra).strip()
            else:
                rows[-1]["open"] = False
    return rows


def read_table(text: str, warnings: list[str]) -> list[ObservedCharge] | None:
    """Itemised receipts: one charge per row."""
    lines = [line.strip() for line in _norm(text).splitlines() if line.strip()]
    rows = table_rows(text)
    if rows is None:
        return _read_stacked(lines, warnings)
    return _rows_to_charges(rows, lines, text, warnings)


AMOUNT_ONLY = r"^\s*(?:₹|rs\.?|inr)?\s*(" + MONEY + r")\s*$"
COLUMN_WORDS = r"^(?:description|particulars|item|items|amount|amount \(.*\)|qty|quantity|rate|price|total)$"


def _read_stacked(lines: list[str], warnings: list[str]) -> list[ObservedCharge] | None:
    """PDF invoices where each item name is on one line and its amount on the next."""
    rows: list[dict] = []
    for prev, line in zip(lines, lines[1:]):
        m = re.match(AMOUNT_ONLY, line, flags=re.I)
        if not m:
            continue
        low = prev.lower()
        if (re.search(MONEY, prev) or is_noise(prev) or re.match(COLUMN_WORDS, low)
                or re.search(r"total|payable|balance|round|tax|gst", low)):
            continue
        rows.append({"name": prev, "amount": Decimal(m.group(1).replace(",", "")), "lines": [prev, line]})
    if not rows:
        return None
    return _rows_to_charges(rows, lines, "\n".join(lines), warnings)


def _tax_line_amount(line: str) -> Decimal:
    """The GST on one line. "GST (CGST 9%, SGST 9%) ₹323.91 (CGST) + ₹323.91 (SGST)" is both halves added."""
    found = [Decimal(m.replace(",", "")) for m in re.findall(MONEY, line)]
    if len(found) >= 2 and re.search(MONEY + r"[^+\d]{0,12}\+\s*(?:₹|rs\.?|inr|r)?\s*" + MONEY, line, flags=re.I):
        return sum(found[-2:], Decimal(0))
    return found[-1]


def _rows_to_charges(rows: list[dict], lines: list[str], text: str, warnings: list[str]) -> list[ObservedCharge] | None:
    if not rows:
        return None
    total = _bill_total(lines) or _stacked_total(lines)
    is_discount_row = [bool(re.search(r"\bdiscount|coupon|savings", r["name"].lower())) for r in rows]
    row_sum = sum((r["amount"] * (-1 if d else 1) for r, d in zip(rows, is_discount_row)), Decimal(0))
    table_lines = {line for row in rows for line in row["lines"]}
    discount_line = next((line for line in lines if line not in table_lines
                          and re.search(r"\bdiscount|coupon|savings", line.lower())
                          and re.search(MONEY, line)), None)
    discount = Decimal(re.findall(MONEY, discount_line)[-1].replace(",", "")) if discount_line else None
    # GST printed as separate lines under the table ("CGST (9%) 424.80").
    tax_lines = [line for line in lines if line not in table_lines and re.search(r"\b(?:c|s|i)?gst\b", line.lower())
                 and not re.search(r"total|gstin|include|incl\.|shown", line.lower()) and re.search(MONEY, line)]
    taxes = sum((_tax_line_amount(ln) for ln in tax_lines), Decimal(0))
    payable = row_sum - (discount or 0)
    # Lines include GST only when they add up to the total. "Grand Total (Incl. 5% GST)" says the *total*
    # includes GST, which is just as true when GST is added on top of the lines.
    inclusive = total is not None and payable == total
    exclusive = not inclusive and taxes > 0 and total is not None and payable + taxes == total
    if not inclusive and not exclusive and total is not None and payable and total > payable:
        # The printed GST lines don't add up (e.g. SGST listed twice), but the total itself may show a
        # standard GST rate on the lines. Trust the total, and point out the GST lines.
        implied = total - payable
        rate_pct = (implied / payable * 100).quantize(Decimal("0.01"))
        if any(abs(rate_pct - r) <= Decimal("0.05") for r in (Decimal(5), Decimal(12), Decimal(18), Decimal(28))):
            exclusive, taxes = True, implied
            if tax_lines:
                printed = sum((_tax_line_amount(ln) for ln in tax_lines), Decimal(0))
                if printed != implied:
                    warnings.append(f"The bill's GST lines add up to ₹{printed:,.2f}, but its total includes "
                                    f"₹{implied:,.2f} GST ({rate_pct.normalize()}%). A GST line may be repeated.")
    if total is not None and not inclusive and not exclusive:
        warnings.append(f"Lines add up to ₹{payable:,.2f}, but the total says ₹{total:,.2f}. Check the amounts.")
    goods_rows = [r for r, d in zip(rows, is_discount_row) if not d]
    charges = []
    for n, (row, is_disc) in enumerate(zip(rows, is_discount_row), start=1):
        name = re.sub(r"\s+", " ", row["name"])[:70] or f"Item {n}"
        tax_amount = taxes if exclusive and len(goods_rows) == 1 and not is_disc else None
        rate = (taxes / payable * 100).quantize(Decimal("0.01")) if exclusive and len(goods_rows) > 1 and payable else None
        charges.append(ObservedCharge(
            item_id=f"c{n}", item="discount" if is_disc else (find_item(name.lower()) or "product"),  # type: ignore[arg-type]
            description=name, amount=row["amount"],
            tax_mode="inclusive" if inclusive or is_disc else ("exclusive" if exclusive else "unknown"),  # type: ignore[arg-type]
            tax_amount=tax_amount, tax_rate=None if is_disc else rate,
            sources=[SourceRef(evidence="outcome", excerpt="\n".join(row["lines"]))]))
    goods = sum((c.amount for c in charges if c.item == "product" and c.amount is not None), Decimal(0))
    for c in charges:
        if c.item == "discount":
            c.product_subtotal = goods or None
    if discount_line is not None:
        charges.append(ObservedCharge(
            item_id=f"c{len(charges) + 1}", item="discount", description="Discount", amount=discount,
            product_subtotal=goods or None, tax_mode="inclusive",
            sources=[SourceRef(evidence="outcome", excerpt=discount_line)]))
    return charges


def read_bill(text: str, warnings: list[str]) -> tuple[list[ObservedCharge], date | None]:
    year = first_year(text)
    table = read_table(text, warnings)
    bill_date = None
    table_order = None
    for d in find_dates(text, year):
        before = _norm(text).lower()[max(0, d.start - 30):d.start]
        if d.value and bill_date is None and re.search(r"(?:invoice|bill)\s*(?:date)?\s*:?\s*$|dated\s*$|\bdate\s*:?\s*$|issued\s*(?:on)?\s*:?\s*$", before):
            bill_date = d.value
        if d.value and table_order is None and re.search(r"order\s*(?:ed)?\s*(?:placed|date)?\s*(?:on)?\s*:?\s*$", before):
            table_order = d.value
    if table:
        ranges = [d for d in find_dates(text, year) if d.value and d.last and not d.month_only]
        for charge in table:
            if charge.item != "plan" and charge.order_date is None:
                charge.order_date = table_order or bill_date  # an invoice is issued on or after the order
            if charge.item == "plan" and charge.period_start is None:
                # "Period: 01/10/2023 to 31/10/2023" under the plan row, or the bill's only billing period
                own = [d for d in find_dates(" ".join(s.excerpt for s in charge.sources), year) if d.value and d.last]
                span = own[0] if own else (ranges[0] if len(ranges) == 1 else None)
                if span is not None:
                    charge.period_start, charge.period_end = span.value, span.last
                    charge.combined_periods = (span.value.month, span.value.year) != (span.last.month, span.last.year)
        return table, bill_date
    period: tuple[date, date] | None = None
    combined = False
    order_date: date | None = None
    no_tax_anywhere = bool(re.search(r"\bno (?:gst|tax)\b", _norm(text).lower()))
    for d in find_dates(text, year):
        low = _norm(text).lower()
        before = low[max(0, d.start - 30):d.start]
        if re.search(r"order\s*(?:ed)?\s*(?:placed|date)?\s*(?:on)?\s*:?\s*$", before):
            order_date = order_date or d.value
        elif re.search(r"(?:invoice|bill)\s*(?:date)?\s*:?\s*$|dated\s*$|\bdate\s*:?\s*$", before):
            pass
        elif d.last and period is None:
            period = (d.value, d.last) if d.value else None
            combined = bool(d.value and d.last and (d.value.month, d.value.year) != (d.last.month, d.last.year))

    charges: list[ObservedCharge] = []
    subtotal: Decimal | None = None
    last: ObservedCharge | None = None
    split_halves: dict[int, set[str]] = {}  # which GST halves (cgst/sgst) each charge has had
    shared_tax: dict[int, set[str]] = {}  # charges taxed by one GST line printed for the whole bill
    total_inclusive = False
    for clause in _clauses(text, split_commas=True):
        low = clause.lower()
        if is_noise(clause):
            continue
        dates = find_dates(clause, year)
        amounts = find_amounts(clause, dates)
        item = find_item(low)
        is_tax = bool(re.search(r"\b(?:c?gst|sgst|igst|tax)\b", low)) and not re.search(EXCLUSIVE + r"|incl", low) and item in (None, "plan") and not re.search(r"\b(?:plan|base)\b.*₹", low[:low.find("gst")] if "gst" in low else "")
        if re.search(r"sub\s*-?total", low) and amounts:
            subtotal = amounts[-1].value
            continue
        if re.search(r"\b(?:grand )?total\b|amount (?:due|payable)|net payable", low) and not re.search(r"recurring|plan|rental", low):
            if re.search(INCLUSIVE, low) and not re.search(EXCLUSIVE, low):
                total_inclusive = True  # "Total ₹2,299.00 (incl. GST)": the lines above already include GST
            continue
        if is_tax:
            if last is not None:
                rate = find_rate(clause)
                tax_amount = next((a.value for a in amounts if a.currency or a.value != rate), None)
                half = re.search(r"\b(cgst|sgst|utgst)\b", low)
                if _tax_for_all_lines(charges, rate, tax_amount, half.group(1) if half else "", shared_tax):
                    for c in charges:
                        if id(c) in shared_tax:
                            c.sources.append(SourceRef(evidence="outcome", excerpt=clause))
                    continue
                # CGST and SGST (or UTGST) are two halves of one GST: CGST 9% + SGST 9% = 18%.
                seen = split_halves.setdefault(id(last), set())
                if half and seen and half.group(1) not in seen:
                    if rate is not None and last.tax_rate is not None:
                        rate = last.tax_rate + rate
                    if tax_amount is not None and last.tax_amount is not None:
                        tax_amount = last.tax_amount + tax_amount
                if half:
                    seen.add(half.group(1))
                if rate is not None:
                    last.tax_rate = rate
                if tax_amount is not None:
                    last.tax_amount = tax_amount
                if rate is not None or tax_amount is not None:
                    last.tax_mode = "exclusive" if last.tax_mode == "unknown" else last.tax_mode
                last.sources.append(SourceRef(evidence="outcome", excerpt=clause))
            continue
        if re.search(INCLUSIVE, low) and not amounts and last is not None:
            last.tax_mode = "inclusive"
            last.sources.append(SourceRef(evidence="outcome", excerpt=clause))
            continue
        if item is None:
            # A named product with a price, e.g. "Single band router Rs 2,999".
            if not (amounts and any(a.currency for a in amounts) and item_name(clause, amounts[0].start)):
                continue
            item = "product"
        zero = bool(re.search(r"\bno\b.*\bcharges?\b|\bfree\b|waived|nil", low))
        if not amounts and not zero:
            continue
        value = Decimal("0") if zero and not amounts else next((a for a in amounts if a.currency), amounts[0]).value
        tax_mode = find_tax_mode(low)
        if tax_mode == "unknown" and no_tax_anywhere:
            tax_mode = "inclusive"
        charge = ObservedCharge(
            item_id="", item=item, description=clause[:80], amount=value, tax_mode=tax_mode,  # type: ignore[arg-type]
            tax_rate=find_rate(clause) if "%" in clause and item != "discount" else None,  # "Discount 5%" isn't GST
            sources=_ref("outcome", clause))
        local = [d for d in dates if d.last]
        if local and local[0].value:
            charge.period_start, charge.period_end = local[0].value, local[0].last
            charge.combined_periods = (local[0].value.month, local[0].value.year) != (local[0].last.month, local[0].last.year)  # type: ignore[union-attr]
        elif period and item == "plan":
            charge.period_start, charge.period_end = period
            charge.combined_periods = combined
        charges.append(charge)
        last = charge
    if total_inclusive and not any(c.tax_mode == "exclusive" for c in charges):
        for c in charges:
            if c.tax_mode == "unknown":
                c.tax_mode = "inclusive"
    goods = sum((c.amount for c in charges if c.item == "product" and c.amount), Decimal(0))
    for n, charge in enumerate(charges, start=1):
        charge.item_id = f"c{n}"
        if order_date and charge.order_date is None and charge.item != "plan":
            charge.order_date = order_date
        if charge.item == "discount":
            charge.product_subtotal = subtotal if subtotal is not None else (goods or None)
            charge.tax_rate = None
    if not charges:
        warnings.append("No bill lines found. Add them below.")
    return charges, bill_date


def read_case(offer_text: str, bill_text: str) -> tuple[CaseFacts, list[str]]:
    warnings: list[str] = []
    commitments = read_offer(offer_text, warnings)
    charges, bill_date = read_bill(bill_text, warnings)
    if (any(c.kind == "absolute_discount" for c in commitments) and charges
            and not any(c.item == "discount" for c in charges) and table_rows(bill_text)):
        # An itemised bill that lists no discount gave none: compare the promise with ₹0.
        goods = sum((c.amount for c in charges if c.item == "product" and c.amount is not None), Decimal(0))
        order = next((c.order_date for c in charges if c.order_date), None)
        charges.append(ObservedCharge(
            item_id=f"c{len(charges) + 1}", item="discount", description="No discount on the bill",
            amount=Decimal("0"), product_subtotal=goods or None, order_date=order, tax_mode="inclusive"))
    charges = _net_unpromised_discount(commitments, charges)
    pair_generic_names(commitments, charges)
    if not commitments:
        warnings.append("No promises found. Add them below.")
    return CaseFacts(commitments=commitments, charges=charges, bill_date=bill_date), warnings


def _net_unpromised_discount(commitments: list[Commitment], charges: list[ObservedCharge]) -> list[ObservedCharge]:
    """A bill discount nobody promised, on a one-product bill, lowers that product's price.

    "Cooktop 3,200 / Discount -701" is a cooktop at 2,499: compared with a ₹2,499 quote it matches, and
    with a ₹2,800 quote it was cheaper. Promised discounts are left alone; they are checked on their own.
    """
    if any(c.kind == "absolute_discount" for c in commitments):
        return charges
    products = [c for c in charges if c.item == "product" and c.amount is not None]
    discounts = [c for c in charges if c.item == "discount" and c.amount]
    if len(products) != 1 or not discounts:
        return charges
    product = products[0]
    off = sum((d.amount for d in discounts), Decimal(0))
    if off >= product.amount:
        return charges
    if product.tax_mode == "exclusive" and product.tax_amount is not None and product.tax_rate:
        product.tax_amount = ((product.amount - off) * product.tax_rate / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    product.amount -= off
    for d in discounts:
        product.sources.extend(d.sources)
    product.detail = (product.detail + f" (after ₹{off:,.2f} discount on the bill)").strip()
    return [c for c in charges if c not in discounts]


# ---------------------------------------------------------------- itemised quote vs itemised bill

PAIR_STOP = {"with", "and", "the", "for", "per", "inr", "charges", "charge", "fee", "fees", "price", "package", "pack",
             "included", "complimentary", "waived", "zero", "free", "total", "rate", "amount", "only", "under", "add",
             "standard", "basic", "genuine", "applied", "via", "code", "from", "full", "all", "set", "lot", "job"}


def _tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{3,}|\b(?:av|ac|tv|sla|pdi|rto|tcs|gst)\b", text.lower()) if w not in PAIR_STOP}


def _pair_score(promise: Commitment, charge: ObservedCharge) -> float:
    title_p, title_c = _tokens(promise.description), _tokens(charge.description)
    detail_p, detail_c = _tokens(promise.detail), _tokens(charge.detail)
    return 2 * len(title_p & title_c) + len((title_p | detail_p) & (title_c | detail_c))


def _doc_dates(text: str) -> tuple[date | None, date | None]:
    year = first_year(text)
    low = _norm(text).lower()
    bill_date = order_date = None
    for d in find_dates(text, year):
        before = low[max(0, d.start - 30):d.start]
        if d.value and order_date is None and re.search(r"order\s*(?:ed)?\s*(?:placed|date)?\s*(?:on)?\s*:?\s*$", before):
            order_date = d.value
        if d.value and bill_date is None and re.search(
                r"(?:invoice|bill|receipt|folio)\s*(?:date)?\s*:?\s*$|\bdate\s*:?\s*$|issued\s*(?:on)?\s*:?\s*$", before):
            bill_date = d.value
    return bill_date, order_date


def _valid_until(text: str) -> date | None:
    year = first_year(text)
    low = _norm(text).lower()
    for d in find_dates(text, year):
        if d.value and re.search(r"(?:valid\s*(?:until|till|upto|up to|through)|offer\s*expiry|expires?(?:\s*on)?)\s*:?\s*$",
                                 low[max(0, d.start - 25):d.start]):
            return d.value
    return None


def _is_discount(title: str, amount: Decimal) -> bool:
    return amount < 0 or bool(re.search(r"\bdiscount\b|\boff\b|coupon|cashback", title.lower()))


def _category(title: str, detail: str) -> str:
    """Itemised rows keep their own names; only clear installation or delivery lines get those categories."""
    low = title.lower()
    if re.search(ITEM_WORDS["installation"], low):  # "Installation", "Setup Charge", "Fitting"
        return "installation"
    if re.search(r"deliver|shipping|courier", low):
        return "delivery"
    return "product"


def commitments_from_table(doc, text: str) -> list[Commitment]:
    mode, rate = doc.gst
    valid_until = _valid_until(text)
    out: list[Commitment] = []
    for row in doc.items:
        common = dict(description=row.title, detail=row.detail, quantity=row.quantity, unit_rate=row.rate,
                      sources=[SourceRef(evidence="offer", excerpt=row.title)])
        if _is_discount(row.title, row.amount):
            out.append(Commitment(promise_id="", kind="absolute_discount", item="discount", amount=abs(row.amount),
                                  unit="order", effective_end=valid_until, **common))
        elif row.amount == 0:
            out.append(Commitment(promise_id="", kind="waived_fee", item=_category(row.title, row.detail),  # type: ignore[arg-type]
                                  unit="once", tax_mode=mode, tax_rate=rate, **common))  # type: ignore[arg-type]
        else:
            out.append(Commitment(promise_id="", kind="fixed_price", item=_category(row.title, row.detail),  # type: ignore[arg-type]
                                  amount=row.amount, unit="once", tax_mode=mode, tax_rate=rate, **common))  # type: ignore[arg-type]
    if not any(c.kind == "absolute_discount" for c in out):
        extra = offer_discount(text, set(), first_year(text), valid_until)
        if extra:
            out.append(extra)
    for n, c in enumerate(out, start=1):
        c.promise_id = f"p{n}"
    return out


def charges_from_table(doc, text: str) -> list[ObservedCharge]:
    mode, rate = doc.gst
    bill_date, order_date = _doc_dates(text)
    out: list[ObservedCharge] = []
    for row in doc.items:
        discount = _is_discount(row.title, row.amount)
        out.append(ObservedCharge(
            item_id="", item="discount" if discount else _category(row.title, row.detail),  # type: ignore[arg-type]
            description=row.title, detail=row.detail, amount=abs(row.amount),
            tax_mode="inclusive" if discount else mode, tax_rate=None if discount else rate,  # type: ignore[arg-type]
            quantity=row.quantity, quantity_unit=(row.unit or "").strip().lower(), unit_rate=row.rate,
            order_date=order_date or bill_date, sources=[SourceRef(evidence="outcome", excerpt=row.title)]))
    if not any(c.item == "discount" for c in out) and doc.discount is not None:
        out.append(ObservedCharge(item_id="", item="discount", description="Discount", amount=doc.discount,
                                  tax_mode="inclusive", order_date=order_date or bill_date,
                                  sources=[SourceRef(evidence="outcome", excerpt=doc.discount_text)]))
    goods = sum((c.amount for c in out if c.item == "product" and c.amount), Decimal(0))
    for n, c in enumerate(out, start=1):
        c.item_id = f"c{n}"
        if c.item == "discount":
            c.product_subtotal = goods or None
    return out


def pair_items(commitments: list[Commitment], charges: list[ObservedCharge]) -> None:
    """Link each promise to the bill line about the same thing (best name match first)."""
    taken: set[str] = set()
    for promise in [c for c in commitments if c.kind == "absolute_discount"]:
        line = next((ch for ch in charges if ch.item == "discount" and ch.item_id not in taken), None)
        if line:
            promise.charge_ref = line.item_id
            taken.add(line.item_id)
    scored = sorted(((_pair_score(p, ch), i, j, p, ch)
                     for i, p in enumerate(commitments) if p.kind != "absolute_discount"
                     for j, ch in enumerate(charges) if ch.item != "discount"),
                    key=lambda t: (-t[0], t[1], t[2]))
    paired: set[str] = set()
    for score, _i, _j, promise, charge in scored:
        if score <= 0 or promise.promise_id in paired or charge.item_id in taken:
            continue
        promise.charge_ref = charge.item_id
        if promise.item != charge.item:  # e.g. "Site Installation" paired with "Transport & Unloading"
            charge.item = promise.item
        paired.add(promise.promise_id)
        taken.add(charge.item_id)
    for promise in commitments:
        if promise.charge_ref is None:
            promise.charge_ref = ""  # nothing on the bill for it: never fall back to loose name matching


def read_evidence(offer, bill) -> tuple[CaseFacts, list[str]]:
    """Read uploaded evidence. Two itemised PDFs are compared row by row; anything else uses the text reader."""
    facts, warnings = _read_evidence(offer, bill)
    if not facts.itemised_offer:  # itemised quote-vs-invoice rows already carry their own details
        _attach_bill_details(facts.charges, bill.text)
    return facts, warnings


def _attach_bill_details(charges: list[ObservedCharge], text: str) -> None:
    """Detail lines printed outside the item table ("Warranty: 1 Year", "Colour: Black") describe the main product."""
    lines = [ln.strip() for ln in _norm(text).splitlines()
             if re.match(DETAIL_LABEL, ln.strip().lower()) and not re.search(MONEY, ln)]
    products = [c for c in charges if c.item == "product" and c.amount]
    if lines and products:
        main = max(products, key=lambda c: c.amount)
        main.detail = " ".join([main.detail, *lines]).strip()


def _read_evidence(offer, bill) -> tuple[CaseFacts, list[str]]:
    offer_table, bill_table = getattr(offer, "table", None), getattr(bill, "table", None)
    textract_bill = bill_table is not None and getattr(bill_table, "source", "") == "textract" and bill_table.items
    if textract_bill:
        _trust_printed_total(bill_table, bill.text)
    if textract_bill and bill_table.gst[0] == "unknown":
        # Textract's invoice reader can drop rows or misread an amount. Its rows don't add up here, so
        # read the bill's plain text too and use that when it does add up to its total.
        facts, warnings = _read_as_text(offer, bill, None)
        if _adds_up(facts):
            _borrow_names(facts.charges, bill_table)
            return facts, warnings
    if offer_table is not None and bill_table is not None and offer_table.items and bill_table.items:
        warnings: list[str] = []
        commitments = commitments_from_table(offer_table, offer.text)
        charges = charges_from_table(bill_table, bill.text)
        pair_items(commitments, charges)
        for doc, side in ((offer_table, "offer"), (bill_table, "bill")):
            if doc.gst[0] == "unknown":
                warnings.append(f"The {side}'s line amounts don't add up to its total. Check GST and amounts.")
        bill_date, _ = _doc_dates(bill.text)
        return CaseFacts(commitments=commitments, charges=charges, bill_date=bill_date, itemised_offer=True,
                         offer_total=offer_table.total, bill_total=bill_table.total), warnings
    if bill_table is not None and getattr(bill_table, "source", "") == "textract" and bill_table.items:
        # A quote in words (handwritten slip, message) against an invoice read by Textract's invoice reader.
        warnings = []
        commitments = read_offer(offer.text, warnings)
        charges = charges_from_table(bill_table, bill.text)
        mode, rate = bill_table.gst
        printed_tax = next((amount for label, amount in bill_table.summary if label == "Tax lines"), None)
        base = bill_table.subtotal if bill_table.subtotal is not None else sum((i.amount for i in bill_table.items), Decimal(0))
        if mode == "exclusive" and printed_tax is not None and bill_table.total is not None \
                and printed_tax != bill_table.total - base:
            warnings.append(f"The bill's GST lines add up to ₹{printed_tax:,.2f}, but its total includes "
                            f"₹{bill_table.total - base:,.2f} GST ({rate}%). A GST line may be repeated.")
        if mode == "unknown":
            warnings.append("The bill's line amounts don't add up to its total. Check GST and amounts.")
        if not commitments:
            warnings.append("No promises found. Add them below.")
        pair_generic_names(commitments, charges)
        bill_date, _ = _doc_dates(bill.text)
        return CaseFacts(commitments=commitments, charges=charges, bill_date=bill_date,
                         offer_total=offer_total_from_text(offer.text, commitments),
                         bill_total=bill_table.total), warnings
    return _read_as_text(offer, bill, bill_table)


def _trust_printed_total(table, text: str) -> None:
    """Textract's 'total' field sometimes holds another figure (e.g. "Balance for Finance").

    When the bill's text prints a total that its rows add up to and Textract's field differs, use the
    printed one.
    """
    if table.gst[0] != "unknown":
        return  # Textract's total already fits its rows (with or without GST): keep it
    lines = [ln.strip() for ln in _norm(text).splitlines() if ln.strip()]
    printed = _bill_total(lines) or _stacked_total(lines)
    rows = sum((i.amount for i in table.items), Decimal(0)) - (table.discount or 0)
    if printed is not None and printed != table.total and abs(rows - printed) <= 1:
        table.total = printed


def _borrow_names(charges: list[ObservedCharge], table) -> None:
    """Text read one cell per line can lose item names ('1'); take them from Textract's rows, in order."""
    named = [c for c in charges if c.item != "discount"]
    if len(named) != len(table.items):
        return
    for charge, row in zip(named, table.items):
        if not re.search(r"[a-z]{3,}", charge.description.lower()):
            charge.description = row.title
            charge.item = _category(row.title, row.detail)  # type: ignore[assignment]


def pair_generic_names(commitments: list[Commitment], charges: list[ObservedCharge]) -> None:
    """A price promised under a generic label ("Handset Price") is about the bill's main product."""
    products = [c for c in charges if c.item == "product" and c.amount]
    if not products:
        return
    main = max(products, key=lambda c: c.amount)
    for c in commitments:
        if (c.kind in ("fixed_price", "promotional_price") and c.item == "product" and not c.charge_ref
                and c.description.lower().strip(" :-") in GENERIC_PRICE_NAMES):
            c.charge_ref = main.item_id


def _read_as_text(offer, bill, bill_table) -> tuple[CaseFacts, list[str]]:
    facts, warnings = read_case(offer.text, bill.text)
    # Keep both grand totals so the result can say how much more was paid, even when items need review.
    facts.offer_total = offer_total_from_text(offer.text, facts.commitments)
    lines = [ln.strip() for ln in _norm(bill.text).splitlines() if ln.strip()]
    facts.bill_total = (bill_table.total if bill_table is not None and bill_table.total is not None
                        else _bill_total(lines) or _stacked_total(lines))
    return facts, warnings


def _adds_up(facts: CaseFacts) -> bool:
    """True when the bill lines, with their GST, come to the bill's grand total (within ₹1)."""
    if facts.bill_total is None or not facts.charges:
        return False
    payable = Decimal(0)
    for c in facts.charges:
        if c.amount is None:
            return False
        if c.item == "discount":
            payable -= c.amount
        elif c.tax_mode == "inclusive":
            payable += c.amount
        elif c.tax_mode == "exclusive" and c.tax_amount is not None:
            payable += c.amount + c.tax_amount
        elif c.tax_mode == "exclusive" and c.tax_rate is not None:
            payable += c.amount * (1 + c.tax_rate / 100)
        else:
            return False
    return abs(payable - facts.bill_total) <= 1


def offer_total_from_text(text: str, commitments: list[Commitment]) -> Decimal | None:
    """The quote's grand total: a printed 'total' line, or the sum of GST-inclusive prices when that is all it promises."""
    lines = [ln.strip() for ln in _norm(text).splitlines() if ln.strip()]
    rupee_r = r"(?<![A-Za-z])[Rr](?=\d{1,3}(?:,\d{2,3})*\.\d{2}\b)"  # OCR reads ₹ as R: "Total :R1,160.00"
    for n in range(len(lines) - 1, -1, -1):
        line = re.sub(rupee_r, "₹", lines[n])
        low = line.lower()
        label = re.search(r"\btotal\b|" + TOTAL_LABEL, low)
        if label and not re.search(r"sub\s*-?\s*total|minimum|before|taxable|per\b|one unit", low):
            found = find_amounts(line[label.start():], [])
            if not found and n + 1 < len(lines):  # "Grand Total:" with the amount on the next line
                nxt = re.sub(rupee_r, "₹", lines[n + 1])
                if re.fullmatch(r"(?:₹|rs\.?|inr)?\s*[\d,]+(?:\.\d{1,2})?\s*(?:/-)?", nxt, flags=re.I):
                    found = find_amounts(nxt, [])
            if found:
                return found[-1].value
    prices = [c for c in commitments if c.kind in ("fixed_price", "promotional_price")]
    discounts = [c for c in commitments if c.kind == "absolute_discount" and c.amount is not None]
    others_free = all(c.kind == "waived_fee" for c in commitments if c not in prices and c not in discounts)
    if not prices or not others_free or any(c.amount is None or c.unit == "monthly" for c in prices):
        return None
    base = sum((c.amount for c in prices), Decimal(0))  # type: ignore[misc]
    off = sum((d.amount for d in discounts if d.min_subtotal is None or base >= d.min_subtotal), Decimal(0))
    if all(c.tax_mode == "inclusive" for c in prices):
        return base - off
    rates = {c.tax_rate for c in prices}
    if all(c.tax_mode == "exclusive" for c in prices) and len(rates) == 1 and None not in rates:
        # "₹50,000 + GST 18%, ₹5,000 discount": the discount comes off before GST, as on a tax invoice.
        return ((base - off) * (1 + rates.pop() / 100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return None
