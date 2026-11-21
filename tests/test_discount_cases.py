"""Eight discount cases (bill discounts and promised discounts; text, image and PDF), plus each fix.

First run on 22 Nov 2026: 3/8 local. Causes fixed:
- "₹50,000 + GST" was read as a minimum order ("₹50,000 and above") and the price was dropped.
- "₹2,499 after discount (MRP ₹3,200)" was read as a ₹2,499 discount; MRP was taken as a price.
- Percentage discounts ("10% discount", "Flat 15% off") were ignored.
- A discount on the bill nobody promised wasn't netted into a one-product bill's price.
- "Total ₹2,299.00 (incl. GST)" didn't make the lines above it GST-inclusive; "Discount 5%" was taken as GST.
- A promised discount wasn't taken off the quote's total (before GST when prices are "+ GST").
- With both totals known and the bill not higher, the headline now always says "No".
"""

import os
from decimal import Decimal

import pytest

from pactcheck import discount_cases
from pactcheck.reader import offer_total_from_text, read_case, read_offer


@pytest.mark.parametrize("case_id", sorted(discount_cases.CASES))
def test_discount_case_local(case_id):
    ok, detail = discount_cases.check(case_id)
    assert ok, f"{case_id} {discount_cases.CASES[case_id].title}: {detail}"


@pytest.mark.skipif(os.environ.get("PACTCHECK_AWS_TESTS") != "1", reason="set PACTCHECK_AWS_TESTS=1 to call Textract")
@pytest.mark.parametrize("case_id", sorted(discount_cases.CASES))
def test_discount_case_aws(case_id):
    ok, detail = discount_cases.check(case_id, use_aws=True)
    assert ok, f"{case_id} {discount_cases.CASES[case_id].title}: {detail}"


@pytest.mark.parametrize("text", ["Laptop ₹50,000 + GST 18%", "TV ₹50,000 + GST", "Fan Rs 4,000 + 18% GST"])
def test_price_plus_gst_is_a_price_not_a_minimum_order(text):
    [c] = read_offer(text, [])
    assert c.kind == "fixed_price" and c.tax_mode == "exclusive" and c.min_subtotal is None


@pytest.mark.parametrize("text,minimum", [("₹200 off on orders of ₹2,000+", 2000), ("₹100 off on ₹999 or more", 999)])
def test_real_minimum_orders_still_work(text, minimum):
    [c] = read_offer(text, [])
    assert c.kind == "absolute_discount" and c.min_subtotal == minimum


def test_after_discount_price_is_the_price_and_mrp_is_ignored():
    [c] = read_offer("Induction Cooktop is ₹2,499 after discount (MRP ₹3,200), including GST.", [])
    assert (c.kind, c.amount, c.tax_mode) == ("fixed_price", Decimal("2499"), "inclusive")


@pytest.mark.parametrize("text,amount", [("Mixer ₹5,000 incl. GST. 10% discount on this mixer", "500.00"),
                                         ("Fan Rs 4,000 (incl. GST). Flat 15% off till 30/11/2026", "600.00")])
def test_percentage_discount_becomes_a_rupee_discount(text, amount):
    discounts = [c for c in read_offer(text, []) if c.kind == "absolute_discount"]
    assert [d.amount for d in discounts] == [Decimal(amount)]


def test_price_after_percent_off_is_a_price_not_a_discount():
    commitments = read_offer("Air Fryer for ₹8,100 including GST after 10% off.", [])
    assert [(c.kind, c.amount) for c in commitments] == [("fixed_price", Decimal("8100"))]


def test_quote_total_takes_off_discount_before_gst():
    text = "Laptop: ₹50,000 + GST 18%. You get a flat ₹5,000 discount."
    assert offer_total_from_text(text, read_offer(text, [])) == Decimal("53100.00")


def test_unpromised_bill_discount_lowers_a_single_product():
    facts, _ = read_case("Bookshelf ₹7,500 including GST", "Wooden Bookshelf ₹7,500.00\nSpecial Discount -₹500.00\n"
                                                           "Total ₹7,000.00 (incl. GST)")
    assert [(c.item, c.amount, c.tax_mode) for c in facts.charges] == [("product", Decimal("7000.00"), "inclusive")]


def test_discount_percent_on_bill_is_not_gst():
    facts, _ = read_case("Mixer ₹5,000 incl GST, 10% discount", "Mixer 5,000.00\nDiscount 5% -250.00\nTotal 4,750.00 (incl. GST)")
    discount = next(c for c in facts.charges if c.item == "discount")
    assert discount.tax_rate is None and discount.amount == Decimal("250.00")


def test_chat_timestamp_pm_is_not_per_month():
    """'[20/11/26, 6:40 PM] … TV for ₹41,300' is a one-time price; 'PM' there is a time, not 'per month'."""
    [c] = read_offer("[20/11/26, 6:40 PM] Meena: We have the Lumex 43 inch 4K Smart TV for ₹41,300 including GST.", [])
    assert c.unit == "once"
    [plan] = read_offer("Fibre 100 Mbps plan Rs 599 p.m. + GST", [])
    assert plan.unit == "monthly"
