"""Five cross-domain cases (SaaS, car dealer, kitchen interiors, hotel banquet, diagnostics).

Run: python -m pactcheck.domain_cases [-v]
"""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

from .ingestion import ingest_file
from .reader import read_evidence
from .schemas import case_verdict
from .verification import verify

FOLDER = Path(__file__).resolve().parent.parent / "tests" / "data" / "domain_cases"

# case: (offer file, invoice file, expected total overcharge, expected feature downgrades)
CASES = {
    "01": ("Test Case 01 - SaaS Sales Proposal.pdf", "Test Case 01 - SaaS Tax Invoice.pdf", Decimal("147500"), 0),
    "02": ("Test Case 02 - Car Dealership On-Road Quote.pdf", "Test Case 02 - Car Dealership Final Proforma Invoice.pdf",
           Decimal("71500"), 0),
    "03": ("Test Case 03 - Modular Kitchen Interior Quote.pdf", "Test Case 03 - Modular Kitchen Final Tax Invoice.pdf",
           Decimal("14750"), 2),
    "04": ("Test Case 04 - Hotel Banquet Event Proposal.pdf", "Test Case 04 - Hotel Banquet Final Folio Invoice.pdf",
           Decimal("99120"), 0),
    "05": ("Test Case 05 - Diagnostic Health Package Offer.pdf", "Test Case 05 - Diagnostic Lab Final Receipt.pdf",
           Decimal("2250"), 0),
    # Expected = invoice total 1,83,855 - quote total 1,50,150; plus the room downgrade.
    "06": ("Test Case 06 - Domestic Holiday Package Quote.pdf", "Test Case 06 - Domestic Holiday Final Tax Invoice.pdf",
           Decimal("33705"), 2),
}


def run_case(case: str):
    offer_name, bill_name, _, _ = CASES[case]
    offer = ingest_file("offer", offer_name, (FOLDER / offer_name).read_bytes())
    bill = ingest_file("outcome", bill_name, (FOLDER / bill_name).read_bytes())
    facts, warnings = read_evidence(offer, bill)
    return offer, bill, facts, warnings, verify(facts)


def run(verbose: bool = False) -> list[tuple[str, bool, str]]:
    results = []
    for case in CASES:
        offer, bill, facts, warnings, findings = run_case(case)
        expected, downgrades = CASES[case][2], CASES[case][3]
        extra = sum((f.delta for f in findings if f.verdict == "potential_mismatch" and f.delta and f.delta > 0), Decimal(0))
        diffs = sum(len(f.feature_diffs) for f in findings)
        ok = extra == expected and diffs >= downgrades
        detail = (f"app: {case_verdict(findings)}, overcharged ₹{extra:,.2f}, {diffs} feature difference(s) | "
                  f"expected ₹{expected:,.2f}" + (f" + {downgrades} downgrade(s)" if downgrades else ""))
        results.append((case, ok, detail))
        if verbose:
            print(f"===== case {case}")
            if "-text" in sys.argv:
                print(offer.text, "\n~~~~~\n", bill.text)
            for c in facts.commitments:
                print("  P", c.kind, c.item, repr(c.description), c.amount, c.tax_mode)
            for c in facts.charges:
                print("  C", c.item, repr(c.description), c.amount, c.tax_mode)
            for f in findings:
                print("  F", f.verdict, f.delta, f.explanation[:110], [(d.promised, d.billed) for d in f.feature_diffs])
            print("  warnings:", warnings)
    return results


if __name__ == "__main__":
    rows = run(verbose="-v" in sys.argv)
    for case, ok, detail in rows:
        print(f"Case {case}: {'PASS' if ok else 'FAIL'}  {detail}")
    print(f"{sum(ok for _, ok, _ in rows)}/{len(rows)} cases correct")
