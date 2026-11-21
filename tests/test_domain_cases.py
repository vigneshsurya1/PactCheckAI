"""Cross-domain itemised cases: SaaS, car dealer, kitchen interiors, hotel banquet, diagnostics."""

from decimal import Decimal as D

import pytest

from pactcheck.domain_cases import CASES, FOLDER, run
from pactcheck.ingestion import ingest_file
from pactcheck.reader import read_evidence
from pactcheck.verification import verify

RESULTS = {case: (ok, detail) for case, ok, detail in run()}


@pytest.mark.parametrize("case", sorted(CASES))
def test_expected_overcharge(case):
    ok, detail = RESULTS[case]
    assert ok, f"case {case}: {detail}"


@pytest.mark.parametrize("case", sorted(CASES))
def test_offer_against_itself_is_not_an_overcharge(case):
    """False-alarm guard: a bill identical to the quote must not report extras or differences."""
    data = (FOLDER / CASES[case][0]).read_bytes()
    offer, bill = ingest_file("offer", "q.pdf", data), ingest_file("outcome", "q.pdf", data)
    facts, _ = read_evidence(offer, bill)
    findings = verify(facts)
    assert not [f for f in findings if f.verdict == "potential_mismatch"]
    assert not [f for f in findings if f.feature_diffs or f.charge_only]


def test_downgrades_are_named():
    facts, _ = read_evidence(*(ingest_file(r, n, (FOLDER / n).read_bytes())
                               for r, n in (("offer", CASES["03"][0]), ("outcome", CASES["03"][1]))))
    diffs = {(d.feature, d.promised, d.billed) for f in verify(facts) for d in f.feature_diffs}
    assert ("Brand", "Blum", "Hettich") in diffs
    assert ("Standard", "IS:710", "IS:303") in diffs


def test_seat_count_and_extra_charges():
    facts, _ = read_evidence(*(ingest_file(r, n, (FOLDER / n).read_bytes())
                               for r, n in (("offer", CASES["01"][0]), ("outcome", CASES["01"][1]))))
    findings = verify(facts)
    seats = findings[0]
    assert [(d.feature, d.promised, d.billed) for d in seats.feature_diffs] == [("Quantity", "25", "30")]
    assert seats.delta == D("84960.00")  # (4,32,000 - 3,60,000) + 18% GST


@pytest.mark.parametrize("case", sorted(CASES))
def test_item_differences_explain_the_totals(case):
    """Safety net: item-level findings must add up to bill total minus quote total."""
    from pactcheck.domain_cases import run_case
    from pactcheck.verification import totals_gap

    _, _, facts, _, findings = run_case(case)
    assert facts.offer_total is not None and facts.bill_total is not None
    assert totals_gap(facts, findings) is None
