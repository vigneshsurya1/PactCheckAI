"""Compare source-backed, normalized terms without network or storage access."""

from calendar import monthrange
from collections import Counter
from collections.abc import Sequence
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext

from pactcheck.schemas import Commitment, Evidence, Finding, ObservedCharge, SourceRef


CENT = Decimal("0.01")
SUPPORTED = {"fixed_price", "promotional_price", "absolute_discount", "waived_fee"}
PRICE_KINDS = {"fixed_price", "promotional_price"}


class NeedsReview(Exception):
    def __init__(self, field: str, explanation: str, *, base_delta: Decimal | None = None):
        super().__init__(explanation)
        self.field = field
        self.base_delta = base_delta


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def line_tax(base: Decimal, rate: Decimal) -> Decimal:
    return money(base * rate / 100)


def source_refs(
    record: Commitment | ObservedCharge, evidence_by_id: dict[str, Evidence],
) -> tuple[SourceRef, ...]:
    checked = []
    for ref in record.source_refs:
        evidence = evidence_by_id.get(ref.evidence_id)
        status = "unverified"
        if evidence is not None and evidence.case_id == record.case_id and ref.excerpt.strip():
            if evidence.kind == "image" or evidence.provenance == "image_derived":
                status = "image_derived"
            elif ref.excerpt in (evidence.raw_text or evidence.extracted_text or ""):
                status = "verified_text"
        checked.append(SourceRef(evidence_id=ref.evidence_id, excerpt=ref.excerpt, status=status))
    return tuple(checked)


def grounded(refs: tuple[SourceRef, ...]) -> bool:
    return bool(refs) and all(ref.status == "verified_text" for ref in refs)


def months_after(start: date, months: int) -> date:
    year, month_index = divmod(start.year * 12 + start.month - 1 + months, 12)
    if year > date.max.year:
        raise NeedsReview("promotion_dates", "The promotional duration exceeds the supported date range.")
    month = month_index + 1
    return date(year, month, min(start.day, monthrange(year, month)[1]))


def offer_windows_may_overlap(first: Commitment, second: Commitment) -> bool:
    return not any(
        earlier.effective_end is not None
        and later.effective_start is not None
        and earlier.effective_end < later.effective_start
        and earlier.post_promo_amount is None
        for earlier, later in ((first, second), (second, first))
    )


def conflicting_promises(promise: Commitment, promises: Sequence[Commitment]) -> list[Commitment]:
    terms_excluded = {"case_id", "promise_id", "description", "source_refs", "corrections"}
    terms = promise.model_dump(exclude=terms_excluded)
    return [
        other for other in promises
        if other is not promise
        and other.case_id == promise.case_id
        and other.target == promise.target
        and (
            other.kind == promise.kind
            or (other.kind in PRICE_KINDS and promise.kind in PRICE_KINDS)
            or {other.kind, promise.kind} == {"fixed_price", "waived_fee"}
        )
        and other.model_dump(exclude=terms_excluded) != terms
        and offer_windows_may_overlap(promise, other)
    ]


def observation_dates(promise: Commitment, charge: ObservedCharge) -> tuple[date, date] | None:
    if charge.unit == "monthly":
        start, end = charge.period_start, charge.period_end
        if (
            start is None or end is None or charge.prorated
            or start.day != 1 or end != start.replace(day=monthrange(start.year, start.month)[1])
        ):
            raise NeedsReview("billing_period", "A full, unprorated calendar month is required.")
        if promise.date_basis == "order":
            raise NeedsReview("date_basis", "Order-based monthly terms require manual review.")
        return start, end

    if promise.effective_start is None and promise.effective_end is None:
        return None
    if promise.date_basis is None:
        raise NeedsReview("date_basis", "Confirm which event determines the validity of the offer.")
    field = "order_date" if promise.date_basis == "order" else "service_date"
    event_date = getattr(charge, field)
    if event_date is None:
        raise NeedsReview(field, "Confirm the date the offer applies to.")
    return event_date, event_date


def applicable_amount(promise: Commitment, dates: tuple[date, date] | None) -> Decimal:
    amount = Decimal(0) if promise.kind == "waived_fee" else promise.amount
    start, end = promise.effective_start, promise.effective_end
    if promise.kind == "promotional_price":
        if promise.unit != "monthly" or dates is None:
            raise NeedsReview("billing_period", "Promotional rules require a full monthly billing period.")
        if promise.duration_months is not None:
            activation = promise.activation_date
            if activation is None:
                raise NeedsReview("activation_date", "Confirm the activation date to place the promotion.")
            boundary = months_after(activation, promise.duration_months)
            calculated_end = date.fromordinal(boundary.toordinal() - 1)
            if start not in (None, activation) or end not in (None, calculated_end):
                raise NeedsReview("promotion_dates", "The stated promotional dates and duration conflict.")
            start, end = activation, calculated_end
        if start is None or end is None:
            raise NeedsReview("promotion_dates", "Confirm the start and end of the promotion.")
        if promise.post_promo_start is not None and promise.post_promo_start <= end:
            raise NeedsReview("promotion_dates", "The regular price overlaps the promotional period.")
        if dates[0] > end:
            if promise.post_promo_start is None or dates[0] < promise.post_promo_start:
                raise NeedsReview("post_promo_start", "Confirm when the stated regular price applies.")
            amount, start, end = promise.post_promo_amount, promise.post_promo_start, None

    if dates is not None and (
        (start is not None and dates[0] < start) or (end is not None and dates[1] > end)
    ):
        raise NeedsReview("effective_dates", "The observed period or event falls outside the supported offer window.")
    if amount is None:
        raise NeedsReview("expected_amount", "Confirm the applicable promised amount.")
    return money(amount)


