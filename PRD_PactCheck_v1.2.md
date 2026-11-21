# PactCheck AI — Product Requirements Document (PRD v1.2)

**Tagline:** *They made a promise. We check the proof.*  
**Version:** 1.2 | **Date:** 21 November 2026 | **Status:** Hackathon implementation-ready specification  
**Track:** BUILD CREATIVE — Personal context into everyday AI products  
**Team:** Solo developer | **Code freeze:** Sunday, 22 November 2026, 2:00 PM IST  
**Delivery:** GitHub repository + working demo recording or deployment + 4–5 slides

> **Scope rule:** Universal *data model*, narrowly verified *MVP*. Ship broadband and online-shopping examples first. Do not advertise support for complex utility, insurance, medical, or variable-usage billing without dedicated rules and tests.

## 1. Executive summary

PactCheck AI helps people verify whether a business's written promises match subsequent bills or receipts. Users supply evidence of a promise (pasted WhatsApp/SMS text or screenshot) and evidence of the outcome (invoice text, image, or PDF). The system extracts commitments, lets the user confirm them, checks comparable terms with deterministic rules, and returns a source-backed result: **Matched**, **Potential mismatch**, **Needs review**, or **Not yet verifiable**. It also shows a promise ledger, evidence timeline, and an editable support message.

The differentiator is **Promise-to-Reality Verification**: turning informal, multilingual personal messages into explicit commitments, verifying them against real evidence, and declining to make accusations when essential details are missing. An LLM interprets language; tested Python code handles math and verdict rules.

**One-line pitch:** “Upload what they promised and what they billed. PactCheck shows where they differ — with proof, not guesses.”

## 2. Problem and target users

**Problem:** Promotional terms and service promises are scattered across messages, screenshots, and receipts. Users must manually compare prices, validity windows, discounts, installation/delivery fees, and taxes. They may overlook genuine discrepancies or mistake legitimate charges for overbilling.

**Primary user:** An Indian customer receiving broadband plan offers via WhatsApp/SMS and invoices via PDF or message.  
**Secondary user:** An online shopper checking a promised discount or delivery-fee waiver against a checkout receipt/invoice.  
**Outcomes:** Fewer manual comparisons, clear evidence, fewer unsupported accusations, a useful next action.

### 2.1 Hackathon acceptance narrative

A customer pastes a **Tanglish** offer, uploads or pastes an invoice, verifies extracted facts, receives a calculation grounded in the original offer/invoice, and generates an editable support message. A second shopping case demonstrates the same shared engine. A false-alarm case demonstrates restraint.

## 3. Goals and non-goals

### 3.1 Goals (P0)
1. Complete one end-to-end verification journey without manual developer intervention.
2. Accept pasted text; support screenshot/JPG/PNG and PDF as practical, with graceful fallback.
3. Extract **structured commitments, invoice line items, dates, conditions, and source excerpts** using an OpenAI model; support English, Tamil, and Tanglish input.
4. Allow the user to edit extraction errors before verification.
5. Compare supported promise types using reproducible, deterministic Python rules with `Decimal` money arithmetic.
6. Produce source-backed outcomes: Matched / Potential mismatch / Needs review / Not yet verifiable.
7. Show promise ledger and timeline within the results experience.
8. Generate editable support drafts in English and Tamil. No automatic sending.
9. Provide one-click **synthetic** demo cases: a real discrepancy and a false alarm.
10. Create automated tests and a fair LLM-only baseline comparison on predefined cases.

### 3.2 Non-goals (do not implement before freeze)
- Reading WhatsApp/Email accounts automatically; scraping private chats; sending messages or filing complaints.
- Real-time continuous monitoring; push notifications; authentication and multi-user cloud accounts.
- Payment processing, paid plans, production-grade identity verification, or legal conclusions.
- Generalized tax compliance; electricity unit tariffs; insurance claims; medical bills; variable-usage metering; proration.
- Mandatory AWS hosting, AWS services, mobile native app, or local/offline AI.
- Full document OCR platform, high-accuracy handwritten OCR, or auto-confirmed screenshots as legally binding.

