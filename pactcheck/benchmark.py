"""Measure the local reader end to end on the ten labelled cases: text -> reader -> verifier.

Run: python -m pactcheck.benchmark
"""

from __future__ import annotations

import sys

from .fixtures import CASES
from .reader import read_case
from .schemas import case_verdict
from .verification import verify


def run(verbose: bool = False) -> list[tuple[str, bool, str]]:
    rows = []
    for case_id, case in CASES.items():
        facts, _warnings = read_case(case.offer_text, case.bill_text)
        findings = verify(facts)
        verdict = case_verdict(findings)
        deltas = [f.delta for f in findings if f.verdict == verdict and f.delta is not None]
        ok = verdict == case.expected_verdict and (
            case.expected_delta is None and not any(f.delta is not None for f in findings if f.verdict == "needs_review")
            or case.expected_delta in deltas)
        detail = f"got {verdict} {deltas} expected {case.expected_verdict} {case.expected_delta}"
        rows.append((case_id, ok, detail))
        if verbose and not ok:
            print(case_id, detail)
            for c in facts.commitments:
                print("   P", c.model_dump(exclude={"sources", "corrections", "description"}, exclude_none=True))
            for c in facts.charges:
                print("   C", c.model_dump(exclude={"sources", "corrections", "description"}, exclude_none=True))
            for f in findings:
                print("   F", f.verdict, f.question, f.explanation[:120])
    return rows


if __name__ == "__main__":
    results = run(verbose="-v" in sys.argv)
    for case_id, ok, detail in results:
        print(f"{case_id} {'PASS' if ok else 'FAIL'}  {detail}")
    print(f"{sum(ok for _, ok, _ in results)}/{len(results)} labelled cases correct end to end (local reader)")
