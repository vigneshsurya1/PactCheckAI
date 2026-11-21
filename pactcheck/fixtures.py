"""Synthetic, labelled cases T01-T10 from TEST_MATRIX_AND_DEMO.md.

Each case holds the raw evidence text (what a user would paste), the normalized facts a
correct extraction should produce, and the expected verdict. Expected values are
requirements, not observed results.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal as D

from .ingestion import excerpt_status
from .schemas import CaseFacts, Commitment, ObservedCharge, SourceRef


@dataclass(frozen=True)
class LabelledCase:
    case_id: str
    title: str
    domain: str
    offer_text: str
    bill_text: str
    facts: CaseFacts
    expected_verdict: str
    expected_delta: D | None


def _src(evidence: str, excerpt: str) -> list[SourceRef]:
    return [SourceRef(evidence=evidence, excerpt=excerpt)]  # type: ignore[arg-type]


def _with_status(case: LabelledCase) -> LabelledCase:
    texts = {"offer": case.offer_text, "outcome": case.bill_text}
    for record in [*case.facts.commitments, *case.facts.charges]:
        for ref in record.sources:
            ref.status = excerpt_status(ref.excerpt, texts[ref.evidence], image_derived=False)
            if ref.status != "verified":
                raise ValueError(f"{case.case_id}: fixture excerpt not in text: {ref.excerpt!r}")
    return case


def _build() -> dict[str, LabelledCase]:
    cases: list[LabelledCase] = []

    offer = "Sir 499 mattum + GST first 3 months. Installation free. Active from 1 Nov 2026."
    bill = ("Invoice: service period 1–30 Nov 2026. Monthly plan ₹599 before GST. GST on plan 18%, "
            "₹107.82. No installation charge. Total ₹706.82.")
    cases.append(LabelledCase(
        "T01", "Broadband price mismatch (Tanglish)", "broadband", offer, bill,
        CaseFacts(
            commitments=[
                Commitment(
                    promise_id="p1", kind="promotional_price", description="Introductory plan price",
                    item="plan", amount=D("499"), unit="monthly", tax_mode="exclusive",
                    relative_to_activation=True, activation_date=date(2026, 11, 1), duration_months=3,
                    sources=_src("offer", "Sir 499 mattum + GST first 3 months.")
                    + _src("offer", "Active from 1 Nov 2026."),
                ),
                Commitment(
                    promise_id="p2", kind="waived_fee", description="Free installation",
                    item="installation", unit="once", sources=_src("offer", "Installation free."),
                ),
            ],
            charges=[
                ObservedCharge(
                    item_id="c1", item="plan", description="Monthly plan", amount=D("599"),
                    tax_mode="exclusive", tax_rate=D("18"), tax_amount=D("107.82"),
                    period_start=date(2026, 11, 1), period_end=date(2026, 11, 30),
                    sources=_src("outcome", "Monthly plan ₹599 before GST.")
                    + _src("outcome", "GST on plan 18%, ₹107.82."),
                ),
                ObservedCharge(
                    item_id="c2", item="installation", description="Installation", amount=D("0"),
                    sources=_src("outcome", "No installation charge."),
                ),
            ],
        ),
        "potential_mismatch", D("118.00"),
    ))

    offer = "First three months from activation 1 Nov 2026: ₹499/month plus 18% GST. Installation is free."
    bill = "Period 1–30 Nov 2026: plan ₹499, GST ₹89.82, installation ₹0, total ₹588.82."
    cases.append(LabelledCase(
        "T02", "Broadband valid bill (false-alarm test)", "broadband", offer, bill,
        CaseFacts(
            commitments=[
                Commitment(
                    promise_id="p1", kind="promotional_price", description="Introductory plan price",
                    item="plan", amount=D("499"), unit="monthly", tax_mode="exclusive", tax_rate=D("18"),
                    relative_to_activation=True, activation_date=date(2026, 11, 1), duration_months=3,
                    sources=_src("offer", "First three months from activation 1 Nov 2026: ₹499/month plus 18% GST."),
                ),
                Commitment(
                    promise_id="p2", kind="waived_fee", description="Free installation",
                    item="installation", unit="once", sources=_src("offer", "Installation is free."),
                ),
            ],
            charges=[
                ObservedCharge(
                    item_id="c1", item="plan", description="Plan", amount=D("499"), tax_mode="exclusive",
                    tax_amount=D("89.82"), period_start=date(2026, 11, 1), period_end=date(2026, 11, 30),
                    sources=_src("outcome", "Period 1–30 Nov 2026: plan ₹499, GST ₹89.82"),
                ),
                ObservedCharge(
                    item_id="c2", item="installation", description="Installation", amount=D("0"),
                    sources=_src("outcome", "installation ₹0"),
                ),
            ],
        ),
        "matched", D("0.00"),
    ))

    offer = "Installation is free for this broadband order, activated 5 Nov 2026."
    bill = "Installation service: ₹100 inclusive, no additional GST on this line. Service activated 5 Nov 2026."
    cases.append(LabelledCase(
        "T03", "Waived installation fee charged", "broadband", offer, bill,
        CaseFacts(
            commitments=[Commitment(
                promise_id="p1", kind="waived_fee", description="Free installation", item="installation",
                unit="once", sources=_src("offer", "Installation is free for this broadband order"),
            )],
            charges=[ObservedCharge(
                item_id="c1", item="installation", description="Installation service", amount=D("100"),
                tax_mode="inclusive",
                sources=_src("outcome", "Installation service: ₹100 inclusive, no additional GST on this line."),
            )],
        ),
        "potential_mismatch", D("100.00"),
    ))

    offer = ("From 1 Aug 2026: ₹499/month for Aug, Sep, Oct; from 1 Nov onwards the regular price is "
             "₹799/month. Prices before tax.")
    bill = "1–30 Nov 2026: recurring plan price ₹799 before tax."
    cases.append(LabelledCase(
        "T04", "Promotion correctly expired", "broadband", offer, bill,
        CaseFacts(
            commitments=[
                Commitment(
                    promise_id="p1", kind="promotional_price", description="Promotional price Aug–Oct",
                    item="plan", amount=D("499"), unit="monthly", tax_mode="exclusive",
                    effective_start=date(2026, 8, 1), effective_end=date(2026, 10, 31),
                    sources=_src("offer", "From 1 Aug 2026: ₹499/month for Aug, Sep, Oct"),
                ),
                Commitment(
                    promise_id="p2", kind="fixed_price", description="Regular price from November",
                    item="plan", amount=D("799"), unit="monthly", tax_mode="exclusive",
                    effective_start=date(2026, 11, 1),
                    sources=_src("offer", "from 1 Nov onwards the regular price is ₹799/month. Prices before tax."),
                ),
            ],
            charges=[ObservedCharge(
                item_id="c1", item="plan", description="Recurring plan price", amount=D("799"),
                tax_mode="exclusive", period_start=date(2026, 11, 1), period_end=date(2026, 11, 30),
                sources=_src("outcome", "1–30 Nov 2026: recurring plan price ₹799 before tax."),
            )],
        ),
        "matched", D("0.00"),
    ))

    offer = "₹499/month for the first three months after activation; then ₹799/month."
    bill = "Monthly plan ₹799 for Nov 2026."
    cases.append(LabelledCase(
        "T05", "Activation date missing", "broadband", offer, bill,
        CaseFacts(
            commitments=[
                Commitment(
                    promise_id="p1", kind="promotional_price", description="First three months",
                    item="plan", amount=D("499"), unit="monthly", relative_to_activation=True,
                    duration_months=3,
                    sources=_src("offer", "₹499/month for the first three months after activation"),
                ),
                Commitment(
                    promise_id="p2", kind="fixed_price", description="Price after the promotion",
                    item="plan", amount=D("799"), unit="monthly", relative_to_activation=True,
                    start_offset_months=3, sources=_src("offer", "then ₹799/month."),
                ),
            ],
            charges=[ObservedCharge(
                item_id="c1", item="plan", description="Monthly plan", amount=D("799"),
                period_start=date(2026, 11, 1), period_end=date(2026, 11, 30),
                sources=_src("outcome", "Monthly plan ₹799 for Nov 2026."),
            )],
        ),
        "needs_review", None,
    ))

    offer = "Monthly broadband plan ₹499 only."
    bill = "Plan base ₹499, GST ₹89.82, total ₹588.82, Nov 2026."
    cases.append(LabelledCase(
        "T06", "Ambiguous tax inclusion", "broadband", offer, bill,
        CaseFacts(
            commitments=[Commitment(
                promise_id="p1", kind="fixed_price", description="Monthly plan", item="plan",
                amount=D("499"), unit="monthly", tax_mode="unknown",
                sources=_src("offer", "Monthly broadband plan ₹499 only."),
            )],
            charges=[ObservedCharge(
                item_id="c1", item="plan", description="Plan base", amount=D("499"), tax_mode="exclusive",
                tax_amount=D("89.82"), period_start=date(2026, 11, 1), period_end=date(2026, 11, 30),
                sources=_src("outcome", "Plan base ₹499, GST ₹89.82, total ₹588.82, Nov 2026."),
            )],
        ),
        "needs_review", None,
    ))

    offer = "1 Nov: plan for Nov ₹499 before GST.\n2 Nov: correction, Nov plan ₹599 before GST."
    bill = "Nov plan ₹599 before GST."
    nov = dict(effective_start=date(2026, 11, 1), effective_end=date(2026, 11, 30))
    cases.append(LabelledCase(
        "T07", "Conflicting sales promises", "broadband", offer, bill,
        CaseFacts(
            commitments=[
                Commitment(
                    promise_id="p1", kind="fixed_price", description="Offer of 1 Nov", item="plan",
                    amount=D("499"), unit="monthly", tax_mode="exclusive", offer_date=date(2026, 11, 1),
                    sources=_src("offer", "1 Nov: plan for Nov ₹499 before GST."), **nov,
                ),
                Commitment(
                    promise_id="p2", kind="fixed_price", description="Correction of 2 Nov", item="plan",
                    amount=D("599"), unit="monthly", tax_mode="exclusive", offer_date=date(2026, 11, 2),
                    sources=_src("offer", "2 Nov: correction, Nov plan ₹599 before GST."), **nov,
                ),
            ],
            charges=[ObservedCharge(
                item_id="c1", item="plan", description="Nov plan", amount=D("599"), tax_mode="exclusive",
                period_start=date(2026, 11, 1), period_end=date(2026, 11, 30),
                sources=_src("outcome", "Nov plan ₹599 before GST."),
            )],
        ),
        "needs_review", None,
    ))

    offer = "₹499 per month before GST."
    bill = ("Total recurring charges ₹1,198 before GST for Nov–Dec 2026 (single combined line, no "
            "allocation or discounts specified).")
    cases.append(LabelledCase(
        "T08", "Multi-month combined bill", "broadband", offer, bill,
        CaseFacts(
            commitments=[Commitment(
                promise_id="p1", kind="fixed_price", description="Monthly plan", item="plan",
                amount=D("499"), unit="monthly", tax_mode="exclusive",
                sources=_src("offer", "₹499 per month before GST."),
            )],
            charges=[ObservedCharge(
                item_id="c1", item="plan", description="Recurring charges Nov–Dec", amount=D("1198"),
                tax_mode="exclusive", period_start=date(2026, 11, 1), period_end=date(2026, 12, 31),
                combined_periods=True,
                sources=_src("outcome", "Total recurring charges ₹1,198 before GST for Nov–Dec 2026"),
            )],
        ),
        "needs_review", None,
    ))

    offer = "Free delivery for all orders placed by 25 Nov 2026, no minimum cart value."
    bill = "Order placed 20 Nov 2026. Product ₹699. Delivery fee ₹49 inclusive, no separate tax on this charge. Total ₹748."
    cases.append(LabelledCase(
        "T09", "Free delivery charged", "shopping", offer, bill,
        CaseFacts(
            commitments=[Commitment(
                promise_id="p1", kind="waived_fee", description="Free delivery", item="delivery",
                unit="order", effective_end=date(2026, 11, 25),
                sources=_src("offer", "Free delivery for all orders placed by 25 Nov 2026, no minimum cart value."),
            )],
            charges=[ObservedCharge(
                item_id="c1", item="delivery", description="Delivery fee", amount=D("49"),
                tax_mode="inclusive", order_date=date(2026, 11, 20),
                sources=_src("outcome", "Order placed 20 Nov 2026.")
                + _src("outcome", "Delivery fee ₹49 inclusive, no separate tax on this charge."),
            )],
        ),
        "potential_mismatch", D("49.00"),
    ))

    offer = ("₹200 off orders of ₹999 or more, valid through 25 Nov 2026. Applies to product subtotal, "
             "no coupon code required.")
    bill = "Order date 21 Nov 2026. Product subtotal ₹1,299. Discount ₹0. Delivery ₹0. No tax in this example. Total ₹1,299."
    cases.append(LabelledCase(
        "T10", "Fixed discount missing", "shopping", offer, bill,
        CaseFacts(
            commitments=[Commitment(
                promise_id="p1", kind="absolute_discount", description="₹200 off ₹999+", item="discount",
                amount=D("200"), unit="order", min_subtotal=D("999"), effective_end=date(2026, 11, 25),
                sources=_src("offer", "₹200 off orders of ₹999 or more, valid through 25 Nov 2026."),
            )],
            charges=[ObservedCharge(
                item_id="c1", item="discount", description="Discount", amount=D("0"),
                order_date=date(2026, 11, 21), product_subtotal=D("1299"),
                sources=_src("outcome", "Order date 21 Nov 2026. Product subtotal ₹1,299. Discount ₹0."),
            )],
        ),
        "potential_mismatch", D("200.00"),
    ))

    return {case.case_id: _with_status(case) for case in cases}


CASES = _build()

DEMOS = {
    "Broadband mismatch": "T01",
    "Broadband valid bill": "T02",
    "Shopping delivery fee": "T09",
}


def load(case_id: str) -> LabelledCase:
    """A deep copy, so UI edits never touch the shared fixture."""
    case = CASES[case_id]
    return LabelledCase(
        case.case_id, case.title, case.domain, case.offer_text, case.bill_text,
        case.facts.model_copy(deep=True), case.expected_verdict, case.expected_delta,
    )