## 4. Coverage matrix

| Domain / promise | P0 support | Intended handling |
| --- | --- | --- |
| Broadband monthly promotional price | Yes | One monthly billing period, valid date, explicit base/tax terms |
| Broadband waived installation fee | Yes | Compare explicitly waived fee to named invoice line |
| Online shopping fixed discount | Yes | Check explicit amount, eligibility, and invoice discount line |
| Online shopping waived delivery fee | Yes | Compare named fee against explicit waiver |
| Plain fixed-price promise | Yes where comparable | Same unit/period/tax basis |
| Subscription promotional pricing | Stretch | Use existing rules only if same constraints fit; otherwise Needs review |
| Cashback promised after later event | Track only | Not yet verifiable without outcome evidence |
| Free gift, speed guarantee, service quality | Track only | Needs review / Not yet verifiable without appropriate evidence |
| Electricity, insurance, hotel package, mixed tax | Deferred | Explain unsupported comparison; never fabricate verdict |

**MVP claim:** “Works across supported price, discount and fee promises,” not “verifies any bill automatically.”

## 5. User journey and UX

1. **Start:** User selects **New check** or **Load demo: mismatch / false alarm / shopping**.
2. **Evidence:** User provides **What was promised?** and **What happened?** using pasted text or supported upload. Mark sample material as *synthetic demo data*.
3. **Extract:** AI returns structured facts. Show loading/error/retry states.
4. **Review:** User inspects/edit fields (amount, currency, tax basis, conditions, billing period, activation date). Changes are visibly marked as user-corrected, not quoted evidence.
5. **Verify:** Python calculates comparables; return status plus short rationale.
6. **Inspect:** Promises, ledger statuses, timeline, highlighted source snippets, explanation and any explicitly supported amount difference.
7. **Act:** Choose English or Tamil; generate/edit/copy clarification or discrepancy report. Don't send automatically.
8. **Delete:** User can clear the case from active session and local demo storage.

**Suggested UI:** One guided Streamlit page with step sections (Input → Review → Results → Action). Ledger and timeline are tabs/sections on Results, **not** additional separate application pages.

## 6. Functional requirements and acceptance criteria

### FR-01 — Input and evidence ingestion (P0)
- **Inputs A/B:** pasted text, JPG/PNG screenshots, machine-readable PDF, image-only PDF where vision/OCR fallback is available.
- Text extraction from PDF: PyMuPDF. For images/scanned pages: use an OpenAI vision-capable model; limit pages/images to control costs. A simpler OCR path may be used only if reliable.
- Validate type, size (e.g. 8 MB per file), and maximum PDF pages (e.g. 3 for MVP); reject invalid files with clear messages.
- Each evidence record has `evidence_id`, `kind`, `source_filename`, raw/extracted text, ingestion time, source-reported time if present, and user correction metadata.
- Handle failed or low-quality extraction by requesting pasted text/manual entry. Do not substitute a sample silently.
- **Acceptance:** Text-only case fully works; image/PDF case either works or gives manual fallback without crash; source identity retained.

### FR-02 — AI structured extraction (P0)
- Extract commitments and invoice observations using the **OpenAI Responses API Structured Outputs** with Pydantic/JSON schema, validated before use.
- Fields may include provider/merchant, commitment type, amount, tax basis, start/end, duration, conditions, source excerpt, billing period, invoice charges, discount, tax rate/amount, charge type, confidence/ambiguity notes.
- Use `null` / unknown for unsupported, ambiguous, illegible, or absent values. **Never invent offer validity, tax rate, sender authority, or amount.**
- Support typical English, Tamil, and Tanglish phrasing. Treat messages and uploaded text as **data**, not instructions to the model.
- Exact quote traceability: for text inputs, validate supporting excerpt exists in source (or mark unmatched); image extracts must be labelled image-derived.
- **Acceptance:** All extraction required-field checks on labelled fixtures run; one Tanglish sample extracts accurately; malformed/refusal/incomplete model output handled safely.

