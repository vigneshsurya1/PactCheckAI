"""PactCheck interface: a three-step guided flow written for everyday users.

Step 1 Add your documents → Step 2 Check the details → Step 3 Your result.
Everything runs on this computer: local OCR, local rules, no AI service.
"""

from __future__ import annotations

import html
import os
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import quote

import pandas as pd
import streamlit as st

from . import cloud, compare, fixtures, llm, resume, summary
from .drafts import build_draft
from .ingestion import Evidence, EvidenceError, excerpt_status, ingest_file, ingest_text
from .insights import forecast, ledger_rows, timeline
from .reader import read_evidence
from .schemas import CaseFacts, Commitment, Correction, ObservedCharge, case_verdict
from .verification import rupees, totals_gap, verify

# Set on the shared demo server: no AWS reading there, and the privacy note says files go to that server.
HOSTED = os.environ.get("PACTCHECK_HOSTED") == "1"
# ChatGPT reading: offered locally whenever a key is set; on the public demo only if the server opts in.
LLM_OFFERED = llm.available() and (not HOSTED or os.environ.get("PACTCHECK_LLM") == "1")
SESSION_LLM_LIMIT = 15

# ------------------------------------------------------------------ plain-language labels

ITEM_UI = {"Monthly plan": "plan", "Installation": "installation", "Delivery": "delivery",
           "Discount": "discount", "Product": "product", "Other": "other"}
KIND_UI = {"Price": "price", "Free": "waived_fee", "Discount": "absolute_discount",
           "Cashback": "cashback", "Other": "other"}
PROMISE_TAX_UI = {"Not mentioned": "unknown", "Extra": "exclusive", "Included": "inclusive"}
BILL_TAX_UI = {"Not shown": "unknown", "Extra": "exclusive", "Included": "inclusive"}
UNIT_FOR_ITEM = {"plan": "monthly", "installation": "once", "delivery": "order", "discount": "order", "product": "once"}

NEXT_STEP = {
    "activation_date": "Add the service start date.",
    "tax_basis": "Check if the offer price includes GST.",
    "tax_rate": "Check the GST % on the offer and bill.",
    "conflict": "Two promises differ. Keep the one you accepted.",
    "combined_period": "Ask the seller for a monthly breakdown.",
    "partial_period": "Ask the seller how this part-month was charged.",
    "billing_period": "Add the billing dates.",
    "order_date": "Add the order date.",
    "observed_amount": "Add the billed amount.",
    "promised_amount": "Add the promised amount.",
    "subtotal": "Add the order subtotal.",
    "line_match": "Keep one bill line per item.",
    "currency": "Only ₹ amounts are supported.",
    "unsupported": "Compare this one yourself.",
}

VERDICT_BADGE = {
    "matched": ("Correct", "ok"),
    "potential_mismatch": ("Overcharged", "warn"),
    "needs_review": ("Need info", "info"),
    "not_yet_verifiable": ("Not billed yet", "grey"),
}


# A receipt with a tick: "your bill, checked". Stroke icon in the style of modern UI icon sets.
LOGO_SVG = (
    "<svg viewBox='0 0 24 24' fill='none' stroke='#ffffff' stroke-width='1.8' stroke-linecap='round' "
    "stroke-linejoin='round' aria-hidden='true'>"
    "<path d='M6 2.75h12a1 1 0 0 1 1 1V21l-2.5-1.6L14 21l-2-1.6L10 21l-2.5-1.6L5 21V3.75a1 1 0 0 1 1-1z'/>"
    "<path d='M8.5 11.2l2.3 2.3 4.7-4.7'/>"
    "<path d='M9 16.2h6' opacity='.7'/>"
    "</svg>"
)


def _css() -> None:
    css = (Path(__file__).parent / "style.css").read_text(encoding="utf-8")
    if st.session_state.get("dark"):
        css += "\n" + (Path(__file__).parent / "dark.css").read_text(encoding="utf-8")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def _theme_toggle() -> None:
    """🌙 / ☀️ switch at the top right. Remembered in the address (?theme=dark) so a reload keeps it."""
    _, right = st.columns([6, 1])
    with right:
        st.toggle("🌙", key="dark", help="Dark mode", on_change=_remember_theme)


def _remember_theme() -> None:
    if st.session_state.get("dark"):
        st.query_params["theme"] = "dark"
    elif "theme" in st.query_params:
        del st.query_params["theme"]


def _esc(text: str) -> str:
    return html.escape(text or "")


# ------------------------------------------------------------------ state helpers

def _go(step: int) -> None:
    st.session_state.step = step


def _new_check() -> None:
    keep = {"uploader_version": st.session_state.get("uploader_version", 0) + 1, "step": 1,
            "dark": bool(st.session_state.get("dark"))}  # a new check keeps the chosen theme
    resume.delete(st.query_params.get("case"))
    st.query_params.clear()
    if keep["dark"]:
        st.query_params["theme"] = "dark"
    st.session_state.clear()
    st.session_state.update(keep)


def _set_case(facts: CaseFacts, origin: str, offer: str, bill: str, warnings: list[str],
              confidence: dict[str, float] | None = None) -> None:
    st.session_state.original = facts.model_copy(deep=True)
    st.session_state.current = facts.model_copy(deep=True)
    st.session_state.origin = origin
    st.session_state.offer_used = offer
    st.session_state.bill_used = bill
    st.session_state.warnings = warnings
    st.session_state.confidence = confidence or {}
    st.session_state.pop("findings", None)
    _load_widgets(facts)
    _go(2)


