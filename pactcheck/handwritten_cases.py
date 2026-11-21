"""Handwritten-style quotation photos vs typed invoice photos (tests/data/handwritten_cases).

Run: python -m pactcheck.handwritten_cases [-v]
"""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

from .ingestion import ingest_file
from .reader import read_evidence
from .schemas import case_verdict
from .verification import verify

FOLDER = Path(__file__).resolve().parent.parent / "tests" / "data" / "handwritten_cases"
EXPECTED = {"01": Decimal("300.00"), "02": Decimal("750.00"), "03": Decimal("199.00"),
            "04": Decimal("849.60"), "05": Decimal("1299.00")}


def run_case(case: str):
    offer_path, bill_path = FOLDER / f"case{case}_quote.png", FOLDER / f"case{case}_invoice.png"
    offer = ingest_file("offer", offer_path.name, offer_path.read_bytes())
    bill = ingest_file("outcome", bill_path.name, bill_path.read_bytes())
    facts, warnings = read_evidence(offer, bill)
    return offer, bill, facts, warnings, verify(facts)


def run(verbose: bool = False) -> list[tuple[str, bool, str]]:
    results = []
    for case, expected in EXPECTED.items():
        offer, bill, facts, warnings, findings = run_case(case)
        extra = sum((f.delta for f in findings if f.verdict == "potential_mismatch" and f.delta and f.delta > 0), Decimal(0))
        ok = extra == expected
        results.append((case, ok, f"app: {case_verdict(findings)}, overcharged ₹{extra:,.2f} | expected ₹{expected:,.2f}"))
        if verbose:
            print(f"===== case {case}")
            if "-text" in sys.argv:
                print(offer.text, "\n~~~~~\n", bill.text)
            for c in facts.commitments:
                print("  P", c.kind, c.item, repr(c.description), c.amount, c.tax_mode, c.min_subtotal, c.effective_end)
            for c in facts.charges:
                print("  C", c.item, repr(c.description), c.amount, c.tax_mode, c.tax_rate, c.tax_amount, c.quantity)
            for f in findings:
                print("  F", f.verdict, f.delta, f.explanation[:100])
            print("  warnings:", warnings)
    return results


if __name__ == "__main__":
    rows = run(verbose="-v" in sys.argv)
    for case, ok, detail in rows:
        print(f"Case {case}: {'PASS' if ok else 'FAIL'}  {detail}")
    print(f"{sum(ok for _, ok, _ in rows)}/{len(rows)} cases correct")
