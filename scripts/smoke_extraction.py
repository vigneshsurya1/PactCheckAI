"""Explicitly opt in to a live request using only synthetic evidence."""

import argparse

from pactcheck.extraction import ExtractionError, extract_evidence
from pactcheck.ingestion import ingest_text


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-paid-api-call", action="store_true")
    args = parser.parse_args()
    if not args.allow_paid_api_call:
        parser.error("A live smoke test requires --allow-paid-api-call.")

    offer = ingest_text("synthetic", "Sir ₹499 mattum + GST per month, first 3 months. Active from 1 Nov 2026.")
    invoice = ingest_text("synthetic", "1–30 Nov 2026. Plan ₹599 before GST. GST on plan 18%, ₹107.82.")
    try:
        review = extract_evidence(offer, invoice)
    except ExtractionError as error:
        raise SystemExit(str(error)) from None
    if not any(promise.amount == 499 for promise in review.commitments):
        raise SystemExit("Synthetic offer amount did not match.")
    if not any(charge.amount == 599 for charge in review.charges):
        raise SystemExit("Synthetic invoice amount did not match.")
    print("Live synthetic extraction returned the expected offer and invoice amounts.")


if __name__ == "__main__":
    main()
