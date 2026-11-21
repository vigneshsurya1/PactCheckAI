"""Photo cases read with Amazon Textract. Costs a few Textract pages, so it runs only on request:

    $env:PACTCHECK_AWS_TESTS = "1"; python -m pytest -q tests/test_aws_cases.py
"""

import os
from decimal import Decimal as D

import pytest

from pactcheck import cloud

pytestmark = pytest.mark.skipif(os.environ.get("PACTCHECK_AWS_TESTS") != "1" or not cloud.available(),
                                reason="AWS tests are opt-in (set PACTCHECK_AWS_TESTS=1 with AWS credentials)")

CASES = [("tests/data/furniture/quote.webp", "tests/data/furniture/invoice.webp", D("25750")),
         ("tests/data/estimate_handwritten.png", "tests/data/receipt_croma.png", D("9000"))] + [
    (f"tests/data/handwritten_cases/case0{n}_quote.png", f"tests/data/handwritten_cases/case0{n}_invoice.png", amount)
    for n, amount in zip(range(1, 6), (D("300"), D("750"), D("199"), D("849.60"), D("1299")))]


@pytest.mark.parametrize("quote,invoice,expected", CASES)
def test_textract_reading(quote, invoice, expected):
    from pactcheck.ingestion import ingest_file
    from pactcheck.reader import read_evidence
    from pactcheck.verification import totals_gap, verify

    offer = ingest_file("offer", quote, open(quote, "rb").read(), use_aws=True)
    bill = ingest_file("outcome", invoice, open(invoice, "rb").read(), use_aws=True)
    assert offer.reader == bill.reader == "aws"
    facts, _ = read_evidence(offer, bill)
    findings = verify(facts)
    assert sum(f.delta for f in findings if f.verdict == "potential_mismatch" and f.delta > 0) == expected
    assert totals_gap(facts, findings) is None
