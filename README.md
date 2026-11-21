# PactCheck AI

PactCheck AI is a Streamlit project for checking written broadband and online shopping promises against bills and receipts.

## Windows PowerShell setup

The local build was checked with Python 3.13.1 on Windows. Run these commands from the project folder:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\Activate.ps1
python -m streamlit run app.py
```

Use the project virtual environment for the app and tests. If PowerShell blocks activation, run `.\.venv\Scripts\python.exe -m streamlit run app.py` directly. Stop the local server with Ctrl+C.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The suite covers evidence intake, mocked OpenAI responses, Streamlit review and fallback, ten structured synthetic verifier cases, Phase 4 result sections, and a temporary SQLite save/reopen/delete flow. The suite requires no API key.

## Evidence intake

Paste an offer and bill or select one PDF, PNG, or JPEG for each. A nonblank pasted excerpt takes precedence over an upload for that item. Files are limited to 8 MiB each, PDFs to three pages, and text to 20,000 characters per evidence item. Images must be under 20 megapixels and are scaled to fit within 1,600 pixels per side.

Select the consent checkbox before using **Extract with OpenAI**, or select **Enter manually** to fill the review fields locally. If a scan fails or a quote cannot be verified, paste the relevant text and prepare the review again. A PDF that needs vision for any page is conservatively treated as image-derived for source verification.

Startup and manual entry require no credentials. For live extraction, set `OPENAI_API_KEY` in the server environment or local Streamlit secrets. `OPENAI_MODEL` defaults to GPT-4.1 mini, which supports image inputs and Structured Outputs according to the model documentation. Account access and live extraction accuracy are unverified. [OpenAI model documentation](https://developers.openai.com/api/docs/models/gpt-4.1-mini)

The following standalone smoke test can incur API charges. Run it only with explicit authorization. It uses synthetic evidence and is excluded from pytest.

```powershell
python -m scripts.smoke_extraction --allow-paid-api-call
```

## Review and verification

Review the editable promises and outcome lines, then select **Verify with Python**. After the first verification, valid field edits recalculate the results. Changes show the original and corrected values separately from the source excerpt. Changing source text or an upload clears the review so results stay tied to the selected evidence.

In manual review, use **Add another promise** for competing offers or separate commitments on the same evidence. Refreshing or closing the browser can clear the unsaved case.

Select **Broadband mismatch**, **Broadband valid bill**, or **Shopping delivery fee** to load a labelled offline fixture, then select **Verify with Python**. The supported differences are ₹118.00, ₹0.00, and ₹49.00 respectively. **New check** clears the current active case.

- The verifier compares INR amounts on one matching line per promise. Monthly pricing requires a full calendar month. Proration, combined periods, ambiguous eligibility, and overlapping conflicting offers require review.
- Amounts and line taxes round independently to two decimal places using `ROUND_HALF_UP`. The verifier calculates a tax-inclusive difference only when the evidence supports both totals. An equal before-tax amount can match on the base price alone.
- Source excerpts are checked against retained text. Image-derived excerpts are labelled and require review. A verified excerpt confirms that the text is present. The review step is still needed to confirm that normalized values reflect what the source says.

Open **Promise ledger** and **Evidence timeline** below the results. The timeline shows reported issue dates and documented activation or order dates. Missing dates stay unknown. **Support draft** generates local English or Tamil text from the current findings. Edit it in the text box and use the copy icon on the preview below. A change to the findings can regenerate the draft.

The expected charge schedule shows the first three months only. It requires documented first-of-month activation, promotion terms, and a comparable full billing cycle. It uses a rate explicitly applicable to the relevant offer period. When a documented regular price has no applicable rate, only its before-tax amount is shown.

## Optional local demo storage

The default is session-only. For a single-user local demo, start the server with an explicit loopback address:

```powershell
$env:PACTCHECK_LOCAL_STORAGE = "1"
python -m streamlit run app.py --server.address=127.0.0.1
```

After verifying a synthetic case, select **Save demo locally**. Use **Saved local demos** to reopen or delete it. The ignored `pactcheck_demo.sqlite3` file stores the fixture identifier and supported typed edits. Evidence, uploads, free-text edits, and drafts are kept out of SQLite. For shared deployment, leave `PACTCHECK_LOCAL_STORAGE` unset.

## Paired baseline evaluation

Check the measurement status without contacting OpenAI.

```powershell
python -m pactcheck.evaluation
```

To run the live benchmark with explicit authorization, set `OPENAI_API_KEY` and optionally pin `OPENAI_MODEL` to a specific model snapshot, then run:

```powershell
python -m pactcheck.evaluation --allow-paid-api-call
```

The live run makes 20 model requests plus up to one SDK retry per request. Both arms receive identical raw case evidence and the same configured model. The comparator prompts one direct verdict. PactCheck extracts and verifies with Python using those same inputs. The expected labels stay local and neither arm receives human corrections.

The report records each arm's verdicts, false mismatch accusations, unsupported deltas, missing supported deltas, traceable excerpts, failed case attempts, and mean processing time. Numeric scoring compares structured deltas and their bases. Explanations are retained for review. A PactCheck case uses its strongest finding status and scores numeric claims for that status. Independent findings remain inspectable in the report.

Each live run produces a separate timestamped JSON file under the ignored `evaluation_runs/` folder, with the prompts, schemas, configured model, fixed inputs, expected labels, and a protocol hash. A run with case failures still writes its report and exits with a nonzero code. Offline verifier tests and mocked benchmark tests measure separate behavior from the live baseline.

## Submission materials

- [Five-slide outline](SUBMISSION_SLIDES.md)
- [Local recording checklist and 115-second script](DEMO_RECORDING.md)

Release check on 21 November 2026 · **114 automated tests passed**, including **10/10 offline verifier cases**. Local Streamlit startup returned HTTP 200. Live extraction accuracy and the paired baseline remain unmeasured.