def _load_example(name: str) -> None:
    case = fixtures.load(fixtures.DEMOS[name])
    _set_case(case.facts, "example", case.offer_text, case.bill_text, [])
    st.session_state.example = name


def _manual() -> None:
    facts = CaseFacts(commitments=[Commitment(promise_id="p1", kind="fixed_price")],
                      charges=[ObservedCharge(item_id="c1")])
    _set_case(facts, "manual", "", "", [])


# ------------------------------------------------------------------ widgets <-> records

def _money_text(value) -> str:
    return "" if value is None else format(value.normalize(), "f")


def _int_text(value) -> str:
    return "" if value is None else str(value)


def _load_widgets(facts: CaseFacts) -> None:
    s = st.session_state
    s.p_ids = [c.promise_id for c in facts.commitments]
    s.c_ids = [c.item_id for c in facts.charges]
    for c in facts.commitments:
        k = c.promise_id
        s[f"{k}:name"] = c.description if c.item in ("product", "other") else ""
        s[f"{k}:item"] = next(lbl for lbl, v in ITEM_UI.items() if v == c.item)
        s[f"{k}:kind"] = next(lbl for lbl, v in KIND_UI.items()
                              if v == ("price" if c.kind in ("fixed_price", "promotional_price") else c.kind)
                              ) if c.kind != "service_benefit" else "Something else"
        s[f"{k}:amount"] = _money_text(c.amount)
        s[f"{k}:tax"] = next(lbl for lbl, v in PROMISE_TAX_UI.items() if v == c.tax_mode)
        s[f"{k}:rate"] = _money_text(c.tax_rate)
        s[f"{k}:duration"] = _int_text(c.duration_months)
        s[f"{k}:offset"] = _int_text(c.start_offset_months)
        s[f"{k}:activation"] = c.activation_date
        s[f"{k}:start"] = c.effective_start
        s[f"{k}:end"] = c.effective_end
        s[f"{k}:min"] = _money_text(c.min_subtotal)
    for c in facts.charges:
        k = c.item_id
        s[f"{k}:name"] = c.description
        s[f"{k}:item"] = next(lbl for lbl, v in ITEM_UI.items() if v == c.item)
        s[f"{k}:amount"] = _money_text(c.amount)
        s[f"{k}:tax"] = next(lbl for lbl, v in BILL_TAX_UI.items() if v == c.tax_mode)
        s[f"{k}:rate"] = _money_text(c.tax_rate)
        s[f"{k}:taxamt"] = _money_text(c.tax_amount)
        s[f"{k}:pstart"] = c.period_start
        s[f"{k}:pend"] = c.period_end
        s[f"{k}:order"] = c.order_date
        s[f"{k}:subtotal"] = _money_text(c.product_subtotal)
        s[f"{k}:combined"] = c.combined_periods


def _num(key: str, label: str, errors: list[str], *, integer: bool = False):
    raw = str(st.session_state.get(key, "") or "").strip().replace(",", "").replace("₹", "").replace("%", "")
    if not raw:
        return None
    try:
        value = int(raw) if integer else Decimal(raw)
    except (InvalidOperation, ValueError):
        errors.append(f"“{st.session_state.get(key)}” in **{label}** is not a number. Use digits like 499, or leave it empty.")
        return None
    if value < 0:
        errors.append(f"**{label}** can't be negative.")
        return None
    return value


def _show(value) -> str | None:
    if value is None or value is False:
        return None
    return format(value.normalize(), "f") if isinstance(value, Decimal) else str(value)


LABELS = {"item": "What it's about", "kind": "Promise type", "amount": "Amount", "tax_mode": "GST",
          "tax_rate": "GST %", "duration_months": "Lasts for (months)", "start_offset_months": "Starts after (months)",
          "activation_date": "Activation date", "effective_start": "Valid from", "effective_end": "Valid until",
          "min_subtotal": "Minimum order", "tax_amount": "GST amount", "period_start": "Billing from",
          "period_end": "Billing to", "order_date": "Order date", "product_subtotal": "Product subtotal",
          "combined_periods": "Covers more than one month"}


def _corrections(original, values: dict) -> list[Correction]:
    if original is None:
        return []
    out = []
    for name, new in values.items():
        old = getattr(original, name)
        if name == "kind":
            same = (old in ("fixed_price", "promotional_price") and new in ("fixed_price", "promotional_price")) or old == new
            if same:
                continue
        if _show(old) != _show(new):
            out.append(Correction(field=LABELS.get(name, name), original=_show(old), corrected=_show(new)))
    return out


