# PactCheck

**Check if your bill matches what the seller promised in three simple steps.**

PactCheck helps anyone check whether a seller's written or texted offer matches what they were charged. It reads screenshots, photos and PDFs, and also accepts typed or pasted text. You check the details it found, then see what was promised, what was charged, and any difference the evidence supports. If something is missing, PactCheck tells you exactly what to look for next. The prototype covers broadband bills and online shopping receipts.

**Runs 100% on your computer.** There's no AI service and no internet upload. Text is read from images with a local OCR engine (RapidOCR/ONNX), and every amount and verdict comes from fixed, tested Python rules.

## The three steps

1. **Add your documents**: upload a photo, screenshot or PDF (max 8 MB, 3 pages), or type or paste the text. Three examples are available if you have no documents to hand.
2. **Check the details**: PactCheck shows what it found as simple cards ("What is it about?", "Amount (₹)", "GST added on top / already included / not mentioned"). Each card shows the exact sentence it came from. Fix anything wrong and leave unknowns empty. Changes are marked as your corrections.
3. **See your result**: a single clear headline ("You were charged ₹118.00 more than promised", "Your bill matches", or "We need a little more information"), Promised / Charged / Difference for each item, how it was worked out, what to check next, and a ready-to-copy message to customer care in English or Tamil. Nothing is sent for you.

## Run it on Windows

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Run it from this folder so `.streamlit/config.toml` (8 MB limit, theme) applies. Then open http://localhost:8501. The first photo takes a few extra seconds while the OCR model loads.

## Optional: read photos with AWS Textract

Local reading is the default and works offline. For handwritten slips and phone photos, switch on **Read photos with AWS Textract** on the first screen. It appears only when AWS credentials are set up on this computer (`%USERPROFILE%\.aws\credentials`, or environment variables). Textract only reads the text. It extracts the invoice items, GST and totals, and all the maths is still done by the Python checker. Text PDFs and typed text always stay on the computer. If AWS fails or the credentials expire, the app reads locally and says so. It doesn't use Bedrock or GPUs. The region is `AWS_REGION`, the profile's region, or `us-west-2`.

When both documents show a grand total, the result headline is **bill total − quoted total**. The items underneath explain it, and any amount they don't explain is shown as "Not explained by any item".

Photo cases with Textract (observed 21 Nov 2026): **7/7**. These are the furniture slip (+₹25,750, plus a repeated-GST-line warning), the TV estimate vs the Croma receipt (+₹9,000), and the five handwritten-style quotes. Run the opt-in check, which costs a few Textract pages:

```powershell
$env:PACTCHECK_AWS_TESTS = "1"; .\.venv\Scripts\python.exe -m pytest -q tests/test_aws_cases.py
```

