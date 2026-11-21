from datetime import date
from decimal import Decimal as D

import pytest

from pactcheck.fixtures import CASES, load
from pactcheck.schemas import CaseFacts, Commitment, ObservedCharge, case_verdict
from pactcheck.verification import add_months, line_tax, money, verify


@pytest.mark.parametrize("case_id", sorted(CASES))
def test_labelled_case_verdict_and_delta(case_id):
    case = load(case_id)
    findings = verify(case.facts)
    assert case_verdict(findings) == case.expected_verdict
    deltas = [f.delta for f in findings if f.verdict == case.expected_verdict]
    if case.expected_delta is None:
        assert all(f.delta is None for f in findings if f.verdict == "needs_review")
    else:
        assert case.expected_delta in deltas


def test_ten_labelled_cases_exist():
    assert sorted(CASES) == [f"T{n:02d}" for n in range(1, 11)]


def test_t01_breakdown_is_base_plus_tax():
    plan = verify(load("T01").facts)[0]
    assert (plan.expected, plan.observed) == (D("588.82"), D("706.82"))
    assert (plan.base_delta, plan.tax_delta) == (D("100.00"), D("18.00"))
    assert plan.delta_basis == "tax_inclusive"


def test_t01_installation_waiver_matches_zero_line():
    install = verify(load("T01").facts)[1]
    assert install.verdict == "matched" and install.delta == D("0.00")


def test_t02_higher_total_than_base_is_not_an_accusation():
    findings = verify(load("T02").facts)
    assert [f.verdict for f in findings] == ["matched", "matched"]
    assert findings[0].observed == D("588.82") > D("499")


def test_t03_waived_fee_adds_no_tax():
    finding = verify(load("T03").facts)[0]
    assert finding.delta == D("100.00")


def test_t04_expired_promo_is_not_compared_and_regular_price_matches_on_base():
    promo, regular = verify(load("T04").facts)
    assert promo.verdict == "not_yet_verifiable"
    assert regular.verdict == "matched" and regular.delta_basis == "before_tax"
    assert "no tax-inclusive total" in regular.explanation


def test_t05_asks_for_activation_date():
    findings = verify(load("T05").facts)
    assert {f.question for f in findings} == {"activation_date"}


def test_t06_does_not_accuse_on_tax_alone():
    finding = verify(load("T06").facts)[0]
    assert finding.verdict == "needs_review" and finding.question == "tax_basis"
    assert "matches the offer" in finding.explanation


def test_t07_conflict_is_flagged_on_both_promises():
    findings = verify(load("T07").facts)
    assert [f.question for f in findings] == ["conflict", "conflict"]


def test_t08_combined_period_is_not_prorated():
    assert verify(load("T08").facts)[0].question == "combined_period"


def test_t10_blank_order_date_needs_review():
    case = load("T10")
    case.facts.charges[0].order_date = None
    finding = verify(case.facts)[0]
    assert finding.verdict == "needs_review" and finding.question == "order_date"


def test_t10_order_after_validity_is_not_tested():
    case = load("T10")
    case.facts.charges[0].order_date = date(2026, 11, 27)
    assert verify(case.facts)[0].verdict == "not_yet_verifiable"


def test_t10_subtotal_below_minimum_does_not_apply():
    case = load("T10")
    case.facts.charges[0].product_subtotal = D("800")
    assert verify(case.facts)[0].verdict == "not_yet_verifiable"


def test_blank_bill_amount_is_unknown_not_zero():
    case = load("T01")
    case.facts.charges[0].amount = None
    finding = verify(case.facts)[0]
    assert finding.verdict == "needs_review" and finding.delta is None
    assert finding.question == "observed_amount"


def test_blank_promised_amount_needs_review():
    case = load("T01")
    case.facts.commitments[0].amount = None
    assert verify(case.facts)[0].question == "promised_amount"


def test_user_correction_recalculates():
    case = load("T01")
    case.facts.commitments[0].amount = D("599")
    assert verify(case.facts)[0].verdict == "matched"
    case.facts.commitments[0].amount = D("499")
    assert verify(case.facts)[0].delta == D("118.00")


def test_missing_activation_after_clearing_date():
    case = load("T01")
    case.facts.commitments[0].activation_date = None
    assert verify(case.facts)[0].question == "activation_date"


def test_no_default_gst_rate():
    case = load("T01")
    case.facts.charges[0].tax_rate = None
    case.facts.charges[0].tax_amount = None
    finding = verify(case.facts)[0]
    assert finding.delta_basis == "before_tax" and finding.delta == D("100.00")


def test_inconsistent_bill_tax_needs_review():
    case = load("T01")
    case.facts.charges[0].tax_amount = D("100.00")
    assert verify(case.facts)[0].question == "tax_rate"


def test_offer_and_bill_rates_disagree():
    case = load("T02")
    case.facts.charges[0].tax_rate = D("12")
    case.facts.charges[0].tax_amount = None
    assert verify(case.facts)[0].question == "tax_rate"


def test_partial_month_is_not_prorated():
    case = load("T02")
    case.facts.charges[0].period_start = date(2026, 11, 10)
    assert verify(case.facts)[0].question == "partial_period"


def test_two_matching_lines_need_review():
    case = load("T02")
    case.facts.charges.append(case.facts.charges[0].model_copy(update={"item_id": "c3"}))
    assert verify(case.facts)[0].question == "line_match"


def test_inclusive_offer_compares_totals():
    facts = CaseFacts(
        commitments=[Commitment(promise_id="p", kind="fixed_price", item="plan", amount=D("588.82"),
                                unit="monthly", tax_mode="inclusive")],
        charges=[ObservedCharge(item_id="c", item="plan", amount=D("499"), tax_mode="exclusive",
                                tax_rate=D("18"), period_start=date(2026, 11, 1),
                                period_end=date(2026, 11, 30))],
    )
    assert verify(facts)[0].verdict == "matched"


def test_cashback_is_not_yet_verifiable():
    facts = CaseFacts(commitments=[Commitment(promise_id="p", kind="cashback", amount=D("50"))])
    assert verify(facts)[0].verdict == "not_yet_verifiable"


def test_missing_bill_line_is_not_yet_verifiable():
    facts = CaseFacts(commitments=[Commitment(promise_id="p", kind="waived_fee", item="delivery")])
    assert verify(facts)[0].verdict == "not_yet_verifiable"


def test_non_inr_needs_review():
    case = load("T03")
    case.facts.charges[0].currency = "USD"
    assert verify(case.facts)[0].question == "currency"


def test_rounding_is_half_up():
    assert money(D("0.005")) == D("0.01")
    assert line_tax(D("0.25"), D("18")) == D("0.05")  # 0.045 -> 0.05


def test_add_months_clamps_day():
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)


def test_fixture_excerpts_are_verified_quotes():
    for case in CASES.values():
        for record in [*case.facts.commitments, *case.facts.charges]:
            assert record.sources and all(ref.status == "verified" for ref in record.sources)