def check_eligibility(promise: Commitment, charge: ObservedCharge) -> None:
    if promise.minimum_subtotal is None:
        return
    if charge.product_subtotal is None:
        raise NeedsReview("product_subtotal", "Confirm the product subtotal before discounts.")
    if charge.product_subtotal < promise.minimum_subtotal:
        raise NeedsReview("minimum_subtotal", "The receipt does not establish eligibility for this offer.")


def result(
    expected: Decimal, observed: Decimal, basis: str,
    *, base_delta: Decimal | None = None, tax_delta: Decimal | None = None,
) -> dict:
    delta = expected - observed if basis == "discount" else observed - expected
    basis_name = {"base": "before-tax amount", "gross": "tax-inclusive amount", "discount": "discount"}[basis]
    return {
        "verdict": "matched" if delta == 0 else "potential_mismatch",
        "explanation": (
            f"The {basis_name} matches the promise." if delta == 0
            else f"The observed {basis_name} differs from the promise."
        ),
        "comparison_basis": basis,
        "expected_amount": expected,
        "observed_amount": observed,
        "delta": delta,
        "base_delta": base_delta,
        "tax_delta": tax_delta,
        "currency": "INR",
    }


def price_result(
    promise: Commitment, charge: ObservedCharge, expected: Decimal, observed: Decimal,
) -> dict:
    expected_mode = promise.tax_mode
    if promise.kind == "waived_fee":
        # Zero stays zero under either tax basis.
        expected_mode = "inclusive"
        if observed == 0 and charge.tax_amount in (None, 0):
            return result(expected, observed, "gross")
    if expected_mode == "unknown" or charge.tax_mode == "unknown":
        raise NeedsReview("tax_mode", "Confirm whether the amounts include tax.")

    observed_tax = money(charge.tax_amount) if charge.tax_amount is not None else None
    if charge.tax_mode == "inclusive" and observed_tax is not None and observed_tax > observed:
        raise NeedsReview("tax_amount", "The stated line tax exceeds the tax-inclusive charge.")
    if charge.tax_rate is not None:
        if charge.tax_mode == "exclusive":
            calculated_tax = line_tax(observed, charge.tax_rate)
            if observed_tax is not None and observed_tax != calculated_tax:
                raise NeedsReview("tax_amount", "The stated line tax disagrees with the stated rate.")
            observed_tax = calculated_tax
        elif observed_tax is not None and observed_tax != line_tax(observed - observed_tax, charge.tax_rate):
            raise NeedsReview("tax_amount", "The tax within the line total disagrees with the stated rate.")
    elif (
        expected_mode == charge.tax_mode == "exclusive"
        and promise.tax_rate is not None
        and observed_tax is not None
        and observed_tax != line_tax(observed, promise.tax_rate)
    ):
        raise NeedsReview("tax_rate", "The invoice tax disagrees with the documented offer rate.")

    if expected_mode == charge.tax_mode == "exclusive":
        base_delta = observed - expected
    else:
        base_delta = None

    if promise.tax_rate is not None and charge.tax_rate is not None and promise.tax_rate != charge.tax_rate:
        if "exclusive" in (expected_mode, charge.tax_mode):
            raise NeedsReview("tax_rate", "The documented line rates differ.", base_delta=base_delta)

    expected_rate = promise.tax_rate if promise.tax_rate is not None else charge.tax_rate
    expected_tax = None
    if expected_mode == "exclusive" and expected_rate is not None:
        expected_tax = line_tax(expected, expected_rate)
    expected_gross = expected if expected_mode == "inclusive" else (
        expected + expected_tax if expected_tax is not None else None
    )
    observed_gross = observed if charge.tax_mode == "inclusive" else (
        observed + observed_tax if observed_tax is not None else None
    )
    if expected_gross is None or observed_gross is None:
        if base_delta == 0:
            return result(expected, observed, "base", base_delta=base_delta)
        raise NeedsReview(
            "applicable_tax", "An applicable line tax rate or amount is needed for a total comparison.",
            base_delta=base_delta,
        )

    if base_delta is None and expected_mode == "exclusive" and observed_tax is not None:
        base_delta = observed_gross - observed_tax - expected
    tax_delta = observed_gross - expected_gross - base_delta if base_delta is not None else None
    return result(expected_gross, observed_gross, "gross", base_delta=base_delta, tax_delta=tax_delta)


