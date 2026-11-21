"""Additional sections on the verification page."""

from datetime import date
from hashlib import sha256

import streamlit as st

from pactcheck.case_results import evidence_timeline, monthly_forecast, promise_ledger
from pactcheck.drafts import support_draft
from pactcheck.extraction import ReviewData
from pactcheck.results_ui import STATUS, _money
from pactcheck.schemas import Finding


def _conditions(promise) -> list[str]:
    conditions = list(promise.conditions)
    if promise.effective_start:
        conditions.append(f"From {promise.effective_start}")
    if promise.effective_end:
        conditions.append(f"Through {promise.effective_end}")
    if promise.date_basis:
        conditions.append(f"Applies by {promise.date_basis} date")
    if promise.duration_months:
        conditions.append(f"Promotion lasts {promise.duration_months} month(s)")
    if promise.minimum_subtotal is not None and promise.currency == "INR":
        conditions.append(f"Minimum product subtotal {_money(promise.minimum_subtotal)}")
    return conditions


def render_case_sections(
    review: ReviewData, findings: tuple[Finding, ...], case_label: str, analysis_date: date,
) -> None:
    ledger = promise_ledger(review, findings)
    case_id = review.evidence[0].case_id
    with st.expander("Promise ledger"):
        st.table([
            {
                "Case": f"{case_label} · {entry.case_id[:8]}",
                "Promise": entry.promise.description,
                "Status": STATUS[entry.finding.verdict][0],
                "Conditions": " · ".join(_conditions(entry.promise)) or "None recorded",
                "Source": "; ".join(
                    f"{ref.status.replace('_', ' ').capitalize()}: {ref.excerpt[:120]}"
                    + ("…" if len(ref.excerpt) > 120 else "")
                    for ref in entry.sources
                ) or "Unknown",
            }
            for entry in ledger
        ])

    with st.expander("Evidence timeline"):
        for event in evidence_timeline(review, analysis_date):
            st.text(f"{event.event_date or 'Unknown'} · {event.narrative}")

    promotions = [entry for entry in ledger if entry.promise.kind == "promotional_price"]
    if promotions:
        with st.expander("Expected monthly charges"):
            st.caption("First three months from activation, based on documented terms.")
            for entry in promotions:
                st.text(entry.promise.description)
                forecast = monthly_forecast(review, entry)
                if forecast.reason:
                    st.write(f"Cannot safely forecast. {forecast.reason}")
                else:
                    st.table([
                        {
                            "Month": month.month.isoformat()[:7],
                            "Before tax": _money(month.base) if month.base is not None else "Unknown",
                            "Tax": _money(month.tax) if month.tax is not None else "Unknown",
                            "Total": _money(month.total) if month.total is not None else "Unknown",
                        }
                        for month in forecast.months
                    ])

    with st.expander("Support draft"):
        language = st.radio("Draft language", ("en", "ta"), format_func={"en": "English", "ta": "தமிழ்"}.get,
                            horizontal=True, key=f"draft_language_{case_id}")
        draft = support_draft(case_id, ledger, language)
        digest = sha256(draft.text.encode("utf-8")).hexdigest()[:16]
        edited = st.text_area("Edit support message", draft.text, height=240, key=f"draft_{case_id}_{language}_{digest}")
        st.caption("Use the copy icon below to copy the current text.")
        st.code(edited, language=None, wrap_lines=True)
