"""Case summaries, evidence dates, and a limited monthly forecast."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, localcontext

from pactcheck.extraction import ReviewData
from pactcheck.schemas import CaseEvent, Commitment, Finding, SourceRef
from pactcheck.verification import (
    NeedsReview, applicable_amount, grounded, line_tax, months_after, observation_dates, source_refs,
)


@dataclass(frozen=True)
class LedgerEntry:
    case_id: str
    promise: Commitment
    finding: Finding
    sources: tuple[SourceRef, ...]


def promise_ledger(review: ReviewData, findings: tuple[Finding, ...]) -> tuple[LedgerEntry, ...]:
    by_promise = {finding.promise_id: finding for finding in findings}
    evidence = {item.evidence_id: item for item in review.evidence}
    return tuple(
        LedgerEntry(promise.case_id, promise, by_promise[promise.promise_id], source_refs(promise, evidence))
        for promise in review.commitments
    )


def evidence_timeline(review: ReviewData, analysis_date: date) -> tuple[CaseEvent, ...]:
    offer, outcome = review.evidence
    evidence = {item.evidence_id: item for item in review.evidence}

    def supported_date(records, field):
        dates = {
            getattr(record, field) for record in records
            if getattr(record, field) is not None and grounded(source_refs(record, evidence))
            and all(edit.field != field for edit in record.corrections)
        }
        return next(iter(dates)) if len(dates) == 1 else None

    def reported_date(item):
        if item.source_reported_date is not None:
            return item.source_reported_date
        return item.source_reported_at.date() if item.source_reported_at else None

    def event(kind, when, narrative, source=None):
        return CaseEvent(
            case_id=offer.case_id, event_type=kind, event_date=when, narrative=narrative,
            evidence_id=source.evidence_id if source else None,
        )

    events = [event("offer", reported_date(offer), "Offer date", offer)]
    if any(promise.kind == "promotional_price" or promise.activation_date for promise in review.commitments):
        events.append(event(
            "activation", supported_date(review.commitments, "activation_date"), "Service activation", offer,
        ))
    if (
        any(charge.order_date for charge in review.charges)
        or any(promise.date_basis == "order" for promise in review.commitments)
    ):
        events.append(event("order", supported_date(review.charges, "order_date"), "Order placed", outcome))
    events.extend((
        event("invoice", reported_date(outcome), "Invoice or receipt issued", outcome),
        event("analysis", analysis_date, "PactCheck analysis"),
    ))
    return tuple(sorted(events, key=lambda item: (item.event_date is None, item.event_date or date.max)))


@dataclass(frozen=True)
class ForecastMonth:
    month: date
    base: Decimal | None
    tax: Decimal | None
    total: Decimal | None


@dataclass(frozen=True)
class Forecast:
    months: tuple[ForecastMonth, ...] = ()
    reason: str | None = None


FORECAST_OFFER_FIELDS = {
    "kind", "target", "currency", "unit", "activation_date", "duration_months", "amount",
    "effective_start", "effective_end", "tax_mode", "tax_rate", "post_promo_amount",
    "post_promo_start", "post_promo_tax_rate", "date_basis", "conditions", "minimum_subtotal",
}
FORECAST_BILL_FIELDS = {"unit", "period_start", "period_end", "prorated", "conditions"}


def monthly_forecast(review: ReviewData, entry: LedgerEntry) -> Forecast:
    """Show at most the first three full months using documented offer terms."""
    promise, finding = entry.promise, entry.finding
    active = promise.activation_date
    charge = next((line for line in review.charges if line.item_id == finding.observed_item_id), None)
    if (
        promise.kind != "promotional_price" or promise.unit != "monthly" or promise.currency != "INR"
        or promise.amount is None or active is None or active.day != 1 or promise.duration_months is None
    ):
        return Forecast(reason="Confirm a monthly INR promotion, first-of-month activation, duration, and price.")
    if (
        not grounded(entry.sources) or promise.conditions or promise.minimum_subtotal is not None
        or any(edit.field in FORECAST_OFFER_FIELDS for edit in promise.corrections)
    ):
        return Forecast(reason="The forecast requires source-backed offer terms with clear eligibility.")
    if (
        finding.verdict not in {"matched", "potential_mismatch"} or charge is None or charge.conditions
        or any(edit.field in FORECAST_BILL_FIELDS for edit in charge.corrections)
    ):
        return Forecast(reason="Confirm the comparable full monthly billing cycle.")
    if promise.tax_mode == "unknown" or (promise.tax_mode == "exclusive" and promise.tax_rate is None):
        return Forecast(reason="The offer needs an explicit tax basis and, for a before-tax price, an applicable rate.")

    try:
        observation_dates(promise, charge)
        with localcontext(prec=40):
            rows = []
            for offset in range(3):
                start = months_after(active, offset)
                end = months_after(active, offset + 1) - timedelta(days=1)
                amount = applicable_amount(promise, (start, end))
                rate = promise.tax_rate if offset < promise.duration_months else promise.post_promo_tax_rate
                if promise.tax_mode == "inclusive":
                    rows.append(ForecastMonth(start, None, None, amount))
                elif rate is None:
                    rows.append(ForecastMonth(start, amount, None, None))
                else:
                    tax = line_tax(amount, rate)
                    rows.append(ForecastMonth(start, amount, tax, amount + tax))
    except NeedsReview as error:
        return Forecast(reason=str(error))
    return Forecast(tuple(rows))