def compare(promise: Commitment, charge: ObservedCharge) -> dict:
    if promise.unit is None or promise.unit != charge.unit:
        raise NeedsReview("unit", "Confirm that the promise and charge use the same unit.")
    if promise.currency != "INR" or charge.currency != promise.currency:
        raise NeedsReview("currency", "Both amounts must be denominated in INR.")
    if promise.conditions or charge.conditions:
        raise NeedsReview("conditions", "Confirm the conditions outside the supported comparison rules.")

    dates = observation_dates(promise, charge)
    expected = applicable_amount(promise, dates)
    check_eligibility(promise, charge)
    if charge.amount is None:
        raise NeedsReview("observed_amount", "Confirm the amount shown on the relevant outcome line.")
    observed = money(charge.amount)
    if promise.kind == "absolute_discount":
        if promise.discount_basis != "product_subtotal" or charge.discount_basis != promise.discount_basis:
            raise NeedsReview("discount_basis", "Confirm that both discounts apply to the product subtotal.")
        return result(expected, observed, "discount")
    if (
        promise.kind == "promotional_price" and dates is not None
        and promise.post_promo_start is not None and dates[0] >= promise.post_promo_start
    ):
        promise = promise.model_copy(update={"tax_rate": promise.post_promo_tax_rate})
    return price_result(promise, charge, expected, observed)


def verify_one(
    promise: Commitment,
    promises: Sequence[Commitment],
    charges: Sequence[ObservedCharge],
    evidence_by_id: dict[str, Evidence],
    *,
    as_of: date | None,
    outcome_available: bool | None,
) -> Finding:
    case_charges = [charge for charge in charges if charge.case_id == promise.case_id]
    candidates = [charge for charge in case_charges if charge.target == promise.target]
    promise_refs = source_refs(promise, evidence_by_id)
    charge_refs = tuple(ref for charge in candidates for ref in source_refs(charge, evidence_by_id))
    conflicts = conflicting_promises(promise, promises) if promise.target is not None else []
    conflict_refs = tuple(ref for other in conflicts for ref in source_refs(other, evidence_by_id))
    charge = candidates[0] if len(candidates) == 1 else None
    details = {
        "case_id": promise.case_id,
        "promise_id": promise.promise_id,
        "observed_item_id": charge.item_id if charge is not None else None,
        "source_refs": (*promise_refs, *conflict_refs, *charge_refs),
        "corrections": (*promise.corrections, *(charge.corrections if charge else ())),
    }

    try:
        if not grounded(promise_refs):
            raise NeedsReview("promise_evidence", "The promise needs a verified excerpt from the source text.")
        if conflicts:
            raise NeedsReview("accepted_offer", "Multiple promises could govern this charge. Confirm the accepted offer.")
        if promise.outcome_due_date is not None and as_of is not None and as_of < promise.outcome_due_date:
            return Finding(**details, verdict="not_yet_verifiable", explanation="The outcome is not yet due.")
        if not case_charges and not outcome_available:
            return Finding(**details, verdict="not_yet_verifiable", explanation="No outcome has been provided.")
        if promise.kind not in SUPPORTED:
            raise NeedsReview("promise_kind", "This promise type requires manual verification.")
        if promise.target is None or charge is None:
            raise NeedsReview("matching_line", "Identify a single outcome line for this commitment.")
        if not grounded(charge_refs):
            raise NeedsReview("outcome_evidence", "The outcome line needs a verified excerpt from the source text.")
        return Finding(**details, **compare(promise, charge))
    except NeedsReview as review:
        return Finding(
            **details,
            verdict="needs_review",
            explanation=str(review),
            missing_fields=(review.field,),
            base_delta=review.base_delta,
            currency="INR" if review.base_delta is not None else None,
        )


def verify_commitments(
    promises: Sequence[Commitment],
    charges: Sequence[ObservedCharge],
    evidence: Sequence[Evidence],
    *,
    as_of: date | None = None,
    outcome_available: bool | None = None,
) -> tuple[Finding, ...]:
    """Verify each promise independently against a single applicable outcome line.

    Supply outcome_available=True when an outcome exists but yielded no lines.
    Pass as_of explicitly to evaluate a future due date without reading the clock.
    """
    counts = Counter(item.evidence_id for item in evidence)
    evidence_by_id = {item.evidence_id: item for item in evidence if counts[item.evidence_id] == 1}
    with localcontext(prec=40, rounding=ROUND_HALF_UP):
        return tuple(
            verify_one(
                promise, promises, charges, evidence_by_id,
                as_of=as_of, outcome_available=outcome_available,
            )
            for promise in promises
        )