def _read_widgets() -> tuple[CaseFacts, list[str]]:
    s = st.session_state
    errors: list[str] = []
    original: CaseFacts = s.original
    orig_p = {c.promise_id: c for c in original.commitments}
    orig_c = {c.item_id: c for c in original.charges}
    current: CaseFacts = s.current
    cur_p = {c.promise_id: c for c in current.commitments}
    cur_c = {c.item_id: c for c in current.charges}

    commitments = []
    for n, k in enumerate(s.p_ids, start=1):
        label = f"Promise {n}"
        item = ITEM_UI[s[f"{k}:item"]]
        kind = KIND_UI[s[f"{k}:kind"]]
        duration = _num(f"{k}:duration", f"{label} · Lasts for", errors, integer=True)
        offset = _num(f"{k}:offset", f"{label} · Starts after", errors, integer=True)
        if kind == "price":
            kind = "promotional_price" if duration or (orig_p.get(k) and orig_p[k].kind == "promotional_price") else "fixed_price"
        values = dict(
            item=item, kind=kind,
            amount=None if kind == "waived_fee" else _num(f"{k}:amount", f"{label} · Amount", errors),
            tax_mode=PROMISE_TAX_UI[s[f"{k}:tax"]], tax_rate=_num(f"{k}:rate", f"{label} · GST %", errors),
            duration_months=duration, start_offset_months=offset,
            activation_date=s.get(f"{k}:activation"), effective_start=s.get(f"{k}:start"),
            effective_end=s.get(f"{k}:end"), min_subtotal=_num(f"{k}:min", f"{label} · Minimum order", errors),
        )
        base = cur_p.get(k) or Commitment(promise_id=k)
        data = base.model_dump()
        data.update(values)
        data["unit"] = UNIT_FOR_ITEM.get(item, base.unit)
        data["relative_to_activation"] = bool(duration or offset)
        typed_name = (s.get(f"{k}:name") or "").strip()
        if item in ("product", "other"):
            data["description"] = typed_name
        elif not data["description"]:
            data["description"] = s[f"{k}:item"]
        data["corrections"] = [c.model_dump() for c in _corrections(orig_p.get(k), values)]
        commitments.append(Commitment(**data))

    charges = []
    for n, k in enumerate(s.c_ids, start=1):
        label = f"Bill line {n}"
        values = dict(
            item=ITEM_UI[s[f"{k}:item"]], amount=_num(f"{k}:amount", f"{label} · Amount", errors),
            tax_mode=BILL_TAX_UI[s[f"{k}:tax"]], tax_rate=_num(f"{k}:rate", f"{label} · GST %", errors),
            tax_amount=_num(f"{k}:taxamt", f"{label} · GST amount", errors),
            period_start=s.get(f"{k}:pstart"), period_end=s.get(f"{k}:pend"), order_date=s.get(f"{k}:order"),
            product_subtotal=_num(f"{k}:subtotal", f"{label} · Product subtotal", errors),
            combined_periods=bool(s.get(f"{k}:combined")),
        )
        base = cur_c.get(k) or ObservedCharge(item_id=k)
        data = base.model_dump()
        data.update(values)
        data["description"] = (s.get(f"{k}:name") or "").strip() or s[f"{k}:item"]
        data["corrections"] = [c.model_dump() for c in _corrections(orig_c.get(k), values)]
        charges.append(ObservedCharge(**data))
    return current.model_copy(update={"commitments": commitments, "charges": charges}), errors


def _add(kind: str) -> None:
    s = st.session_state
    s.counter = s.get("counter", 0) + 1
    current, _ = _read_widgets()
    if kind == "promise":
        current.commitments.append(Commitment(promise_id=f"p_new{s.counter}", kind="fixed_price"))
    else:
        current.charges.append(ObservedCharge(item_id=f"c_new{s.counter}"))
    s.current = current
    _load_widgets(current)


def _remove(record_id: str) -> None:
    s = st.session_state
    current, _ = _read_widgets()
    current.commitments = [c for c in current.commitments if c.promise_id != record_id]
    current.charges = [c for c in current.charges if c.item_id != record_id]
    s.current = current
    _load_widgets(current)


def _check() -> None:
    facts, errors = _read_widgets()
    st.session_state.current = facts
    if errors:
        st.session_state.form_errors = errors
        return
    st.session_state.form_errors = []
    st.session_state.findings = verify(facts)
    _go(3)
    # Keep the result if the page is left (a shop link can open in this same tab); Back restores it.
    st.query_params["case"] = resume.save(st.session_state, st.query_params.get("case"))


def _restore_from_address() -> None:
    """Coming back to ?case=… (e.g. Back from Amazon) shows that result again."""
    s = st.session_state
    case_id = st.query_params.get("case")
    if "current" in s or not case_id:
        return
    data = resume.load(case_id)
    if data is None:
        del st.query_params["case"]
        return
    for key, value in data.items():
        if value is not None:
            s[key] = value
    _load_widgets(s.current)
    s.step = 3


def _back_to_review() -> None:
    _load_widgets(st.session_state.current)
    _go(2)


# ------------------------------------------------------------------ layout pieces

def _header() -> None:
    st.markdown(
        f"<div class='pc-brand'><div class='pc-logo'>{LOGO_SVG}</div><div class='pc-title'>Pact<span>Check</span></div></div>"
        "<div class='pc-tagline'>Did you pay what you were promised?</div>",
        unsafe_allow_html=True)
    step = st.session_state.step
    names = ["Add", "Review", "Result"]
    pills = []
    for n, name in enumerate(names, start=1):
        cls = "active" if n == step else "done" if n < step else ""
        mark = "✓" if n < step else str(n)
        pills.append(f"<div class='pc-step {cls}'><span class='num'>{mark}</span>{name}</div>")
    st.markdown(f"<div class='pc-steps'>{''.join(pills)}</div>", unsafe_allow_html=True)


