"""WhatsApp offer screenshot vs a photographed TV invoice (21 Nov 2026 report: compare online didn't work).

Chat: Samsung 55" 4K TV 'around ₹42,500', FREE wall mount and FREE installation.
Bill: TV 36,016.95 + bracket 1,200 + installation 1,500, plus CGST 9% + SGST 9% = 45,685.99.
Expected: TV matches (36,016.95 x 1.18 = 42,500), bracket +1,416 and installation +1,770 = ₹3,186 overcharged.
"""

import os
from decimal import Decimal
from pathlib import Path

import pytest

from pactcheck.compare import purchase, search_links
from pactcheck.ingestion import ingest_file
from pactcheck.reader import join_chat, read_evidence
from pactcheck.summary import answer
from pactcheck.verification import verify

DATA = Path(__file__).parent / "data" / "tv_chat"


def _run(use_aws):
    offer = ingest_file("offer", "chat.webp", (DATA / "whatsapp_offer.webp").read_bytes(), use_aws=use_aws)
    bill = ingest_file("outcome", "bill.webp", (DATA / "tv_invoice.webp").read_bytes(), use_aws=use_aws)
    facts, _ = read_evidence(offer, bill)
    return facts, verify(facts)


def _check(facts, findings):
    names = [c.description for c in facts.commitments]
    assert len(names) == 3, names  # TV, wall mount, installation; no status bar or chat noise
    tv = next(c for c in facts.commitments if c.amount is not None)
    assert tv.amount == Decimal("42500") and "Samsung" in tv.description
    assert sorted(f.delta for f in findings if f.verdict == "potential_mismatch") == [Decimal("1416.00"), Decimal("1770.00")]
    assert answer(findings, facts).headline == "Yes, overcharged ₹3,186.00"
    item = purchase(facts)
    assert item.query == "Samsung 55 inch 4K UHD Smart TV UA55C"
    assert item.paid_each == Decimal("42500.00")
    assert "Samsung+55+inch+4K+UHD+Smart+TV+UA55C" in dict(search_links(item.query))["Flipkart"]


def test_tv_chat_local():
    _check(*_run(False))


@pytest.mark.skipif(os.environ.get("PACTCHECK_AWS_TESTS") != "1", reason="set PACTCHECK_AWS_TESTS=1 to call Textract")
def test_tv_chat_aws():
    _check(*_run(True))


def test_join_chat_makes_one_line_per_message_and_drops_status_bar():
    text = "11:34 ( 4 +=l 89%\nShop\nWe have the TV.\nPrice is ₹500.\n11:30 AM\nAnd FREE\ndelivery!\n11:31 AMV\nMessage"
    assert join_chat(text).splitlines() == ["Shop We have the TV. Price is ₹500.", "And FREE delivery!", "Message"]


def test_join_chat_leaves_other_text_alone():
    text = "Burger - 250\nFries - 100\nTotal: 350"
    assert join_chat(text) == text
