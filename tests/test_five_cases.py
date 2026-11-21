"""The five synthetic retail cases (quotation PDF vs tax invoice PDF) with expected overcharges."""

import pytest

from pactcheck.five_cases import EXPECTED, pairs, run
from pactcheck.ingestion import ingest_file
from pactcheck.reader import read_case
from pactcheck.verification import verify

RESULTS = {case: (ok, detail) for case, ok, detail in run()}


@pytest.mark.parametrize("case", sorted(EXPECTED))
def test_case(case):
    ok, detail = RESULTS[case]
    assert ok, f"case {case}: {detail}"


def test_discount_that_was_applied_matches():
    files = pairs()["02"]
    offer = ingest_file("offer", "q.pdf", files["offer"].read_bytes())
    bill = ingest_file("outcome", "i.pdf", files["bill"].read_bytes())
    applied = (bill.text.replace("Promotional discount applied INR 0.00", "Promotional discount applied INR 500.00")
               .replace("Grand total (including GST) INR 7,499.00", "Grand total (including GST) INR 6,999.00"))
    facts, warnings = read_case(offer.text, applied)
    assert [f.verdict for f in verify(facts)] == ["matched", "matched"]
    assert not warnings
