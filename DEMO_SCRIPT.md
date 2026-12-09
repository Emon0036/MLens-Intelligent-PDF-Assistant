# MLens demo script — 4 minutes 35 seconds

## Before recording

1. Build the corpus and index and start the loopback API and frontend using the [README](./README.md#backend-build-and-test-commands). Keep keys, environment files, and logs off screen. Show the supplied textbook's content or crops only to an authorized audience.
2. Rehearse the five exact prompts below with **Groq and `openai/gpt-oss-120b`**. Check for five successful `200` responses and compare each displayed result with the expected evidence. A `configured_unverified` health status is not a pass.
3. Pause between questions, and respect any provider cooldown. If access is blocked, do not read or paste expected answers as live output. A controlled walkthrough should be explicitly labelled as such and does not replace a live demo.

For local rehearsal with real retrieval, citations, and the Python calculator, but a mocked provider boundary:

```powershell
.\.venv\Scripts\python.exe -m pytest -W error -v backend/tests/test_phase9_end_to_end.py
```

These are the five live acceptance prompts supplied for the Groq migration. In a live recording, use the app output rather than rehearsal fixtures.

## Shot list and narration

| Time | Prompt or action | What to show and say |
| --- | --- | --- |
| **0:00–0:35** | Open MLens. Show the verified document count and the citation panel. | “MLens answers from one supplied 48-page textbook. It combines MiniLM/FAISS with BM25, then shows the evidence alongside the answer. The citation page is the physical PDF page.” |
| **0:35–1:15 — Table** | “Which algorithms are slow to scale to big data?” | Show **k-NN and kernel SVM**, then open **Table A.1.1, PDF 47** to check the scaling column. |
| **1:15–1:55 — Figure** | “Loan tree: income above 40k, debt ratio 0.5. Approve?” | Open **Figure 7.1.1, PDF 33**. Trace the income-yes branch to the debt-ratio test. A ratio of 0.5 exceeds 0.45, so the outcome is **Reject**. |
| **1:55–2:50 — Calculation** | “House-price model: 70 square metres, 5 years old. What is the predicted price?” | Show the terms and the expected Python-rendered result: **179.5 thousand dollars ($179,500)**. Open the model on PDF 16; the method may also cite PDF 15. “Groq proposes a plan. Python checks the inputs and does the arithmetic.” |
| **2:50–3:35 — False premise** | “Does ridge regression set weights to exactly zero?” | Show the correction and contrast with **lasso**, which can set weights exactly to zero. Open **Table 3.5.1, PDF 18**. |
| **3:35–4:10 — Unsupported** | “Who invented the Python programming language?” | Show the explicit textbook limitation and empty citations. Explain that this `200` response differs from an operational `429` or `503`. |
| **4:10–4:35** | Briefly show the evaluation summary. | “All 50 held-out questions ran through local retrieval; mean recall@7 was 98.75% on the 40 answerable cases. That measures evidence retrieval, not answer quality.” Mention only live checks actually completed. |