def _side(title: str, hint: str, role: str, placeholder: str):
    st.markdown(f"<div class='pc-card-title'>{title}</div><div class='pc-hint'>{hint}</div>", unsafe_allow_html=True)
    upload_tab, type_tab = st.tabs(["📷  Upload", "⌨️  Type"])
    with upload_tab:
        file = st.file_uploader(f"{role} file", type=["png", "jpg", "jpeg", "webp", "pdf"], label_visibility="collapsed",
                                key=f"{role}_file_{st.session_state.get('uploader_version', 0)}")
    with type_tab:
        st.text_area(f"{role} text", key=f"{role}_text", height=140, label_visibility="collapsed", placeholder=placeholder)
    return file


def _step_documents() -> None:
    with st.container(border=True):
        left, right = st.columns(2, gap="large")
        with left:
            offer_file = _side("📩 The promise", "Offer screenshot, photo or text",
                               "offer", "Sir 499 + GST for 3 months. Installation free.")
        with right:
            bill_file = _side("🧾 The bill", "Bill photo, PDF or text",
                              "bill", "Plan ₹599 + GST 18% ₹107.82. Total ₹706.82")
        if not HOSTED and cloud.available():
            st.session_state.setdefault("use_aws", True)  # on by default; users can switch it off
            st.toggle("Read photos with AWS Textract (more accurate for handwriting and photos)", key="use_aws")
        if LLM_OFFERED:
            # Off by default locally; on by default on the public demo (when the server allows it).
            # ChatGPT reads, Python still does every calculation.
            st.session_state.setdefault("use_llm", HOSTED)
            st.toggle("Read with ChatGPT (OpenAI)" + ("" if HOSTED else ", experimental"), key="use_llm",
                      help="ChatGPT reads both documents; every amount it reports is checked against the document "
                           "text, and all maths is still done by PactCheck's tested Python rules.")
        read = st.button("Check  →", type="primary", width="stretch")
        if LLM_OFFERED and st.session_state.get("use_llm"):
            st.markdown("<div class='pc-privacy'>🤖 Both documents (text and photos) are sent to OpenAI to read."
                        "</div>", unsafe_allow_html=True)
        if HOSTED:
            # A shared demo server: say plainly where files go, and that this is not the private local app.
            st.markdown("<div class='pc-privacy'>🌐 Public demo. Files are read on the PactCheck demo server and "
                        "results are kept there for up to a day. Please use sample documents, not personal ones."
                        "</div>", unsafe_allow_html=True)
        elif st.session_state.get("use_aws"):
            st.markdown("<div class='pc-privacy'>☁️ Photos and scans are sent to Amazon Textract (US) to read. "
                        "Text PDFs and typed text stay on your computer.</div>", unsafe_allow_html=True)
        else:
            st.markdown("<div class='pc-privacy'>🔒 Stays on your computer</div>", unsafe_allow_html=True)
    if read:
        _read_documents(offer_file, bill_file)

    _photo_gallery()
    st.markdown("<div class='pc-hint' style='margin-top:1rem'>Or a quick text example</div>", unsafe_allow_html=True)
    examples = [("📶 Broadband overcharge", "Broadband mismatch"),
                ("📶 Broadband correct", "Broadband valid bill"),
                ("🛒 Delivery fee", "Shopping delivery fee")]
    cols = st.columns(3)
    for col, (label, name) in zip(cols, examples):
        col.button(label, on_click=_load_example, args=(name,), width="stretch")
    st.button("✍️  Enter manually", on_click=_manual, type="tertiary")


def _collect(role: str, label: str, file) -> Evidence:
    text = st.session_state.get("offer_text" if role == "offer" else "bill_text", "")
    if text.strip():
        return ingest_text(role, text)
    if file is not None:
        return ingest_file(role, file.name, file.getvalue(), use_aws=bool(st.session_state.get("use_aws")))
    raise EvidenceError(f"Add {label}.")


def _read_documents(offer_file, bill_file) -> None:
    with st.spinner("Reading…"):
        try:
            offer = _collect("offer", "the promise", offer_file)
            bill = _collect("outcome", "the bill", bill_file)
        except EvidenceError as exc:
            st.error(str(exc))
            return
    _use_evidence(offer, bill, "read")
    st.rerun()


# Real-looking photo pairs bundled with the app (synthetic shops), so anyone can try it in one tap.
PHOTO_EXAMPLES = [
    ("orbit", "📱 Mobile shop", "Phone estimate vs tax invoice"),
    ("greenleaf", "🔊 Speaker offer", "Speaker estimate vs tax invoice"),
    ("novatech", "💻 Laptop offer", "Laptop estimate vs tax invoice"),
]
EXAMPLES_DIR = Path(__file__).parent / "examples"


def _photo_gallery() -> None:
    st.markdown("<div class='pc-card-title' style='margin-top:1.2rem'>✨ Try a real case</div>"
                "<div class='pc-hint'>Sample photos of a handwritten estimate and the bill. One tap to check.</div>",
                unsafe_allow_html=True)
    for col, (key, title, hint) in zip(st.columns(3), PHOTO_EXAMPLES):
        with col, st.container(border=True):
            # One compact strip (not two Streamlit columns, which stack into huge photos on phones).
            st.markdown(
                "<div class='pc-thumbs'>"
                f"<figure><img src='{_thumb(key, 'estimate')}' alt='Estimate photo'><figcaption>Estimate</figcaption></figure>"
                f"<figure><img src='{_thumb(key, 'invoice')}' alt='Bill photo'><figcaption>Bill</figcaption></figure></div>"
                f"<div class='pc-card-title'>{title}</div><div class='pc-hint'>{hint}</div>", unsafe_allow_html=True)
            if st.button("Check this  →", key=f"photo_{key}", type="primary", width="stretch"):
                _check_photo_example(key)


