"""20 more synthetic estimate/invoice sets (Set 26-45) made by the user, scored against their answer key.

expected_result: confirmed_mismatch (money difference -> "overcharged ₹X"; same price -> "wrong item"),
requires_verification / match -> no accusation.

First run on 22 Nov 2026: 17/20 local and AWS. Misses were details not compared yet: power bank mAh,
dumbbell weight (kg) and rug material (cotton vs polyester). The photo reader also split "mAh" into "m Ah",
and "20,000 mAh" was taken as a ₹20,000 price. Now 20/20 local and AWS.
"""

import csv
import os
from decimal import Decimal
from pathlib import Path

import pytest

from pactcheck.features import differences
from pactcheck.ingestion import ingest_file
from pactcheck.ocr import unglue
from pactcheck.reader import find_amounts, read_evidence
from pactcheck.summary import answer
from pactcheck.verification import verify

DATA = Path(__file__).parent / "data" / "more_sets"
KEY = {row["set_id"]: row for row in csv.DictReader(open(DATA / "answer_key.csv", encoding="utf-8-sig"))}


def _check(set_id: str, use_aws: bool) -> None:
    row = KEY[set_id]
    offer = ingest_file("offer", "e.jpg", (DATA / row["estimate_file"]).read_bytes(), use_aws=use_aws)
    bill = ingest_file("outcome", "i.jpg", (DATA / row["invoice_file"]).read_bytes(), use_aws=use_aws)
    if use_aws and "aws" not in (offer.reader, bill.reader):
        pytest.skip(f"AWS reading unavailable: {offer.note or bill.note}")  # e.g. expired credentials
    facts, _ = read_evidence(offer, bill)
    result = answer(verify(facts), facts)
    diff = Decimal(row["monetary_difference"].replace("₹", "").replace(",", ""))
    if row["expected_result"] == "confirmed_mismatch" and diff > 0:
        assert result.kind == "yes" and f"₹{diff:,.2f}" in result.headline, (set_id, result.headline)
    elif row["expected_result"] == "confirmed_mismatch":
        assert result.kind == "diff", (set_id, row["expected_finding"], result.headline)
    else:
        assert result.kind == "no", (set_id, row["expected_finding"], result.headline)


@pytest.mark.parametrize("set_id", sorted(KEY))
def test_more_set_local(set_id):
    _check(set_id, False)


@pytest.mark.skipif(os.environ.get("PACTCHECK_AWS_TESTS") != "1", reason="set PACTCHECK_AWS_TESTS=1 to call Textract")
@pytest.mark.parametrize("set_id", sorted(KEY))
def test_more_set_aws(set_id):
    _check(set_id, True)


@pytest.mark.parametrize("promised,billed,expected", [
    ("VoltPebble 20,000 mAh Power Bank", "VoltPebble 10,000 mAh Power Bank", ("Battery capacity", "20,000 mAh", "10,000 mAh")),
    ("Dumbbell Pair (10 kg Each)", "Dumbbell Pair (5 kg Each)", ("Weight", "10 kg", "5 kg")),
    ("Rug Material: Cotton 5 x 7 ft", "Polyester Rug 5 x 7 ft", ("Material", "Cotton", "Polyester")),
    ("Inverter Battery 150 Ah", "Inverter Battery 100 Ah", ("Battery capacity", "150 Ah", "100 Ah")),
])
def test_new_details_compared(promised, billed, expected):
    assert expected in differences(promised, billed)


@pytest.mark.parametrize("same", ["Basmati Rice 5 kg", "Stainless Steel Kettle 1.8 L", "BrightVolt 150 Ah Battery"])
def test_same_details_no_difference(same):
    assert differences(same, same) == []


@pytest.mark.parametrize("text", ["Volt Pebble 20,000 mAh Power Bank", "Battery 150 Ah", "Rice 5 kg", "Cooler 1,500 W"])
def test_measurements_are_not_money(text):
    assert find_amounts(text, []) == []


def test_measurement_next_to_a_real_price_keeps_the_price():
    assert [a.value for a in find_amounts("Power Bank 20,000 mAh ₹2,499.00", [])] == [Decimal("2499.00")]


def test_ocr_rejoins_mah():
    assert unglue("Volt Pebble 20,000 mAh") == "Volt Pebble 20,000 mAh"


@pytest.mark.parametrize("raw", ["Volt Pebble 20,000 m Ah", "Volt Pebble 20,000m Ah"])
def test_ocr_rejoins_split_mah(raw):
    assert unglue(raw) == "Volt Pebble 20,000 mAh"


def test_mah_with_full_stop_thousands():
    assert differences("Power Bank 20.000 mAh", "Power Bank 10,000 mAh") == [("Battery capacity", "20,000 mAh", "10,000 mAh")]
