"""Structured synthetic fixtures from TEST_MATRIX_AND_DEMO.md."""

from datetime import date
from decimal import Decimal, localcontext

import pytest
from pydantic import ValidationError

from pactcheck.schemas import Commitment, Correction, Evidence, ObservedCharge, SourceRef
from pactcheck.verification import verify_commitments


NOV1 = date(2026, 11, 1)
NOV30 = date(2026, 11, 30)
NOV25 = date(2026, 11, 25)


def make_case(offer, bill, promise_fields, charge_fields, *, target="plan", unit="monthly"):
    evidence = [
        Evidence(evidence_id="offer", case_id="synthetic", kind="text", raw_text=offer),
        Evidence(evidence_id="bill", case_id="synthetic", kind="text", raw_text=bill),
    ]
    promise = Commitment.model_validate({
        "promise_id": "p", "case_id": "synthetic", "kind": "fixed_price",
        "description": "Synthetic promise", "target": target, "unit": unit,
        "currency": "₹", "source_refs": [SourceRef(evidence_id="offer", excerpt=offer)],
        **promise_fields,
    })
    charge = ObservedCharge.model_validate({
        "item_id": "c", "case_id": "synthetic", "target": target, "unit": unit,
        "currency": "INR", "source_refs": [SourceRef(evidence_id="bill", excerpt=bill)],
        **charge_fields,
    })
    return [promise], [charge], evidence


@pytest.fixture
def synthetic_cases():
    cases = {}
    nov_period = {"period_start": NOV1, "period_end": NOV30}
    cases["T01"] = make_case(
        "Sir 499 mattum + GST first 3 months. Installation free. Active from 1 Nov 2026.",
        "Invoice: service period 1–30 Nov 2026. Monthly plan ₹599 before GST. GST on plan 18%, ₹107.82. No installation charge. Total ₹706.82.",
        {"kind": "promotional_price", "amount": "499", "tax_mode": "exclusive",
         "activation_date": NOV1, "duration_months": 3},
        {"amount": "599", "tax_mode": "exclusive", "tax_rate": "18", "tax_amount": "107.82", **nov_period},
    )
    cases["T02"] = make_case(
        "First three months from activation 1 Nov 2026: ₹499/month plus 18% GST. Installation is free.",
        "Period 1–30 Nov 2026: plan ₹499, GST ₹89.82, installation ₹0, total ₹588.82.",
        {"kind": "promotional_price", "amount": "499", "tax_mode": "exclusive",
         "activation_date": NOV1, "duration_months": 3, "tax_rate": "18"},
        {"amount": "499", "tax_mode": "exclusive", "tax_amount": "89.82", **nov_period},
    )
    cases["T03"] = make_case(
        "Installation is free for this broadband order, activated 5 Nov 2026.",
        "Installation service: ₹100 inclusive, no additional GST on this line. Service activated 5 Nov 2026.",
        {"kind": "waived_fee", "amount": "0"}, {"amount": "100", "tax_mode": "inclusive"},
        target="installation", unit="once",
    )
    cases["T04"] = make_case(
        "From 1 Aug 2026: ₹499/month for Aug, Sep, Oct; from 1 Nov onwards the regular price is ₹799/month. Prices before tax.",
        "1–30 Nov 2026: recurring plan price ₹799 before tax.",
        {"kind": "promotional_price", "amount": "499", "tax_mode": "exclusive",
         "effective_start": date(2026, 8, 1), "effective_end": date(2026, 10, 31),
         "post_promo_amount": "799", "post_promo_start": NOV1},
        {"amount": "799", "tax_mode": "exclusive", **nov_period},
    )
    cases["T05"] = make_case(
        "₹499/month for the first three months after activation; then ₹799/month.",
        "Monthly plan ₹799 for Nov 2026.",
        {"kind": "promotional_price", "amount": "499", "duration_months": 3,
         "post_promo_amount": "799"},
        {"amount": "799", **nov_period},
    )
    cases["T06"] = make_case(
        "Monthly broadband plan ₹499 only.",
        "Plan base ₹499, GST ₹89.82, total ₹588.82, Nov 2026.",
        {"amount": "499"}, {"amount": "499", "tax_mode": "exclusive", "tax_amount": "89.82", **nov_period},
    )
    cases["T07"] = make_case(
        "1 Nov: plan for Nov ₹499 before GST.", "Nov plan ₹599 before GST.",
        {"amount": "499", "tax_mode": "exclusive", "effective_start": NOV1, "effective_end": NOV30},
        {"amount": "599", "tax_mode": "exclusive", **nov_period},
    )
    promises, _, evidence = cases["T07"]
    correction = "2 Nov: correction, Nov plan ₹599 before GST."
    evidence.append(Evidence(evidence_id="second", case_id="synthetic", kind="text", raw_text=correction))
    promises.append(Commitment.model_validate({
        **promises[0].model_dump(), "promise_id": "p2", "amount": "599",
        "source_refs": [SourceRef(evidence_id="second", excerpt=correction)],
    }))
    cases["T08"] = make_case(
        "₹499 per month before GST.",
        "Total recurring charges ₹1,198 before GST for Nov–Dec 2026 (single combined line, no allocation or discounts specified).",
        {"amount": "499", "tax_mode": "exclusive"},
        {"amount": "1198", "tax_mode": "exclusive", "period_start": NOV1, "period_end": date(2026, 12, 31)},
    )
    cases["T09"] = make_case(
        "Free delivery for all orders placed by 25 Nov 2026, no minimum cart value.",
        "Order placed 20 Nov 2026. Product ₹699. Delivery fee ₹49 inclusive, no separate tax on this charge. Total ₹748.",
        {"kind": "waived_fee", "effective_end": NOV25, "date_basis": "order"},
        {"amount": "49", "tax_mode": "inclusive", "order_date": date(2026, 11, 20)},
        target="delivery", unit="once",
    )
    cases["T10"] = make_case(
        "₹200 off orders of ₹999 or more, valid through 25 Nov 2026. Applies to product subtotal, no coupon code required.",
        "Order date 21 Nov 2026. Product subtotal ₹1,299. Discount ₹0. Delivery ₹0. No tax in this example. Total ₹1,299.",
        {"kind": "absolute_discount", "amount": "200", "minimum_subtotal": "999",
         "discount_basis": "product_subtotal", "effective_end": NOV25, "date_basis": "order"},
        {"amount": "0", "discount_basis": "product_subtotal", "order_date": date(2026, 11, 21),
         "product_subtotal": "1299"},
        target="discount", unit="once",
    )
    return cases


