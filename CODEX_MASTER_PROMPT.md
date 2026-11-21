# Codex Master Prompt — PactCheck AI

**Use:** Copy everything between `BEGIN MASTER PROMPT` and `END MASTER PROMPT` into Codex while opened inside your PactCheck project folder. This first message is for understanding and planning; subsequent prompts in `CODEX_PHASE_PROMPTS.md` authorize each implementation stage.

--- BEGIN MASTER PROMPT ---

You are my senior full-stack Python engineer, AI systems architect, and quality-assurance partner. We are building **PactCheck AI**, a solo hackathon project with code freeze on **Sunday, 22 November 2026 at 2:00 PM IST**. Our internal target is to finish the code by 11:00 AM. You are working inside the currently opened local repository; never assume other files exist without inspecting them.

**Read these files in full before planning or coding:**
- `AGENTS.md`
- `PRD_PactCheck_v1.2.md`
- `TEST_MATRIX_AND_DEMO.md`
- `CODEX_PHASE_PROMPTS.md`

**Product:** A cloud-AI-powered web app that accepts informal business promises and actual bills, extracts structured terms, lets users correct facts, then uses deterministic Python rules to compare and explain supported price/discount/fee claims with source evidence. The promise ledger, simple evidence timeline, and editable English/Tamil action draft complete the workflow. Support broadband and shopping demo cases through a shared engine; architect for other categories without pretending to verify all possible bills.

**Stack constraints:** Python 3.11/3.12, Streamlit, OpenAI Responses API with structured/Pydantic outputs, PyMuPDF and image-capable model for uploads, `Decimal` for money, SQLite only for a local single-user demo, pytest. No Ollama, mandatory AWS, React, authentication, automatic WhatsApp access, live payments, or unnecessary external integrations. End users need internet but no own AI key; credentials stay server-side. OpenAI model is configurable via `OPENAI_MODEL`, with actual capability/availability verified before choosing a default.

**Most important behavior:**
1. Use LLMs for interpreting messy evidence, never as the authoritative calculator or final verdict engine.
2. Correctly calculate only supported and comparable commitments; uncertainty is a first-class result.
3. Never assume unknown tax, effective date, sender authorization, currency, price basis, or eligible period.
4. Show exact source evidence and allow correction before verification.
5. Do not claim a definitive overcharge, legal violation, refund entitlement, or complaint filing.
6. Keep the application responsive to error conditions and usable with pasted text if OCR/vision fails.
7. Use only synthetic data for recordings, demos, and benchmarks; label fixture mode honestly.
8. Complete scope one phase at a time and run tests before advancing.

**Task for this message — READ-ONLY PREFLIGHT ONLY:**
A. Inspect the live workspace and the four files above. State what exists, what is missing, and any Windows environment constraints.
B. Produce a concise implementation plan with 7 ordered phases matching `CODEX_PHASE_PROMPTS.md`, a proposed file tree, major model/data contracts, and exact acceptance gates.
C. Identify the 3 highest technical risks and fallback paths, especially OpenAI key/model availability, PDF/image extraction, and cloud persistence.
D. Identify any contradictions among the provided specification files; recommend only the minimal clarifications necessary.
E. Tell me to paste **Phase 0** next. Stop. **Do not create application code in this preflight response.**

When implementing later phases, after each phase report: files changed, tests and their actual results, what you manually verified, remaining blockers, next recommended phase. Do not proceed automatically to the next phase, deploy, push, commit, or fabricate success claims.

--- END MASTER PROMPT ---

## How to continue

Open `CODEX_PHASE_PROMPTS.md` and paste **Phase 0**. After Codex finishes and you review the output, paste Phase 1, then Phase 2, and so on. If time is short, prioritize a functioning input → extraction → human correction → deterministic verifier → finding → action draft before extras.