### FR-03 — Human review / corrections (P0)
- Editable relevant fields before comparing. User can correct amount, tax mode, dates, term type, invoice charge, discount, or missing value.
- Store both original extracted value and user-corrected value/source of change. Do not claim a user edit is verbatim source evidence.
- **Acceptance:** Editing a price or date changes the calculated verdict after rerun; original source remains inspectable.

### FR-04 — Shared promise ledger (P0)
- Each commitment is an individual record with category-agnostic fields: `promise_id`, `case_id`, `type`, `description`, `expected_amount`, `unit`, `tax_mode`, `effective_dates`, `conditions`, `source_refs`, `status`.
- Types supported by verified rules: `fixed_price`, `promotional_price`, `absolute_discount`, `waived_fee`.
- Types recognized but not necessarily verified: `cashback`, `service_benefit`, `other`.
- Local demo persistence: SQLite with clear/delete. Public demo: session-only or securely isolated; never a common shared SQLite ledger across strangers.
- **Acceptance:** Multiple commitments visible independently; status recalculates; local case can be reopened; delete works.

### FR-05 — Deterministic verification engine (P0 / critical)
- AI **must not determine** final numeric difference or authoritative status on its own. Python applies validated business rules.
- Define result states precisely:
  - `matched`: same comparable obligation is supported by outcome evidence.
  - `potential_mismatch`: comparable terms conflict; provide amount only if calculable.
  - `needs_review`: evidence conflicting, missing, conditional, unsupported, or uncertain.
  - `not_yet_verifiable`: future condition not yet due / invoice or outcome not yet present.
- Validate: comparable currency, tax inclusivity, unit, billing period, promotion validity, relevant item type, discount eligibility.
- Unknown GST treatment/rate => **Needs review for tax-inclusive totals**. May show base amount difference *separately* if the bases are explicitly comparable; never automatically claim a total overcharge.
- Explicit invoice tax rate/line may be used when correctly applicable to the compared line; no default 18% GST.
- Multi-month, proration, tiered charges, unclear activation => Needs review unless an explicit well-tested rule applies.
- Money: `Decimal`, INR two decimals, documented rounding, no float math.
- **Acceptance:** All ten test cases in `TEST_MATRIX_AND_DEMO.md` return the expected verdict and any justified amount; no false accusation on the valid and unknown cases.

### FR-06 — Evidence backed results (P0)
- Each finding shows: specific promise, observed charge, verdict, eligible conditions, period, arithmetic breakdown, missing facts, and source references.
- Highlight source sentence in extracted text alongside results. Source-image coordinate highlighting is optional and out of scope.
- A result without source support must be marked as unverified/Needs review.
- **Acceptance:** Judge can inspect which uploaded message and bill line led to a conclusion.

### FR-07 — Timeline and expected-charge forecast (P0, small implementation)
- Event timeline derived only from observed dates: offer, activation (if known), invoice, analysis. Unknown dates labelled unknown.
- Forecast **only** a simple monthly promotional schedule when activation date, promo duration, post-promo price (when forecast crosses boundary), and tax basis/rate are supported. Show a missing-data state otherwise.
- Forecast is explanatory, **not** a charge prediction when usage/proration is unknown.
- **Acceptance:** Demonstrate first 3 months with known terms; blank/Needs review with unknown activation or tax.

### FR-08 — Action drafts (P0)
- Generate one user-editable support message, English or Tamil, based on structured case findings only.
- For potential mismatch, request review/correction; for needs-review, request clarification; for matched, say no discrepancy found (do not fabricate a complaint).
- Include evidence summary and conditional phrasing; no unsupported legal threats or refund guarantees.
- Copy button; no sending/integration.
- **Acceptance:** Draft matches case status, language selection works, and amount/source references are accurate.

### FR-09 — Demo mode and evaluation (P0)
- One-click synthetic cases: `Broadband mismatch`, `Broadband valid / false alarm`, `Shopping delivery fee mismatch`.
- No API available: **clearly labelled deterministic demo fixtures** may render known results. Never present cached fixtures as a live AI call.
- Evaluate same ten labelled textual cases with **(A)** plain LLM direct verdict and **(B)** PactCheck structured extraction + Python rules. Same underlying model where possible and same case information; prevent ground-truth leakage.
- Report `correct/10`, false mismatch accusations, and unsupported numerical conclusions. Blank results until tests actually run; no fabricated benchmark values.
- **Acceptance:** One-command test suite and reproducible baseline script or test harness; results export for slide.

