"""Validated records shared by extraction, review, and verification."""

from datetime import date, datetime
from decimal import Decimal
import re
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, JsonValue, model_validator
from pydantic.types import StringConstraints


NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Verdict = Literal["matched", "potential_mismatch", "needs_review", "not_yet_verifiable"]
TaxMode = Literal["inclusive", "exclusive", "unknown"]
Unit = Literal["monthly", "once"]
PromiseKind = Literal[
    "fixed_price", "promotional_price", "absolute_discount", "waived_fee",
    "cashback", "service_benefit", "other",
]
DiscountBasis = Literal["product_subtotal"]
ComparisonBasis = Literal["base", "gross", "discount"]


def require_decimal_input(value: object) -> object:
    if isinstance(value, bool) or not isinstance(value, (int, str, Decimal)):
        raise ValueError("Use a decimal string, Decimal, or integer for amounts and rates")
    return value


def normalize_currency(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Use a three-letter currency code or the rupee symbol")
    code = value.strip().upper()
    if code == "₹":
        return "INR"
    if not re.fullmatch(r"[A-Z]{3}", code):
        raise ValueError("Use a three-letter currency code or the rupee symbol")
    return code


Currency = Annotated[str, BeforeValidator(normalize_currency)]
Amount = Annotated[
    Decimal, Field(ge=0, max_digits=16, decimal_places=6, allow_inf_nan=False),
    BeforeValidator(require_decimal_input),
]
TaxRate = Annotated[Amount, Field(le=100)]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Case(Record):
    case_id: NonEmpty
    category: NonEmpty | None = None
    label: NonEmpty
    mode: Literal["live", "demo"]
    status: Literal["draft", "reviewed", "verified"] = "draft"
    created_at: datetime
    updated_at: datetime | None = None


class Correction(Record):
    """A revision record. Decimal values are recorded as decimal strings."""

    provenance: Literal["user_corrected"] = "user_corrected"
    field: NonEmpty
    original_value: JsonValue
    corrected_value: JsonValue


class Evidence(Record):
    evidence_id: NonEmpty
    case_id: NonEmpty
    kind: Literal["text", "image", "pdf"]
    source_filename: NonEmpty | None = None
    raw_text: str | None = None
    extracted_text: str | None = None
    ingested_at: datetime | None = None
    source_reported_at: datetime | None = None
    source_reported_date: date | None = None
    provenance: Literal["original", "image_derived"] = "original"
    corrections: tuple[Correction, ...] = ()


class SourceRef(Record):
    evidence_id: NonEmpty
    excerpt: Annotated[str, Field(min_length=1)]
    status: Literal["unverified", "verified_text", "image_derived"] = "unverified"


class ChargeTerms(Record):
    case_id: NonEmpty
    target: NonEmpty | None = None
    amount: Amount | None = None
    currency: Currency | None = None
    unit: Unit | None = None
    tax_mode: TaxMode = "unknown"
    tax_rate: TaxRate | None = None  # Percentage applicable to this line.
    discount_basis: DiscountBasis | None = None
    conditions: tuple[NonEmpty, ...] = ()  # Conditions outside the typed rules.
    source_refs: tuple[SourceRef, ...] = ()
    corrections: tuple[Correction, ...] = ()


class Commitment(ChargeTerms):
    promise_id: NonEmpty
    kind: PromiseKind
    description: NonEmpty
    effective_start: date | None = None
    effective_end: date | None = None  # Inclusive.
    date_basis: Literal["order", "service"] | None = None
    activation_date: date | None = None
    duration_months: Annotated[int, Field(strict=True, gt=0, le=120)] | None = None
    # The regular price uses the same tax basis, with its own stated start and rate.
    post_promo_amount: Amount | None = None
    post_promo_start: date | None = None
    post_promo_tax_rate: TaxRate | None = None
    minimum_subtotal: Amount | None = None
    outcome_due_date: date | None = None

    @model_validator(mode="after")
    def validate_terms(self):
        if self.effective_start and self.effective_end and self.effective_start > self.effective_end:
            raise ValueError("Effective start must be on or before effective end")
        if self.kind == "waived_fee" and self.amount not in (None, Decimal(0)):
            raise ValueError("A waived fee must have zero or unspecified amount")
        return self


class ObservedCharge(ChargeTerms):
    item_id: NonEmpty
    tax_amount: Amount | None = None  # Tax for this line only, never the invoice's total tax.
    period_start: date | None = None
    period_end: date | None = None  # Inclusive.
    order_date: date | None = None
    service_date: date | None = None
    product_subtotal: Amount | None = None  # In the line currency, before the discount.
    prorated: bool | None = None

    @model_validator(mode="after")
    def validate_period(self):
        if self.period_start and self.period_end and self.period_start > self.period_end:
            raise ValueError("Billing period start must be on or before its end")
        return self


class Finding(Record):
    case_id: NonEmpty
    promise_id: NonEmpty
    observed_item_id: NonEmpty | None = None
    verdict: Verdict
    explanation: NonEmpty
    missing_fields: tuple[str, ...] = ()
    source_refs: tuple[SourceRef, ...] = ()
    corrections: tuple[Correction, ...] = ()
    currency: Currency | None = None
    comparison_basis: ComparisonBasis | None = None
    expected_amount: Decimal | None = None
    observed_amount: Decimal | None = None
    # For discounts, a positive delta means less discount was applied than promised.
    # For charges, a positive delta means the observed charge was higher.
    delta: Decimal | None = None
    base_delta: Decimal | None = None
    tax_delta: Decimal | None = None


class CaseEvent(Record):
    case_id: NonEmpty
    event_type: Literal["offer", "activation", "order", "invoice", "analysis"]
    event_date: date | None = None
    evidence_id: NonEmpty | None = None
    narrative: NonEmpty


class ActionDraft(Record):
    case_id: NonEmpty
    language: Literal["en", "ta"]
    text: str
    source_findings: tuple[Finding, ...] = ()
