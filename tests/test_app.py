from dataclasses import replace
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image
from streamlit.testing.v1 import AppTest

from pactcheck import extraction, ui
from pactcheck.demo import broadband_demo
from pactcheck.schemas import SourceRef
from pactcheck.storage import DemoStore


APP_PATH = Path(__file__).resolve().parents[1] / "app.py"
OFFER = "Monthly plan ₹499 before GST"
OUTCOME = "1–30 Nov 2026: monthly plan charge ₹499 before GST"


def open_app():
    return AppTest.from_file(str(APP_PATH), default_timeout=15).run()


@pytest.fixture(autouse=True)
def block_live_api(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(ui, "_setting", lambda name: None)

    def unexpected_cloud_call(**kwargs):
        raise AssertionError("App integration tests must never construct a live API client")

    monkeypatch.setattr(extraction.openai, "OpenAI", unexpected_cloud_call)


def test_app_starts_without_an_api_key():
    app = open_app()

    assert not app.exception
    assert app.title[0].value == "PactCheck AI"
    assert app.button(key="extract").disabled
    assert app.button(key="manual")


@pytest.mark.parametrize(("scenario", "label", "delta", "quote"), [
    ("mismatch", "Potential mismatch", "₹118.00", "Monthly plan ₹599 before GST."),
    ("matched", "Matched", "₹0.00", "Period 1–30 Nov 2026: plan ₹499, GST ₹89.82"),
])
def test_broadband_demo_runs_offline(scenario, label, delta, quote):
    app = open_app()
    app.button(key=f"demo_{scenario}").click().run()
    assert not app.exception
    assert "Synthetic demo result — no live AI request." in app.info[0].value
    assert "Installation" in app.text_area(key="offer_text").value
    assert "Nov 2026" in app.text_area(key="outcome_text").value
    assert app.button(key="extract").disabled

    app.button(key="verify").click().run()
    assert not app.exception
    alerts = [item.value for item in (*app.success, *app.warning)]
    assert any(label in message for message in alerts)
    assert any(f"{delta} difference" in item.value for item in app.markdown)
    assert any("<mark " in item.proto.body and quote in item.proto.body for item in app.get("html"))
    if scenario == "mismatch":
        assert any("Base difference ₹100.00" in item.value for item in app.caption)
        assert any("Tax difference ₹18.00" in item.value for item in app.caption)


def test_correction_recalculates_and_invalid_input_hides_stale_result():
    app = open_app()
    app.button(key="demo_mismatch").click().run()
    app.button(key="verify").click().run()
    baseline = app.session_state["review_data"]
    promise = baseline.commitments[0]
    prefix = f"review_{promise.promise_id}_"

    app.text_input(key=prefix + "amount").set_value("599").run()
    assert not app.exception
    assert len(app.success) == 2
    assert not app.warning
    assert any("499 → 599 (user_corrected)" in item.value for item in app.text)
    assert any("Sir 499 mattum" in item.proto.body for item in app.get("html"))
    assert str(app.session_state["review_data"].commitments[0].amount) == "499"

    app.text_input(key=prefix + "activation_date").set_value("bad-date").run()
    assert not app.exception
    assert app.button(key="verify").disabled
    assert not app.success
    assert any("YYYY-MM-DD" in item.value for item in app.error)

    app.text_input(key=prefix + "activation_date").set_value("").run()
    assert not app.exception
    assert any("Needs review" in item.value and "activation date" in item.value for item in app.warning)
    # Only the independent installation waiver still has a supported comparison.
    assert sum("difference" in item.value for item in app.markdown if "₹" in item.value) == 1


def test_missing_key_has_retry_and_manual_verification():
    app = open_app()
    app.text_area(key="offer_text").set_value(OFFER)
    app.text_area(key="outcome_text").set_value(OUTCOME)
    app.checkbox(key="cloud_consent").check().run()
    app.button(key="extract").click().run()
    assert not app.exception
    assert "OpenAI is unconfigured" in app.error[0].value
    assert app.text_area(key="offer_text").value == OFFER
    assert app.text_area(key="outcome_text").value == OUTCOME

    app.button(key="manual").click().run()
    assert not app.error
    review = app.session_state["review_data"]
    assert review.mode == "manual"
    assert review.commitments[0].amount is None
    promise = f"review_{review.commitments[0].promise_id}_"
    charge = f"review_{review.charges[0].item_id}_"
    app.selectbox(key=promise + "kind").select("fixed_price")
    for prefix in (promise, charge):
        app.text_input(key=prefix + "target").set_value("plan")
        app.text_input(key=prefix + "currency").set_value("INR")
        app.text_input(key=prefix + "amount").set_value("499")
        app.selectbox(key=prefix + "unit").select("monthly")
        app.selectbox(key=prefix + "tax_mode").select("exclusive")
    app.text_input(key=charge + "period_start").set_value("2026-11-01")
    app.text_input(key=charge + "period_end").set_value("2026-11-30")
    app.button(key="verify").click().run()
    assert not app.exception
    assert "Matched" in app.success[0].value
    assert any("₹0.00 difference** (before tax)" in item.value for item in app.markdown)
    assert any("499 (user_corrected)" in item.value for item in app.text)


def test_timeout_after_preparing_review_preserves_edits(monkeypatch):
    def timeout(*args, **kwargs):
        raise extraction.ExtractionError("timeout", "OpenAI timed out. Retry or use manual entry.", retryable=True)

    monkeypatch.setattr(ui, "extract_evidence", timeout)
    app = open_app()
    app.text_area(key="offer_text").set_value(OFFER)
    app.text_area(key="outcome_text").set_value(OUTCOME)
    app.button(key="manual").click().run()
    review = app.session_state["review_data"]
    amount = f"review_{review.commitments[0].promise_id}_amount"
    app.text_input(key=amount).set_value("499")
    app.checkbox(key="cloud_consent").check().run()
    app.button(key="extract").click().run()
    assert not app.exception
    assert "OpenAI timed out" in app.error[0].value
    assert app.text_input(key=amount).value == "499"
    app.run()
    assert app.button(key="extract").label == "Retry extraction"


def test_manual_review_can_compare_two_conflicting_offers():
    app = open_app()
    app.text_area(key="offer_text").set_value("November plan ₹499 before GST. Correction: ₹599 before GST.")
    app.text_area(key="outcome_text").set_value("1–30 Nov 2026: monthly plan ₹599 before GST.")
    app.button(key="manual").click().run()
    first = app.session_state["review_data"].commitments[0]
    app.text_input(key=f"review_{first.promise_id}_amount").set_value("499")
    app.button(key="add_promise").click().run()
    review = app.session_state["review_data"]
    assert len(review.commitments) == 2
    assert app.text_input(key=f"review_{first.promise_id}_amount").value == "499"
    for promise, amount in zip(review.commitments, ("499", "599"), strict=True):
        prefix = f"review_{promise.promise_id}_"
        app.selectbox(key=prefix + "kind").select("fixed_price")
        app.text_input(key=prefix + "target").set_value("plan")
        app.text_input(key=prefix + "amount").set_value(amount)
    app.button(key="verify").click().run()
    assert not app.exception
    assert len([item for item in app.warning if "Confirm the accepted offer" in item.value]) == 2
    assert all("difference" not in item.value for item in app.markdown if "₹" in item.value)


@pytest.mark.parametrize("kind", ["image", "pdf"])
def test_upload_error_recovers_using_pasted_text_and_manual_review(kind):
    app = open_app()
    app.text_area(key="outcome_text").set_value(OUTCOME)
    if kind == "image":
        buffer = BytesIO()
        Image.new("RGB", (32, 32), "white").save(buffer, format="PNG")
        app.file_uploader[0].set_value(("offer.png", buffer.getvalue(), "image/png"))
        expected_error = "OpenAI is unconfigured"
    else:
        app.file_uploader[0].set_value(("offer.pdf", b"%PDF-broken", "application/pdf"))
        expected_error = "Check the offer evidence. This PDF could not be read."
    app.checkbox(key="cloud_consent").check().run()
    app.button(key="extract").click().run()
    assert not app.exception
    assert expected_error in app.error[0].value
    assert app.text_area(key="outcome_text").value == OUTCOME

    app.text_area(key="offer_text").set_value(OFFER)
    app.button(key="manual").click().run()
    assert not app.exception
    assert not app.error
    review = app.session_state["review_data"]
    assert review.mode == "manual"
    assert tuple(item.raw_text for item in review.evidence) == (OFFER, OUTCOME)


def test_unverified_quote_cannot_support_a_numeric_finding(monkeypatch):
    def extraction_with_unsupported_quote(offer, outcome, **settings):
        fixture = broadband_demo(offer.evidence.case_id, "mismatch")
        promise = fixture.commitments[0].model_copy(update={
            "source_refs": (SourceRef(evidence_id=offer.evidence.evidence_id, excerpt="invented excerpt"),),
        })
        charge = fixture.charges[0].model_copy(update={
            "source_refs": (SourceRef(evidence_id=outcome.evidence.evidence_id, excerpt=OUTCOME),),
        })
        return replace(
            fixture, evidence=(offer.evidence, outcome.evidence), commitments=(promise,),
            charges=(charge,), mode="ai",
        )

    monkeypatch.setattr(ui, "extract_evidence", extraction_with_unsupported_quote)
    app = open_app()
    app.text_area(key="offer_text").set_value(OFFER)
    app.text_area(key="outcome_text").set_value(OUTCOME)
    app.checkbox(key="cloud_consent").check().run()
    app.button(key="extract").click().run()
    app.button(key="verify").click().run()
    assert not app.exception
    assert any("Needs review" in item.value for item in app.warning)
    assert any("Unverified excerpt" in item.value for item in app.caption)
    assert not any("difference" in item.value for item in app.markdown if "₹" in item.value)


def test_evidence_edit_invalidates_review_and_new_check_clears_the_demo():
    app = open_app()
    app.button(key="demo_mismatch").click().run()
    app.button(key="verify").click().run()
    app.text_area(key="outcome_text").set_value(OUTCOME).run()
    assert not app.exception
    assert not any("difference" in item.value for item in app.markdown)
    assert all(item.value != "Verification results" for item in app.subheader)
    assert "review_data" not in app.session_state

    old_case = app.session_state["case_id"]
    app.button(key="new_check").click().run()
    assert not app.exception
    assert app.session_state["case_id"] != old_case
    assert not app.text_area(key="offer_text").value
    assert not app.text_area(key="outcome_text").value
    assert not app.info


def test_shopping_demo_timeline_and_edited_tamil_copy_text():
    app = open_app()
    app.button(key="demo_shopping").click().run()
    app.button(key="verify").click().run()
    assert not app.exception
    assert any("₹49.00 difference" in item.value for item in app.markdown)
    assert any("2026-11-20 · Order placed" in item.value for item in app.text)
    assert any("Unknown · Invoice or receipt issued" in item.value for item in app.text)
    assert "Delivery fee" in app.code[0].value
    assert "₹49.00" in app.code[0].value
    app.radio[0].set_value("ta").run()
    assert "விநியோகக் கட்டணம்" in app.code[0].value
    editor = next(item for item in app.text_area if item.label == "Edit support message")
    editor.set_value("வணக்கம், இந்தக் கட்டணத்தைச் சரிபார்க்க முடியுமா?").run()
    assert app.code[0].value == "வணக்கம், இந்தக் கட்டணத்தைச் சரிபார்க்க முடியுமா?"


def test_demo_sqlite_reopens_corrected_case_in_new_session_then_deletes(monkeypatch, tmp_path):
    store = DemoStore(tmp_path / "demo.sqlite3")
    monkeypatch.setattr(ui, "_local_store", lambda: store)
    first = open_app()
    first.button(key="demo_shopping").click().run()
    case_id = first.session_state["case_id"]
    charge = first.session_state["review_data"].charges[0]
    amount = f"review_{charge.item_id}_amount"
    first.text_input(key=amount).set_value("0")
    first.button(key="verify").click().run()
    first.button(key="save_demo").click().run()
    assert not first.exception
    assert store.list_cases()[0].case_id == case_id

    second = open_app()
    second.button(key="reopen_demo").click().run()
    assert not second.exception
    assert second.session_state["case_id"] == case_id
    assert second.text_input(key=amount).value == "0"
    assert any("49 → 0 (user_corrected)" in item.value for item in second.text)
    assert any("Matched" in item.value for item in second.success)
    assert "Delivery fee ₹49" in second.text_area(key="outcome_text").value

    second.button(key="delete_demo").click().run()
    assert not second.exception
    assert store.list_cases() == ()
    assert second.session_state["case_id"] != case_id
    assert not second.text_area(key="outcome_text").value
