"""Real-world photos supplied by the user: a handwritten estimate and a thermal-printed receipt."""

from decimal import Decimal as D
from pathlib import Path

import pytest

from pactcheck.ingestion import ingest_file
from pactcheck.reader import read_case
from pactcheck.schemas import case_verdict
from pactcheck.verification import verify

DATA = Path(__file__).parent / "data"


@pytest.fixture(scope="module")
def photo_case():
    offer = ingest_file("offer", "estimate.png", (DATA / "estimate_handwritten.png").read_bytes())
    bill = ingest_file("outcome", "receipt.png", (DATA / "receipt_croma.png").read_bytes())
    facts, warnings = read_case(offer.text, bill.text)
    return facts, warnings, verify(facts)


def test_header_lines_are_not_promises_or_charges(photo_case):
    facts, _, _ = photo_case
    texts = " ".join(c.description for c in [*facts.commitments, *facts.charges]).lower()
    for noise in ("gstin", "madurai", "invoice", "cashier", "21/", "upi"):
        assert noise not in texts
    assert len(facts.commitments) == 4 and len(facts.charges) == 4


def test_each_free_item_is_matched_to_its_own_bill_line(photo_case):
    facts, _, findings = photo_case
    by_promise = {f.promise_id: f for f in findings}
    charges = {c.item_id: c.description.lower() for c in facts.charges}
    expected = {"tv": "smart tv", "soundbar": "soundbar", "bracket": "bracket", "install": "installation"}
    for promise in facts.commitments:
        key = next(k for k in expected if k in promise.description.lower() or k in promise.item)
        billed = charges[by_promise[promise.promise_id].observed_item_id].replace(" ", "")
        assert expected[key].replace(" ", "") in billed  # OCR may drop spaces ("SMARTTV")


def test_pdf_offer_and_invoice_with_amounts_on_next_line():
    offer = ingest_file("offer", "offer.pdf", (DATA / "salesperson_offer.pdf").read_bytes())
    bill = ingest_file("outcome", "invoice.pdf", (DATA / "shop_invoice.pdf").read_bytes())
    facts, warnings = read_case(offer.text, bill.text)
    findings = verify(facts)
    assert [c.description for c in facts.charges] == ["Desk lamp, warm white (quantity 1)", "Delivery fee"]
    assert all(c.amount != D("25") for c in facts.commitments)  # "SL-OFFER-025" is a code, not a price
    assert sorted((f.verdict, f.delta) for f in findings) == [("matched", D("0.00")), ("potential_mismatch", D("49.00"))]
    assert not warnings


def test_gst_quotation_table_against_tax_invoice_table():
    """Each table cell is a separate line in the PDF text; rows must be rebuilt from word positions."""
    offer = ingest_file("offer", "quote.pdf", (DATA / "salesperson_quotation.pdf").read_bytes())
    bill = ingest_file("outcome", "invoice.pdf", (DATA / "retail_tax_invoice.pdf").read_bytes())
    facts, warnings = read_case(offer.text, bill.text)
    assert [c.description for c in facts.commitments] == [
        "LG 1.5 Ton 5-Star AI Dual Inverter Split AC", "V-Guard VG 400 Voltage Stabilizer",
        "Standard Wall Installation & 3m Copper Pipe Kit", "Doorstep Delivery & Floor Handling"]
    assert not any("402" in c.description for c in facts.commitments)  # "Flat 402" is an address
    findings = verify(facts)
    assert [f.delta for f in findings] == [D("2000.00"), D("2490.00"), D("1500.00"), D("590.00")]
    assert sum(f.delta for f in findings) == D("6580.00")  # 45,080 billed - 38,500 quoted
    assert not warnings


def test_quotation_saying_including_gst():
    """'INR 12,999.00 including GST' must count as a GST-inclusive price, not 'unknown'."""
    offer = ingest_file("offer", "quote.pdf", (DATA / "quotation_v2.pdf").read_bytes())
    bill = ingest_file("outcome", "invoice.pdf", (DATA / "tax_invoice_v2.pdf").read_bytes())
    facts, _ = read_case(offer.text, bill.text)
    assert facts.commitments[0].tax_mode == "inclusive"
    [finding] = verify(facts)
    assert finding.verdict == "potential_mismatch" and finding.delta == D("1000.00")


def test_overcharge_total_is_nine_thousand(photo_case):
    _, warnings, findings = photo_case
    assert case_verdict(findings) == "potential_mismatch"
    assert sorted(f.delta for f in findings) == [D("800.00"), D("1200.00"), D("3500.00"), D("3500.00")]
    assert sum(f.delta for f in findings) == D("9000.00")  # 51,000 billed - 42,000 promised
    assert not warnings  # bill lines add up to the printed total


def test_furniture_handwritten_webp_quote_vs_tax_invoice():
    """WebP photos; '₹' read as another glyph; duplicate quote line; SGST printed twice on the invoice."""
    offer = ingest_file("offer", "quote.webp", (DATA / "furniture" / "quote.webp").read_bytes())
    bill = ingest_file("outcome", "invoice.webp", (DATA / "furniture" / "invoice.webp").read_bytes())
    from pactcheck.reader import read_evidence

    facts, warnings = read_evidence(offer, bill)
    findings = verify(facts)
    assert len(facts.commitments) == 4  # dining set + 3 free items, the repeated cushion line counted once
    assert sum(f.delta for f in findings if f.verdict == "potential_mismatch") == D("25750.00")
    assert any("GST line may be repeated" in w for w in warnings)
