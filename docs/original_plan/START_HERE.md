# START HERE — PactCheck AI Codex Build Kit

This folder contains **planning, product requirements, prompts, and test specifications only**. It does **not** contain app source code. Codex will build the application in your workspace after you start the prompts.

## Files

1. **`PRD_PactCheck_v1.2.md`** — authoritative updated product requirements, multi-category MVP scope and architecture.
2. **`AGENTS.md`** — short repository instructions Codex recognizes automatically if placed in the project root.
3. **`CODEX_MASTER_PROMPT.md`** — first prompt to paste into Codex to inspect the workspace and plan the build.
4. **`CODEX_PHASE_PROMPTS.md`** — implementation prompts for each phase; run one at a time.
5. **`TEST_MATRIX_AND_DEMO.md`** — ten semantic ground-truth tests, input acceptance checks and a demo script.

## How to use on Windows

1. Create a new empty folder, for example `C:\\Users\\Admin\\Desktop\\PactCheckAI`.
2. Copy **all six Markdown files** into that folder, keeping their names unchanged.
3. Open that folder in VS Code with the Codex extension, or start Codex CLI from inside it. Ensure Codex has permission to edit the workspace.
4. Open `CODEX_MASTER_PROMPT.md`; paste the prompt from **BEGIN MASTER PROMPT** through **END MASTER PROMPT** into Codex.
5. After the planning response, run **Phase 0** in `CODEX_PHASE_PROMPTS.md`, then proceed sequentially. Review tests at each checkpoint. Codex should not blindly implement every phase at once.
6. Configure your OpenAI API key only in environment variables or an ignored local Streamlit secrets file. **Never paste your key into Codex prompts, public chat, or Git files.**
7. Prioritize verified end-to-end behavior; a recorded local demo is sufficient if cloud deployment is unstable.

## Must-do decisions

- **Broader product, narrower validation:** Two demo domains (broadband and shopping); do not attempt all bill types now.
- **Default input:** Pasted text; screenshots/PDF are second-stage features, and manual fallback stays available.
- **No live integrations:** No automatic WhatsApp reading or payment connections.
- **Cloud AI:** Users need internet but no OpenAI credentials. Developer funds API calls with available credits.
- **Demo mode:** Synthetic fixtures clearly labelled; no fabricated measurements.

## Suggested execution order

`Phase 0 (scaffold)` → `Phase 1 (schemas + rules + tests)` → `Phase 2 (AI extraction + upload fallback)` → `Phase 3 (UI + review)` → `Phase 4 (ledger + drafting + forecast)` → `Phase 5 (evaluation + demo)` → `Phase 6 (packaging + optional deploy)`

If you only have time for four phases, finish **0–3** and a minimal action draft, record the demo, and submit reliable work. If a phase is blocked by an AI credit/key issue, use manual/fixture fallback, continue the deterministic engine, and clearly disclose demo mode.

## Implementation documentation

- OpenAI Structured Outputs: https://developers.openai.com/api/docs/guides/structured-outputs
- OpenAI images: https://developers.openai.com/api/docs/guides/images-vision
- Codex AGENTS instructions: https://learn.chatgpt.com/docs/agent-configuration/agents-md
- Streamlit secrets: https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management

**Code freeze:** Sunday, 22 November 2026 at 2:00 PM IST. Aim to finish app changes by 11:00 AM.
