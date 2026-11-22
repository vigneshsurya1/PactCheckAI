"""Editable support drafts built only from verified findings. Nothing is sent anywhere.

Wording rules: polite, conditional, no legal threats, no refund promises, no amount that
the verifier did not calculate.
"""

from __future__ import annotations

from .schemas import CaseFacts, Finding
from .verification import rupees

ITEMS = {
    "en": {"plan": "Plan charge", "installation": "Installation fee", "delivery": "Delivery fee",
           "discount": "Discount", "product": "Product price", "other": "Charge"},
    # "கட்டணம்" (charge) is used for bill lines; "வரி" is kept for tax only, because it also
    # means "line" in Tamil and would be ambiguous.
    "ta": {"plan": "திட்டக் கட்டணம்", "installation": "நிறுவல் கட்டணம்", "delivery": "டெலிவரி கட்டணம்",
           "discount": "தள்ளுபடி", "product": "பொருளின் விலை", "other": "கட்டணம்"},
}

BASIS = {
    "en": {"tax_inclusive": "including tax", "before_tax": "before tax", "discount": "", "as_printed": "", None: ""},
    "ta": {"tax_inclusive": "ஜிஎஸ்டி உட்பட", "before_tax": "வரிக்கு முந்தைய தொகை", "discount": "", "as_printed": "", None: ""},
}

QUESTIONS = {
    "en": {
        "activation_date": "Could you confirm the date my service was activated?",
        "tax_basis": "Could you confirm whether the offered price includes GST?",
        "tax_rate": "Could you confirm the tax rate that applies to this charge?",
        "conflict": "I received two different written offers for this charge. Could you confirm which offer applies to my account?",
        "combined_period": "Could you share a month-by-month breakdown of this combined charge?",
        "partial_period": "Could you explain how this charge was calculated for a partial billing period?",
        "billing_period": "Could you confirm the billing period for this charge?",
        "order_date": "Could you confirm the order date so the offer's validity can be checked?",
        "observed_amount": "Could you confirm the amount billed for this charge?",
        "promised_amount": "Could you confirm the price that was offered for this charge?",
        "subtotal": "Could you confirm the product subtotal used for this order?",
        "line_match": "Could you clarify which bill line corresponds to this offer?",
        "currency": "Could you confirm the currency of this charge?",
        "unsupported": "Could you clarify how this promise is reflected on my bill?",
    },
    "ta": {
        "activation_date": "எனது சேவை செயல்படுத்தப்பட்ட தேதியை உறுதிப்படுத்த முடியுமா?",
        "tax_basis": "சலுகையில் சொல்லப்பட்ட விலையில் ஜிஎஸ்டி சேர்க்கப்பட்டுள்ளதா என்பதை உறுதிப்படுத்த முடியுமா?",
        "tax_rate": "இந்தக் கட்டணத்திற்குப் பொருந்தும் வரி விகிதத்தை உறுதிப்படுத்த முடியுமா?",
        "conflict": "இந்தக் கட்டணத்திற்கு இரண்டு வெவ்வேறு எழுத்துப்பூர்வச் சலுகைகள் கிடைத்தன. எனது கணக்கிற்கு எந்தச் சலுகை பொருந்தும் என்பதை உறுதிப்படுத்த முடியுமா?",
        "combined_period": "இந்த ஒருங்கிணைந்த கட்டணத்தை மாதவாரியாகப் பிரித்துக் காட்ட முடியுமா?",
        "partial_period": "பகுதி பில்லிங் காலத்திற்கு இந்தக் கட்டணம் எப்படிக் கணக்கிடப்பட்டது என்பதை விளக்க முடியுமா?",
        "billing_period": "இந்தக் கட்டணத்தின் பில்லிங் காலத்தை உறுதிப்படுத்த முடியுமா?",
        "order_date": "சலுகை பொருந்துமா எனச் சரிபார்க்க, ஆர்டர் தேதியை உறுதிப்படுத்த முடியுமா?",
        "observed_amount": "இந்தக் கட்டணத்திற்கு வசூலிக்கப்பட்ட தொகையை உறுதிப்படுத்த முடியுமா?",
        "promised_amount": "இந்தக் கட்டணத்திற்குச் சலுகையில் சொல்லப்பட்ட விலையை உறுதிப்படுத்த முடியுமா?",
        "subtotal": "இந்த ஆர்டரின் பொருள் மொத்தத் தொகையை உறுதிப்படுத்த முடியுமா?",
        "line_match": "இந்தச் சலுகை பில்லில் எந்தக் கட்டணத்துடன் தொடர்புடையது என்பதைத் தெளிவுபடுத்த முடியுமா?",
        "currency": "இந்தக் கட்டணத்தின் நாணயத்தை உறுதிப்படுத்த முடியுமா?",
        "unsupported": "இந்த வாக்குறுதி எனது பில்லில் எப்படிப் பிரதிபலிக்கிறது என்பதைத் தெளிவுபடுத்த முடியுமா?",
    },
}