@st.cache_data(show_spinner=False)
def _thumb(key: str, side: str) -> str:
    """A small JPEG thumbnail as a data URI (a few KB), made once per server."""
    import base64
    from io import BytesIO

    from PIL import Image

    with Image.open(EXAMPLES_DIR / f"{key}_{side}.jpg") as image:
        image = image.convert("RGB")
        image.thumbnail((240, 300))
        out = BytesIO()
        image.save(out, "JPEG", quality=70)
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()


def _check_photo_example(key: str) -> None:
    """Read the bundled photos exactly like uploads, then go straight to the result (Edit shows what was read)."""
    use_aws = bool(st.session_state.get("use_aws"))
    with st.spinner("Reading the photos…"):
        offer = ingest_file("offer", f"{key}_estimate.jpg", (EXAMPLES_DIR / f"{key}_estimate.jpg").read_bytes(), use_aws=use_aws)
        bill = ingest_file("outcome", f"{key}_invoice.jpg", (EXAMPLES_DIR / f"{key}_invoice.jpg").read_bytes(), use_aws=use_aws)
        _use_evidence(offer, bill, "example")
        _check()
    st.rerun()


def _use_evidence(offer: Evidence, bill: Evidence, origin: str) -> None:
    facts = None
    warnings: list[str] = []
    if LLM_OFFERED and st.session_state.get("use_llm"):
        session_used = st.session_state.get("llm_reads", 0)
        if HOSTED and session_used >= SESSION_LLM_LIMIT:
            warnings = [f"ChatGPT reading is limited to {SESSION_LLM_LIMIT} checks per visitor on the public demo. "
                        "Read without it instead."]
        elif not llm.take_daily_slot():
            warnings = ["Today's ChatGPT reading limit for the demo is used up. Read without it instead."]
        else:
            st.session_state["llm_reads"] = session_used + 1
    if LLM_OFFERED and st.session_state.get("use_llm") and not warnings:
        try:
            facts, warnings = llm.read_case_with_llm(offer, bill)
        except llm.LLMError as exc:
            facts, warnings = None, [f"ChatGPT reading unavailable ({exc}) Read without it instead."]
        except Exception:  # never let an outside service break the check
            facts, warnings = None, ["ChatGPT reading failed. Read without it instead."]
    if facts is None:
        facts, more = read_evidence(offer, bill)
        warnings = warnings + more
    warnings = [e.note for e in (offer, bill) if e.note][:1] + warnings  # e.g. AWS unavailable, read locally
    for record in [*facts.commitments, *facts.charges]:
        evidence = offer if isinstance(record, Commitment) else bill
        for ref in record.sources:
            ref.status = excerpt_status(ref.excerpt, evidence.text, image_derived=evidence.image_derived)  # type: ignore[assignment]
    if not facts.commitments:
        facts.commitments.append(Commitment(promise_id="p1", kind="fixed_price"))
    if not facts.charges:
        facts.charges.append(ObservedCharge(item_id="c1"))
    confidence = {"offer": offer.confidence, "bill": bill.confidence}
    _set_case(facts, origin, offer.text, bill.text, warnings, confidence)


def _quote(record) -> None:
    for ref in record.sources:
        note = {"verified": "From your document",
                "image_derived": "From your photo. Please compare.",
                "unverified": "Not found in your document",
                "user_entered": "Typed by you"}[ref.status]
        st.markdown(f"<div class='pc-quote'>“{_esc(ref.excerpt)}”<small>{note}</small></div>", unsafe_allow_html=True)


def _promise_card(n: int, k: str, original: Commitment | None) -> None:
    s = st.session_state
    with st.container(border=True):
        head, rm = st.columns([5, 1])
        head.markdown(f"<div class='pc-card-title'>Promise {n}</div>", unsafe_allow_html=True)
        rm.button("✕", key=f"{k}:rm", on_click=_remove, args=(k,), type="tertiary", help="Remove")
        if original:
            _quote(original)
        a, b = st.columns(2)
        a.selectbox("Item", list(ITEM_UI), key=f"{k}:item")
        b.selectbox("Promise", list(KIND_UI), key=f"{k}:kind")
        if ITEM_UI[s[f"{k}:item"]] in ("product", "other"):
            st.text_input("Name", key=f"{k}:name", placeholder="Soundbar", help="Used to find it on the bill")
        free = KIND_UI[s[f"{k}:kind"]] == "waived_fee"
        a, b, c = st.columns([1.1, 1.2, 0.8])
        if free:
            a.text_input("Amount ₹", value="Free", disabled=True, key=f"{k}:free_display")
        else:
            a.text_input("Amount ₹", key=f"{k}:amount", placeholder="499")
        b.selectbox("GST", list(PROMISE_TAX_UI), key=f"{k}:tax")
        c.text_input("GST %", key=f"{k}:rate", placeholder="18")
        with st.expander("📅 Dates"):
            a, b, c = st.columns(3)
            a.text_input("Lasts (months)", key=f"{k}:duration", placeholder="3", help="From activation")
            b.date_input("Activated on", key=f"{k}:activation", format="DD/MM/YYYY")
            c.text_input("Starts after (months)", key=f"{k}:offset", placeholder="3")
            a, b, c = st.columns(3)
            a.date_input("Valid from", key=f"{k}:start", format="DD/MM/YYYY")
            b.date_input("Valid until", key=f"{k}:end", format="DD/MM/YYYY")
            c.text_input("Min. order ₹", key=f"{k}:min", placeholder="999")


