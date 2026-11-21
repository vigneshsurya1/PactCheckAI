from decimal import Decimal as D

import pytest

from pactcheck.benchmark import run
from pactcheck.ingestion import EvidenceError, ingest_file
from pactcheck.ocr import unglue
from pactcheck.reader import read_case
from pactcheck.schemas import case_verdict
from pactcheck.verification import verify


@pytest.mark.parametrize("case_id,ok,detail", run())
def test_local_reader_end_to_end(case_id, ok, detail):
    assert ok, f"{case_id}: {detail}"


def _verdicts(offer, bill):
    facts, _ = read_case(offer, bill)
    findings = verify(facts)
    return case_verdict(findings), [f.delta for f in findings]


def test_ocr_style_text_with_rs_and_glued_words():
    offer = "Sir 499 mattum + GST first 3months.\nInstallation free. Active from 1 Nov 2026"
    bill = unglue("Invoice: service period 1-30 Nov 2026.\nMonthly plan Rs 599 before GsT.\nGsT on plan 18%, Rs 107.82.\nTotalRs 706.82")
    verdict, deltas = _verdicts(offer, bill)
    assert verdict == "potential_mismatch" and D("118.00") in deltas


def test_shopping_receipt_with_abbreviations():
    verdict, deltas = _verdicts(
        "Flat Rs.150 off on orders above Rs.1000 till 30/11/2026",
        "Order date: 22/11/2026\nSubtotal: Rs. 1,450.00\nDiscount: Rs. 0.00\nShipping: Rs. 40 (incl. GST)\nGrand Total: Rs. 1,490.00",
    )
    assert verdict == "potential_mismatch" and D("150.00") in deltas


def test_inclusive_price_matches():
    verdict, _ = _verdicts("Unlimited plan Rs 699 per month inclusive of GST", "Bill for Dec 2026\nBroadband rental Rs 699.00 (incl. GST)")
    assert verdict == "matched"


def test_order_date_survives_glued_ocr():
    verdict, deltas = _verdicts("Free delivery for all orders placed by 25 Nov 2026",
                                "Orderplaced 20 Nov 2026.\nProductRs699\nDelivery fee Rs 49 inclusive")
    assert verdict == "potential_mismatch" and D("49.00") in deltas


def test_unreadable_text_finds_nothing_and_invents_nothing():
    facts, warnings = read_case("hello there", "thanks")
    assert not facts.commitments and not facts.charges and len(warnings) == 2


def test_unglue():
    assert unglue("ProductRs699 20Nov") == "Product Rs 699 20 Nov"


@pytest.mark.parametrize("data,message", [(b"%PDF-broken", "could not be opened"), (b"PK\x03\x04", "Unsupported"),
                                          (b"%PDF" + b"0" * (9 * 1024 * 1024), "8 MB")])
def test_bad_files_are_rejected(data, message):
    with pytest.raises(EvidenceError, match=message):
        ingest_file("offer", "x", data)


def test_cgst_and_sgst_halves_add_up_to_full_gst():
    """CGST 9% + SGST 9% on separate lines is 18% GST, not 9% (typed sofa bill, 21 Nov)."""
    from pactcheck.reader import read_case
    from pactcheck.verification import verify

    facts, _ = read_case("Sofa Set 3+2 Seater Teak Wood - 45,000 incl GST. Free delivery.",
                         "Sofa Set 3+2 Seater Teak Wood 40,000.00\nCGST 9% 3,600.00\nSGST 9% 3,600.00\nTotal 47,200.00")
    sofa = facts.charges[0]
    assert sofa.tax_rate == 18 and sofa.tax_amount == 7200
    assert [f.delta for f in verify(facts) if f.verdict == "potential_mismatch"] == [2200]
