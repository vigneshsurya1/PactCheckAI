"""Deterministic verification. The AI never decides a verdict or an amount.

Rules (documented in README):
* Money is Decimal, INR, two decimals, ROUND_HALF_UP; tax is rounded per line.
* One promise is compared with exactly one bill line for the same item.
* A monthly price needs one full calendar-month billing period: no proration.
* No default GST rate. A rate is used only when the offer or the bill line states it.
* Missing or conflicting facts give ``needs_review``; a promise whose window does not
  cover the bill gives ``not_yet_verifiable``.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from .features import differences
from .schemas import (
    VERIFIED_KINDS,
    CaseFacts,
    Commitment,
    FeatureDiff,
    Finding,
    ObservedCharge,
)

CENT = Decimal("0.01")
ZERO = Decimal("0")

ITEM_NAMES = {
    "plan": "plan charge",
    "installation": "installation fee",
    "delivery": "delivery fee",
    "discount": "discount",
    "product": "product price",
    "other": "item",
}


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def rupees(value: Decimal | None) -> str:
    return "unknown" if value is None else f"₹{money(value):,.2f}"


def line_tax(base: Decimal, rate_percent: Decimal) -> Decimal:
    return money(base * rate_percent / Decimal(100))


def add_months(day: date, months: int) -> date:
    year, month0 = divmod(day.month - 1 + months, 12)
    year += day.year
    last = calendar.monthrange(year, month0 + 1)[1]
    return date(year, month0 + 1, min(day.day, last))


def is_full_month(start: date, end: date) -> bool:
    return start.day == 1 and start.year == end.year and start.month == end.month and (
        end.day == calendar.monthrange(end.year, end.month)[1]
    )


class _Review(Exception):
    """Raised inside a rule when a confident result is impossible."""

    def __init__(self, question: str, explanation: str, missing: str | None = None):
        super().__init__(explanation)
        self.question = question
        self.explanation = explanation
        self.missing = missing


@dataclass(frozen=True)
class Window:
    start: date | None  # inclusive
    end: date | None  # exclusive

    def label(self) -> str:
        if self.start is None and self.end is None:
            return "no stated limit"
        start = self.start.isoformat() if self.start else "…"
        end = (self.end - timedelta(days=1)).isoformat() if self.end else "onwards"
        return f"{start} to {end}"


def promise_window(promise: Commitment) -> Window:
    if promise.relative_to_activation:
        if promise.activation_date is None:
            raise _Review(
                "activation_date",
                "The offer starts at activation, but the activation date is missing.",
                "activation date",
            )
        start = add_months(promise.activation_date, promise.start_offset_months or 0)
        end = add_months(start, promise.duration_months) if promise.duration_months else None
        return Window(start, end)
    end = promise.effective_end + timedelta(days=1) if promise.effective_end else None
    return Window(promise.effective_start, end)


def charge_span(charge: ObservedCharge, promise: Commitment) -> tuple[date, date] | None:
    if promise.unit == "monthly":
        if charge.period_start is None or charge.period_end is None:
            raise _Review(
                "billing_period",
                "Monthly price, but the bill has no billing dates.",
                "billing period",
            )
        if not is_full_month(charge.period_start, charge.period_end):
            raise _Review(
                "partial_period",
                "The bill is for part of a month. Part-month charges aren't checked.",
                "full-month billing period",
            )
        return charge.period_start, charge.period_end
    day = charge.order_date or charge.period_start
    return (day, charge.period_end or day) if day else None


def applies(window: Window, span: tuple[date, date] | None, promise: Commitment) -> bool:
    if window.start is None and window.end is None:
        return True
    if span is None:
        what = "order date" if promise.unit in ("order", "once") else "billing date"
        raise _Review(
            "order_date",
            f"The offer is valid {window.label()}, but the {what} is missing.",
            what,
        )
    first, last = span
    inside = (window.start is None or first >= window.start) and (window.end is None or last < window.end)
    overlaps = (window.start is None or last >= window.start) and (window.end is None or first < window.end)
    if inside:
        return True
    if not overlaps:
        return False
    raise _Review(
        "partial_period",
        f"The bill only partly falls inside the offer period ({window.label()}).",
        "billing period within the offer window",
    )


NAME_STOP = {"with", "the", "and", "for", "inch", "free", "charges", "charge", "fee", "fees", "price", "only", "new",
             "led", "item", "per", "month", "plus", "gst", "tax", "incl", "inclusive", "rs", "of", "on", "in"}


def name_tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{2,}", text.lower()) if w not in NAME_STOP}


def name_score(promise: Commitment, charge: ObservedCharge) -> int:
    """Words of the promise found on the bill line; one-letter OCR slips count ("Cole" for "Coke")."""
    from difflib import SequenceMatcher

    squashed = re.sub(r"[^a-z]", "", charge.description.lower())
    words = re.findall(r"[a-z]{3,}", charge.description.lower())
    score = 0
    for token in name_tokens(promise.description):
        if token in squashed or (len(token) >= 4 and any(
                len(w) == len(token) and SequenceMatcher(None, token, w).ratio() >= 0.75 for w in words)):
            score += 1
    return score


GOODS = ("product", "other")


def match_charge(promise: Commitment, charges: list[ObservedCharge]) -> ObservedCharge | None:
    """The one bill line this promise is about: same kind of item, then the best name match."""
    if promise.charge_ref is not None:  # paired by the itemised reader
        return next((c for c in charges if c.item_id == promise.charge_ref), None)
    named_goods = promise.item in GOODS
    pool = [c for c in charges if (c.item in GOODS if named_goods else c.item == promise.item)]
    if not pool:
        return None
    if not named_goods and len(pool) == 1:
        return pool[0]
    if not name_tokens(promise.description):
        if len(pool) == 1:
            return pool[0]
        raise _Review("line_match", "Several bill lines could match this promise. Give the promise a name, like “Soundbar”.",
                      "item name")
    scored = sorted(((name_score(promise, c), n, c) for n, c in enumerate(pool)), key=lambda t: (-t[0], t[1]))
    best = scored[0][0]
    if best == 0:
        if named_goods:
            return None
        raise _Review("line_match", f"Several bill lines look like the {ITEM_NAMES[promise.item]}. "
                      "PactCheck compares one line per promise.", "single matching bill line")
    if len(scored) > 1 and scored[1][0] == best:
        raise _Review("line_match", "Two bill lines match this promise equally well. Remove the one that doesn't apply.",
                      "single matching bill line")
    return scored[0][2]


def _expected_base(promise: Commitment) -> Decimal | None:
    return ZERO if promise.kind == "waived_fee" else promise.amount


def _same_line(promise: Commitment, charges: list[ObservedCharge], charge: ObservedCharge) -> bool:
    try:
        return match_charge(promise, charges) is charge
    except _Review:
        return False


def _possibly_applies(promise: Commitment, span: tuple[date, date] | None) -> bool:
    try:
        return applies(promise_window(promise), span, promise)
    except _Review:
        return True  # unknown windows are treated as possibly overlapping


@dataclass
class _Observed:
    amount: Decimal
    base: Decimal | None
    tax: Decimal | None
    total: Decimal | None


def observed_totals(charge: ObservedCharge) -> _Observed:
    if charge.amount is None:
        raise _Review(
            "observed_amount",
            "The bill line has no amount. A blank is treated as unknown, not zero.",
            "billed amount",
        )
    amount = money(charge.amount)
    if charge.tax_mode == "inclusive":
        return _Observed(amount, None, None, amount)
    if charge.tax_mode == "exclusive":
        computed = line_tax(amount, charge.tax_rate) if charge.tax_rate is not None else None
        tax = None
        if charge.tax_amount is not None:
            tax = money(charge.tax_amount)
            if computed is not None and computed != tax:
                raise _Review(
                    "tax_rate",
                    f"The bill shows tax of {rupees(tax)}, but {charge.tax_rate}% of "
                    f"{rupees(amount)} is {rupees(computed)}.",
                    "consistent tax amount",
                )
        else:
            tax = computed
        return _Observed(amount, amount, tax, None if tax is None else amount + tax)
    return _Observed(amount, None, None, None)


def _result(
    promise: Commitment,
    charge: ObservedCharge,
    expected: Decimal,
    observed: Decimal,
    basis: str,
    breakdown: list[str],
    *,
    base_delta: Decimal | None = None,
    tax_delta: Decimal | None = None,
    note: str = "",
) -> Finding:
    delta = money(observed - expected)
    item = (f"price of {promise.description}" if (promise.item in GOODS or promise.detail) and promise.description
            else ITEM_NAMES[promise.item])
    basis_text = {"tax_inclusive": "including tax", "before_tax": "before tax", "discount": "", "as_printed": "as printed"}[basis]
    if delta == 0:
        verdict = "matched"
        text = f"The billed {item} ({rupees(observed)} {basis_text}) agrees with the promise."
    else:
        verdict = "potential_mismatch"
        direction = "higher" if delta > 0 else "lower"
        text = (
            f"The billed {item} is {rupees(abs(delta))} {direction} than promised "
            f"({rupees(observed)} vs {rupees(expected)} {basis_text})."
        )
    return Finding(
        promise_id=promise.promise_id,
        observed_item_id=charge.item_id,
        verdict=verdict,
        explanation=(text.replace("  ", " ").replace(" )", ")") + (" " + note if note else "")).strip(),
        expected=money(expected),
        observed=money(observed),
        delta=delta,
        delta_basis=basis,  # type: ignore[arg-type]
        base_delta=None if base_delta is None else money(base_delta),
        tax_delta=None if tax_delta is None else money(tax_delta),
        breakdown=breakdown,
    )


def _verify_waived_fee(promise: Commitment, charge: ObservedCharge) -> Finding:
    obs = observed_totals(charge)
    if obs.amount == 0:
        return _result(promise, charge, ZERO, ZERO, "tax_inclusive", ["Promised: free", "Billed: ₹0.00"])
    if obs.total is not None:
        return _result(
            promise, charge, ZERO, obs.total, "tax_inclusive",
            ["Promised: free (₹0.00)", f"Billed including tax: {rupees(obs.total)}"],
        )
    return _result(
        promise, charge, ZERO, obs.amount, "before_tax",
        ["Promised: free (₹0.00)", f"Billed before tax: {rupees(obs.amount)}"],
        note="Tax on this line is not stated, so only the amount as printed is compared.",
    )


def _verify_price(promise: Commitment, charge: ObservedCharge) -> Finding:
    assert promise.amount is not None
    promised = money(promise.amount)
    obs = observed_totals(charge)

    if promise.tax_mode == "inclusive":
        if obs.total is None:
            raise _Review(
                "tax_basis",
                "The offer includes GST, but the bill doesn't show GST for this item.",
                "bill tax details",
            )
        return _result(
            promise, charge, promised, obs.total, "tax_inclusive",
            [f"Promised including tax: {rupees(promised)}", f"Billed including tax: {rupees(obs.total)}"],
        )

    if promise.tax_mode == "exclusive":
        rate = promise.tax_rate
        if charge.tax_rate is not None:
            if rate is not None and rate != charge.tax_rate:
                raise _Review(
                    "tax_rate",
                    f"The offer states {rate}% tax but the bill applies {charge.tax_rate}%.",
                    "agreed tax rate",
                )
            rate = charge.tax_rate
        if charge.tax_mode == "exclusive":
            assert obs.base is not None
            if rate is not None and obs.tax is not None:
                exp_tax = line_tax(promised, rate)
                return _result(
                    promise, charge, promised + exp_tax, obs.total, "tax_inclusive",  # type: ignore[arg-type]
                    [
                        f"Promised: {rupees(promised)} + {rate}% tax {rupees(exp_tax)} = {rupees(promised + exp_tax)}",
                        f"Billed: {rupees(obs.base)} + tax {rupees(obs.tax)} = {rupees(obs.total)}",
                    ],
                    base_delta=obs.base - promised,
                    tax_delta=obs.tax - exp_tax,
                )
            return _result(
                promise, charge, promised, obs.base, "before_tax",
                [f"Promised before tax: {rupees(promised)}", f"Billed before tax: {rupees(obs.base)}"],
                base_delta=obs.base - promised,
                note="GST details incomplete, so no tax-inclusive total is assessed.",
            )
        if charge.tax_mode == "inclusive":
            if rate is None:
                raise _Review(
                    "tax_rate",
                    "The offer price is before tax and the bill amount includes tax, but no tax "
                    "rate is stated, so the two cannot be compared.",
                    "tax rate",
                )
            exp_tax = line_tax(promised, rate)
            return _result(
                promise, charge, promised + exp_tax, obs.amount, "tax_inclusive",
                [
                    f"Promised: {rupees(promised)} + {rate}% tax = {rupees(promised + exp_tax)}",
                    f"Billed including tax: {rupees(obs.amount)}",
                ],
            )
        raise _Review(
            "tax_basis",
            "The bill does not say whether this amount includes tax.",
            "bill tax basis",
        )

    # Offer does not say whether the price includes tax (e.g. "₹499 only").
    if charge.tax_mode == "unknown" and charge.tax_rate is None and charge.tax_amount is None:
        # Neither side mentions GST: the printed bill amount is what was paid, so compare as printed.
        return _result(
            promise, charge, promised, obs.amount, "as_printed",
            [f"Promised: {rupees(promised)}", f"Billed: {rupees(obs.amount)}"],
            note="Neither side mentions GST, so the printed amounts are compared.",
        )
    if obs.total is not None and obs.total == promised:
        return _result(
            promise, charge, promised, obs.total, "tax_inclusive",
            [f"Promised: {rupees(promised)}", f"Billed total: {rupees(obs.total)}"],
        )
    if obs.base is not None and obs.base > promised:
        return _result(
            promise, charge, promised, obs.base, "before_tax",
            [f"Promised: {rupees(promised)} (tax treatment not stated)", f"Billed before tax: {rupees(obs.base)}"],
            base_delta=obs.base - promised,
            note="The offer does not say whether its price includes tax, so only the before-tax difference is stated.",
        )
    detail = (
        f" Price before GST ({rupees(obs.base)}) matches the offer. Total with GST is {rupees(obs.total)}." if obs.base is not None and obs.base == promised and obs.total is not None else ""
    )
    raise _Review(
        "tax_basis",
        f"The offer says {rupees(promised)} but not whether GST is included.{detail}",
        "whether the offer price includes tax",
    )


def _verify_discount(promise: Commitment, charge: ObservedCharge) -> Finding | None:
    assert promise.amount is not None
    if charge.amount is None:
        raise _Review("observed_amount", "The bill's discount line has no amount.", "discount applied")
    if promise.min_subtotal is not None:
        if charge.product_subtotal is None:
            raise _Review(
                "subtotal",
                f"The discount needs an order of at least {rupees(promise.min_subtotal)}, but the "
                "product subtotal is unknown.",
                "product subtotal",
            )
        if charge.product_subtotal < promise.min_subtotal:
            return Finding(
                promise_id=promise.promise_id,
                observed_item_id=charge.item_id,
                verdict="not_yet_verifiable",
                explanation=(
                    f"The product subtotal {rupees(charge.product_subtotal)} is below the "
                    f"{rupees(promise.min_subtotal)} minimum, so this discount does not apply to this order."
                ),
            )
    owed = money(promise.amount)
    applied = money(abs(charge.amount))
    finding = _result(
        promise, charge, applied, owed, "discount",
        [f"Promised discount: {rupees(owed)}", f"Discount on the bill: {rupees(applied)}"],
    )
    if finding.verdict == "potential_mismatch":
        finding.explanation = (
            f"The offer promised {rupees(owed)} off, but the bill applies {rupees(applied)}, "
            f"a difference of {rupees(abs(owed - applied))}."
        )
        finding.expected, finding.observed = owed, applied
    return finding


def verify_promise(promise: Commitment, facts: CaseFacts) -> Finding:
    charge: ObservedCharge | None = None
    try:
        if promise.kind not in VERIFIED_KINDS:
            if promise.kind == "cashback":
                return Finding(
                    promise_id=promise.promise_id,
                    verdict="not_yet_verifiable",
                    explanation="Cashback depends on a later event. It is recorded, but this bill cannot show it.",
                )
            raise _Review(
                "unsupported",
                "This promise type is recorded, but PactCheck has no tested rule to verify it.",
            )
        if promise.currency.upper() != "INR":
            raise _Review("currency", "PactCheck compares INR amounts only.", "INR amount")
        if promise.kind != "waived_fee" and promise.amount is None:
            raise _Review("promised_amount", "The promised amount is unknown.", "promised amount")
        if promise.item == "other" and not name_tokens(promise.description):
            raise _Review("line_match", "Choose the item this promise is about so it can be matched to a bill line.", "item")
        charge = match_charge(promise, _open_lines(promise, facts))
        if charge is None:
            what = promise.description if promise.item in GOODS else ITEM_NAMES[promise.item].capitalize()
            return Finding(
                promise_id=promise.promise_id,
                verdict="not_yet_verifiable",
                explanation=f"{what} is not on this bill.",
            )
        if charge.currency.upper() != "INR":
            raise _Review("currency", "PactCheck compares INR amounts only.", "INR amount")
        if charge.combined_periods:
            raise _Review(
                "combined_period",
                "One bill line covers several months.",
                "per-period breakdown",
            )
        window = promise_window(promise)
        undated: _Review | None = None
        try:
            span = charge_span(charge, promise)
        except _Review as review:
            if review.question != "billing_period" or window.start is not None or window.end is not None:
                raise
            # A monthly price with no offer dates: the bill's dates only matter if the amount differs
            # (a part-month bill is charged less). Matching amounts are checked; a difference asks for them.
            span, undated = None, review
        if not applies(window, span, promise):
            return Finding(
                promise_id=promise.promise_id,
                observed_item_id=charge.item_id,
                verdict="not_yet_verifiable",
                explanation=(
                    f"This bill is outside the offer period ({window.label()})."
                ),
            )
        mine = _expected_base(promise)
        rivals = [
            other for other in facts.commitments
            if other is not promise
            and other.kind in VERIFIED_KINDS
            and _same_line(other, _open_lines(other, facts), charge)
            and _expected_base(other) is not None
            and _expected_base(other) != mine
            and _possibly_applies(other, span)
        ]
        if rivals:
            amounts = ", ".join(rupees(_expected_base(o)) for o in rivals)
            raise _Review(
                "conflict",
                f"Two promises differ: {rupees(mine)} and {amounts}.",
                "which offer was accepted",
            )
        if promise.kind == "waived_fee":
            finding = _verify_waived_fee(promise, charge)
        elif promise.kind == "absolute_discount":
            finding = _verify_discount(promise, charge)
        else:
            finding = _verify_price(promise, charge)
        if undated is not None and finding.verdict != "matched":
            raise undated
    except _Review as review:
        finding = Finding(
            promise_id=promise.promise_id,
            observed_item_id=charge.item_id if charge else None,
            verdict="needs_review",
            explanation=review.explanation,
            question=review.question,
            missing=[review.missing] if review.missing else [],
        )
    finding.uses_corrections = bool(promise.corrections or (charge and charge.corrections))
    if charge is not None:
        promised_text = " ".join([promise.description, promise.detail, *(s.excerpt for s in promise.sources)])
        billed_text = " ".join([charge.description, charge.detail])
        diffs = [FeatureDiff(feature=f, promised=p, billed=b) for f, p, b in differences(promised_text, billed_text)]
        if promise.kind != "absolute_discount":
            if promise.quantity and charge.quantity and promise.quantity != charge.quantity:
                diffs.append(FeatureDiff(feature="Quantity", promised=_qty(promise.quantity), billed=_qty(charge.quantity)))
            if promise.unit_rate and charge.unit_rate and money(promise.unit_rate) != money(charge.unit_rate):
                diffs.append(FeatureDiff(feature="Rate", promised=rupees(promise.unit_rate), billed=rupees(charge.unit_rate)))
        finding.feature_diffs = diffs
    return finding


def _qty(value: Decimal) -> str:
    return format(value.normalize(), "f")


def extra_charges(facts: CaseFacts, findings: list[Finding]) -> list[Finding]:
    """Bill lines that an itemised offer never mentioned: charges added on top of the deal."""
    linked = {f.observed_item_id for f in findings if f.observed_item_id}
    linked |= {c.charge_ref for c in facts.commitments if c.charge_ref}
    out = []
    for charge in facts.charges:
        if charge.item_id in linked or charge.item == "discount" or not charge.amount or charge.amount <= 0:
            continue
        try:
            obs = observed_totals(charge)
        except _Review:
            continue
        total, basis = (obs.total, "tax_inclusive") if obs.total is not None else (obs.amount, "as_printed")
        line = [f"Billed: {rupees(obs.amount)}" + (f" + GST {rupees(obs.tax)} = {rupees(total)}" if obs.tax else "")]
        out.append(Finding(
            promise_id="", observed_item_id=charge.item_id, verdict="potential_mismatch", charge_only=True,
            label=charge.description, expected=ZERO, observed=money(total), delta=money(total), delta_basis=basis,  # type: ignore[arg-type]
            explanation=f"{charge.description} is on the bill but not in the offer.",
            breakdown=["Promised: not in the offer", *line], uses_corrections=bool(charge.corrections)))
    return out


def totals_gap(facts: CaseFacts, findings: list[Finding]) -> tuple[Decimal, Decimal] | None:
    """(bill total - offer total, what the item findings explain) when they disagree by more than ₹1."""
    if facts.offer_total is None or facts.bill_total is None:
        return None
    difference = facts.bill_total - facts.offer_total
    explained = sum((f.delta for f in findings if f.delta is not None and f.verdict in ("matched", "potential_mismatch")),
                    ZERO)
    return (money(difference), money(explained)) if abs(difference - explained) > 1 else None


def _open_lines(promise: Commitment, facts: CaseFacts) -> list[ObservedCharge]:
    """Bill lines a promise may be matched to.

    A free gift ("Laptop Bag: Free") never takes the line a priced product promise already matches
    ("SwiftBook 14 Laptop ₹42,500"), even when they share a word. Its own line ("Laptop Bag ₹999") still counts.
    """
    if promise.kind != "waived_fee" or promise.item not in GOODS:
        return facts.charges
    claimed = set()
    for other in facts.commitments:
        if other is promise or other.item not in GOODS:
            continue
        priced = other.kind in ("fixed_price", "promotional_price")
        if not priced and other.kind != "waived_fee":
            continue
        try:
            line = match_charge(other, facts.charges)
        except _Review:
            line = None
        # Another free/excluded item that names the line better takes it: "Zero Router Security Deposit"
        # owns "Router Security Deposit ₹1,500", not "free Wi-Fi router".
        if line is not None and (priced or name_score(other, line) > name_score(promise, line)):
            claimed.add(line.item_id)
    return [c for c in facts.charges if c.item_id not in claimed]


def verify(facts: CaseFacts) -> list[Finding]:
    findings = [verify_promise(promise, facts) for promise in facts.commitments]
    if facts.itemised_offer:
        findings += extra_charges(facts, findings)
    return findings