def _charge_card(n: int, k: str, original: ObservedCharge | None) -> None:
    with st.container(border=True):
        head, rm = st.columns([5, 1])
        head.markdown(f"<div class='pc-card-title'>Bill line {n}</div>", unsafe_allow_html=True)
        rm.button("✕", key=f"{k}:rm", on_click=_remove, args=(k,), type="tertiary", help="Remove")
        if original:
            _quote(original)
        st.text_input("Name", key=f"{k}:name", placeholder="Soundbar")
        a, b = st.columns(2)
        a.selectbox("Item", list(ITEM_UI), key=f"{k}:item")
        b.text_input("Amount ₹", key=f"{k}:amount", placeholder="599", help="Leave empty if not shown")
        a, b, c = st.columns([1.2, 0.8, 1.1])
        a.selectbox("GST", list(BILL_TAX_UI), key=f"{k}:tax")
        b.text_input("GST %", key=f"{k}:rate", placeholder="18")
        c.text_input("GST ₹", key=f"{k}:taxamt", placeholder="107.82")
        with st.expander("📅 Dates"):
            a, b, c = st.columns(3)
            a.date_input("Billed from", key=f"{k}:pstart", format="DD/MM/YYYY")
            b.date_input("Billed to", key=f"{k}:pend", format="DD/MM/YYYY")
            c.date_input("Order date", key=f"{k}:order", format="DD/MM/YYYY")
            a, b = st.columns([1, 2])
            a.text_input("Subtotal ₹", key=f"{k}:subtotal")
            b.checkbox("Covers several months", key=f"{k}:combined")


def _step_review() -> None:
    s = st.session_state
    original: CaseFacts = s.original
    st.markdown("### Review")
    st.markdown("<div class='pc-hint'>Fix mistakes. Leave unknowns empty.</div>", unsafe_allow_html=True)
    if s.origin == "example":
        st.info("📘 Sample data. Try changing a number.")
    for side, score in s.get("confidence", {}).items():
        if score < 0.85:
            st.warning(f"{'Offer' if side == 'offer' else 'Bill'} photo was hard to read. Check the numbers.")
    for warning in s.get("warnings", []):
        st.warning(warning)
    if s.offer_used or s.bill_used:
        with st.expander("👀 Text we read"):
            a, b = st.columns(2)
            a.caption("Promise")
            a.text(s.offer_used or "")
            b.caption("Bill")
            b.text(s.bill_used or "")

    orig_p = {c.promise_id: c for c in original.commitments}
    orig_c = {c.item_id: c for c in original.charges}
    st.markdown("#### 📩 Promised")
    for n, k in enumerate(s.p_ids, start=1):
        _promise_card(n, k, orig_p.get(k))
    st.button("＋ Add promise", on_click=_add, args=("promise",), type="tertiary")
    st.markdown("#### 🧾 Charged")
    for n, k in enumerate(s.c_ids, start=1):
        _charge_card(n, k, orig_c.get(k))
    st.button("＋ Add bill line", on_click=_add, args=("charge",), type="tertiary")

    for error in s.get("form_errors", []):
        st.error(error)
    back, go = st.columns([1, 2])
    back.button("←  Back", on_click=_go, args=(1,), width="stretch")
    go.button("See result  →", type="primary", on_click=_check, width="stretch")


def _item_name(promise: Commitment) -> str:
    if (promise.item in ("product", "other") or promise.detail) and promise.description:
        return promise.description
    return next(lbl for lbl, v in ITEM_UI.items() if v == promise.item).split(" /")[0]


def _answer(findings, promises: dict[str, Commitment], facts: CaseFacts | None = None) -> str:
    """The big Yes / No / Can't tell box. Returns 'yes', 'diff', 'no' or 'unknown'.

    When both documents show a grand total, the headline is bill total minus quote total (the money
    actually at stake); the items below explain it, and any part they can't explain is shown openly.
    """
    result = summary.answer(findings, facts)
    extra = "".join(f"<div class='sub' style='margin-top:.4rem'>{_esc(n)}</div>" for n in result.notes)
    st.markdown(f"<div class='pc-hero {result.style}'><div class='question'>Were you overcharged?</div>"
                f"<div class='headline'>{result.icon} {_esc(result.headline)}</div><div class='sub'>{_esc(result.sub)}</div>"
                f"{extra}</div>", unsafe_allow_html=True)
    return result.kind


def _name(f, promises: dict[str, Commitment]) -> str:
    return f.label if f.charge_only else _item_name(promises[f.promise_id])


def _is_free_gift(promise: Commitment) -> bool:
    """A free extra item ("Bluetooth Headset", "Carry Pouch"), not a waived fee or a 'not included' line."""
    return (promise.kind == "waived_fee" and promise.item == "product"
            and "(not included)" not in promise.description)


