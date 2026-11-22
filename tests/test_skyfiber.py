"""SkyFiber broadband (user-reported 22 Nov 2026): a WhatsApp chat promising "₹599/month + GST, installation
FREE, Zero Router Security Deposit, free Wi-Fi router", and an invoice charging ₹1,500 installation and ₹1,500
router deposit with 18% GST. Right answer: overcharged ₹3,540.00 (₹3,000 + 18% GST).

It went wrong with both readers:
- the local reader read the bill rows by their headings ("One-time Charges:") and missed "Zero ... Deposit";
- the CGST and SGST amounts printed on one line ("₹323.91 (CGST) + ₹323.91 (SGST)") were counted once;
- with ChatGPT, the free router took the deposit line, and the "+ GST" quote figure was compared with the
  GST-inclusive bill total (₹3,647.82, which blamed GST on the seller);
- a monthly plan with no offer dates was held back for "billing dates" even though the price matched.
"""

from decimal import Decimal
from pathlib import Path

from pactcheck.ingestion import ingest_file, ingest_text
from pactcheck.llm import LLMCharge, LLMPromise, LLMReading, to_facts
from pactcheck.reader import _tax_line_amount, read_case, read_evidence
from pactcheck.summary import answer
from pactcheck.verification import verify

DATA = Path(__file__).parent / "data" / "skyfiber"

CHAT = """We have a festive offer for you! Our 300 Mbps unlimited fiber plan is only ₹599/month.
This includes truly unlimited data, 300 Mbps speed (Upload & Download), and a free dual-band Wi-Fi router.
That's the best part! Installation is Absolutely FREE (worth ₹1500), and there is Zero Router Security Deposit required.
So it's just ₹599 monthly + GST?
Yes, exactly! No hidden costs."""

INVOICE = """Bill Summary & Charges
Description HSN/SAC Qty Amount (₹)
1. Broadband Plan: 599.00
SkyFiber 300 Mbps (Monthly Rental)
Period: 01/10/2023 to 31/10/2023
2. One-time Charges: 1500.00
Installation Fee (Fiber Connection) One-Time
3. Deposit Charges: 1500.00
Router Security Deposit (Refundable) One-Time
Subtotal ₹3,599.00
GST (CGST 9%, SGST 9%) ₹323.91 (CGST) + ₹323.91 (SGST)
Total Amount Payable ₹4,246.82"""


def test_cgst_plus_sgst_on_one_line_are_added():
    assert _tax_line_amount("GST (CGST 9%, SGST 9%) R323.91 (CGST) + R323.91 (SGST)") == Decimal("647.82")
    assert _tax_line_amount("CGST (9%) 424.80") == Decimal("424.80")


def test_text_case_overcharged_3540():
    facts, warnings = read_case(CHAT, INVOICE)
    names = [c.description for c in facts.charges]
    assert "One-time Charges: Installation Fee (Fiber Connection)" in names
    assert "Deposit Charges: Router Security Deposit (Refundable)" in names
    assert not any("GST line may be repeated" in w for w in warnings)
    assert any(c.kind == "waived_fee" and "Deposit" in c.description for c in facts.commitments)
    result = answer(verify(facts), facts)
    assert result.headline == "Yes, overcharged ₹3,540.00"


def test_photo_case_overcharged_3540():
    offer = ingest_file("offer", "chat.webp", (DATA / "chat.webp").read_bytes(), use_aws=False)
    bill = ingest_file("outcome", "invoice.webp", (DATA / "invoice.webp").read_bytes(), use_aws=False)
    facts, _ = read_evidence(offer, bill)
    assert answer(verify(facts), facts).headline == "Yes, overcharged ₹3,540.00"


def _p(description, kind, item, amount=None, gst="not_mentioned"):
    return LLMPromise(description=description, kind=kind, item=item, amount=amount, gst=gst, gst_rate=None,
                      quantity=None, details="", source_quote=description)


def _c(description, item, amount):
    return LLMCharge(description=description, item=item, amount=amount, gst="added", gst_rate=18, quantity=1,
                     details="", source_quote=description)


def test_chatgpt_reading_free_router_does_not_take_the_deposit_line_and_plus_gst_total_is_not_compared():
    reading = LLMReading(
        promises=[_p("300 Mbps unlimited fiber plan", "price", "plan", 599, gst="added"),
                  _p("Free dual-band Wi-Fi router", "free", "product"),
                  _p("Installation", "free", "installation"),
                  _p("Router Security Deposit", "not_included", "product")],
        charges=[_c("SkyFiber 300 Mbps (Monthly Rental) Period: 01/10/2023 to 31/10/2023", "plan", 599),
                 _c("Installation Fee (Fiber Connection)", "installation", 1500),
                 _c("Router Security Deposit (Refundable)", "product", 1500)],
        offer_total=599, bill_total=4246.82)
    facts, _ = to_facts(reading, ingest_text("offer", CHAT), ingest_text("outcome", INVOICE))
    assert facts.offer_total is None  # ₹599 + GST is not comparable with a GST-inclusive bill total
    findings = verify(facts)
    router = next(f for f, c in zip(findings, facts.commitments) if "Wi-Fi router" in c.description)
    assert router.verdict == "not_yet_verifiable"  # not on the bill; the deposit line belongs to the deposit
    assert answer(findings, facts).headline == "Yes, overcharged ₹3,540.00"


def test_monthly_plan_without_offer_dates_matches_without_billing_dates():
    facts, _ = read_case("Fiber plan ₹599/month + GST", "Description Qty Amount\nFiber Plan 1 599.00\n"
                         "CGST 9% 53.91\nSGST 9% 53.91\nTotal ₹706.82")
    findings = verify(facts)
    assert findings[0].verdict == "matched"


def test_monthly_plan_with_a_different_amount_still_asks_for_billing_dates():
    facts, _ = read_case("Fiber plan ₹599/month + GST", "Description Qty Amount\nFiber Plan 1 799.00\n"
                         "CGST 9% 71.91\nSGST 9% 71.91\nTotal ₹942.82")
    assert verify(facts)[0].question == "billing_period"  # a part-month bill could explain it
