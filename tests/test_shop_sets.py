"""Five handwritten shop estimates vs printed invoices, made by the user (26 Nov 2026 sample set).

First run: the overcharge amount was right in 5/5, but only 3/5 were fully right:
- sets 2 and 5 billed a cheaper edition (EchoSound Max -> Mini, FitPulse Smartwatch -> Lite) and the app
  called the product a match;
- set 4: "Laptop Bag: Free" was paired with the laptop itself, the OCR'd laptop row was split in two,
  and with AWS "Setup Charge" was filed as a product so the "Setup Fee: Not Included" promise missed it;
- set 1 with AWS: "Home Delivery" / ":" / "Free" (colon on its own line) and "Insurance : : Not Included"
  weren't read as promises.
"""

import os
from decimal import Decimal
from pathlib import Path

import pytest

from pactcheck.features import differences
from pactcheck.ingestion import ingest_file
from pactcheck.reader import join_label_values, read_case, read_evidence, table_rows
from pactcheck.summary import answer
from pactcheck.verification import verify

DATA = Path(__file__).parent / "data" / "shop_sets"
CASES = {
    "01_Orbit_Mobiles": ("₹1,749.00", ["1499.00", "250.00"], []),
    "02_GreenLeaf_Electronics": ("₹199.00", ["199.00"], [("Max", "Mini")]),
    "03_Bright_Home_Appliances": ("₹600.00", ["600.00"], []),
    "04_Nova_Tech_World": ("₹799.00", ["799.00"], []),
    "05_Urban_Gadgets": ("₹149.00", ["149.00"], [("standard", "Lite")]),
}


def _run(case, use_aws):
    offer = ingest_file("offer", "estimate.jpg", (DATA / f"{case}_estimate.jpg").read_bytes(), use_aws=use_aws)
    bill = ingest_file("outcome", "invoice.jpg", (DATA / f"{case}_invoice.jpg").read_bytes(), use_aws=use_aws)
    facts, _ = read_evidence(offer, bill)
    return facts, verify(facts)


def _check(case, facts, findings):
    amount, items, swaps = CASES[case]
    assert answer(findings, facts).headline == f"Yes, overcharged {amount}"
    assert sorted(str(f.delta) for f in findings if f.verdict == "potential_mismatch") == sorted(items)
    assert [(d.promised, d.billed) for f in findings for d in f.feature_diffs] == swaps
    assert not [f for f in findings if f.verdict == "needs_review"]


@pytest.mark.parametrize("case", sorted(CASES))
def test_shop_set_local(case):
    _check(case, *_run(case, False))


@pytest.mark.skipif(os.environ.get("PACTCHECK_AWS_TESTS") != "1", reason="set PACTCHECK_AWS_TESTS=1 to call Textract")
@pytest.mark.parametrize("case", sorted(CASES))
def test_shop_set_aws(case):
    _check(case, *_run(case, True))


@pytest.mark.parametrize("promised,billed,expected", [
    ("EchoSound Max Bluetooth Speaker", "EchoSound Mini Bluetooth Speaker", [("Model edition", "Max", "Mini")]),
    ("FitPulse Smartwatch", "FitPulse Smartwatch Lite", [("Model edition", "standard", "Lite")]),
    ("Phone 15 Pro", "Phone 15", []),              # bills often shorten names: not flagged
    ("Philips Air Fryer", "Philips Air Fryer XL", []),  # "Air Fryer" is a product, not the Air edition
])
def test_model_edition(promised, billed, expected):
    assert differences(promised, billed) == expected


def test_free_gift_never_pairs_with_the_main_product():
    facts, _ = read_case("Item: SwiftBook 14 Laptop\nOffer Price : ₹42,500\nLaptop Bag : Free\nNo extra charges",
                         "SwiftBook 14 Laptop ₹42,500.00\nTotal ₹42,500.00 (incl. GST)")
    by_name = {f.promise_id: f.verdict for f in verify(facts)}
    assert sorted(by_name.values()) == ["matched", "not_yet_verifiable"]


def test_colon_on_its_own_line_and_double_colon():
    text = "Home Delivery\n:\nFree\nMobile Insurance : : Not Included"
    assert join_label_values(text).splitlines() == ["Home Delivery: Free", "Mobile Insurance : Not Included"]


def test_amount_on_the_line_below_is_the_same_row():
    rows = table_rows("Description Qty Rate Amount\nSwift Book 14 Laptop #42,500.00\n42,500.00\n8GB/512GBSSD\n"
                      "Setup Charge 799.00 799.00\nSubtotal 43,299.00")
    assert [(r["name"], r["amount"]) for r in rows] == [("Swift Book 14 Laptop # 8GB/512GBSSD", Decimal("42500.00")),
                                                        ("Setup Charge", Decimal("799.00"))]
