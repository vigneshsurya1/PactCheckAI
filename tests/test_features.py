from decimal import Decimal as D

import pytest

from pactcheck.drafts import build_draft
from pactcheck.features import differences, extract
from pactcheck.reader import read_case
from pactcheck.verification import verify


@pytest.mark.parametrize("text,key,value", [
    ("TP-Link Dual Band Wi-Fi Router", "band", "dual band"),
    ("double band router", "band", "dual band"),
    ("Single-Band WiFi Router", "band", "single band"),
    ("55-INCH 4K SMART TV (LED)", "size", "55 inch"),
    ("43\" Full HD LED TV", "resolution", "Full HD"),
    ("Phone 8GB RAM 256 GB", "memory", "256 GB + 8 GB"),
    ("Fibre plan 100 Mbps", "speed", "100 Mbps"),
    ("2.1 CH soundbar 300W", "channels", "2.1 CH"),
    ("Fridge 253 L 3 star", "capacity", "253 L"),
    ("AC 5 star", "stars", "5 star"),
    ("2 years extended warranty", "warranty", "2 year"),
])
def test_extract(text, key, value):
    assert extract(text)[key] == value


def test_only_features_on_both_sides_are_compared():
    assert differences("Dual band router", "Router") == []
    assert differences("55-inch 4K Smart TV", "55-INCH 4K SMART TV (LED)") == []
    assert differences("Dual band router", "Single band router") == [("Wi-Fi band", "dual band", "single band")]


def test_router_same_price_but_single_band():
    facts, _ = read_case("TP-Link Dual Band Wi-Fi Router: Rs 2,499 only",
                         "Item Qty Amount\nTP-Link Single Band WiFi Router 1 2,499.00\nTotal 2,499.00")
    [finding] = verify(facts)
    assert finding.verdict == "matched" and finding.delta == D("0.00")
    assert [(d.promised, d.billed) for d in finding.feature_diffs] == [("dual band", "single band")]
    assert "offered dual band, billed single band" in build_draft(facts, [finding], "en")


def test_plain_text_bill_with_named_product_and_no_gst_mentioned():
    facts, _ = read_case("Double band router Rs 2499\nFree installation",
                         "Single band router Rs 2,999\nInstallation charges Rs 200")
    findings = {f.promise_id: f for f in verify(facts)}
    router = findings["p1"]
    assert router.delta == D("500.00") and router.delta_basis == "as_printed"
    assert router.feature_diffs[0].billed == "single band"
    assert findings["p2"].delta == D("200.00")