@pytest.mark.parametrize(("case_id", "verdict", "delta", "basis"), [
    ("T01", "potential_mismatch", "118.00", "gross"),
    ("T02", "matched", "0.00", "gross"),
    ("T03", "potential_mismatch", "100.00", "gross"),
    ("T04", "matched", "0.00", "base"),
    ("T05", "needs_review", None, None),
    ("T06", "needs_review", None, None),
    ("T07", "needs_review", None, None),
    ("T08", "needs_review", None, None),
    ("T09", "potential_mismatch", "49.00", "gross"),
    ("T10", "potential_mismatch", "200.00", "discount"),
], ids=[f"T{index:02}" for index in range(1, 11)])
def test_labelled_case(synthetic_cases, case_id, verdict, delta, basis):
    findings = verify_commitments(*synthetic_cases[case_id])
    assert len(findings) == (2 if case_id == "T07" else 1)
    for finding in findings:
        assert finding.verdict == verdict
        assert finding.delta == (Decimal(delta) if delta is not None else None)
        assert finding.comparison_basis == basis
        assert {"offer", "bill"} <= {ref.evidence_id for ref in finding.source_refs}
    if case_id == "T01":
        assert findings[0].base_delta == Decimal("100.00")
        assert findings[0].tax_delta == Decimal("18.00")
        assert findings[0].expected_amount == Decimal("588.82")
        assert findings[0].observed_amount == Decimal("706.82")
    if case_id == "T04":
        assert findings[0].tax_delta is None
    if case_id == "T05":
        assert "activation_date" in findings[0].missing_fields


