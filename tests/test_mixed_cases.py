"""Ten mixed-input cases (pasted text, photo-style images, PDFs in every combination), plus each fix they drove.

First run on 22 Nov 2026: 8/10 local, 8/10 AWS. Causes fixed:
- 'NO GST' on a heading line ("Estimate from … (NO GST)") was dropped with the heading.
- One "GST 18%" line under several bill lines was applied only to the last line.
- "Bill period: 01/10/2026 to 31/10/2026" was two dates, not a period; dashed dates (01-10-2026) weren't read.
- "Activation date: 01/10/2026" was dropped as a header line.
- PDFs with soft hyphens (U+00AD) instead of '-'.
- AWS: Textract's invoice reader dropped rows / misread the total; the plain-text reading is now used
  when it adds up to the bill total and the table doesn't.
"""

import os
from datetime import date
from decimal import Decimal

import pytest

from pactcheck import mixed_cases
from pactcheck.reader import find_dates, read_case


@pytest.mark.parametrize("case_id", sorted(mixed_cases.CASES))
def test_mixed_case_local(case_id):
    ok, detail = mixed_cases.check(case_id)
    assert ok, f"{case_id} {mixed_cases.CASES[case_id].title}: {detail}"


@pytest.mark.skipif(os.environ.get("PACTCHECK_AWS_TESTS") != "1", reason="set PACTCHECK_AWS_TESTS=1 to call Textract")
@pytest.mark.parametrize("case_id", sorted(mixed_cases.CASES))
def test_mixed_case_aws(case_id):
    ok, detail = mixed_cases.check(case_id, use_aws=True)
    assert ok, f"{case_id} {mixed_cases.CASES[case_id].title}: {detail}"


@pytest.mark.parametrize("text", ["Bill period: 01/10/2026 to 31/10/2026", "Period: 01-10-2026 - 31-10-2026",
                                  "Billing period 1 Oct 2026 - 31 Oct 2026", "from 01.10.2026 till 31.10.2026"])
def test_two_dates_joined_by_to_are_one_period(text):
    [d] = find_dates(text, 2026)
    assert (d.value, d.last) == (date(2026, 10, 1), date(2026, 10, 31))


def test_single_dates_are_not_merged():
    assert [(d.value, d.last) for d in find_dates("Invoice Date: 21/11/2026, Due: 30/11/2026", 2026)] == \
        [(date(2026, 11, 21), None), (date(2026, 11, 30), None)]


def test_one_gst_line_for_the_whole_bill_taxes_every_line():
    facts, _ = read_case("Plan Rs 599/month + GST 18%. Installation free.",
                         "Plan 100 Mbps Monthly Rental Rs 799.00\nInstallation Charges Rs 1,000.00\n"
                         "GST 18% Rs 323.82\nTotal Payable Rs 2,122.82")
    assert [(c.tax_rate, c.tax_amount) for c in facts.charges] == [(18, Decimal("143.82")), (18, Decimal("180.00"))]


def test_gst_line_for_the_last_line_only_still_works():
    facts, _ = read_case("TV ₹40,000 + GST", "TV ₹40,000\nGST 18% ₹7,200.00\nDelivery ₹500 (incl. GST)\nTotal ₹47,700")
    tv = facts.charges[0]
    assert tv.tax_rate == 18 and tv.tax_amount == Decimal("7200.00")


def test_no_gst_on_a_heading_line_applies_to_the_quote():
    facts, _ = read_case("Estimate from Vasant Kirana (NO GST)\nBasmati Rice 5 kg - 550\nTotal: 550",
                         "Basmati Rice 5 kg 550.00\nCGST 2.5% 13.75\nSGST 2.5% 13.75\nGrand Total 577.50")
    assert all(c.tax_mode == "inclusive" for c in facts.commitments if c.amount)


def test_activation_date_on_its_own_line_is_kept():
    facts, _ = read_case("Your plan is Rs 599/month for the first 3 months. Activation date: 01/10/2026.",
                         "Bill period: 01/10/2026 to 31/10/2026\nPlan Rs 599.00 (incl. GST)\nTotal Rs 599.00")
    plan = next(c for c in facts.commitments if c.amount)
    assert plan.activation_date == date(2026, 10, 1)


def test_soft_hyphen_from_pdfs_is_a_dash():
    [d] = find_dates("Period: 01/10/2026 ­ 31/10/2026", 2026)
    assert d.last == date(2026, 10, 31)
