"""Promise ledger, evidence timeline and the conservative expected-charge forecast."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .schemas import VERDICT_LABELS, CaseFacts, Finding
from .verification import _Review, add_months, line_tax, money, promise_window, rupees

KIND_LABELS = {
    "fixed_price": "Fixed price",
    "promotional_price": "Promotional price",
    "absolute_discount": "Fixed discount",
    "waived_fee": "Waived fee",
    "cashback": "Cashback",
    "service_benefit": "Service benefit",
    "other": "Other",
}


def conditions(promise) -> str:
    parts = []
    if promise.relative_to_activation:
        start = f"from month {promise.start_offset_months + 1} after activation" if promise.start_offset_months else "from activation"
        span = f" for {promise.duration_months} month(s)" if promise.duration_months else " onwards"
        parts.append(start + span)
    if promise.effective_start:
        parts.append(f"from {promise.effective_start.isoformat()}")
    if promise.effective_end:
        parts.append(f"until {promise.effective_end.isoformat()}")
    if promise.min_subtotal is not None:
        parts.append(f"order of at least {rupees(promise.min_subtotal)}")
    if promise.tax_mode == "exclusive":
        parts.append("before tax" + (f" ({promise.tax_rate}% stated)" if promise.tax_rate is not None else ""))
    elif promise.tax_mode == "inclusive":
        parts.append("including tax")
    else:
        parts.append("tax treatment not stated")
    return "; ".join(parts)


def ledger_rows(facts: CaseFacts, findings: list[Finding]) -> list[dict[str, str]]:
    by_id = {f.promise_id: f for f in findings}
    rows = []
    for promise in facts.commitments:
        finding = by_id.get(promise.promise_id)
        source = promise.sources[0] if promise.sources else None
        rows.append({
            "Promise": promise.description or KIND_LABELS[promise.kind],
            "Type": KIND_LABELS[promise.kind],
            "Amount": "free" if promise.kind == "waived_fee" else rupees(promise.amount),
            "Conditions": conditions(promise),
            "Status": VERDICT_LABELS[finding.verdict] if finding else "Not checked",
            "Source": f"{source.status.replace('_', ' ')}: “{source.excerpt}”" if source else "no source quote",
        })
    return rows


@dataclass
class Event:
    when: date | None
    label: str


def timeline(facts: CaseFacts, analysed_on: date) -> list[Event]:
    events: list[Event] = []
    offer_dates = sorted({c.offer_date for c in facts.commitments if c.offer_date} | ({facts.offer_date} - {None}))
    events += [Event(d, "Offer or message sent") for d in offer_dates]
    for d in sorted({c.activation_date for c in facts.commitments if c.activation_date}):
        events.append(Event(d, "Service activation (documented)"))
    for d in sorted({ch.order_date for ch in facts.charges if ch.order_date}):
        events.append(Event(d, "Order placed"))
    for ch in facts.charges:
        if ch.period_start and ch.period_end:
            events.append(Event(ch.period_start, f"Billing period starts ({ch.period_start.isoformat()} to {ch.period_end.isoformat()})"))
    if facts.bill_date:
        events.append(Event(facts.bill_date, "Bill or receipt issued"))
    events.append(Event(analysed_on, "PactCheck analysis"))
    unique = {(e.when, e.label): e for e in events}
    known = sorted((e for e in unique.values() if e.when), key=lambda e: e.when)  # type: ignore[arg-type,return-value]
    unknown = []
    if not offer_dates:
        unknown.append(Event(None, "Offer date"))
    if not facts.bill_date:
        unknown.append(Event(None, "Bill or receipt issue date"))
    return known + unknown


@dataclass
class ForecastRow:
    month: str
    base: Decimal | None
    tax: Decimal | None
    total: Decimal | None
    note: str


@dataclass
class Forecast:
    rows: list[ForecastRow]
    reason: str | None  # set when no safe forecast is possible


def forecast(facts: CaseFacts, months: int = 3) -> Forecast:
    plans = [c for c in facts.commitments if c.item == "plan" and c.kind in ("fixed_price", "promotional_price")]
    if not plans:
        return Forecast([], "Cannot forecast safely: no recurring plan price was found.")
    activations = {c.activation_date for c in plans if c.activation_date}
    if len(activations) != 1:
        return Forecast([], "Cannot forecast safely: a single documented activation date is needed.")
    activation = activations.pop()
    if activation.day != 1:
        return Forecast([], "Cannot forecast safely: activation is mid-month, so the billing cycle is uncertain.")
    rows = []
    for offset in range(months):
        start = add_months(activation, offset)
        end = add_months(start, 1)
        applicable = []
        for promise in plans:
            if promise.amount is None:
                continue
            try:
                window = promise_window(promise)
            except _Review:
                return Forecast([], "Cannot forecast safely: more information is needed about when each price applies.")
            if (window.start is None or window.start <= start) and (window.end is None or end <= window.end):
                applicable.append(promise)
        label = start.strftime("%b %Y")
        if len({money(p.amount) for p in applicable}) > 1:  # type: ignore[arg-type]
            return Forecast([], "Cannot forecast safely: two promises give different prices for the same month.")
        if not applicable:
            rows.append(ForecastRow(label, None, None, None, "No documented price for this month"))
            continue
        promise = applicable[0]
        amount = money(promise.amount)  # type: ignore[arg-type]
        if promise.tax_mode == "inclusive":
            rows.append(ForecastRow(label, None, None, amount, "Price stated including tax"))
        elif promise.tax_mode == "exclusive" and promise.tax_rate is not None:
            tax = line_tax(amount, promise.tax_rate)
            rows.append(ForecastRow(label, amount, tax, amount + tax, f"{promise.tax_rate}% tax stated in the offer"))
        else:
            rows.append(ForecastRow(label, amount, None, None, "Total unknown: the offer states no tax rate"))
    return Forecast(rows, None)
