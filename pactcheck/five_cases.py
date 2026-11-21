"""Run the five synthetic retail cases (tests/data/five_cases) the same way the app does.

Run: python -m pactcheck.five_cases
"""

from __future__ import annotations

import re
import sys
from decimal import Decimal
from pathlib import Path

import pymupdf

from .ingestion import ingest_file
from .reader import read_evidence
from .schemas import case_verdict
from .verification import verify

FOLDER = Path(__file__).resolve().parent.parent / "tests" / "data" / "five_cases"
EXPECTED = {"01": Decimal("1000.00"), "02": Decimal("500.00"), "03": Decimal("149.00"),
            "04": Decimal("2124.00"), "05": Decimal("899.00")}


def pairs() -> dict[str, dict[str, Path]]:
    found: dict[str, dict[str, Path]] = {}
    for pdf in FOLDER.glob("*.pdf"):
        with pymupdf.open(pdf) as doc:
            text = doc[0].get_text()
        case = re.search(r"CASE\s*(\d+)", text).group(1)  # type: ignore[union-attr]
        found.setdefault(case, {})["offer" if "QUOTATION" in text else "bill"] = pdf
    return found


def run(verbose: bool = False) -> list[tuple[str, bool, str]]:
    results = []
    for case, files in sorted(pairs().items()):
        offer = ingest_file("offer", files["offer"].name, files["offer"].read_bytes())
        bill = ingest_file("outcome", files["bill"].name, files["bill"].read_bytes())
        facts, warnings = read_evidence(offer, bill)
        findings = verify(facts)
        overcharge = sum((f.delta for f in findings if f.verdict == "potential_mismatch" and f.delta and f.delta > 0),
                         Decimal(0))
        ok = case_verdict(findings) == "potential_mismatch" and overcharge == EXPECTED[case]
        detail = f"app: {case_verdict(findings)} ₹{overcharge:,.2f} | expected overcharge ₹{EXPECTED[case]:,.2f}"
        results.append((case, ok, detail))
        if verbose and not ok:
            print(f"--- case {case}")
            print(offer.text)
            print("~~~")
            print(bill.text)
            for c in facts.commitments:
                print("  P", c.kind, c.item, repr(c.description), c.amount, c.tax_mode, c.min_subtotal, c.effective_end)
            for c in facts.charges:
                print("  C", c.item, repr(c.description), c.amount, c.tax_mode, c.product_subtotal, c.order_date)
            for f in findings:
                print("  F", f.verdict, f.delta, f.explanation)
            print("  warnings:", warnings)
    return results


if __name__ == "__main__":
    rows = run(verbose="-v" in sys.argv)
    for case, ok, detail in rows:
        print(f"Case {case}: {'PASS' if ok else 'FAIL'}  {detail}")
    print(f"{sum(ok for _, ok, _ in rows)}/{len(rows)} cases correct")
