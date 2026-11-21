from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from pactcheck.case_results import evidence_timeline, monthly_forecast, promise_ledger
from pactcheck.demo import load_demo
from pactcheck.drafts import support_draft
from pactcheck.schemas import Correction, SourceRef
from pactcheck.verification import verify_commitments


TODAY = date(2026, 11, 21)


def ledger_for(review):
    findings = verify_commitments(review.commitments, review.charges, review.evidence, as_of=TODAY)
    return promise_ledger(review, findings)


def test_ledger_lists_independent_promises_with_case_status_and_sources():
    review = load_demo("case", "mismatch")
    plan, installation = ledger_for(review)
    assert plan.case_id == installation.case_id == "case"
    assert plan.promise.target == "plan"
    assert plan.promise.duration_months == 3
    assert plan.finding.verdict == "potential_mismatch"
    assert installation.promise.target == "installation"
    assert installation.finding.verdict == "matched"
    assert all(ref.status == "verified_text" for ref in (*plan.sources, *installation.sources))


def test_shopping_delivery_uses_shared_verifier():
    review = load_demo("shopping-case", "shopping")
    entry, = ledger_for(review)
    assert entry.promise.effective_end == date(2026, 11, 25)
    assert entry.finding.verdict == "potential_mismatch"
    assert entry.finding.delta == Decimal("49.00")
    assert entry.finding.observed_amount == Decimal("49.00")
    assert any("Delivery fee ₹49" in ref.excerpt for ref in entry.finding.source_refs)


def test_timeline_orders_documented_dates_and_leaves_issue_dates_unknown():
    broadband = load_demo("case", "matched")
    events = evidence_timeline(broadband, TODAY)
    assert [(event.event_type, event.event_date) for event in events] == [
        ("activation", date(2026, 11, 1)), ("analysis", TODAY), ("offer", None), ("invoice", None),
    ]
    shopping = load_demo("case", "shopping")
    events = evidence_timeline(shopping, TODAY)
    assert events[0].event_type == "order"
    assert events[0].event_date == date(2026, 11, 20)
    assert events[0].evidence_id == shopping.evidence[1].evidence_id


def test_timeline_uses_reported_dates_and_excludes_user_edited_activation():
    review = load_demo("case", "matched")
    plan, installation = review.commitments
    plan = plan.model_copy(update={"corrections": (
        Correction(field="activation_date", original_value="2026-11-01", corrected_value="2026-11-02"),
    )})
    offer, bill = review.evidence
    offer = offer.model_copy(update={"source_reported_date": date(2026, 10, 29)})
    bill = bill.model_copy(update={"source_reported_date": date(2026, 11, 2)})
    events = evidence_timeline(replace(review, evidence=(offer, bill), commitments=(plan, installation)), TODAY)
    assert [(event.event_type, event.event_date) for event in events] == [
        ("offer", date(2026, 10, 29)), ("invoice", date(2026, 11, 2)), ("analysis", TODAY), ("activation", None),
    ]


@pytest.mark.parametrize(("language", "word"), [("en", "Delivery fee"), ("ta", "விநியோகக் கட்டணம்")])
def test_draft_uses_only_verified_shopping_line(language, word):
    review = load_demo("case", "shopping")
    draft = support_draft("case", ledger_for(review), language)
    assert draft.language == language
    assert word in draft.text
    assert "₹49.00" in draft.text
    assert "₹0.00" in draft.text
    assert "699" not in draft.text
    assert "748" not in draft.text
    assert draft.source_findings[0].promise_id == review.commitments[0].promise_id


@pytest.mark.parametrize("language", ["en", "ta"])
def test_matched_and_needs_review_drafts_do_not_request_corrections(language):
    review = load_demo("case", "matched")
    entries = ledger_for(review)
    matched = support_draft("case", entries, language)
    assert ("agree" if language == "en" else "பொருந்துகிறது") in matched.text
    assert "correct it" not in matched.text
    assert "திருத்த" not in matched.text

    plan, installation = review.commitments
    unsupported = plan.model_copy(update={"source_refs": (SourceRef(
        evidence_id=review.evidence[0].evidence_id, excerpt="unverified ₹9999",
    ),)})
    uncertain = support_draft("case", ledger_for(replace(review, commitments=(unsupported, installation))), language)
    assert ("clarify" if language == "en" else "தெளிவுபடுத்த") in uncertain.text
    assert "₹9999" not in uncertain.text
    assert "₹588.82" not in uncertain.text


