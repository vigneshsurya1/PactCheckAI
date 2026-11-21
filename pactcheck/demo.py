"""Synthetic evidence and normalized fixtures for offline demonstrations."""

from typing import Literal

from pactcheck.extraction import ReviewData
from pactcheck.ingestion import ingest_text
from pactcheck.schemas import Commitment, ObservedCharge, SourceRef


Demo = Literal["mismatch", "matched", "shopping"]
DEMO_NAMES = {
    "mismatch": "Broadband mismatch",
    "matched": "Broadband valid bill",
    "shopping": "Shopping delivery fee",
}


def load_demo(case_id: str, scenario: Demo) -> ReviewData:
    if scenario == "shopping":
        return shopping_demo(case_id)
    return broadband_demo(case_id, scenario)


def broadband_demo(case_id: str, scenario: Literal["mismatch", "matched"]) -> ReviewData:
    if scenario == "mismatch":
        offer = "Sir 499 mattum + GST first 3 months. Installation free. Active from 1 Nov 2026."
        bill = (
            "Invoice: service period 1–30 Nov 2026. Monthly plan ₹599 before GST. "
            "GST on plan 18%, ₹107.82. No installation charge. Total ₹706.82."
        )
        offer_plan = "Sir 499 mattum + GST first 3 months."
        bill_plan = "Monthly plan ₹599 before GST. GST on plan 18%, ₹107.82."
        offer_context = "Active from 1 Nov 2026."
        bill_context = "Invoice: service period 1–30 Nov 2026."
        offer_fee, bill_fee = "Installation free.", "No installation charge."
        plan_amount, offer_rate, bill_rate, bill_tax = "599", None, "18", "107.82"
    else:
        offer = "First three months from activation 1 Nov 2026: ₹499/month plus 18% GST. Installation is free."
        bill = "Period 1–30 Nov 2026: plan ₹499, GST ₹89.82, installation ₹0, total ₹588.82."
        offer_plan = "First three months from activation 1 Nov 2026: ₹499/month plus 18% GST."
        bill_plan = "Period 1–30 Nov 2026: plan ₹499, GST ₹89.82"
        offer_context, bill_context = None, None
        offer_fee, bill_fee = "Installation is free.", "installation ₹0"
        plan_amount, offer_rate, bill_rate, bill_tax = "499", "18", None, "89.82"

    offer_evidence = ingest_text(case_id, offer).evidence
    bill_evidence = ingest_text(case_id, bill).evidence

    def refs(evidence, *excerpts):
        return tuple(
            SourceRef(evidence_id=evidence.evidence_id, excerpt=excerpt, status="verified_text")
            for excerpt in excerpts if excerpt is not None
        )

    plan_promise = Commitment(
        case_id=case_id, promise_id=f"{case_id}-plan", kind="promotional_price",
        description="Introductory broadband plan", target="plan", unit="monthly",
        currency="INR", amount="499", tax_mode="exclusive", tax_rate=offer_rate,
        activation_date="2026-11-01", duration_months=3,
        source_refs=refs(offer_evidence, offer_plan, offer_context),
    )
    plan_charge = ObservedCharge(
        case_id=case_id, item_id=f"{case_id}-plan-line", target="plan", unit="monthly",
        currency="INR", amount=plan_amount, tax_mode="exclusive",
        tax_rate=bill_rate, tax_amount=bill_tax,
        period_start="2026-11-01", period_end="2026-11-30",
        source_refs=refs(bill_evidence, bill_plan, bill_context),
    )
    fee_promise = Commitment(
        case_id=case_id, promise_id=f"{case_id}-installation", kind="waived_fee",
        description="Installation fee waiver", target="installation", unit="once",
        currency="INR", amount="0", source_refs=refs(offer_evidence, offer_fee),
    )
    fee_charge = ObservedCharge(
        case_id=case_id, item_id=f"{case_id}-installation-line", target="installation",
        unit="once", currency="INR", amount="0", source_refs=refs(bill_evidence, bill_fee),
    )
    return ReviewData(
        (offer_evidence, bill_evidence), (plan_promise, fee_promise), (plan_charge, fee_charge), "demo",
    )


def shopping_demo(case_id: str) -> ReviewData:
    offer = ingest_text(case_id, "Free delivery for all orders placed by 25 Nov 2026, no minimum cart value.").evidence
    receipt = ingest_text(
        case_id, "Order placed 20 Nov 2026. Product ₹699. Delivery fee ₹49 inclusive, "
        "no separate tax on this charge. Total ₹748.",
    ).evidence
    waiver = Commitment(
        case_id=case_id, promise_id=f"{case_id}-delivery", kind="waived_fee",
        description="Free delivery", target="delivery", unit="once", currency="INR",
        amount="0", effective_end="2026-11-25", date_basis="order",
        source_refs=(SourceRef(evidence_id=offer.evidence_id, excerpt=offer.raw_text, status="verified_text"),),
    )
    delivery = ObservedCharge(
        case_id=case_id, item_id=f"{case_id}-delivery-line", target="delivery",
        unit="once", currency="INR", amount="49", tax_mode="inclusive", order_date="2026-11-20",
        source_refs=(SourceRef(
            evidence_id=receipt.evidence_id, status="verified_text",
            excerpt="Delivery fee ₹49 inclusive, no separate tax on this charge.",
        ), SourceRef(
            evidence_id=receipt.evidence_id, status="verified_text", excerpt="Order placed 20 Nov 2026.",
        )),
    )
    return ReviewData((offer, receipt), (waiver,), (delivery,), "demo")