def change(record, **fields):
    return type(record).model_validate({**record.model_dump(), **fields})


@pytest.mark.parametrize(("case_id", "promise_changes", "charge_changes", "reason"), [
    ("T01", {}, {"tax_rate": None, "tax_amount": None}, "applicable_tax"),
    ("T01", {}, {"tax_amount": "108.00"}, "tax_amount"),
    ("T01", {"tax_rate": "12"}, {}, "tax_rate"),
    ("T01", {}, {"currency": "USD"}, "currency"),
    ("T01", {}, {"amount": None}, "observed_amount"),
    ("T01", {}, {"unit": "once"}, "unit"),
    ("T01", {}, {"period_start": date(2026, 11, 2)}, "billing_period"),
    ("T01", {}, {"prorated": True}, "billing_period"),
    ("T01", {}, {"conditions": ["Variable usage"]}, "conditions"),
    ("T01", {"conditions": ["New subscribers only"]}, {}, "conditions"),
    ("T01", {"effective_start": date(2026, 11, 2)}, {}, "promotion_dates"),
    ("T09", {}, {"order_date": None}, "order_date"),
    ("T09", {}, {"order_date": date(2026, 11, 26)}, "effective_dates"),
    ("T10", {}, {"product_subtotal": "998"}, "minimum_subtotal"),
    ("T10", {}, {"product_subtotal": None}, "product_subtotal"),
    ("T10", {}, {"discount_basis": None}, "discount_basis"),
])
def test_unsafe_comparisons(synthetic_cases, case_id, promise_changes, charge_changes, reason):
    (promise,), (charge,), evidence = synthetic_cases[case_id]
    finding, = verify_commitments([change(promise, **promise_changes)], [change(charge, **charge_changes)], evidence)
    assert finding.verdict == "needs_review"
    assert finding.delta is None
    assert reason in finding.missing_fields


def test_unknown_tax_preserves_base_comparison(synthetic_cases):
    promises, (charge,), evidence = synthetic_cases["T01"]
    finding, = verify_commitments(promises, [change(charge, tax_rate=None, tax_amount=None)], evidence)
    assert finding.base_delta == Decimal("100.00")
    assert finding.tax_delta is None
    assert finding.delta is None


def test_inclusive_line_tax_is_not_added_twice(synthetic_cases):
    (promise,), (charge,), evidence = synthetic_cases["T01"]
    evidence[1] = change(evidence[1], raw_text="November plan ₹706.82 including ₹107.82 GST at 18%.")
    charge = change(charge, amount="706.82", tax_mode="inclusive",
                    source_refs=[SourceRef(evidence_id="bill", excerpt=evidence[1].raw_text)])
    finding, = verify_commitments([promise], [charge], evidence)
    assert (finding.delta, finding.base_delta, finding.tax_delta) == (
        Decimal("118.00"), Decimal("100.00"), Decimal("18.00"),
    )


def test_half_up_tax_rounding_uses_separately_rounded_lines():
    data = make_case(
        "₹0.025 before tax", "₹0.075 before tax, line tax rate 50%",
        {"amount": "0.025", "tax_mode": "exclusive"},
        {"amount": "0.075", "tax_mode": "exclusive", "tax_rate": "50"},
        target="item", unit="once",
    )
    with localcontext() as context:
        context.prec = 3
        finding, = verify_commitments(*data)
    assert finding.expected_amount == Decimal("0.05")
    assert finding.observed_amount == Decimal("0.12")
    assert finding.base_delta == Decimal("0.05")
    assert finding.tax_delta == Decimal("0.02")
    assert finding.delta == Decimal("0.07")


def test_duplicate_and_missing_lines(synthetic_cases):
    promises, (charge,), evidence = synthetic_cases["T09"]
    duplicate, = verify_commitments(promises, [charge, change(charge, item_id="other")], evidence)
    missing, = verify_commitments(promises, [change(charge, target="installation")], evidence)
    future, = verify_commitments(promises, [], evidence)
    partial, = verify_commitments(promises, [], evidence, outcome_available=True)
    assert duplicate.verdict == missing.verdict == partial.verdict == "needs_review"
    assert future.verdict == "not_yet_verifiable"
    assert all(item.delta is None for item in (duplicate, missing, partial, future))


