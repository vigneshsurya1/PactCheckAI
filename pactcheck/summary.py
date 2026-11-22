"""The one-line answer to "Were you overcharged?", kept separate from the screen so it can be tested.

Rules, in order:
1. When both documents show a grand total, the answer always states the money difference
   (bill total - quoted total), even when some items still need checking. "Can't tell yet" with
   no number is only for cases with no totals to compare.
2. If every price matches and GST added on top is the whole difference, say exactly that.
3. Otherwise answer from the items: overcharged, wrong item, charged less, or matches.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from .schemas import CaseFacts, Finding
from .verification import rupees, totals_gap


@dataclass
class Answer:
    kind: str  # yes | gst | diff | no | unknown
    style: str  # warn | ok | info
    icon: str
    headline: str
    sub: str
    notes: list[str] = field(default_factory=list)


def item_overcharge(findings: list[Finding]) -> tuple[Decimal, bool]:
    """Total extra paid across items, and whether any part is only a before-GST figure."""
    extra = [f for f in findings if f.verdict == "potential_mismatch" and f.delta is not None and f.delta > 0]
    return sum((f.delta for f in extra), Decimal(0)), any(f.delta_basis == "before_tax" for f in extra)


def answer(findings: list[Finding], facts: CaseFacts | None) -> Answer:
    total, partial = item_overcharge(findings)
    unclear = [f for f in findings if f.verdict == "needs_review"]
    mismatches = [f for f in findings if f.verdict == "potential_mismatch"]
    different = [f for f in findings if f.feature_diffs]
    diff = (facts.bill_total - facts.offer_total
            if facts is not None and facts.offer_total is not None and facts.bill_total is not None else None)
    gap = totals_gap(facts, findings) if facts is not None else None

    # "The difference is GST added on top" only when the bill visibly adds GST; otherwise an unexplained
    # difference must not be blamed on GST (e.g. a "free" service billed as its own line).
    gst_on_bill = facts is not None and any(c.tax_mode == "exclusive" or c.tax_rate for c in facts.charges)
    if (diff is not None and diff > 0 and not mismatches and unclear and gst_on_bill
            and all(f.question == "tax_basis" for f in unclear)):
        rates = {c.tax_rate for c in facts.charges if c.tax_rate} if facts is not None else set()
        rate = f" ({next(iter(rates)).normalize()}%)" if len(rates) == 1 else ""
        result = Answer("gst", "warn", "⚠️", f"You paid {rupees(diff)} more than quoted",
                        f"Every price matches. The difference is GST{rate} added on top. The quote doesn't say "
                        "whether its prices included GST, so ask the seller.")
    elif diff is not None and diff > 0:
        sub = ("The bill total is that much more than the quoted total. Ask the seller to fix it."
               if not gap or gap[1] <= 0 else
               f"The bill total is {rupees(diff)} more than the quoted total. The items below explain "
               f"{rupees(gap[1])}; check the bill for the rest.")
        result = Answer("yes", "warn", "⚠️", f"Yes, overcharged {rupees(diff)}", sub)
    elif diff is not None and diff <= 0 and not different:
        # Both totals are known and the bill is not higher: the money answer is "no", whatever the
        # line-by-line view shows (a bill discount, items priced differently but the same total).
        result = (Answer("no", "ok", "✅", f"No, you paid {rupees(-diff)} less than quoted",
                         "The bill total is lower than the quoted total.") if diff < 0 else
                  Answer("no", "ok", "✅", "No, not overcharged", "The bill total matches the quoted total."))
    elif total > 0:
        result = Answer("yes", "warn", "⚠️", f"Yes, overcharged {rupees(total)}",
                        "You paid more than promised" + (" (before GST)" if partial else "") + ". Ask the seller to fix it.")
    elif different:
        d = different[0].feature_diffs[0]
        result = Answer("diff", "warn", "⚠️", "Not overcharged, but wrong item",
                        f"Promised {d.promised}, billed {d.billed}. Ask the seller to fix it." if len(different) == 1
                        else f"{len(different)} items differ from the promise. Ask the seller to fix it.")
    elif diff is not None and diff < 0:
        result = Answer("no", "ok", "✅", f"No, you paid {rupees(-diff)} less than quoted",
                        "The bill total is lower than the quoted total.")
    elif mismatches:  # only under-charges
        less = sum((abs(f.delta) for f in mismatches if f.delta is not None), Decimal(0))
        result = Answer("no", "ok", "✅", f"No, you paid {rupees(less)} less", "The bill is lower than promised.")
    elif diff is not None and diff == 0:
        result = Answer("no", "ok", "✅", "No, not overcharged", "The bill total matches the quoted total.")
    elif not unclear and any(f.verdict == "matched" for f in findings):
        result = Answer("no", "ok", "✅", "No, not overcharged", "Your bill matches the promise.")
    else:
        result = Answer("unknown", "info", "🔎", "Can't tell yet",
                        "Some details are missing." if unclear else "This bill doesn't cover the promise yet.")
    if result.kind == "yes" and different:
        result.notes.append(f"{len(different)} item(s) also differ from the promise.")
    if result.kind not in ("unknown", "gst") and unclear:
        result.notes.append(f"{len(unclear)} item(s) need more info.")
    return result
