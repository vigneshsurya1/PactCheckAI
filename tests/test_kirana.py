"""Handwritten 'NO GST' grocery estimate (₹1,160) vs a printed tax invoice that adds 18% GST (₹1,368.80).

21 Nov 2026 report: the app said "Can't tell yet". Causes: "NO GST (GST Exempt / Not charged)" wasn't read
as "prices are final"; the quote's "Grand Total :R1,160.00" (₹ read as R, or the amount on the next line)
wasn't found; with AWS the handwritten table came out one cell per line and address lines became promises.
Expected: rice +99, oil +52.20, dal +57.60 = ₹208.80 overcharged.
"""

import os
from decimal import Decimal
from pathlib import Path

import pytest

from pactcheck.ingestion import ingest_file
from pactcheck.reader import find_tax_mode, is_noise, offer_total_from_text, read_evidence
from pactcheck.summary import answer
from pactcheck.verification import verify

DATA = Path(__file__).parent / "data" / "kirana"


def _run(use_aws):
    offer = ingest_file("offer", "estimate.webp", (DATA / "estimate.webp").read_bytes(), use_aws=use_aws)
    bill = ingest_file("outcome", "invoice.webp", (DATA / "invoice.webp").read_bytes(), use_aws=use_aws)
    facts, _ = read_evidence(offer, bill)
    return facts, verify(facts)


def _check(facts, findings):
    assert facts.offer_total == Decimal("1160") and facts.bill_total == Decimal("1368.80")
    assert [c.amount for c in facts.commitments if c.amount] == [Decimal("550"), Decimal("290"), Decimal("320")]
    assert all(c.tax_mode == "inclusive" for c in facts.commitments if c.amount)
    assert sorted(f.delta for f in findings if f.verdict == "potential_mismatch") == \
        [Decimal("52.20"), Decimal("57.60"), Decimal("99.00")]
    assert answer(findings, facts).headline == "Yes, overcharged ₹208.80"


def test_kirana_local():
    _check(*_run(False))


@pytest.mark.skipif(os.environ.get("PACTCHECK_AWS_TESTS") != "1", reason="set PACTCHECK_AWS_TESTS=1 to call Textract")
def test_kirana_aws():
    _check(*_run(True))


@pytest.mark.parametrize("text", ["NO GST (GST Exempt / Not charged)", "GST exempt", "non-GST bill", "Tax free",
                                  "gst not applicable"])
def test_no_gst_means_prices_are_final(text):
    assert find_tax_mode(text.lower()) == "inclusive"


@pytest.mark.parametrize("text,mode", [("gst no: 29abcde1234f1z5", "unknown"), ("price 500 without gst", "exclusive")])
def test_no_gst_does_not_catch_gst_numbers_or_before_tax_prices(text, mode):
    assert find_tax_mode(text) == mode


@pytest.mark.parametrize("text", ["Rupees One Thousand One Hundred Sixty Only Grand Total :R1,160.00",
                                  "Sub-Total:\n₹1,160.00\nGrand Total:\n₹1,160.00\nRupees One Thousand One Hundred Sixty Only"])
def test_offer_total_found_with_ocr_rupee_or_on_next_line(text):
    assert offer_total_from_text(text, []) == Decimal("1160.00")


@pytest.mark.parametrize("line", ["Shop No. 4, Gole Market, New Delhi, Delhi - 110001",
                                  "Billed to Apt 302, Block C, Shanti Vihar, New Delhi - 110048"])
def test_address_lines_are_noise(line):
    assert is_noise(line)
