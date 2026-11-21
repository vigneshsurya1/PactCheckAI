"""Single-page evidence intake, human review, and verification."""

from dataclasses import replace
from datetime import date
import os
from pathlib import Path
from uuid import uuid4

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from pactcheck.case_ui import render_case_sections
from pactcheck.demo import DEMO_NAMES, Demo, load_demo
from pactcheck.extraction import MAX_LINES_PER_SIDE, ExtractionError, ReviewData, extract_evidence, manual_promise, prepare_manual_review
from pactcheck.ingestion import MAX_FILE_BYTES, MAX_TEXT_CHARS, IngestionError, ingest_text, ingest_upload
from pactcheck.results_ui import render_findings
from pactcheck.review_ui import render_review
from pactcheck.storage import LOCAL_DB, DemoStore, SavedDemoCase, StorageError, demo_snapshot, validated_edits
from pactcheck.verification import verify_commitments


INTERFACE_CSS = Path(__file__).with_name("interface.css")


def _setting(name: str) -> str | None:
    if value := os.environ.get(name):
        return value
    try:
        value = st.secrets.get(name)
    except StreamlitSecretNotFoundError:
        return None
    return value if isinstance(value, str) else None


def _clear_review() -> None:
    for key in ("review_data", "has_verified", "extraction_error", "review_initial_edits"):
        st.session_state.pop(key, None)


def _add_manual_promise() -> None:
    review = st.session_state.review_data
    st.session_state.review_data = replace(
        review, commitments=(*review.commitments, manual_promise(review.evidence[0])),
    )
    st.session_state.has_verified = False


def _new_check(scenario: Demo | None = None, *, baseline: ReviewData | None = None) -> None:
    _clear_review()
    state = st.session_state
    for key in tuple(state):
        if key.startswith(("review_", "draft_")):
            del state[key]
    state.case_id = baseline.evidence[0].case_id if baseline is not None else uuid4().hex
    state.demo = scenario
    state.cloud_consent = False
    state.offer_text = ""
    state.outcome_text = ""
    if scenario is not None:
        review = baseline or load_demo(state.case_id, scenario)
        state.offer_text = review.evidence[0].raw_text
        state.outcome_text = review.evidence[1].raw_text
        state.review_data = review


def _local_store() -> DemoStore | None:
    if (
        os.environ.get("PACTCHECK_LOCAL_STORAGE") == "1"
        and st.get_option("server.address") in {"127.0.0.1", "::1"}
    ):
        return DemoStore(LOCAL_DB)
    return None


def _reopen(case: SavedDemoCase) -> None:
    baseline = load_demo(case.case_id, case.scenario)
    try:
        edits = validated_edits(case, baseline)
    except StorageError as error:
        st.session_state.storage_error = str(error)
        return
    _new_check(case.scenario, baseline=baseline)
    st.session_state.review_initial_edits = edits
    st.session_state.has_verified = True
    st.session_state.storage_notice = "Saved demo reopened."


def _delete(store: DemoStore, case_id: str) -> None:
    try:
        deleted = store.delete(case_id)
    except StorageError as error:
        st.session_state.storage_error = str(error)
        return
    if deleted:
        st.session_state.pop("saved_case", None)
        if st.session_state.case_id == case_id:
            _new_check()
        st.session_state.storage_notice = "Saved demo deleted."


def _saved_cases(store: DemoStore) -> None:
    with st.expander("Saved local demos"):
        st.caption("This SQLite store keeps synthetic cases and typed edits on this computer.")
        try:
            cases = {case.case_id: case for case in store.list_cases()}
        except StorageError as error:
            st.error(str(error))
            return
        if not cases:
            st.write("No saved demos yet.")
            return
        chosen = st.selectbox(
            "Saved case", tuple(cases), key="saved_case",
            format_func=lambda case_id: f"{DEMO_NAMES[cases[case_id].scenario]} · {case_id[:8]}",
        )
        with st.container(horizontal=True):
            st.button("Reopen saved demo", key="reopen_demo", on_click=_reopen, args=(cases[chosen],))
            st.button("Delete saved demo", key="delete_demo", on_click=_delete, args=(store, chosen))


def _evidence_widgets(label: str, key: str):
    with st.container(border=True, key=f"pactcheck_{key}", width=450):
        st.subheader(label)
        placeholder = "Paste the offer, message, or promotion terms…" if key == "offer" else "Paste the invoice or receipt text…"
        text = st.text_area(
            f"{label} Pasted text", key=f"{key}_text", max_chars=MAX_TEXT_CHARS,
            on_change=_clear_review, label_visibility="collapsed", placeholder=placeholder, height=144,
        )
        upload = st.file_uploader(
            f"{label} PDF or image", type=["pdf", "png", "jpg", "jpeg"],
            key=f"{key}_file_{st.session_state.case_id}", max_upload_size=MAX_FILE_BYTES // (1024 * 1024),
            on_change=_clear_review, label_visibility="collapsed",
        )
    return text, upload