## Tests and measurement

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pactcheck.benchmark
```

- **150 tests pass, 8 skipped** (observed 21 Nov 2026; the 8 skipped call AWS Textract and pass with `PACTCHECK_AWS_TESTS=1`, also observed).
- **Compare online** (Result page, `pactcheck/compare.py`): shows what you paid for the main billed product (GST included), with one-tap Amazon, Flipkart and Google Shopping searches. If you type a listing's price, Python says "Cheaper on <site> by ₹X (p%)" or "Good price: ₹X less than <site>". PactCheck does not fetch prices: shops have no free price feed, scraping breaks their terms, and items like sofas have no model number to match, so the user picks a listing that is the same product. Only the search words are sent, and only when the user taps a shop.
- CGST and SGST printed on separate lines are added together (9% + 9% = 18%).
- **Search words** for Compare online are cleaned for shop search: codes, amounts, GST words and OCR debris are dropped, `55"` becomes "55 inch", model codes split by OCR are rejoined ("UA 55C" → "UA55C"), at most 10 words. Tested on TVs, ACs, phones, fridges, sofas, jewellery and routers. Checked in the browser: with the cleaned words Flipkart lists Samsung 55-inch 4K TVs; with the raw OCR words it led with another brand.
- **Leaving the page keeps the result**: some browsers (including the Claude app's browser pane) open shop links in the same tab. Each finished check is saved to this computer's temp folder (`pactcheck_cases`) under a random id in the address (`?case=…`), so Back restores the result. Files are deleted on "New check" and after a day; nothing is uploaded. Checked in the browser: Result → Amazon → Back showed the same result.
- **Discount cases: 8/8 local, 8/8 AWS** (`python -m pactcheck.discount_cases -v`): bill discounts (MRP minus discount, a Disc% column, a coupon, an unpromised extra discount) and promised discounts (flat ₹, 10% and 15%, before GST, left off the bill). First run was 3/8; fixes: "₹50,000 + GST" was taken as a minimum order and the price dropped; "₹2,499 after discount (MRP ₹3,200)" is the price; % discounts are worked out in Python on the quoted prices; an unpromised bill discount lowers a one-product price; "Total … (incl. GST)" applies to the lines above it; a promised discount comes off the quote total (before GST for "+ GST" prices); and "6:40 PM" in a chat timestamp is no longer read as "per month".
- **Mixed-input cases: 10/10 local, 10/10 AWS** (`python -m pactcheck.mixed_cases -v`, add `--aws` for Textract): pasted WhatsApp/SMS text, photo-style images and PDFs in every combination for promise and bill; overcharged, not overcharged, paid less, GST added and wrong item. First run was 8/10 on each; the fixes: "No GST" on a heading line, one GST line covering several bill lines, "01/10/2026 to 31/10/2026" as one billing period and dashed dates, an "Activation date:" line, PDF soft hyphens, and using the plain-text reading of a bill when Textract's invoice reader drops rows or misreads the total.
- **Weights are not counts**: Compare online splits the price paid only across a count (4 pcs, 2 nos), never across a weight or measure (30 g, 2.5 kg, 3 L). A 30 g gold chain at ₹2,97,859.52 is one chain, not 30 items at ₹9,928.65 (`tests/test_jewellery.py`).
- **₹ read as a digit**: OCR sometimes reads ₹ as a leading 7 or 2 (₹3,61,840 → 73,61,840). The bill total is corrected only when the printed subtotal proves it (GST is at most 28%, so a total above subtotal + 30% is impossible). "Total CGST" lines are never taken as the bill total.
- **"NO GST" estimates**: wording such as "NO GST (GST Exempt / Not charged)", "non-GST" or "tax free" means the quoted prices are final. A handwritten grocery estimate (₹1,160, no GST) vs a tax invoice adding 18% (₹1,368.80) gives "Yes, overcharged ₹208.80" (rice +₹99, oil +₹52.20, dal +₹57.60), locally and with AWS (`tests/test_kirana.py`). Quotes laid out as a table (Qty and Rate/Amount headings) are also read with Textract's invoice reader; chats and notes are not. Shop and customer address lines are ignored.
- **Chat screenshots** (WhatsApp/SMS): wrapped lines are joined into one line per message, the phone status bar is dropped, a price sentence without a product ("The rough estimate is around ₹42,500") takes the product from the sentence before, and "FREE wall mount and FREE installation" gives two promises. Regression: `tests/test_tv_chat.py` (TV matches ₹42,500; wall mount +₹1,416 and installation +₹1,770 = ₹3,186), local and AWS.
- **249 tests pass, 31 skipped** (observed 22 Nov 2026, latest run); the 31 skipped tests call AWS Textract and pass with `PACTCHECK_AWS_TESTS=1`.
- **The headline answer** ("Were you overcharged?") lives in `pactcheck/summary.py` and is tested on its own. When both documents show a grand total it always states the money difference; "Can't tell yet" appears only when there are no totals to compare. If every price matches and the gap is GST the quote never mentioned, it says so (restaurant note ₹410 vs bill ₹430.50 with 5% GST: "You paid ₹20.50 more than quoted").
- Earlier suite notes: They cover the verifier rules, the ten labelled synthetic cases T01–T10, OCR-style text, receipt formats, file rejection, and two real photos (`tests/data`): a handwritten shop estimate (TV ₹42,000 incl. GST plus a free soundbar, bracket and installation) and a printed itemised receipt (₹51,000). They are read as overcharged by ₹9,000 (TV +₹3,500, soundbar +₹3,500, bracket +₹1,200, installation +₹800). Address, GSTIN, invoice number, date and payment lines are ignored.
- **Itemised PDF quotes vs invoices:** tables are read cell by cell. Each quoted item is paired with its billed item, GST is worked out from the document totals, and billed items that the quote never listed are flagged as extra charges. Quantity, unit rate, brand, material grade and IS standard changes are shown as differences.
- **Cross-domain cases: 5/5** (`python -m pactcheck.domain_cases`): SaaS seats (+₹1,47,500), car on-road price (+₹71,500), modular kitchen (+₹14,750 plus Blum→Hettich and BWP→MR downgrades), hotel banquet (+₹99,120), diagnostics (+₹2,250). Each quote checked against itself gives no overcharge (false-alarm guard).
- **Retail quotation cases: 5/5** (`python -m pactcheck.five_cases`).
- **Local reader benchmark: 10/10** labelled cases correct end to end (text → reader → verifier).
- Tested in the browser: an offer screenshot and a receipt screenshot (PNG) were read by OCR in about 7 seconds and gave the correct ₹49.00 result. A scanned, slightly tilted PDF bill gave the correct ₹118.00 result (tested in Python). Editing an amount recalculated the result and showed the correction. The layout was checked at phone width (375 px).

## How the checking works

- One promise is compared with one bill line for the same item. Empty means unknown, never zero.
- No default GST rate. A rate is used only when the offer or the bill states it.
- Monthly prices need one full calendar-month bill. There's no proration or splitting of combined months.
- If the offer doesn't say whether the price includes GST, PactCheck won't claim a GST overcharge.
- Conflicting promises, missing activation or order dates, and unclear GST give "We need a little more information", plus what to check.
- Money uses `Decimal`, two decimals, `ROUND_HALF_UP`, with tax rounded per line.

## Limits

- The reader recognises common broadband and shopping wording (English with some Tanglish/Tamil words). Unusual layouts may need more fixing in step 2. Handwriting and Tamil script text in images are not read reliably.
- Results are guidance, not legal advice. A difference may be a billing mistake.
- Everything is held in the browser session only and nothing is saved to disk. Example data is made up and labelled.
- The Tamil message text should be reviewed by a native speaker.