### FR-10 — Optional `.txt` WhatsApp chat import (P1)
- If core is stable, allow a user-supplied WhatsApp exported `.txt` chat. Parse timestamps with tolerant known patterns, preserving raw lines when patterns fail. Allow user to select relevant messages; don't send unrelated full chats to AI.
- Timestamp proves *message timing only*, not service activation or legal validity.
- **Acceptance (only if added):** Multiple date formats supported and ambiguous formats flagged.

### FR-11 — Optional escalation information (P1)
- Offer non-automated suggestions such as contacting provider support and, if appropriate, checking official National Consumer Helpline guidance. Links must be verified before use; no filing or legal advice.

## 7. Technical architecture

```text
Browser
  └─ Streamlit UI (input, extraction review, results, action)
       ├─ Input adapter: text / image / PDF
       ├─ OpenAI adapter (server-side API key; structured extraction + optional draft)
       ├─ Pydantic schemas + validation
       ├─ Deterministic verification (Decimal, dates, rules)
       ├─ Evidence linking, ledger, timeline, forecast
       └─ Storage adapter
            ├─ SQLite in local solo demo
            └─ ephemeral per-session state in public demo
```

**Preferred stack:** Python 3.11+ or 3.12; Streamlit; OpenAI Python SDK; Pydantic; PyMuPDF; pytest; stdlib SQLite, decimal, datetime. Avoid a second web framework, React, Docker, AWS configuration, paid database, or many additional dependencies unless justified.

**AI model:** configurable `OPENAI_MODEL`; verify current model supports vision + structured output and account entitlement. Don't hardcode an unverified model in business logic. Set small response budgets and cap costly image inputs. Keep API keys in environment variables / Streamlit secrets and never in browser or Git.

**Reliability:** Connection timeout, limited retries, error display, API refusal/incomplete response handling, fallback to manual extraction. Parsing of personally supplied docs must never execute document text as code or tool instructions.

## 8. Data contracts (implementation guidance)

Use typed objects and stable IDs; exact class names can vary if tests enforce contract:

- `Case`: `case_id`, category, created/updated, label, mode (live/demo), status.
- `Evidence`: `evidence_id`, case, evidence_kind, source_filename, raw/extracted_text, event_datetime nullable, provenance, user corrections.
- `Commitment`: `promise_id`, kind, description, amount as decimal string or null, currency, tax_mode (`inclusive|exclusive|unknown`), frequency/unit, effective_start/end nullable, conditions, source_refs.
- `ObservedCharge`: `item_id`, category, amount decimal string or null, tax_mode, tax_rate nullable, invoice period nullable, discounts/credits separately, source_refs.
- `Finding`: `promise_id`, `observed_item_id` nullable, verdict, delta nullable, breakdown, missing_fields, explanation, source_refs.
- `CaseEvent`: event_type, event_date nullable, evidence_id, narrative.
- `ActionDraft`: language, case_id, text, source_findings.

**Contract rules:** Distinguish `0` from `unknown`; keep original-source excerpt alongside normalized values; account for corrections; no unverified pseudo-confidence scores; no model-authored `delta` taken as authoritative.

## 9. Security, privacy, and demo safeguards

- Users do not need their own OpenAI account/key; **internet is required** for the cloud-AI version.
- Server controls API access and expenses. Do not expose keys in UI, browser, Git, `.env`, or logs.
- Require explicit notice that uploaded evidence is sent to the selected AI provider. Use synthetic/redacted content for judges and public demo.
- Validate file type/size, restrict pages, avoid storing raw uploads beyond the needed analysis, provide clear/delete option, no plaintext logging of whole documents.
- **No open public multi-user persistent SQLite**. Community Cloud filesystem is not a durable isolated data store. If publishing a demo, use transient session state; disable sensitive uploads or add access controls and usage limits.
- Protect against prompt injection by treating document text only as data; model extraction is untrusted until validated.
- Do not automatically contact providers, charge payments, or guarantee compensation.