def _prepare_input(case_id, text, upload, *, side):
    try:
        if text.strip() or upload is None:
            return ingest_text(case_id, text)
        return ingest_upload(case_id, upload.name, upload.getvalue())
    except IngestionError as error:
        raise IngestionError(f"Check the {side} evidence. {error}") from None


def _prepare_review(offer_input, outcome_input, *, use_ai: bool) -> ReviewData:
    case_id = st.session_state.case_id
    offer = _prepare_input(case_id, *offer_input, side="offer")
    outcome = _prepare_input(case_id, *outcome_input, side="outcome")
    if use_ai:
        with st.spinner("Extracting evidence…"):
            return extract_evidence(
                offer, outcome, api_key=_setting("OPENAI_API_KEY"), model=_setting("OPENAI_MODEL"),
            )
    return prepare_manual_review(offer, outcome)


def render_app() -> None:
    st.set_page_config(page_title="PactCheck AI", page_icon="✓", layout="wide")
    st.html(INTERFACE_CSS)
    state = st.session_state
    if "case_id" not in state:
        _new_check()

    with st.container(key="pactcheck_hero"):
        st.html('<div class="pactcheck-mark" aria-hidden="true">✓</div>')
        st.title("PactCheck AI", anchor=False)
        st.write("See whether the bill matches what you were promised.")

    with st.container(
        key="pactcheck_navigation", horizontal=True, horizontal_alignment="distribute", vertical_alignment="center",
    ):
        progress = st.empty()
        st.button("New check", key="new_check", on_click=_new_check)
    with st.container(border=True, key="pactcheck_demos"):
        st.markdown("### Try a sample case")
        with st.container(horizontal=True):
            for scenario, label in DEMO_NAMES.items():
                st.button(label, key=f"demo_{scenario}", on_click=_new_check, args=(scenario,))
    store = _local_store()
    if store is not None:
        _saved_cases(store)
        if message := state.pop("storage_notice", None):
            st.success(message)
        if message := state.pop("storage_error", None):
            st.error(message)
    if state.demo is not None:
        st.info("Synthetic demo result — no live AI request.")
    st.header("Your evidence", anchor=False)
    st.caption("Paste text or upload a PDF, PNG or JPEG for each side. Pasted text takes precedence.")
    with st.container(key="pactcheck_evidence", horizontal=True, gap="medium"):
        offer_input = _evidence_widgets("What was promised?", "offer")
        outcome_input = _evidence_widgets("What happened?", "outcome")
    if state.demo is None:
        st.caption("Cloud extraction sends the selected text or images to OpenAI. Remove personal details you do not need to share.")
        consent = st.checkbox("Send the selected evidence to OpenAI for extraction", key="cloud_consent")
    else:
        consent = False

    with st.container(horizontal=True):
        run_ai = st.button(
            "Retry extraction" if state.get("extraction_error") else "Extract with OpenAI",
            key="extract", type="primary", disabled=not consent,
        )
        run_manual = st.button("Enter manually", key="manual")

    if run_ai or run_manual:
        try:
            review = _prepare_review(offer_input, outcome_input, use_ai=run_ai)
        except (IngestionError, ExtractionError) as error:
            state.extraction_error = str(error)
        else:
            _clear_review()
            state.review_data = review
    if message := state.get("extraction_error"):
        st.error(message)

    stage = "Evidence"
    if baseline := state.get("review_data"):
        stage = "Review"
        st.divider()
        reviewed = render_review(baseline, state.get("review_initial_edits"))
        if baseline.mode == "manual" and len(baseline.commitments) < MAX_LINES_PER_SIDE:
            st.button("Add another promise", key="add_promise", on_click=_add_manual_promise)
        if st.button("Verify with Python", key="verify", type="primary", disabled=reviewed is None):
            state.has_verified = True
        if reviewed is not None and state.get("has_verified"):
            stage = "Results"
            analysis_date = date.today()
            findings = verify_commitments(
                reviewed.commitments, reviewed.charges, reviewed.evidence,
                as_of=analysis_date, outcome_available=True,
            )
            render_findings(reviewed, findings)
            render_case_sections(
                reviewed, findings, DEMO_NAMES.get(state.demo, "Current check"), analysis_date,
            )
            if store is not None and reviewed.mode == "demo" and st.button("Save demo locally", key="save_demo"):
                try:
                    store.save(demo_snapshot(state.demo, baseline, reviewed))
                except StorageError as error:
                    st.error(str(error))
                else:
                    state.storage_notice = "Demo saved locally."
                    st.rerun()

    steps = " → ".join(f"<b>{step}</b>" if step == stage else step for step in ("Evidence", "Review", "Results"))
    progress.html(f'<div class="pactcheck-stage" aria-label="Current step: {stage}">{steps}</div>')
