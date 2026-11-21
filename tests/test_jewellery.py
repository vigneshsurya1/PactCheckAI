"""Handwritten jewellery estimate (₹3,39,621, no GST) vs a printed tax invoice (₹3,61,840).

22 Nov 2026 report: Compare online showed ₹9,928.65 for the chain, which is ₹2,97,859.52 / 30 because the
weight (30.000 g) was treated as 30 pieces. Local OCR also read '₹' as a leading 7 (₹3,61,840 -> 73,61,840),
which claimed a ₹70 lakh overcharge. Expected: ₹22,219 more than quoted; chain price ₹2,97,859.52.
"""

import os
from decimal import Decimal
from pathlib import Path

import pytest

from pactcheck.compare import countable, purchase
from pactcheck.ingestion import ingest_file
from pactcheck.reader import _bill_total, read_evidence
from pactcheck.schemas import ObservedCharge
from pactcheck.summary import answer
from pactcheck.verification import verify

DATA = Path(__file__).parent / "data" / "jewellery"


def _run(use_aws):
    offer = ingest_file("offer", "estimate.webp", (DATA / "estimate.webp").read_bytes(), use_aws=use_aws)
    bill = ingest_file("outcome", "invoice.webp", (DATA / "invoice.webp").read_bytes(), use_aws=use_aws)
    facts, _ = read_evidence(offer, bill)
    return facts, verify(facts)


def _check(facts, findings):
    assert facts.offer_total == Decimal("339621") and facts.bill_total == Decimal("361840")
    assert answer(findings, facts).headline == "Yes, overcharged ₹22,219.00"
    item = purchase(facts)
    assert item.paid_each == Decimal("297859.52") and item.quantity == 1
    assert "Chain" in item.query


def test_jewellery_local():
    _check(*_run(False))


@pytest.mark.skipif(os.environ.get("PACTCHECK_AWS_TESTS") != "1", reason="set PACTCHECK_AWS_TESTS=1 to call Textract")
def test_jewellery_aws():
    _check(*_run(True))


@pytest.mark.parametrize("qty,unit,expected", [
    ("30.000", "g", 1), ("2.5", "kg", 1), ("3", "L", 1), ("120", "sq ft", 1), ("8", "hours", 1),  # measures
    ("4", "pcs", 4), ("2", "nos", 2), ("3", "", 3), ("2", "Units", 2), ("1", "unit", 1),  # counts
    ("30.000", "", 1),  # a measured amount with no unit printed
])
def test_price_is_split_only_across_counts(qty, unit, expected):
    charge = ObservedCharge(item_id="c1", amount=Decimal("1000"), quantity=Decimal(qty), quantity_unit=unit)
    assert countable(charge) == expected


@pytest.mark.parametrize("lines,total", [
    (["Sub-Total (Taxable Value): 3,50,500.00", "Total CGST: 75,670.00", "Grand Total: 73,61,840.00"], "361840.00"),
    (["Sub-Total: 1,000.00", "Grand Total: 21,180.00"], "1180.00"),  # '₹' read as 2
    (["Sub-Total: 3,50,500.00", "Grand Total: 3,61,840.00"], "361840.00"),  # already right: unchanged
    (["Grand Total: 73,61,840.00"], "7361840.00"),  # no subtotal to prove a misread: left as printed
])
def test_rupee_read_as_digit_is_corrected_only_when_the_subtotal_proves_it(lines, total):
    assert _bill_total(lines) == Decimal(total)


def test_tax_total_lines_are_not_the_bill_total():
    assert _bill_total(["Sub-Total: 1,000.00", "Grand Total: 1,180.00", "Total CGST: 90.00"]) == Decimal("1180.00")
