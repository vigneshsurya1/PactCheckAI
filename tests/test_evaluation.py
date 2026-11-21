from decimal import Decimal
import json

import httpx
from openai import OpenAI
import pytest

from pactcheck import evaluation
from pactcheck.demo import load_demo
from pactcheck.eval_cases import CASES
from pactcheck.evaluation import Answer, Attempt, NumericClaim, evaluate, score
from pactcheck.extraction import WireCharge, WireCommitment


def test_scoring_counts_distinct_verdict_numeric_evidence_and_failure_metrics():
    cases = {case.case_id: case for case in CASES}
    attempts = (
        (cases["T01"], Attempt(elapsed_seconds=1, answer=Answer(
            verdict="potential_mismatch", explanation="Synthetic answer", evidence_traceable=True,
            claims=(NumericClaim(delta=Decimal("118"), basis="gross"),),
        ))),
        (cases["T04"], Attempt(elapsed_seconds=2, answer=Answer(
            verdict="matched", explanation="Synthetic answer", evidence_traceable=False,
            claims=(NumericClaim(delta=Decimal("0"), basis="gross"),),
        ))),
        (cases["T06"], Attempt(elapsed_seconds=3, answer=Answer(
            verdict="potential_mismatch", explanation="Synthetic answer", evidence_traceable=False,
            claims=(NumericClaim(delta=Decimal("89.82"), basis="gross"),),
        ))),
        (cases["T09"], Attempt(elapsed_seconds=4, answer=Answer(
            verdict="potential_mismatch", explanation="Synthetic answer", evidence_traceable=False, claims=(),
        ))),
        (cases["T10"], Attempt(elapsed_seconds=5, error="timeout")),
    )
    assert score(attempts) == {
        "cases": 5, "correct_verdicts": 3, "failed_requests": 1, "false_mismatch_accusations": 1,
        "unsupported_numeric_conclusions": 2, "missing_supported_deltas": 1,
        "traceable_cases": 1, "average_latency_seconds": 3.0,
    }


@pytest.mark.parametrize(("case_id", "scenario"), [("T01", "mismatch"), ("T02", "matched"), ("T09", "shopping")])
def test_demos_use_the_frozen_raw_evidence(case_id, scenario):
    case = next(item for item in CASES if item.case_id == case_id)
    offer, outcome = load_demo(case_id, scenario).evidence
    assert (case.offer, case.outcome) == (offer.raw_text, outcome.raw_text)


def _reply(data=None, *, refusal=False):
    part = (
        {"type": "refusal", "refusal": "Mock refusal"}
        if refusal else {"type": "output_text", "text": json.dumps(data), "annotations": []}
    )
    return httpx.Response(200, json={
        "id": "mock-response", "object": "response", "created_at": 0, "status": "completed",
        "output": [{"type": "message", "id": "mock-message", "role": "assistant",
                    "status": "completed", "content": [part]}],
    })


def test_paired_mock_runs_all_ten_cases_with_equal_inputs_and_no_labels():
    received = []
    fixture = load_demo("T01", "mismatch")
    offer, outcome = fixture.evidence

    def record(wire_type, domain_record, excerpt):
        return {
            **domain_record.model_dump(mode="json", include=wire_type.model_fields.keys() - {"excerpt"}),
            "excerpt": excerpt,
        }

    def handler(request):
        payload = json.loads(request.content)
        received.append(payload)
        role_content = payload["input"][0]["content"]
        first_case = json.loads(role_content[0]["text"])["text"] == offer.raw_text
        if payload["text"]["format"]["name"] == "direct_verdict":
            if not first_case:
                return _reply(refusal=True)
            return _reply({
                "verdict": "potential_mismatch", "delta": "100.00", "basis": "base",
                "explanation": "Mock baseline gives the wrong comparison basis.",
                "offer_excerpt": "Sir 499 mattum", "outcome_excerpt": "Monthly plan ₹599 before GST.",
            })
        if not first_case:
            return _reply({"commitments": [], "charges": [], "offer_issue": None, "outcome_issue": None})
        return _reply({
            "commitments": [record(WireCommitment, item, offer.raw_text) for item in fixture.commitments],
            "charges": [record(WireCharge, item, outcome.raw_text) for item in fixture.charges],
            "offer_issue": None, "outcome_issue": None,
        })

    with OpenAI(api_key="synthetic-test", http_client=httpx.Client(transport=httpx.MockTransport(handler))) as client:
        report = evaluate(client, "same-mocked-model")

    assert len(received) == 20
    assert [row["case_id"] for row in report["results"]] == [case.case_id for case in CASES]
    for case, baseline, pactcheck in zip(CASES, received[::2], received[1::2], strict=True):
        assert baseline["model"] == pactcheck["model"] == "same-mocked-model"
        assert baseline["input"] == pactcheck["input"]
        assert baseline["instructions"] != pactcheck["instructions"]
        assert baseline["max_output_tokens"] == pactcheck["max_output_tokens"]
        assert baseline["store"] is pactcheck["store"] is False
        assert [json.loads(part["text"]) for part in baseline["input"][0]["content"]] == [
            {"evidence_role": "offer", "text": case.offer},
            {"evidence_role": "outcome", "text": case.outcome},
        ]
    row = report["results"][0]
    assert row["pactcheck"]["answer"]["claims"] == [{"delta": "118.00", "basis": "gross"}]
    assert len(row["pactcheck"]["answer"]["findings"]) == 2
    assert row["pactcheck"]["answer"]["evidence_traceable"]
    assert report["results"][1]["plain_llm"]["error"] == "refusal"
    assert report["results"][1]["pactcheck"]["error"] == "insufficient_evidence"
    assert report["metrics"]["plain_llm"]["unsupported_numeric_conclusions"] == 1
    assert report["metrics"]["pactcheck"]["unsupported_numeric_conclusions"] == 0
    assert report["metrics"]["pactcheck"]["failed_requests"] == 9
    assert len(report["protocol_sha256"]) == 64


def test_cli_status_cannot_call_provider_or_create_report(tmp_path, monkeypatch, capsys):
    directory = tmp_path / "runs"
    monkeypatch.setattr(evaluation, "RUN_DIRECTORY", directory)
    monkeypatch.setattr("sys.argv", ["evaluation"])
    monkeypatch.setattr(evaluation.openai, "OpenAI", lambda **kwargs: pytest.fail("Unexpected live client"))
    assert evaluation.main() == 0
    assert "not yet measured" in capsys.readouterr().out
    assert not directory.exists()


def test_distinct_reports_do_not_overwrite_earlier_runs(tmp_path):
    first = evaluation.save_report({"kind": "test_fixture", "example": "first"}, tmp_path)
    second = evaluation.save_report({"kind": "test_fixture", "example": "second"}, tmp_path)
    assert first != second
    assert json.loads(first.read_text(encoding="utf-8"))["example"] == "first"
    assert json.loads(second.read_text(encoding="utf-8"))["example"] == "second"
    assert not list(tmp_path.glob("*.tmp"))
