"""Build editable support drafts from Python findings."""

from typing import Literal

from pactcheck.case_results import LedgerEntry
from pactcheck.schemas import ActionDraft
from pactcheck.verification import grounded


Language = Literal["en", "ta"]

LABELS = {
    "en": {
        "plan": "Broadband plan", "installation": "Installation fee", "delivery": "Delivery fee",
        "discount": "Product discount", "other": "Charge under review",
        "gross": "including tax", "base": "before tax", "discount_basis": "on the product subtotal",
    },
    "ta": {
        "plan": "இணையத் திட்டம்", "installation": "நிறுவல் கட்டணம்", "delivery": "விநியோகக் கட்டணம்",
        "discount": "பொருள் தள்ளுபடி", "other": "பரிசீலனையில் உள்ள கட்டணம்",
        "gross": "வரியுடன்", "base": "வரிக்கு முன்", "discount_basis": "பொருட்களின் கூட்டுத்தொகையில்",
    },
}


def _line(entry: LedgerEntry, language: Language) -> str:
    finding = entry.finding
    labels = LABELS[language]
    label = labels[entry.promise.target] if entry.promise.target in {"plan", "installation", "delivery", "discount"} else labels["other"]
    if finding.verdict == "not_yet_verifiable":
        detail = (
            "Could you share the relevant record when it is available?"
            if language == "en" else
            "சம்பந்தப்பட்ட ஆவணம் கிடைக்கும்போது அதைப் பகிர முடியுமா?"
        )
    elif finding.verdict == "needs_review" or not grounded(finding.source_refs):
        if "activation_date" in finding.missing_fields:
            detail = (
                "Could you confirm the service activation date?"
                if language == "en" else
                "சேவை செயல்படுத்தப்பட்ட தேதியை உறுதிப்படுத்த முடியுமா?"
            )
        else:
            detail = (
                "Could you clarify which terms and charges apply to this item?"
                if language == "en" else
                "இந்த உருப்படிக்கு எந்தச் சலுகை விதிகளும் கட்டணங்களும் பொருந்தும் என்பதைத் தெளிவுபடுத்த முடியுமா?"
            )
    elif finding.verdict == "matched":
        detail = (
            "The comparable amounts in the written offer and bill agree."
            if language == "en" else
            "எழுத்துப்பூர்வச் சலுகையிலும் ரசீதிலும் ஒப்பிடக்கூடிய தொகை பொருந்துகிறது."
        )
    elif (
        finding.comparison_basis is not None and finding.delta is not None
        and finding.expected_amount is not None and finding.observed_amount is not None
    ):
        detail = _difference(entry, language)
    else:
        detail = (
            "Could you compare this line with the written offer and correct it if needed?"
            if language == "en" else
            "இந்த வரியை எழுத்துப்பூர்வச் சலுகையுடன் ஒப்பிட்டுத் தேவைப்பட்டால் திருத்த முடியுமா?"
        )
    return f"{label}\n{detail}"


def _difference(entry: LedgerEntry, language: Language) -> str:
    finding = entry.finding
    labels = LABELS[language]
    basis = labels["discount_basis" if finding.comparison_basis == "discount" else finding.comparison_basis]
    expected = f"₹{finding.expected_amount:,.2f}"
    observed = f"₹{finding.observed_amount:,.2f}"
    difference = f"₹{finding.delta.copy_abs():,.2f}"
    if language == "en":
        detail = (
            f"Based on the written offer and the corresponding line on the bill, I expected "
            f"{expected} {basis} and the bill shows {observed}, a difference of {difference}. "
            "Could you review this line and correct it if needed?"
        )
    else:
        detail = (
            f"எழுத்துப்பூர்வச் சலுகையையும் ரசீதிலுள்ள சம்பந்தப்பட்ட வரியையும் ஒப்பிட்டபோது, "
            f"{basis} எதிர்பார்த்த தொகை {expected}; ரசீதில் {observed} உள்ளது. வேறுபாடு {difference}. "
            "இந்த வரியைச் சரிபார்த்து, தேவைப்பட்டால் திருத்த முடியுமா?"
        )
    return detail


def support_draft(case_id: str, ledger: tuple[LedgerEntry, ...], language: Language) -> ActionDraft:
    opening, closing = ("Hello,", "Thank you.") if language == "en" else ("வணக்கம்,", "நன்றி.")
    supported = tuple(entry for entry in ledger if entry.case_id == case_id)
    text = "\n\n".join((opening, *(_line(entry, language) for entry in supported), closing))
    return ActionDraft(
        case_id=case_id, language=language, text=text,
        source_findings=tuple(entry.finding for entry in supported),
    )
