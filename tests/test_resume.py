"""A finished check survives leaving the page (shop link opened in the same tab) and coming back."""

from decimal import Decimal

from pactcheck import fixtures, resume
from pactcheck.summary import answer
from pactcheck.verification import verify


def _state():
    case = fixtures.load(next(iter(fixtures.DEMOS.values())))
    return {"original": case.facts, "current": case.facts, "findings": verify(case.facts), "origin": "example",
            "offer_used": case.offer_text, "bill_used": case.bill_text, "warnings": ["w"], "confidence": {}}


def test_round_trip_restores_the_same_answer():
    state = _state()
    case_id = resume.save(state)
    data = resume.load(case_id)
    try:
        assert data["current"] == state["current"] and data["findings"] == state["findings"]
        assert answer(data["findings"], data["current"]).headline == answer(state["findings"], state["current"]).headline
        assert data["warnings"] == ["w"]
    finally:
        resume.delete(case_id)
    assert resume.load(case_id) is None


def test_same_id_is_reused_for_the_same_check():
    case_id = resume.save(_state())
    try:
        assert resume.save(_state(), case_id) == case_id
    finally:
        resume.delete(case_id)


def test_bad_or_unknown_ids_are_ignored():
    assert resume.load("../../etc/passwd") is None
    assert resume.load("doesNotExist123") is None
    resume.delete("../x")  # no error, nothing outside the folder is touched


def test_decimals_survive():
    state = _state()
    state["current"].charges[0].amount = Decimal("36016.95")
    case_id = resume.save(state)
    try:
        assert resume.load(case_id)["current"].charges[0].amount == Decimal("36016.95")
    finally:
        resume.delete(case_id)
