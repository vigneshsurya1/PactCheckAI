"""Compare online: what you paid vs a price the user finds on a shopping site.

PactCheck does not fetch prices itself. Shops have no free price feed, scraping breaks their
terms, and products like sofas have no model number to match on. Instead it builds a search
from the billed product, the user picks a listing they judge to be the same product, types its
price, and Python works out the difference.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import quote_plus

from .schemas import CaseFacts, ObservedCharge
from .verification import rupees

SHOPS = (
    ("Amazon", "https://www.amazon.in/s?k={q}"),
    ("Flipkart", "https://www.flipkart.com/search?q={q}"),
    ("Google Shopping", "https://www.google.com/search?udm=28&q={q}"),  # udm=28 replaced tbm=shop
)
SKIP_ITEMS = ("plan", "discount", "delivery", "installation")  # monthly plans and fees aren't sold as products
CENT = Decimal("0.01")


@dataclass
class Purchase:
    name: str  # as billed
    query: str  # cleaned search words
    paid_each: Decimal  # GST included where the bill shows it
    quantity: Decimal


@dataclass
class Comparison:
    kind: str  # cheaper_online | good_price | same
    difference: Decimal  # always positive
    percent: Decimal
    headline: str
    sub: str


def main_item(facts: CaseFacts) -> ObservedCharge | None:
    """The most expensive billed product line (not a plan, fee or discount)."""
    items = [c for c in facts.charges if c.amount is not None and c.amount > 0 and c.item not in SKIP_ITEMS]
    return max(items, key=lambda c: c.amount) if items else None


MAX_WORDS = 10  # shop search ranks badly when the query is long or noisy
FILLER = {"supply", "of", "the", "and", "item", "with", "for", "new", "brand", "charges", "charge", "qty", "nos",
          "no", "pcs", "unit", "units"}


def search_words(description: str) -> str:
    """Short, clean search words from a billed line, which may be OCR text.

    Drops codes, amounts, GST words and OCR debris (a lone 'R' from a misread ₹), turns 55" into
    '55 inch', rejoins model codes split by OCR ('UA 55C' -> 'UA55C') and keeps at most 10 words.
    """
    text = re.sub(r"\([^)]*\b(?:hsn|sac|code)\b[^)]*\)", " ", description, flags=re.I)
    text = re.sub(r"\b(?:hsn|sac|sku|code|model no\.?|item no\.?)\s*[:#-]?\s*\w+", " ", text, flags=re.I)
    text = re.sub(r"(?i)(?:₹|\brs\.?|\binr)\s*[\d,]+(?:\.\d+)?(?:\s*/-)?", " ", text)  # Rs 2,999 / ₹42,500
    text = re.sub(r"\d+(?:[ ,]\d{2,3})*\.\d{2}\b", " ", text)  # printed amounts like 12,91,724.14
    text = re.sub(r"\b\d{5,}\b", " ", text)  # HSN and part numbers
    text = re.sub(r"(?i)\b(?:incl|excl|inclusive|exclusive|gst|cgst|sgst|igst|tax(?:es)?)\b\.?", " ", text)
    text = re.sub(r"(\d+(?:\.\d+)?)\s*(?:\"|”|''|-?\s*inch(?:es)?\b)", r"\1 inch ", text, flags=re.I)
    text = re.sub(r"\b([A-Z]{1,4})\s+(\d{2,4}[A-Z][A-Z0-9]*)\b", r"\1\2", text)  # UA 55C -> UA55C
    text = re.sub(r"\b(\d+(?:\.\d+)?)\s+(L|ltr|kg|g|gb|tb|w)\b", r"\1\2", text, flags=re.I)  # 265 L -> 265L
    text = re.sub(r"[()\[\]{}]", " ", text)
    text = re.sub(r"[^\w\s+./-]", " ", text)
    tokens = text.split()
    words: list[str] = []
    for n, w in enumerate(tokens):
        low = w.lower()
        if low in FILLER or re.fullmatch(r"[-+./&]+", w):
            continue
        if len(w) == 1 and not w.isdigit():
            continue  # OCR debris such as 'R' (₹) or 'l'
        following = tokens[n + 1].lower() if n + 1 < len(tokens) else ""
        previous = tokens[n - 1] if n else ""
        model_number = re.fullmatch(r"[A-Za-z][A-Za-z-]*", previous) and 2 <= len(w) <= 4 and previous.lower() not in FILLER  # iPhone 15
        if re.fullmatch(r"\d+", w) and not re.match(UNIT_AFTER, following) and not model_number:
            continue  # a stray number (rate, qty, part of an amount), unless it's a size like "55 inch"
        if low not in (x.lower() for x in words):
            words.append(w)
    return " ".join(words[:MAX_WORDS]).strip()


UNIT_AFTER = (r"(?:inch|in\b|cm|mm|l\b|ltr|litre|kg|g\b|gb|tb|mb|w\b|watt|seater|seat|door|star|ton|"
              r"hp|cc|mp|nights?|days?|pcs|piece|pack|year|month|band|k\b)")


def purchase(facts: CaseFacts) -> Purchase | None:
    charge = main_item(facts)
    if charge is None:
        return None
    query = search_words(charge.description)
    if not query:
        return None
    priced = [c for c in facts.charges if c.amount is not None and c.amount > 0 and c.item != "discount"]
    if len(priced) == 1 and facts.bill_total is not None and facts.bill_total > 0:
        paid = facts.bill_total  # the only thing on the bill: the total is what was paid for it
    else:
        paid = charge.amount
        if charge.tax_mode == "exclusive" and charge.tax_rate:
            paid = paid * (1 + charge.tax_rate / 100)
    quantity = countable(charge)
    each = (paid / quantity).quantize(CENT, rounding=ROUND_HALF_UP)
    return Purchase(name=charge.description, query=query, paid_each=each, quantity=quantity)


COUNT_UNITS = {"", "unit", "units", "no", "nos", "pc", "pcs", "piece", "pieces", "set", "sets", "pair", "pairs",
               "box", "boxes", "pack", "packs", "item", "items", "qty", "ea", "each"}


def countable(charge: ObservedCharge) -> Decimal:
    """How many separate items the line is for. 2 pcs -> 2. 30 g, 2.5 kg, 3 L or 120 sq ft -> 1.

    Online listings are priced per item, so the price paid is split only across a count, never
    across a weight or measure (a 30 g gold chain is one chain, not 30 things).
    """
    q = charge.quantity
    if q is None or q <= 1 or q != q.to_integral_value():
        return Decimal(1)
    if charge.quantity_unit.lower().strip(". ") not in COUNT_UNITS:
        return Decimal(1)  # g, kg, L, m, sq ft, hours…
    if not charge.quantity_unit and q.as_tuple().exponent < 0:
        return Decimal(1)  # "30.000" with no unit is a measured amount, not a count
    return q.normalize() if q.normalize().as_tuple().exponent >= 0 else q


def search_links(query: str) -> list[tuple[str, str]]:
    return [(shop, url.format(q=quote_plus(query))) for shop, url in SHOPS]


def parse_price(text: str) -> Decimal | None:
    from .pdftables import money

    value = money(re.sub(r"(?i)rs\.?|/-|\s", "", text or ""))
    return value if value is not None and value > 0 else None


def compare(paid: Decimal, online: Decimal, where: str = "") -> Comparison:
    """Positive differences only; the kind says which way. Within ₹1 counts as the same price."""
    diff = (online - paid).quantize(CENT, rounding=ROUND_HALF_UP)
    percent = (abs(diff) / paid * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP) if paid else Decimal(0)
    site = where.strip() or "online"
    on_site = f"on {where.strip()}" if where.strip() else "online"
    if abs(diff) <= 1:
        return Comparison("same", abs(diff), percent, f"Same price as {site}",
                          "You paid about the same as this listing.")
    if diff < 0:
        return Comparison("cheaper_online", -diff, percent, f"Cheaper {on_site} by {rupees(-diff)} ({percent}%)",
                          "Check it's the same product, size and material, and add delivery and fitting before deciding.")
    return Comparison("good_price", diff, percent, f"Good price: {rupees(diff)} less than {site}",
                      f"You paid {percent}% less than the listing you entered.")
