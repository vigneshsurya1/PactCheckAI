"""Render deterministic findings and distinguish source text from user edits."""

from decimal import Decimal
from html import escape

import streamlit as st

from pactcheck.extraction import ReviewData
from pactcheck.review_ui import field_label
from pactcheck.schemas import Evidence, Finding, SourceRef


STATUS = {
    "matched": ("Matched", st.success),
    "potential_mismatch": ("Potential mismatch", st.warning),
    "needs_review": ("Needs review", st.warning),
    "not_yet_verifiable": ("Not yet verifiable", st.info),
}
BASIS = {"base": "before tax", "gross": "tax-inclusive", "discount": "product subtotal discount"}


def _money(amount: Decimal) -> str:
    return f"{'-' if amount < 0 else ''}₹{amount.copy_abs():,.2f}"


def _show_source(ref: SourceRef, evidence: Evidence) -> None:
    text = evidence.raw_text or evidence.extracted_text or ""
    if ref.status == "verified_text" and (start := text.find(ref.excerpt)) >= 0:
        end = start + len(ref.excerpt)
        before = text[max(0, start - 100):start]
        after = text[end:end + 100]
        st.html(
            '<div class="pactcheck-source">'
            f'{escape(("…" if start > 100 else "") + before)}'
            '<mark style="background: #ffe8a3; color: #352305;">'
            f'{escape(ref.excerpt)}</mark>'
            f'{escape(after + ("…" if end + 100 < len(text) else ""))}'
            '</div>'
        )
    else:
        st.caption("Image-derived excerpt" if ref.status == "image_derived" else "Unverified excerpt")
        st.text(ref.excerpt)


def render_findings(review: ReviewData, findings: tuple[Finding, ...]) -> None:
    st.subheader("Verification results")
    evidence_by_id = {item.evidence_id: item for item in review.evidence}
    charges = {charge.item_id: charge for charge in review.charges}
    for index, (promise, finding) in enumerate(zip(review.commitments, findings, strict=True)):
        with st.container(border=True, key=f"pactcheck_finding_{index}"):
            st.text(promise.description)
            name, alert = STATUS[finding.verdict]
            alert(f"**{name}** · {finding.explanation}")
            if finding.missing_fields:
                st.caption("Check " + ", ".join(field_label(field).lower() for field in finding.missing_fields) + ".")

            charge = charges.get(finding.observed_item_id)
            if charge and charge.target:
                st.text(f"Observed line: {charge.target}")
            if charge and charge.period_start and charge.period_end:
                st.caption(f"Billing period {charge.period_start} to {charge.period_end}")
            if charge and charge.order_date:
                st.caption(f"Order date {charge.order_date}")
            for condition in promise.conditions:
                st.text(condition)

            if finding.delta is not None:
                basis = BASIS[finding.comparison_basis]
                with st.container(key=f"pactcheck_delta_{index}", gap="small"):
                    st.markdown(f"**{_money(finding.delta)} difference** ({basis})")
                    st.caption(
                        f"Expected {_money(finding.expected_amount)} · Observed {_money(finding.observed_amount)}"
                    )
            if finding.base_delta is not None and finding.comparison_basis != "base":
                st.caption(f"Base difference {_money(finding.base_delta)}")
            if finding.tax_delta is not None:
                st.caption(f"Tax difference {_money(finding.tax_delta)}")
            if finding.corrections:
                st.caption("This calculation uses user-corrected fields shown in the review above.")

            if finding.source_refs:
                with st.expander("Source evidence", expanded=len(findings) == 1 or finding is findings[0]):
                    for evidence in evidence_by_id.values():
                        excerpts = tuple(dict.fromkeys(ref for ref in finding.source_refs if ref.evidence_id == evidence.evidence_id))
                        if not excerpts:
                            continue
                        st.caption("Promise source" if evidence is review.evidence[0] else "Outcome source")
                        if evidence.source_filename:
                            st.text(evidence.source_filename)
                        for ref in excerpts:
                            _show_source(ref, evidence)
            else:
                st.caption("No source excerpts are attached to this finding.")