def test_unsupported_future_benefit(synthetic_cases):
    (promise,), charges, evidence = synthetic_cases["T09"]
    promise = change(promise, kind="cashback", outcome_due_date=date(2026, 12, 1))
    pending, = verify_commitments([promise], charges, evidence, as_of=NOV30)
    due, = verify_commitments([promise], charges, evidence, as_of=date(2026, 12, 1))
    assert pending.verdict == "not_yet_verifiable"
    assert due.verdict == "needs_review"


def test_unverified_quote_blocks_verdict(synthetic_cases):
    (promise,), charges, evidence = synthetic_cases["T01"]
    promise = change(promise, source_refs=[SourceRef(evidence_id="offer", excerpt="₹499")])
    finding, = verify_commitments([promise], charges, evidence)
    assert finding.verdict == "needs_review"
    assert finding.source_refs[0].status == "unverified"


def test_user_edit_recalculates_and_preserves_original_quote(synthetic_cases):
    (promise,), charges, evidence = synthetic_cases["T01"]
    correction = Correction(field="amount", original_value="499", corrected_value="599")
    revised = change(promise, amount="599", corrections=[correction])
    finding, = verify_commitments([revised], charges, evidence)
    assert finding.verdict == "matched"
    assert finding.corrections == (correction,)
    assert finding.corrections[0].provenance == "user_corrected"
    assert finding.source_refs[0].excerpt.startswith("Sir 499")
    assert promise.amount == Decimal("499")


def test_two_commitments_use_their_own_bill_lines(synthetic_cases):
    (price,), (plan,), evidence = synthetic_cases["T01"]
    waiver = Commitment(
        case_id=price.case_id, promise_id="waiver", kind="waived_fee",
        description="Synthetic installation waiver", target="installation", unit="once",
        currency="INR", source_refs=[SourceRef(evidence_id="offer", excerpt="Installation free.")],
    )
    installation = ObservedCharge(
        case_id=price.case_id, item_id="installation", target="installation",
        amount=Decimal(0), currency="INR", unit="once",
        source_refs=[SourceRef(evidence_id="bill", excerpt="No installation charge.")],
    )
    price_finding, fee_finding = verify_commitments([price, waiver], [installation, plan], evidence)
    assert (price_finding.verdict, price_finding.observed_item_id) == ("potential_mismatch", plan.item_id)
    assert (fee_finding.verdict, fee_finding.observed_item_id) == ("matched", installation.item_id)
    assert fee_finding.delta == Decimal("0.00")


def test_threshold_is_inclusive_and_higher_discount_has_negative_delta(synthetic_cases):
    promises, (charge,), evidence = synthetic_cases["T10"]
    receipt = "Order date 21 Nov 2026. Product subtotal ₹999. Discount ₹225."
    charge = change(
        charge, product_subtotal="999", amount="225",
        source_refs=[SourceRef(evidence_id="bill", excerpt=receipt)],
    )
    evidence[1] = change(evidence[1], raw_text=receipt)
    finding, = verify_commitments(promises, [charge], evidence)
    assert finding.verdict == "potential_mismatch"
    assert finding.delta == Decimal("-25.00")


def test_image_derived_evidence_does_not_count_as_verified_text(synthetic_cases):
    promises, charges, evidence = synthetic_cases["T01"]
    evidence[1] = change(evidence[1], kind="pdf", provenance="image_derived")
    finding, = verify_commitments(promises, charges, evidence)
    assert finding.verdict == "needs_review"
    assert finding.source_refs[-1].status == "image_derived"


@pytest.mark.parametrize("amount", [499.0, True, "-1", "NaN", "Infinity"])
def test_invalid_money_is_rejected(synthetic_cases, amount):
    (promise,), _, _ = synthetic_cases["T01"]
    with pytest.raises(ValidationError):
        change(promise, amount=amount)