def _summary_rows(findings, promises: dict[str, Commitment]) -> None:
    rows = []
    for f in findings:
        name = _esc(_name(f, promises))
        if f.charge_only:
            line, cls = f"+{rupees(f.delta)} not in offer", "warn"
        elif f.verdict == "potential_mismatch" and f.delta is not None and f.delta > 0:
            line, cls = f"+{rupees(f.delta)}", "warn"
        elif f.verdict == "potential_mismatch":
            line, cls = f"{rupees(abs(f.delta or 0))} less", "ok"
        elif f.verdict == "matched":
            line, cls = "Correct", "ok"
        elif f.verdict == "needs_review":
            line, cls = "Need info", "info"
        elif promises.get(f.promise_id) is not None and _is_free_gift(promises[f.promise_id]):
            line, cls = "Free gift, not on bill", "info"  # promised extra the invoice doesn't list: confirm with seller
        else:
            line, cls = "Not billed yet", "grey"
        badges = f"<span class='pc-badge {cls}'>{line}</span>"
        if f.feature_diffs:
            d = f.feature_diffs[0]
            badges = (f"<span class='pc-badge warn'>{_esc(d.feature)}: {_esc(d.billed)}</span>"
                      + ("" if line == "Correct" else badges))
        rows.append(f"<div class='pc-row'><span>{name}</span><span>{badges}</span></div>")
    st.markdown(f"<div class='pc-rows'>{''.join(rows)}</div>", unsafe_allow_html=True)


def _after_colon(line: str) -> str:
    text = line.split(": ", 1)[1] if ": " in line else line
    return text.replace(" tax ", " GST ").replace("% tax", "% GST").replace("including tax", "incl. GST")


def _proof(record, text: str) -> None:
    """The exact words from the document that support this line."""
    if record is None:
        return
    for c in record.corrections:
        st.caption(f"✏️ Edited {c.field}: {c.original or 'empty'} → {c.corrected or 'empty'}")
    if record.sources:
        quotes = " · ".join(f"“{_esc(' '.join(r.excerpt.split()))}”" for r in record.sources)
        st.markdown(f"<div class='pc-quote'>{quotes}</div>", unsafe_allow_html=True)


def _step(n: int, title: str, body: str) -> None:
    st.markdown(f"<div class='pc-stepline'><span class='n'>{n}</span><div><b>{title}</b><br>{body}</div></div>",
                unsafe_allow_html=True)


def _how_card(finding, promise: Commitment | None, charge: ObservedCharge | None) -> None:
    """Step-by-step explanation of one item."""
    label, cls = VERDICT_BADGE[finding.verdict]
    if finding.feature_diffs and finding.verdict == "matched":
        label, cls = "Different item", "warn"
    s = st.session_state
    if finding.charge_only:
        label, cls = "Not in offer", "warn"
    with st.container(border=True):
        title = finding.label if finding.charge_only else _item_name(promise)
        st.markdown(f"<div class='pc-card-title'>{_esc(title)}<span class='pc-badge {cls}'>{label}</span></div>",
                    unsafe_allow_html=True)
        if finding.delta is not None and len(finding.breakdown) >= 2:
            if finding.charge_only:
                _step(1, "Promised", "Not in the offer")
            else:
                _step(1, "Promised", "Free" if promise.kind == "waived_fee" else _esc(_after_colon(finding.breakdown[0])))
                _proof(promise, s.offer_used)
            _step(2, "Charged", _esc(_after_colon(finding.breakdown[1])))
            _proof(charge, s.bill_used)
            delta = finding.delta
            if finding.delta_basis == "discount":
                maths = f"{rupees(finding.expected)} promised, {rupees(finding.observed)} given = <b>{rupees(abs(delta))}</b> missing"
            elif delta == 0:
                maths = "<b>₹0.00</b>, correct"
            else:
                word = "extra" if delta > 0 else "less"
                maths = f"{rupees(finding.observed)} − {rupees(finding.expected)} = <b>{rupees(abs(delta))} {word}</b>"
            if finding.charge_only:
                maths = f"<b>{rupees(delta)} extra</b>"
            if finding.base_delta and finding.tax_delta is not None and delta > 0:
                maths += f"<br><small>{rupees(finding.base_delta)} price + {rupees(finding.tax_delta)} GST</small>"
            if finding.delta_basis == "before_tax":
                maths += "<br><small>Before GST</small>"
            _step(3, "Difference", maths)
        else:
            st.write(finding.explanation)
            if finding.verdict == "needs_review":
                st.markdown(f"<div class='pc-next'><b>Next:</b> {_esc(NEXT_STEP.get(finding.question or '', NEXT_STEP['unsupported']))}</div>",
                            unsafe_allow_html=True)
            _proof(promise, s.offer_used)
            _proof(charge, s.bill_used)
        for d in finding.feature_diffs:
            st.markdown(f"<div class='pc-diff'><b>{_esc(d.feature)}:</b> promised {_esc(d.promised)}, "
                        f"billed {_esc(d.billed)}</div>", unsafe_allow_html=True)


