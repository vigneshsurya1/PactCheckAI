# PactCheck AI · Five-slide submission outline

## 1. The promise is in a chat. The charge is in a bill.

- A customer gets a broadband offer over WhatsApp or SMS, then receives an invoice with different wording, taxes, and dates.
- An online shopper sees “free delivery,” then has to check whether the receipt honored it.
- Customers need to know what they can verify before contacting support.

**Visual** · Put the synthetic Tanglish offer and the November plan line side by side.

## 2. Check the promise against the evidence

- Paste text or upload a screenshot or PDF. Review and correct the extracted amounts, dates, and terms.
- PactCheck shows a verdict, any supported difference, and exact source excerpts where available.
- The promise ledger tracks commitments independently. An editable English or Tamil draft gives the customer a next step.

**Visual** · Use one result card with its highlighted offer and invoice excerpts.

## 3. Three cases, one workflow

| Synthetic case | What the user sees |
| --- | --- |
| Broadband promotion | ₹118.00 potential mismatch, comprising ₹100.00 base difference and ₹18.00 tax difference |
| Shopping delivery waiver | ₹49.00 potential mismatch on the delivery line |
| Valid broadband invoice | Matched, with a ₹0.00 difference |

**Visual** · Use the three verdict cards in this order. Keep the offline fixture label visible.

## 4. AI extracts. People review. Python verifies.

- The OpenAI adapter extracts structured terms with consent. Manual entry is available offline.
- Pydantic validates the records. The Python verifier checks eligibility, dates and tax basis, then calculates supported differences using Decimal.
- **Observed offline results** · 10/10 labelled verifier cases passed using structured synthetic inputs. The full automated suite passed 114 tests.
- **Live extraction accuracy and paired LLM baseline** · Not yet measured.

**Visual** · Evidence → structured extraction → editable review → Python verdict → source-backed result.

## 5. Scope, limitations, and next validation

- Verified scope is broadband and online shopping. INR is supported. Monthly comparisons require a full calendar month.
- Ambiguous tax, missing dates, and conflicting offers can require review. Image-derived excerpts can require a text transcription.
- The live validation priority is measuring extraction on English, Tamil, and Tanglish samples and running the paired benchmark with approval.
- The demo runs locally using synthetic data. Shared use requires a separate decision on deployment, access and API spending.

**Visual** · Show the scope beside a “Needs review” example or the forecast withholding message.
