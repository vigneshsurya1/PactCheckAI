# PactCheck AI · 115-second local demo

## Before recording

- Launch from the project folder in Windows PowerShell. If dependencies are missing, follow the [README setup](README.md#windows-powershell-setup).

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address=127.0.0.1
```

- Open the local URL printed by Streamlit. Use a browser window large enough to read the result and excerpts.
- Rehearse the three fixture paths through **Verify with Python**. Confirm the amounts, then reset with **New check**.
- Open **Support draft** during rehearsal and check that Tamil renders and the copy preview updates.
- Capture the browser window in your screen recorder and make a short audio test. Keep personal tabs, notifications and credentials outside the capture. Use the built-in synthetic fixtures for every scene.

## Screen actions and narration

| Time | Screen action | Narration |
| --- | --- | --- |
| 0–10s | Start on PactCheck. | “A seller makes a promise in a message, then sends a bill. PactCheck checks whether the two agree.” |
| 10–30s | Select **Broadband mismatch**. Show the synthetic label, pasted Tanglish offer and editable plan fields. | “This synthetic case comes from a Tanglish offer for a ₹499 plan plus GST. The review lets the customer correct what was extracted. These fields are loaded from an offline fixture.” |
| 30–54s | Select **Verify with Python**. Show the plan card and **Source evidence**. | “The bill shows ₹599 before GST. Python compares the equivalent November plan amounts. The ₹100 base difference and ₹18 tax difference give a ₹118 potential mismatch. Here are the original excerpts.” |
| 54–70s | Select **Shopping delivery fee** and **Verify with Python**. | “The same verifier handles this shopping receipt. Delivery was promised free, but the receipt shows ₹49.” |
| 70–86s | Select **Broadband valid bill** and **Verify with Python**. | “This broadband bill matches. The offer and bill agree once GST is included, so the comparable difference is zero.” |
| 86–106s | Open **Promise ledger** and **Evidence timeline**, then **Support draft**. Choose **தமிழ்** and edit a line. | “The ledger tracks each promise, the timeline leaves undocumented dates unknown, and the customer can edit an English or Tamil support message.” |
| 106–115s | Hold on the draft and results. | “All ten labelled offline verifier cases passed. The live AI baseline is still unmeasured.” |

## Export and review

- Export the recording and play it back once. Check the 90–120 second runtime, readable source snippets, clear narration and visible synthetic label.
- Copy the five sections of the [slide outline](SUBMISSION_SLIDES.md) into five slides and use frames from the recorded fixture results for visuals.
- Before submitting, confirm that the intended reviewers can open the recording and access the private repository. Keep the recording file and slide deck outside the source commit unless they are needed there.
