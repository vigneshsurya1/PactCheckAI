"""Handwritten-style quotation photos vs typed invoice photos (OCR path)."""

import pytest

from pactcheck.handwritten_cases import EXPECTED, run, run_case
from pactcheck.reader import read_case
from pactcheck.verification import verify

RESULTS = {case: (ok, detail) for case, ok, detail in run()}


@pytest.mark.parametrize("case", sorted(EXPECTED))
def test_expected_overcharge(case):
    ok, detail = RESULTS[case]
    assert ok, f"case {case}: {detail}"


@pytest.mark.parametrize("case", sorted(EXPECTED))
def test_one_promise_per_product_no_junk(case):
    """Totals, subtotals, minimums and 'no separate tax' lines must not become promises."""
    _, _, facts, _, _ = run_case(case)
    names = [c.description.lower() for c in facts.commitments]
    assert not any(n.startswith(("final", "total", "subtotal", "minimum", "no ", "unit")) for n in names), names
    assert sum(c.item == "product" for c in facts.commitments) == 1


@pytest.mark.parametrize("case,fixed_bill", [
    ("01", lambda t: t.replace("2,699.00", "2,399.00")),
    ("02", lambda t: t.replace("Promotional discount applied 0.00", "Promotional discount applied 750.00")
                      .replace("INR 6,250.00", "INR 5,500.00")),
    ("03", lambda t: t.replace("Delivery fee (tax included) 199.00\n", "").replace("3,349.00", "3,150.00")),
])
def test_a_correct_invoice_is_not_an_overcharge(case, fixed_bill):
    offer, bill, _, _, _ = run_case(case)
    facts, _ = read_case(offer.text, fixed_bill(bill.text))
    assert not [f for f in verify(facts) if f.verdict == "potential_mismatch"]