def _compare_online(facts: CaseFacts) -> None:
    """Search shops for the billed product; if the user types a listing's price, compare it."""
    item = compare.purchase(facts)
    if item is None:
        return
    with st.container(border=True):
        st.markdown("<div class='pc-card-title'>🛒 Compare online</div>", unsafe_allow_html=True)
        each = " each" if item.quantity > 1 else ""
        st.markdown(f"<div class='pc-rows'><div class='pc-row'><span>{_esc(item.query)}</span>"
                    f"<span><b>{rupees(item.paid_each)}</b>{each}</span></div></div>", unsafe_allow_html=True)
        query = st.text_input("Search for", value=item.query, key=f"cmp_query_{item.query}")  # resets if the product changes
        for column, (shop, url) in zip(st.columns(len(compare.SHOPS)), compare.search_links(query or item.query)):
            column.link_button(shop, url, width="stretch")
        price_col, where_col = st.columns(2)
        typed = price_col.text_input("Price you found (₹)", key="cmp_price", placeholder="e.g. 42,999")
        where = where_col.text_input("Website", key="cmp_where", placeholder="e.g. Amazon")
        if typed.strip():
            online = compare.parse_price(typed)
            if online is None:
                st.caption("Type a price like 42,999.")
            else:
                result = compare.compare(item.paid_each, online, where)
                cls, icon = ("warn", "⚠️") if result.kind == "cheaper_online" else ("ok", "✅")
                st.markdown(f"<div class='pc-hero {cls}' style='margin-top:.5rem'><div class='headline'>{icon} "
                            f"{_esc(result.headline)}</div><div class='sub'>{_esc(result.sub)}</div></div>",
                            unsafe_allow_html=True)
        st.caption("Opens the shop's search; only the search words are sent. If it opens in this tab, "
                   "press Back to return here. PactCheck doesn't fetch prices, so pick a listing that's the same product.")


def _step_result() -> None:
    s = st.session_state
    facts: CaseFacts = s.current
    if s.origin == "example":
        st.caption("📘 Sample data")
    promises = {c.promise_id: c for c in facts.commitments}
    charges = {c.item_id: c for c in facts.charges}
    order = {"potential_mismatch": 0, "needs_review": 1, "matched": 2, "not_yet_verifiable": 3}
    findings = sorted(s.findings, key=lambda f: order[f.verdict])
    answer = _answer(findings, promises, facts)
    _summary_rows(findings, promises)
    gap = totals_gap(facts, findings)
    if gap and gap[0] > gap[1] and answer != "gst":
        st.markdown(f"<div class='pc-rows'><div class='pc-row'><span>Not explained by any item</span>"
                    f"<span><span class='pc-badge warn'>+{rupees(gap[0] - gap[1])} check the bill</span></span></div></div>",
                    unsafe_allow_html=True)
    for f in findings:
        if f.verdict == "needs_review":
            st.markdown(f"<div class='pc-next'><b>{_esc(_name(f, promises))}:</b> "
                        f"{_esc(NEXT_STEP.get(f.question or '', NEXT_STEP['unsupported']))}</div>", unsafe_allow_html=True)
    title = {"yes": "🔍  How?", "diff": "🔍  What's different?", "gst": "🔍  How?", "no": "🔍  How we checked",
             "unknown": "🔍  Details"}[answer]
    with st.expander(title, expanded=False):
        for finding in findings:
            _how_card(finding, promises.get(finding.promise_id), charges.get(finding.observed_item_id or ""))

    verdict = case_verdict(findings)
    with st.container(border=True):
        st.markdown("<div class='pc-card-title'>💬 Message to the seller</div>", unsafe_allow_html=True)
        if verdict == "matched" and not any(f.feature_diffs for f in findings):
            st.caption("Nothing to dispute.")
        lang = st.radio("Language", ["English", "தமிழ்"], horizontal=True, key="draft_lang", label_visibility="collapsed")
        code = "en" if lang == "English" else "ta"
        draft = build_draft(facts, findings, code)
        st.code(draft, language=None, wrap_lines=True)
        # wa.me opens WhatsApp (app or web) with the message filled in; the user picks the chat and presses send.
        st.link_button("💬  Share on WhatsApp", f"https://wa.me/?text={quote(draft)}", width="stretch")
        st.caption("Copy it, or open WhatsApp with this message ready. You choose who gets it; nothing is sent "
                   "until you press send there.")

    _compare_online(facts)

    with st.expander("More"):
        ledger, events, expected = st.tabs(["Promises", "Timeline", "Monthly"])
        with ledger:
            st.dataframe(pd.DataFrame(ledger_rows(facts, findings)), hide_index=True, width="stretch")
        with events:
            for event in timeline(facts, date.today()):
                when = event.when.strftime("%d %b %Y") if event.when else "Unknown"
                st.markdown(f"- **{when}** · {event.label}")
        with expected:
            plan = forecast(facts)
            if plan.reason:
                st.caption(plan.reason)
            else:
                st.dataframe(pd.DataFrame([{
                    "Month": r.month, "Before GST": rupees(r.base) if r.base is not None else "",
                    "GST": rupees(r.tax) if r.tax is not None else "",
                    "Total": rupees(r.total) if r.total is not None else "Unknown",
                } for r in plan.rows]), hide_index=True, width="stretch")

    back, new = st.columns(2)
    back.button("←  Edit", on_click=_back_to_review, width="stretch")
    new.button("New check", on_click=_new_check, type="primary", width="stretch")


def main() -> None:
    st.set_page_config(page_title="PactCheck", page_icon="✅", layout="centered", initial_sidebar_state="collapsed")
    st.session_state.setdefault("dark", st.query_params.get("theme") == "dark")
    _css()
    st.session_state.setdefault("step", 1)
    _restore_from_address()
    if st.session_state.step > 1 and "original" not in st.session_state:
        st.session_state.step = 1
    _theme_toggle()
    _header()
    if st.session_state.step == 1:
        _step_documents()
    elif st.session_state.step == 2:
        _step_review()
    else:
        _step_result()
    st.markdown("<div class='pc-privacy' style='margin-top:2rem'>Guidance only, not legal advice</div>", unsafe_allow_html=True)
