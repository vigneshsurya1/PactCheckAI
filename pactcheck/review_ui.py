"""Editable normalized records with separate correction provenance."""

from dataclasses import replace
from datetime import date
from typing import get_args

from pydantic import ValidationError
import streamlit as st

from pactcheck.extraction import ReviewData
from pactcheck.schemas import Commitment, Correction, DiscountBasis, ObservedCharge, PromiseKind, TaxMode, Unit


LABELS = {
    "amount": "Amount",
    "tax_mode": "Tax basis",
    "tax_rate": "Line tax rate (%)",
    "target": "Item",
    "kind": "Promise type",
    "duration_months": "Promotion duration (months)",
    "minimum_subtotal": "Minimum product subtotal",
    "tax_amount": "Tax on this line",
    "post_promo_tax_rate": "Regular price tax rate (%)",
    "period_start": "Billing period start",
    "period_end": "Billing period end",
    "prorated": "Prorated charge",
}
OPTIONS = {
    "kind": get_args(PromiseKind),
    "unit": (None, *get_args(Unit)),
    "tax_mode": get_args(TaxMode),
    "discount_basis": (None, *get_args(DiscountBasis)),
    "date_basis": (None, "order", "service"),
    "prorated": (None, True, False),
}
DATES = {
    "activation_date", "effective_start", "effective_end", "post_promo_start", "outcome_due_date",
    "period_start", "period_end", "order_date", "service_date",
}
DETAILS = ("tax_rate", "discount_basis", "conditions")
PROMOTION_DETAILS = (
    "activation_date", "duration_months", "effective_start", "effective_end", "date_basis",
    "post_promo_amount", "post_promo_start", "post_promo_tax_rate", "minimum_subtotal", "outcome_due_date",
)
LINE_DETAILS = ("tax_amount", "period_start", "period_end", "order_date", "service_date", "product_subtotal", "prorated")


def field_label(field: str) -> str:
    return LABELS.get(field, field.replace("_", " ").capitalize())


def _display(value) -> str:
    if value is None:
        return "Unknown"
    if isinstance(value, (tuple, list)):
        return ", ".join(value) or "None entered"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return str(value).replace("_", " ")


def _edit_field(field: str, original, key: str):
    label = field_label(field)
    if field in OPTIONS:
        options = OPTIONS[field]
        return st.selectbox(label, options, index=options.index(original), format_func=_display, key=key)
    if field == "conditions":
        text = st.text_area(label, "\n".join(original), help="Enter one unresolved condition per line.", key=key)
        return tuple(line.strip() for line in text.splitlines() if line.strip())

    value = st.text_input(
        label, "" if original is None else str(original),
        placeholder="YYYY-MM-DD" if field in DATES else None,
        key=key,
    ).strip()
    if not value:
        return None
    if field == "duration_months":
        return int(value) if len(value) <= 3 and value.isascii() and value.isdecimal() else value
    if field in DATES:
        try:
            parsed = date.fromisoformat(value)
            if parsed.isoformat() == value:
                return parsed
        except ValueError:
            pass
        return value
    return value


def _record_editor(record: Commitment | ObservedCharge, index: int, mode: str, initial_edits: dict):
    is_promise = isinstance(record, Commitment)
    record_id = record.promise_id if is_promise else record.item_id
    prefix = f"review_{record_id}_"
    st.markdown(f"**{'Promise' if is_promise else 'Outcome line'} {index}**")
    fields = {}

    def edit(names):
        defaults = initial_edits.get(record_id, {})
        for field in names:
            initial_value = defaults.get(field, getattr(record, field))
            fields[field] = _edit_field(field, initial_value, f"{prefix}{field}")

    if is_promise:
        edit(("description",))
    for names in (("kind", "target") if is_promise else ("target",), ("amount", "currency"), ("unit", "tax_mode")):
        with st.container(horizontal=True):
            edit(names)
    with st.expander("Tax, dates and conditions"):
        edit((*DETAILS, *(PROMOTION_DETAILS if is_promise else LINE_DETAILS)))

    with st.expander("Original source excerpts"):
        if not record.source_refs:
            st.caption("No source excerpt is attached to this record.")
        for ref in record.source_refs:
            st.caption(_display(ref.status))
            st.text(ref.excerpt)

    invalid_dates = [field for field in DATES if isinstance(fields.get(field), str)]
    if invalid_dates:
        st.error("Enter dates as YYYY-MM-DD for " + ", ".join(field_label(field) for field in sorted(invalid_dates)) + ".")
        return None

    try:
        original = record.model_dump(mode="json", include=set(fields))
        updated = type(record).model_validate({**record.model_dump(), **fields})
    except ValidationError as error:
        labels = sorted({
            field_label(str(issue["loc"][0])) if issue["loc"] else "Date range or promise terms"
            for issue in error.errors()
        })
        st.error("Check these fields before verifying: " + ", ".join(labels) + ".")
        return None

    normalized = updated.model_dump(mode="json", include=set(fields))
    corrections = tuple(
        Correction(
            field=field,
            original_value=None if mode == "manual" else old_value,
            corrected_value=normalized[field],
        )
        for field, old_value in original.items()
        if normalized[field] != old_value
    )
    if corrections:
        st.caption("User corrections")
        for correction in corrections:
            change = _display(correction.corrected_value)
            if mode != "manual":
                change = f"{_display(correction.original_value)} → {change}"
            st.text(f"{field_label(correction.field)}: {change} (user_corrected)")
    return updated.model_copy(update={"corrections": (*record.corrections, *corrections)})


def render_review(review: ReviewData, initial_edits: dict | None = None) -> ReviewData | None:
    st.subheader("Review the extracted fields" if review.mode == "ai" else "Review the fields")
    st.caption("Compare the values with the source excerpts. Leave unknown values blank.")
    defaults = initial_edits or {}
    with st.container(border=True, key="pactcheck_review_promises"):
        commitments = tuple(
            _record_editor(record, index, review.mode, defaults)
            for index, record in enumerate(review.commitments, 1)
        )
    with st.container(border=True, key="pactcheck_review_outcomes"):
        charges = tuple(
            _record_editor(record, index, review.mode, defaults)
            for index, record in enumerate(review.charges, 1)
        )
    if any(record is None for record in (*commitments, *charges)):
        return None
    return replace(review, commitments=commitments, charges=charges)