TEXT = {
    "en": {
        "hello": "Hello,",
        "intro": "My bill doesn't match your offer. Please check:",
        "intro_review": "I need a few details about my bill:",
        "mismatch": "{heading}: offered {expected}{basis}, billed {observed} ({delta} {word}).",
        "discount": "{heading}: offered {expected} off, got {observed} off ({delta} short).",
        "free": "{heading}: offered free, billed {observed}.",
        "feature": "{heading}: offered {promised}, billed {billed}.",
        "extra": "{heading}: not in the offer, billed {observed}.",
        "gift": "{heading}: offered free, not on the bill. Please confirm it is included.",
        "more": "extra", "less": "less",
        "close": "Please correct the bill. Thank you.",
        "none": "My bill matches your offer. Thank you.",
        "thanks": "Thank you.",
    },
    "ta": {
        "hello": "வணக்கம்,",
        "intro": "எனது பில் உங்கள் சலுகையுடன் பொருந்தவில்லை. தயவுசெய்து சரிபார்க்கவும்:",
        "intro_review": "எனது பில் தொடர்பாக சில விவரங்கள் தேவை:",
        "mismatch": "{heading}: சலுகை {expected}{basis}, பில் {observed} ({delta} {word}).",
        "discount": "{heading}: சலுகை {expected} தள்ளுபடி, கிடைத்தது {observed} ({delta} குறைவு).",
        "free": "{heading}: சலுகையில் இலவசம், பில்லில் {observed}.",
        "feature": "{heading}: சலுகையில் {promised}, பில்லில் {billed}.",
        "extra": "{heading}: சலுகையில் இல்லை, பில்லில் {observed}.",
        "gift": "{heading}: சலுகையில் இலவசம், ஆனால் பில்லில் இல்லை. இது வழங்கப்படும் என உறுதிப்படுத்தவும்.",
        "more": "கூடுதல்", "less": "குறைவு",
        "close": "பில்லைச் சரிசெய்து தரவும். நன்றி.",
        "none": "எனது பில் உங்கள் சலுகையுடன் பொருந்துகிறது. நன்றி.",
        "thanks": "நன்றி.",
    },
}


def build_draft(facts: CaseFacts, findings: list[Finding], language: str) -> str:
    """A short message listing only what needs action. Nothing is sent anywhere."""
    text = TEXT[language]
    promises = {c.promise_id: c for c in facts.commitments}
    lines: list[str] = []
    mismatch = False
    for finding in findings:
        promise = promises.get(finding.promise_id)
        if finding.charge_only:
            mismatch = True
            lines.append("• " + text["extra"].format(heading=finding.label, observed=rupees(finding.observed)))
            continue
        if promise is None:
            continue
        heading = (promise.description if (promise.item in ("product", "other") or promise.detail) and promise.description
                   else ITEMS[language][promise.item])
        for diff in finding.feature_diffs:
            mismatch = True
            lines.append("• " + text["feature"].format(heading=heading, promised=diff.promised, billed=diff.billed))
        if (finding.verdict == "not_yet_verifiable" and promise.kind == "waived_fee" and promise.item == "product"
                and "(not included)" not in promise.description):
            lines.append("• " + text["gift"].format(heading=promise.description))  # a promised free gift
            continue
        if finding.verdict not in ("potential_mismatch", "needs_review"):
            continue
        if finding.verdict == "needs_review":
            lines.append(f"• {heading}: " + QUESTIONS[language].get(finding.question or "", QUESTIONS[language]["unsupported"]))
            continue
        mismatch = True
        if promise.kind == "waived_fee" and "(not included)" in promise.description:
            # "Insurance: Not Included" — it wasn't part of the deal, so it was added on, not "offered free"
            label = promise.description.replace("(not included)", "").strip()
            lines.append("• " + text["extra"].format(heading=label, observed=rupees(finding.observed)))
        elif promise.kind == "waived_fee":
            lines.append("• " + text["free"].format(heading=heading, observed=rupees(finding.observed)))
        elif finding.delta_basis == "discount":
            lines.append("• " + text["discount"].format(heading=heading, expected=rupees(finding.expected),
                                                        observed=rupees(finding.observed), delta=rupees(abs(finding.delta))))
        else:
            basis = BASIS[language][finding.delta_basis] if finding.delta_basis == "before_tax" else ""
            lines.append("• " + text["mismatch"].format(
                heading=heading, expected=rupees(finding.expected), basis=f" {basis}" if basis else "",
                observed=rupees(finding.observed), delta=rupees(abs(finding.delta)),  # type: ignore[arg-type]
                word=text["more"] if finding.delta > 0 else text["less"]))  # type: ignore[operator]
    lines = list(dict.fromkeys(lines))  # the same question once
    if not lines:
        return text["hello"] + "\n\n" + text["none"]
    intro = text["intro"] if mismatch else text["intro_review"]
    body = intro + "\n" + "\n".join(lines)
    return "\n\n".join([text["hello"], body, text["close"] if mismatch else text["thanks"]])
