"""Handwritten mobile-shop estimates vs printed tax invoices (22 Nov 2026 reports).

EMI case: estimate ₹18,500 (insurance not included, delivery free, EMI split lines) vs invoice ₹20,349
(insurance ₹1,499 + delivery ₹350 added). Expected overcharged ₹1,849. With AWS the app said
"paid ₹651 less": Textract took "Balance for Finance ₹17,849" as the total.

SmartZone case: "Final Price ₹21,999, no extra charges" vs invoice ₹27,726.46 (GST added, insurance
₹1,299 and delivery ₹199 added). Expected overcharged ₹5,727.46. Locally OCR read "₹27,726.46" as
"R27.726.46" (total ₹6.46); with AWS the phone came out as ₹22,999 and names as "1". (Customer name and
mobile number on this invoice photo are blurred.)
"""

import os
import re
from decimal import Decimal
from pathlib import Path

import pytest

from pactcheck.ingestion import ingest_file
from pactcheck.ocr import unglue
from pactcheck.reader import join_label_values, offer_total_from_text, read_case, read_evidence, read_offer
from pactcheck.summary import answer
from pactcheck.verification import verify

DATA = Path(__file__).parent / "data"
CASES = {"emi_phone": ("₹1,849.00", [Decimal("350.00"), Decimal("1499.00")]),
         "smartzone": ("₹5,727.46", [Decimal("234.82"), Decimal("1532.82"), Decimal("3959.82")])}


def _run(case, use_aws):
    folder = DATA / case
    offer = ingest_file("offer", "estimate.jpg", (folder / "estimate.jpg").read_bytes(), use_aws=use_aws)
    bill = ingest_file("outcome", "invoice.jpg", (folder / "invoice.jpg").read_bytes(), use_aws=use_aws)
    facts, _ = read_evidence(offer, bill)
    return facts, verify(facts)


def _check(case, facts, findings):
    headline, deltas = CASES[case]
    assert answer(findings, facts).headline == f"Yes, overcharged {headline}"
    assert sorted(f.delta for f in findings if f.verdict == "potential_mismatch") == deltas
    # EMI and finance lines are how the bill is paid, never promises.
    assert not any(re.search(r"down|financ|emi\b", c.description.lower()) for c in facts.commitments)


@pytest.mark.parametrize("case", sorted(CASES))
def test_phone_estimate_local(case):
    _check(case, *_run(case, False))


@pytest.mark.skipif(os.environ.get("PACTCHECK_AWS_TESTS") != "1", reason="set PACTCHECK_AWS_TESTS=1 to call Textract")
@pytest.mark.parametrize("case", sorted(CASES))
def test_phone_estimate_aws(case):
    _check(case, *_run(case, True))


def test_ocr_full_stop_for_comma_in_amount():
    assert unglue("Total Amount Payable R27.726.46") == "Total Amount Payable R27,726.46"
    assert unglue("Total 1.23.456.00") == "Total 1,23,456.00"
    assert unglue("Date 25.11.2026, price 107.82") == "Date 25.11.2026, price 107.82"


def test_label_and_value_on_separate_lines_are_joined():
    text = "Item\n: Xnova Note 14 5G\nHome Delivery:\nFree\nComplimentary offers:\nFree mat\nFree bag"
    assert join_label_values(text).splitlines() == [
        "Item: Xnova Note 14 5G", "Home Delivery: Free", "Complimentary offers: Free mat", "Free bag"]


def test_final_price_is_the_quote_total_not_another_promise():
    text = "Item: Xnova Note 14 5G\nHandset Price : ₹21,999.00\nFinal Price\n₹21,999.00\nNo extra charges promised"
    commitments = read_offer(text, [])
    assert [(c.description, c.amount, c.tax_mode) for c in commitments] == [("Xnova Note 14 5G", Decimal("21999.00"), "inclusive")]
    assert offer_total_from_text(text, commitments) == Decimal("21999.00")


@pytest.mark.parametrize("line", ["Insurance : Not Included", "Mobile Lnsurance.: Not Included", "Extended warranty - excluded"])
def test_not_included_item_is_a_zero_promise(line):
    [c] = read_offer(line, [])
    assert c.kind == "waived_fee" and "(not included)" in c.description


def test_emi_lines_are_not_charges_or_promises():
    facts, _ = read_case("Handset Price : ₹18,500\nDown Payment : ₹2,500\nFinance Amount : ₹16,000\nEMI Plan : 8 x ₹2,000",
                         "Phone ₹18,500.00\nDown Payment Received ₹2,500.00\nBalance for Finance ₹16,000.00\n"
                         "Total Invoice Amount ₹18,500.00")
    assert [c.amount for c in facts.commitments] == [Decimal("18500")]
    assert [c.amount for c in facts.charges] == [Decimal("18500.00")]


def test_zero_fee_is_a_free_promise():
    [c] = read_offer("Processing Fee : ₹0.00", [])
    assert c.kind == "waived_fee"
