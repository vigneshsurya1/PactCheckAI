# PactCheck AI

**Did you pay what you were promised?** PactCheck compares a seller's promise (a WhatsApp chat, a handwritten
estimate, a quotation PDF) with the bill you were given, and tells you in one line whether you were overcharged,
by how much, and why.

**Live demo:** https://52-27-83-104.sslip.io (public sample-data demo; runs until the hackathon AWS account ends, around 23–24 Nov 2026)

![Flow: Add → Review → Result](https://img.shields.io/badge/flow-Add%20%E2%86%92%20Review%20%E2%86%92%20Result-0b7a6f) ![Tests](https://img.shields.io/badge/automated%20tests-335%20passing-15803d) ![Money](https://img.shields.io/badge/money%20maths-Python%20Decimal%2C%20never%20AI-1d4ed8)

## The problem

In India most purchases start with a promise that is not a formal quote: *"₹41,300 including GST, free wall mount
and installation"* on WhatsApp, or a handwritten slip at a shop counter. The bill then adds GST on top, charges
the "free" delivery, swaps a 16 GB laptop for an 8 GB one, or quietly drops a promised discount. Most people never
check, because comparing a scrawled note with a GST invoice is tedious and confusing.

## What PactCheck does

1. **Add** the promise and the bill: photo, screenshot, PDF or pasted text, in any combination.
2. **Review** what was read. Every value shows the exact line it came from; fix anything, leave unknowns empty.
3. **Result:** a plain answer and the evidence.
   - *"Yes, overcharged ₹1,749"*: insurance marked "Not Included" was billed ₹1,499, "free" delivery ₹250.
   - *"Not overcharged, but wrong item"*: 16 GB promised, 8 GB billed; Max model promised, Mini billed.
   - *"You paid ₹20.50 more than quoted"*: every price matches; the difference is 5% GST added on top.
   - *"Free gift, not on bill"*: shown honestly as something to confirm, **never** as an accusation.

Then: a ready-to-send message to the seller in **English or Tamil**, **Share on WhatsApp**, **Compare online**
(Amazon/Flipkart/Google Shopping search for the billed product), dark/light mode, and one-tap sample cases.

## Measured accuracy

Every number below comes from test sets with an answer key, run automatically (`python -m pytest`).
"AWS" uses Amazon Textract to read photos; "local" uses the built-in offline reader (what the public demo uses).

| Test set | What it covers | Local | AWS |
|---|---|---|---|
| 20 user-made sets (26–45) | extra charges, capacity/warranty/weight/material swaps, free gifts, a correct bill | **20/20** | **20/20** |
| 20 user-made sets (06–25) | delivery/installation billed, RAM, jars, router model, pack, size, warranty, colour | **19/20** | **20/20** |
| 10 mixed-input cases | WhatsApp/SMS text, photos and PDFs in every combination | **10/10** | **10/10** |
| 8 discount cases | flat ₹ and % discounts, coupons, discount before GST, unpromised discounts | **8/8** | **8/8** |
| 6 cross-domain PDF pairs | SaaS, car dealer, modular kitchen, banquet, diagnostics, holiday | **6/6** | – |
| Retail PDFs, handwritten photos, broadband/shopping benchmark | | **5/5 · 5/5 · 10/10** | – |

The one local miss: the offline reader cannot read the handwritten word "Warranty" on one slip, and PactCheck
does not guess what an unlabelled "2 Years" means. Reading it with AWS gets it right.

## How it works: AI reads, Python decides

```mermaid
flowchart LR
  A[Promise: chat / slip / PDF] --> R[Reading<br/>Textract or offline OCR<br/>PDF table reader]
  B[Bill: photo / PDF / text] --> R
  R --> S[Structured facts<br/>items, prices, GST, free items, details<br/>each with its source line]
  S --> U[User review<br/>edit or confirm]
  U --> V[Python verifier<br/>Decimal maths, tested rules]
  V --> O[Answer + evidence<br/>EN/Tamil message, WhatsApp, compare online]
```

- **Reading** turns images and PDFs into text and tables (Amazon Textract for photos and handwriting, or RapidOCR
  offline; PyMuPDF for PDF tables).
- **Understanding** is a tested rule engine for Indian bills: GST included / added / split as CGST+SGST, "No GST"
  estimates, discounts, EMI lines, free and "not included" items, and product details (RAM, size, colour, mAh, …).
- **Verification** is plain Python with `Decimal` and `ROUND_HALF_UP`. No AI model ever computes a rupee amount.

### Why you can trust the answer

- **Every value is traceable** to a quoted line from your document, and your edits are marked as corrections.
- **Unknown is never zero.** No GST rate is assumed. Missing evidence gives "Can't tell yet" plus what to check.
- **No false accusations.** A free gift missing from an invoice is "please confirm", not "fraud"; the 4 control
  and "needs verification" cases in the test sets above all pass.
- **Totals first.** When both documents show a total, the headline is bill total − quoted total, and any amount
  the items don't explain is shown openly.

## Privacy

- On your computer the app runs offline by default. AWS reading is a visible switch, and the screen says exactly
  what is sent to Amazon Textract (photos and scans only).
- ChatGPT reading (OpenAI) is an optional switch. ChatGPT only reads the documents; every amount it reports is
  checked against the document text, and all maths stays in the tested Python rules. Locally it is off by default.
- The public demo reads with ChatGPT by default (the switch is visible and the screen says documents go to
  OpenAI), with the offline reader as fallback. Its spend is capped at 300 reads a day for the server and 15 per
  visitor. The key stays in a root-only file on the server, never in the code.
- Nothing is sent to the seller: messages are drafts you copy or open in WhatsApp yourself.

## Run it on Windows

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open http://localhost:8501. Optional AWS reading: put credentials in `%USERPROFILE%\.aws\credentials` and the switch
appears on the first screen. Tests: `.\.venv\Scripts\python.exe -m pytest -q` (add `$env:PACTCHECK_AWS_TESTS = "1"`
to include the AWS reading tests).

## Project layout

| Path | What it is |
|---|---|
| `app.py`, `pactcheck/ui.py`, `style.css`, `dark.css` | Streamlit app: 3 steps, gallery, dark mode |
| `pactcheck/ingestion.py`, `ocr.py`, `cloud.py`, `pdftables.py` | Reading: files, offline OCR, Textract, PDF tables |
| `pactcheck/reader.py`, `features.py` | Understanding: promises, bill lines, GST, details |
| `pactcheck/verification.py`, `summary.py` | Python verifier and the one-line answer |
| `pactcheck/drafts.py`, `compare.py` | English/Tamil seller message, Compare online |
| `tests/` | 335 automated tests and the labelled photo/PDF sets |
| `docs/ENGINEERING_NOTES.md` | Detailed notes on every rule and fix |
| `docs/original_plan/` | The first (Codex) plan and PRD, kept for history; this build replaced it |

## Limits

- Guidance, not legal advice. A difference can be an honest billing mistake.
- Tuned for Indian retail, services and broadband bills in English (with some Tanglish/Tamil words). Very messy
  handwriting and Tamil script in images are not read reliably; the Review step lets you correct anything.
- The Tamil message should be reviewed by a native speaker.
- Finished results are kept for up to a day so the browser's Back button works (local temp folder, or the demo server).