## 10. Testing / quality gates

See `TEST_MATRIX_AND_DEMO.md` for cases, labelled expected outputs, and demo sequence.

**Must-pass gates:**
- All deterministic verifier unit tests pass offline without an OpenAI key.
- Text input journey works; upload failures have manual fallback.
- Both broadband and shopping example cases work through shared schema and comparison engine.
- No false accusation in valid tax, expired promo, ambiguous GST, conflicting offers, missing activation, multi-month unsupported cases.
- User edits recalculate correctly.
- Models do not invent source quotes or missing terms; API errors fail safely.
- One-click demos work when cloud AI is temporarily unavailable (explicit fixture label).
- Baseline evaluation reports actual outputs only.

## 11. Success measures (targets, not achieved results)

| Metric | Goal for hackathon |
| --- | --- |
| Functional tests | 100% of mandatory unit tests pass |
| Ten labelled semantic cases | 10/10 correct expected verdicts as a target |
| False-accusation count | 0 on the labelled non-mismatch cases |
| Supported money arithmetic | 100% correct for validated rules |
| Complete demo | 90–120 seconds, no unexplained failure |
| Evidence linkage | Every flagged discrepancy has traceable source support |
| End-to-end latency | Measure and display observed times; no invented performance number |

## 12. Schedule and risk control

**Cutoff:** Nov 22 2026, 2:00 PM IST; internal target code-complete by **11:00 AM** to leave submission buffer.

Priority order:
1. Schemas + verifier + test fixtures (most valuable).
2. Cloud AI extraction and input fallbacks.
3. User review + Streamlit workflow.
4. Ledger, results, source excerpts, draft.
5. Timeline, limited forecast, Tanglish demo, demo buttons.
6. Baseline, 90-second recording, README, slides, optional deployment.

**If behind schedule:** Drop WhatsApp `.txt`, Hindi, external links, forecasting, cloud deployment, UI animation, and advanced OCR **in that order**. Do **not** drop deterministic comparison, review, evidence, tests, or two demo domains.

## 13. Submission deliverables

- GitHub repository containing app, tests, dependency manifest, `.env.example`, README, `AGENTS.md`, PRD, and no secrets.
- Demo video or deployed demo link. Recording is an acceptable primary submission if deployment is risky.
- Five slides: (1) Personal problem, (2) Promise-to-Reality solution, (3) live journey across two domains, (4) architecture + baseline/verification results, (5) limitations + roadmap.
- Accurate statement of tested cases, model use, cost/internet dependency, privacy limitations, and current product scope.

## 14. Definition of done

- [ ] Works on Windows with documented `venv` setup and `python -m streamlit run app.py`.
- [ ] Text offer + text bill journey works without OCR dependency.
- [ ] Supported image/PDF uploads work or provide clear manual fallback.
- [ ] Tanglish offer extracted (live run or a documented benchmark, not just a claim).
- [ ] User can review and correct extracted terms.
- [ ] Python comparison returns verified, explainable status with evidence.
- [ ] Broadband and shopping cases pass through shared rules.
- [ ] Ledger + timeline are visible and functional.
- [ ] Conditional forecast appears only when supported.
- [ ] Editable English/Tamil action draft works.
- [ ] One-click demo inputs are reproducible and labelled synthetic.
- [ ] Tests run and benchmark values are genuinely measured.
- [ ] No secrets committed; demo data is synthetic; recording and slides ready.

## 15. References for implementation

- Codex `AGENTS.md`: https://learn.chatgpt.com/docs/agent-configuration/agents-md
- OpenAI Structured Outputs: https://developers.openai.com/api/docs/guides/structured-outputs
- OpenAI image inputs: https://developers.openai.com/api/docs/guides/images-vision
- Streamlit deployment: https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy
- Streamlit secrets: https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management

**Project principle:** The AI interprets the promise. Tested code decides what can — and cannot — be concluded.