def test_forecast_three_months_with_documented_rate():
    review = load_demo("case", "matched")
    forecast = monthly_forecast(review, ledger_for(review)[0])
    assert forecast.reason is None
    assert [row.month for row in forecast.months] == [
        date(2026, 11, 1), date(2026, 12, 1), date(2027, 1, 1),
    ]
    assert all((row.base, row.tax, row.total) == (
        Decimal("499.00"), Decimal("89.82"), Decimal("588.82"),
    ) for row in forecast.months)


def test_forecast_does_not_project_a_rate_seen_only_on_an_invoice():
    review = load_demo("case", "mismatch")
    forecast = monthly_forecast(review, ledger_for(review)[0])
    assert not forecast.months
    assert "rate" in forecast.reason


@pytest.mark.parametrize(("record", "field", "value"), [
    ("promise", "activation_date", None), ("promise", "activation_date", date(2026, 11, 2)),
    ("promise", "tax_mode", "unknown"), ("charge", "prorated", True),
    ("charge", "period_end", date(2026, 12, 31)), ("promise", "conditions", ("New customers only",)),
])
def test_forecast_withholds_schedule_for_incomplete_or_unsupported_terms(record, field, value):
    review = load_demo("case", "matched")
    plan, installation = review.commitments
    charge, fee = review.charges
    if record == "promise":
        review = replace(review, commitments=(plan.model_copy(update={field: value}), installation))
    else:
        review = replace(review, charges=(charge.model_copy(update={field: value}), fee))
    result = monthly_forecast(review, ledger_for(review)[0])
    assert result.reason
    assert not result.months


def test_regular_price_uses_its_own_documented_tax_rate():
    review = load_demo("case", "matched")
    offer, bill = review.evidence
    text = ("Active from 1 Nov 2026: ₹499/month plus 18% GST for two months. "
            "From 1 Jan 2027 ₹799/month plus 5% GST.")
    offer = offer.model_copy(update={"raw_text": text})
    plan, _ = review.commitments
    plan = plan.model_copy(update={
        "duration_months": 2, "post_promo_amount": Decimal("799.00"),
        "post_promo_start": date(2027, 1, 1), "post_promo_tax_rate": Decimal("5"),
        "source_refs": (SourceRef(evidence_id=offer.evidence_id, excerpt=text),),
    })
    promo_review = replace(review, evidence=(offer, bill), commitments=(plan,))
    forecast = monthly_forecast(promo_review, ledger_for(promo_review)[0])
    assert forecast.months[2].total == Decimal("838.95")

    bill_text = "January 2027 plan ₹799 before tax, GST 5% ₹39.95."
    charge = review.charges[0].model_copy(update={
        "amount": Decimal("799"), "tax_rate": Decimal("5"), "tax_amount": Decimal("39.95"),
        "period_start": date(2027, 1, 1), "period_end": date(2027, 1, 31),
        "source_refs": (SourceRef(evidence_id=bill.evidence_id, excerpt=bill_text),),
    })
    regular_review = replace(promo_review, evidence=(offer, bill.model_copy(update={"raw_text": bill_text})),
                             charges=(charge,))
    finding = ledger_for(regular_review)[0].finding
    assert finding.verdict == "matched"
    assert finding.observed_amount == Decimal("838.95")


def test_forecast_crossing_promotion_only_shows_documented_post_promo_base():
    review = load_demo("case", "matched")
    offer, bill = review.evidence
    text = "Active from 1 Nov 2026: ₹499/month plus 18% GST for two months. From 1 Jan 2027 ₹799/month before GST."
    offer = offer.model_copy(update={"raw_text": text})
    plan, _ = review.commitments
    plan = plan.model_copy(update={
        "duration_months": 2, "post_promo_amount": Decimal("799.00"), "post_promo_start": date(2027, 1, 1),
        "source_refs": (SourceRef(evidence_id=offer.evidence_id, excerpt=text),),
    })
    review = replace(review, evidence=(offer, bill), commitments=(plan,))
    result = monthly_forecast(review, ledger_for(review)[0])
    assert result.reason is None
    assert [row.total for row in result.months] == [Decimal("588.82"), Decimal("588.82"), None]
    assert result.months[2].base == Decimal("799.00")
    assert result.months[2].tax is None

    no_post_price = replace(review, commitments=(plan.model_copy(update={"post_promo_amount": None}),))
    result = monthly_forecast(no_post_price, ledger_for(no_post_price)[0])
    assert not result.months
    assert result.reason
