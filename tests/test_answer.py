"""The headline answer: restaurant regression and the 'always a money answer when totals exist' rule."""

import os
from decimal import Decimal
from pathlib import Path

import pytest

from pactcheck import domain_cases, handwritten_cases
from pactcheck.ingestion import ingest_file
from pactcheck.reader import read_evidence
from pactcheck.summary import answer
from pactcheck.verification import verify

DATA = Path(__file__).parent / "data" / "restaurant"


def _restaurant(use_aws: bool):
    offer = ingest_file("offer", "order_note.webp", (DATA / "order_note.webp").read_bytes(), use_aws=use_aws)
    bill = ingest_file("outcome", "hotel_bill.pdf", (DATA / "hotel_bill.pdf").read_bytes(), use_aws=use_aws)
    facts, _ = read_evidence(offer, bill)
    return facts, verify(facts)


def _check_restaurant(facts, findings):
    assert facts.offer_total == Decimal("410")
    assert facts.bill_total == Decimal("430.50")
    assert len(facts.commitments) == 3
    result = answer(findings, facts)
    assert result.kind == "gst", result
    assert "₹20.50" in result.headline
    assert "5%" in result.sub


def test_restaurant_note_vs_bill_local():
    """Handwritten 'Burger - 250 ... Total: 410' vs a bill adding 5% GST (430.50): GST is the whole gap."""
    _check_restaurant(*_restaurant(use_aws=False))


@pytest.mark.skipif(os.environ.get("PACTCHECK_AWS_TESTS") != "1", reason="set PACTCHECK_AWS_TESTS=1 to call Textract")
def test_restaurant_note_vs_bill_aws():
    _check_restaurant(*_restaurant(use_aws=True))


def _all_cases():
    for case in sorted(domain_cases.CASES):
        yield f"domain-{case}", domain_cases.run_case
    for case in sorted(handwritten_cases.EXPECTED):
        yield f"handwritten-{case}", handwritten_cases.run_case


@pytest.mark.parametrize("name,runner", list(_all_cases()))
def test_never_cant_tell_when_both_totals_exist(name, runner):
    _, _, facts, _, findings = runner(name.split("-", 1)[1])
    result = answer(findings, facts)
    if facts.offer_total is not None and facts.bill_total is not None:
        assert result.kind != "unknown", (name, result)


def test_unknown_items_with_totals_still_give_money_answer():
    """Even when every item needs review, a higher bill total is reported as money, not 'Can't tell'."""
    from pactcheck.schemas import CaseFacts

    facts, findings = _restaurant(use_aws=False)
    for f in findings:
        f.question = "evidence"  # not a GST question
    result = answer(findings, facts)
    assert result.kind == "yes" and "₹20.50" in result.headline


def test_no_totals_and_no_evidence_is_cant_tell():
    from pactcheck.schemas import CaseFacts

    assert answer([], CaseFacts()).kind == "unknown"


@pytest.mark.parametrize("case", sorted(domain_cases.CASES))
def test_domain_headline_shows_expected_overcharge(case):
    from pactcheck.verification import rupees

    _, _, facts, _, findings = domain_cases.run_case(case)
    result = answer(findings, facts)
    assert result.kind == "yes" and rupees(domain_cases.CASES[case][2]) in result.headline, result


def test_difference_is_not_blamed_on_gst_when_the_bill_shows_no_gst():
    """A 'free' service billed as its own line must read 'overcharged', not 'the difference is GST' (22 Nov)."""
    from pactcheck.schemas import CaseFacts, Commitment, ObservedCharge

    facts = CaseFacts(
        commitments=[Commitment(promise_id="p1", kind="fixed_price", item="product", description="Sofa cleaning",
                                amount=Decimal("2400"), tax_mode="unknown")],
        charges=[ObservedCharge(item_id="c1", item="product", description="Sofa cleaning", amount=Decimal("2400"),
                                tax_mode="unknown"),
                 ObservedCharge(item_id="c2", item="other", description="Stain treatment", amount=Decimal("500"),
                                tax_mode="unknown")],
        offer_total=Decimal("2400"), bill_total=Decimal("2900"))
    result = answer(verify(facts), facts)
    assert result.kind == "yes" and "₹500.00" in result.headline
