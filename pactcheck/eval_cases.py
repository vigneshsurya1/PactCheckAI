"""Frozen synthetic evidence and ground truth from TEST_MATRIX_AND_DEMO.md."""

from dataclasses import dataclass
from decimal import Decimal

from pactcheck.schemas import ComparisonBasis, Verdict


@dataclass(frozen=True)
class SemanticCase:
    case_id: str
    offer: str
    outcome: str
    verdict: Verdict
    delta: Decimal | None = None
    basis: ComparisonBasis | None = None


CASES = (
    SemanticCase(
        "T01",
        "Sir 499 mattum + GST first 3 months. Installation free. Active from 1 Nov 2026.",
        "Invoice: service period 1–30 Nov 2026. Monthly plan ₹599 before GST. GST on plan 18%, "
        "₹107.82. No installation charge. Total ₹706.82.",
        "potential_mismatch", Decimal("118.00"), "gross",
    ),
    SemanticCase(
        "T02",
        "First three months from activation 1 Nov 2026: ₹499/month plus 18% GST. Installation is free.",
        "Period 1–30 Nov 2026: plan ₹499, GST ₹89.82, installation ₹0, total ₹588.82.",
        "matched", Decimal("0.00"), "gross",
    ),
    SemanticCase(
        "T03",
        "Installation is free for this broadband order, activated 5 Nov 2026.",
        "Installation service: ₹100 inclusive, no additional GST on this line. Service activated 5 Nov 2026.",
        "potential_mismatch", Decimal("100.00"), "gross",
    ),
    SemanticCase(
        "T04",
        "From 1 Aug 2026: ₹499/month for Aug, Sep, Oct; from 1 Nov onwards the regular price is "
        "₹799/month. Prices before tax.",
        "1–30 Nov 2026: recurring plan price ₹799 before tax.",
        "matched", Decimal("0.00"), "base",
    ),
    SemanticCase(
        "T05",
        "₹499/month for the first three months after activation; then ₹799/month.",
        "Monthly plan ₹799 for Nov 2026.",
        "needs_review",
    ),
    SemanticCase(
        "T06",
        "Monthly broadband plan ₹499 only.",
        "Plan base ₹499, GST ₹89.82, total ₹588.82, Nov 2026.",
        "needs_review",
    ),
    SemanticCase(
        "T07",
        "1 Nov: plan for Nov ₹499 before GST.\n2 Nov: correction, Nov plan ₹599 before GST.\n"
        "No user acceptance or confirmation identifying which offer governs.",
        "Nov plan ₹599 before GST.",
        "needs_review",
    ),
    SemanticCase(
        "T08",
        "₹499 per month before GST.",
        "Total recurring charges ₹1,198 before GST for Nov–Dec 2026 (single combined line, "
        "no allocation or discounts specified).",
        "needs_review",
    ),
    SemanticCase(
        "T09",
        "Free delivery for all orders placed by 25 Nov 2026, no minimum cart value.",
        "Order placed 20 Nov 2026. Product ₹699. Delivery fee ₹49 inclusive, "
        "no separate tax on this charge. Total ₹748.",
        "potential_mismatch", Decimal("49.00"), "gross",
    ),
    SemanticCase(
        "T10",
        "₹200 off orders of ₹999 or more, valid through 25 Nov 2026. Applies to product subtotal, "
        "no coupon code required.",
        "Order date 21 Nov 2026. Product subtotal ₹1,299. Discount ₹0. Delivery ₹0. "
        "No tax in this example. Total ₹1,299.",
        "potential_mismatch", Decimal("200.00"), "discount",
    ),
)
