"""Typed data contracts shared by extraction, verification and the UI.

Money is always ``Decimal`` and ``None`` always means *unknown*, never zero.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

Verdict = Literal["matched", "potential_mismatch", "needs_review", "not_yet_verifiable"]
TaxMode = Literal["inclusive", "exclusive", "unknown"]
Unit = Literal["monthly", "once", "order", "unknown"]
Item = Literal["plan", "installation", "delivery", "discount", "product", "other"]
CommitmentKind = Literal[
    "fixed_price",
    "promotional_price",
    "absolute_discount",
    "waived_fee",
    "cashback",
    "service_benefit",
    "other",
]
VERIFIED_KINDS = ("fixed_price", "promotional_price", "absolute_discount", "waived_fee")
SourceStatus = Literal["verified", "unverified", "image_derived", "user_entered"]

VERDICT_LABELS = {
    "matched": "Matched",
    "potential_mismatch": "Potential mismatch",
    "needs_review": "Needs review",
    "not_yet_verifiable": "Not yet verifiable",
}


class SourceRef(BaseModel):
    """A quote from the evidence that supports a record."""

    evidence: Literal["offer", "outcome"]
    excerpt: str
    status: SourceStatus = "unverified"


class Correction(BaseModel):
    """A field the user changed during review. Never shown as a source quote."""

    field: str
    original: str | None
    corrected: str | None
    provenance: Literal["user_corrected"] = "user_corrected"


class Commitment(BaseModel):
    promise_id: str
    kind: CommitmentKind
    description: str = ""
    item: Item = "other"
    amount: Decimal | None = None
    currency: str = "INR"
    unit: Unit = "unknown"
    tax_mode: TaxMode = "unknown"
    tax_rate: Decimal | None = None  # percent, only when the offer states it
    # Validity window: either relative to activation, or absolute dates (inclusive).
    relative_to_activation: bool = False
    activation_date: date | None = None
    start_offset_months: int | None = None
    duration_months: int | None = None
    effective_start: date | None = None
    effective_end: date | None = None
    min_subtotal: Decimal | None = None  # discount eligibility threshold
    offer_date: date | None = None  # when the promise was made
    quantity: Decimal | None = None  # itemised quotes: quantity and unit rate of the line
    unit_rate: Decimal | None = None
    detail: str = ""  # full description text (specs, brand, grade)
    charge_ref: str | None = None  # the bill line this promise was paired with
    sources: list[SourceRef] = Field(default_factory=list)
    corrections: list[Correction] = Field(default_factory=list)


class ObservedCharge(BaseModel):
    item_id: str
    item: Item = "other"
    description: str = ""
    amount: Decimal | None = None  # the line amount as printed
    currency: str = "INR"
    tax_mode: TaxMode = "unknown"  # does `amount` include tax?
    tax_rate: Decimal | None = None
    tax_amount: Decimal | None = None
    period_start: date | None = None
    period_end: date | None = None
    order_date: date | None = None
    product_subtotal: Decimal | None = None
    combined_periods: bool = False  # one line covering several billing periods
    quantity: Decimal | None = None
    quantity_unit: str = ""  # "g", "kg", "unit", "pcs"… as printed next to the quantity
    unit_rate: Decimal | None = None
    detail: str = ""
    sources: list[SourceRef] = Field(default_factory=list)
    corrections: list[Correction] = Field(default_factory=list)


class FeatureDiff(BaseModel):
    """A product feature written differently on the promise and the bill, e.g. dual band vs single band."""

    feature: str
    promised: str
    billed: str


class Finding(BaseModel):
    promise_id: str
    observed_item_id: str | None = None
    verdict: Verdict
    explanation: str
    question: str | None = None  # code for the clarifying question to ask
    expected: Decimal | None = None
    observed: Decimal | None = None
    delta: Decimal | None = None  # observed - expected (discounts: owed - applied)
    delta_basis: Literal["tax_inclusive", "before_tax", "discount", "as_printed"] | None = None
    base_delta: Decimal | None = None
    tax_delta: Decimal | None = None
    breakdown: list[str] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)
    uses_corrections: bool = False
    charge_only: bool = False  # a billed item that the itemised offer never mentioned
    label: str = ""  # name to show for a charge_only finding
    feature_diffs: list[FeatureDiff] = Field(default_factory=list)


class CaseFacts(BaseModel):
    """Everything verification needs, after review."""

    commitments: list[Commitment] = Field(default_factory=list)
    charges: list[ObservedCharge] = Field(default_factory=list)
    offer_date: date | None = None
    bill_date: date | None = None
    itemised_offer: bool = False
    offer_total: Decimal | None = None  # grand totals printed on itemised documents
    bill_total: Decimal | None = None  # the offer lists every item, so unlisted bill lines are extra charges
    notes: list[str] = Field(default_factory=list)


def case_verdict(findings: list[Finding]) -> Verdict:
    """Strongest finding wins: mismatch > review > matched > not yet verifiable."""
    order = ["potential_mismatch", "needs_review", "matched", "not_yet_verifiable"]
    for verdict in order:
        if any(f.verdict == verdict for f in findings):
            return verdict  # type: ignore[return-value]
    return "not_yet_verifiable"
