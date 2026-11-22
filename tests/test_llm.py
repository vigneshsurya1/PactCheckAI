"""The optional ChatGPT reader: no API calls here. A fixed reading stands in for the model's reply, so these
tests check what PactCheck does with it: Python maths, % discounts worked out in Python, and every amount
checked against the document text."""

from decimal import Decimal

from pactcheck import llm
from pactcheck.ingestion import ingest_text
from pactcheck.llm import LLMCharge, LLMPromise, LLMReading, found_in, to_facts
from pactcheck.summary import answer
from pactcheck.verification import verify


def _p(**kw):
    base = dict(description="Astra Z5 Smartphone", kind="price", item="product", amount=18999, gst="included",
                gst_rate=None, quantity=None, details="", source_quote="Handset Price : ₹18,999.00")
    return LLMPromise(**{**base, **kw})


def _c(**kw):
    base = dict(description="Astra Z5 Smartphone 8GB/128GB", item="product", amount=18999, gst="included",
                gst_rate=None, quantity=1, details="", source_quote="Astra Z5 Smartphone 8GB/128GB ₹18,999.00")
    return LLMCharge(**{**base, **kw})


OFFER = ingest_text("offer", "Item: Astra Z5 Smartphone\nHandset Price : ₹18,999.00\nMobile Insurance : Not Included\n"
                             "Home Delivery : Free\nFinal Price : ₹18,999.00")
BILL = ingest_text("outcome", "Astra Z5 Smartphone 8GB/128GB ₹18,999.00\nMobile Insurance ₹1,499.00\n"
                              "Home Delivery Charge ₹250.00\nTotal Amount ₹20,748.00")


def test_model_reading_is_verified_by_python():
    reading = LLMReading(
        promises=[_p(), _p(description="Mobile Insurance", kind="not_included", amount=None, source_quote="Mobile Insurance : Not Included"),
                  _p(description="Home Delivery", kind="free", item="delivery", amount=None, source_quote="Home Delivery : Free")],
        charges=[_c(), _c(description="Mobile Insurance", amount=1499, source_quote="Mobile Insurance ₹1,499.00"),
                 _c(description="Home Delivery Charge", item="delivery", amount=250, source_quote="Home Delivery Charge ₹250.00")],
        offer_total=18999, bill_total=20748)
    facts, warnings = to_facts(reading, OFFER, BILL)
    assert not warnings
    result = answer(verify(facts), facts)
    assert result.headline == "Yes, overcharged ₹1,749.00"


def test_an_amount_not_in_the_document_is_flagged_and_a_wrong_total_dropped():
    reading = LLMReading(promises=[_p(amount=17999)], charges=[_c()], offer_total=17999, bill_total=20748)
    facts, warnings = to_facts(reading, OFFER, BILL)
    assert any("₹17,999.00" in w and "isn't in the text" in w for w in warnings)
    assert facts.offer_total is None  # a total the document doesn't show is never used


def test_percent_discount_is_computed_in_python_not_by_the_model():
    offer = ingest_text("offer", "Mixer ₹5,000 incl GST\n10% discount")
    reading = LLMReading(promises=[_p(description="Mixer", amount=5000, source_quote="Mixer ₹5,000 incl GST"),
                                   _p(description="10% discount", kind="discount_percent", item="other", amount=10,
                                      gst="not_mentioned", source_quote="10% discount")],
                         charges=[], offer_total=None, bill_total=None)
    facts, _ = to_facts(reading, offer, BILL)
    discount = next(c for c in facts.commitments if c.kind == "absolute_discount")
    assert discount.amount == Decimal("500.00")


def test_found_in_ignores_formatting_but_not_digits():
    assert found_in("Total ₹38,500.00", Decimal("38500"))
    assert found_in("R38.500.00", Decimal("38500.00"))
    assert not found_in("Price 4,999", Decimal("5999"))


def test_daily_limit_stops_chatgpt_reading_and_resets_next_day(monkeypatch, tmp_path):
    monkeypatch.setattr(llm, "USAGE_FILE", tmp_path / "usage.json")
    monkeypatch.setenv("PACTCHECK_LLM_DAILY_LIMIT", "2")
    assert llm.take_daily_slot("2026-11-22") and llm.take_daily_slot("2026-11-22")
    assert not llm.take_daily_slot("2026-11-22")  # limit reached: the app reads without ChatGPT
    assert llm.take_daily_slot("2026-11-23")


def test_daily_limit_zero_or_unwritable_counter_means_no_spend(monkeypatch, tmp_path):
    monkeypatch.setattr(llm, "USAGE_FILE", tmp_path / "usage.json")
    monkeypatch.setenv("PACTCHECK_LLM_DAILY_LIMIT", "0")
    assert not llm.take_daily_slot("2026-11-22")
    monkeypatch.setenv("PACTCHECK_LLM_DAILY_LIMIT", "5")
    monkeypatch.setattr(llm, "USAGE_FILE", tmp_path / "missing_dir" / "usage.json")
    assert not llm.take_daily_slot("2026-11-22")


def test_key_is_never_required_and_absent_key_means_unavailable(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(llm, "KEY_FILES", [tmp_path / "missing.txt"])
    assert llm.api_key() is None and not llm.available()
