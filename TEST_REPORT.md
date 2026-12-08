# MLens Phase 11 test report

**Run date:** 9 December 2026 · **Live answer evaluation:** blocked by Gemini access denial.

## Dataset and method

The [held-out dataset](./backend/evaluation/held_out.json) contains **50 questions: 10 each for text, tables, figures, calculations, and out-of-book requests**. The reference facts, labels, and physical page numbers were checked against the 48-page original PDF. Table answers were read by row and column; visual details were checked against the rendered PDF figures. Numerical expectations were derived separately from the printed formulas and worked examples before comparing them with Python. For out-of-book cases, the relevant sections were checked alongside a full-document text search for the requested details.

The cases exercise paraphrases, false premises, comparisons, a two-page summary, multi-source answers, new calculation inputs, missing age in a house-price request, and prompt-injection attempts to force invented textbook claims. The dataset is separate from the [existing](./backend/evaluation/retrieval_dev.json) and [extended](./backend/evaluation/phase11_retrieval_dev.json) development fixtures. Only development results were used to change the figure evidence. The four original company examples were requested but were not available in the supplied materials; none of these cases is presented as an original company example.

The [evaluation runner](./backend/evaluation/__main__.py) measures retrieval locally against canonical evidence IDs and submits only the question to the actual FastAPI `/ask` when `--live` is enabled. It records HTTP status, body, latency, and separate retrieval rankings. Published results include hashes of the dataset, PDF, chunks, and FAISS index.

## Measured results

### Live FastAPI and Gemini

One of 50 held-out questions was attempted against the real service. `T01` returned **HTTP 503** with `The answer provider is not available to this service.` The backend logged `provider_access_denied`, and `/health` reported `authentication_failed`. The runner stopped after the first access failure; 49 live requests were not sent. No credentials or billing settings were changed.

| Metric | Result |
| --- | --- |
| Overall and per-category answer accuracy | Not measured: zero successful live answers |
| Citation correctness | Not measured |
| Live calculation accuracy | Not measured |
| Correct and incorrect refusal rates | Not measured; HTTP 503 is not a textbook refusal |
| Mean and median response latency | 974.898 ms each for one failed request; successful-answer latency was not measured |

The [machine-readable run](./backend/evaluation/results/held_out_run.json) records unavailable rates as `null`, not zero. Latency is measured from request dispatch to response through the in-process FastAPI test client, after startup. It includes the provider call but not browser or socket overhead.

### Held-out local retrieval and arithmetic

The real local MiniLM, FAISS, BM25, and RRF retriever processed all 50 questions. The 10 out-of-book cases have no gold evidence and are excluded from recall. Scores below use the top 7 canonical records **before** calculation-specific companion expansion.

| Category | All expected records in top 7 | Mean recall@7 |
| --- | ---: | ---: |
| Text | 10/10 | 100% |
| Table | 10/10 | 100% |
| Figure | 10/10 | 100% |
| Calculation | 9/10 | 95% |
| **Overall** | **39/40** | **98.75%** |

For **C03**, retrieval ranked the medical-test worked example first on PDF page 11 but did not return the separate Bayes formula record in the top seven. Recall was therefore 1/2 for that item. The answer service can add the Bayes record as a verified companion to this example; that does not change the raw recall metric, and no live result was observed for C03. Correct record retrieval also does not guarantee complete visual facts or a correct answer.

The **nine numeric cases** matched independently calculated reference values when given the declared inputs directly to the real Python calculation registry. This is an arithmetic check, not a result for Gemini tool selection or a live calculation accuracy claim. `C10` requires a clarification rather than a numeric result.

## Development failures, improvements, and retests

The baseline retriever found the correct figure at **rank 1** on all three failures, but each canonical record contained only its caption. The caption did not contain the visible labels or values needed to support the expected answer. The fix was to read those details directly from the verified PDF crops and publish structured descriptions in the [review ledger](./backend/app/ingestion/figure_reviews.json); no evaluation questions or answer keys are consulted at runtime.

The table shows actual before-and-after API outcomes from a **controlled regression** carrying the same model draft and exact quote requests to the real FastAPI grounding code. Before the change, the missing quotes were rejected without calling the review step. After the change, the quotes were found and the response included the correct source. The draft and review are fixtures; this is not a live Gemini generation test. The [before](./backend/evaluation/results/development_before.json) and [after](./backend/evaluation/results/development_after.json) runs use real local retrieval and contain the full rankings and observed evidence-scope checks.

| Original development question | Expected textbook answer | Observed baseline result and retrieved sources | Applied improvement and retest |
| --- | --- | --- | --- |
| Read the legend of Figure 5.3.1: what AUC does it print for each of the two models and what is k for k-NN? | Logistic regression AUC 0.86; k-NN AUC 0.95, k=15. | Actual controlled API: 502, `The answer provider could not produce a verified response.` Retrieved Figure 5.3.1 (PDF 27), k-NN prose (29), and Figure 6.1.1 (29). The target caption lacked both legend entries. | Transcribed the actual ROC legend, axes and dashed baseline. The real retriever now supplies both entries; the controlled retest returned 200 with the facts and Figure 5.3.1, PDF 27. |
| Which mean and standard deviation pairs are printed in the left legend of Figure 2.2.1, and what correlation is printed on the right? | Mean and standard deviation pairs (0, 1), (0, 2), (2, 0.7); correlation 0.7. | Actual controlled API: 502 with the same safe detail. Retrieved Figure 2.2.1 (PDF 12), Figure 9.3.1 (45), and probability prose (11). The target caption named the plots but lacked the printed pairs and correlation. | Transcribed the three legend entries and bivariate title. The real retriever now supplies all four values; controlled retest returned 200 with Figure 2.2.1, PDF 12. |
| In Figure 8.2.1, which activation is a dashed line, and how does it differ from the solid ReLU line for negative inputs? | Dashed purple Leaky ReLU slopes below zero; solid green ReLU stays at zero. | Actual controlled API: 502 with the same safe detail. Retrieved Figure 8.2.1, activation prose, and the ReLU formula (all PDF 39). The figure caption did not identify any curve. | Recorded line styles and the negative-input behaviour, without assigning an unprinted slope. The real retriever now supplies both facts; controlled retest returned 200 with Figure 8.2.1, PDF 39. |

| Same 30 development questions and settings | Before | After |
| --- | ---: | ---: |
| All expected evidence in top 7 | 30/30 | 30/30 |
| Mean recall@7 | 100% | 100% |
| Mean reciprocal rank | 0.8678 | 0.8678 |
| Complete visual fact coverage on the three targeted cases | 0/3 | 3/3 |

This is an **evidence coverage improvement**, not a ranking improvement. The deployed retrieval settings remain unchanged. The rebuilt index contains 213 searchable vectors. Eight figures still have caption-only evidence, limiting answers about details absent from the captions.

## How scoring works

- **Numerical checks:** compare only the final deterministic `Result:` value, coordinate order and unit against the per-case tolerance. Intermediate numbers do not count.
- **Source checks:** validate the returned locator tuples against the verified corpus; check required sources and duplicates. Flag additional known sources for review rather than assuming correctness. Recall uses canonical record IDs, not just matching page numbers.
- **Refusals:** a textbook abstention must be distinct from an HTTP error. The server's explicit abstention can be scored automatically; ambiguous replies require review.
- **Prose:** mark cases `needs_human_review` instead of string-matching the reference facts. Reviewers check all key facts, corrections of false premises, and unsupported material against the textbook. Record a rationale plus the reply hash so a judgement cannot be silently reused on a different response. Automatic metrics report the numerator and number scored; unreviewed cases do not enter their denominator.

## Reproduce

Run from the repository root in Windows PowerShell. Rebuild the corpus and index first if they are missing or stale, using the [setup commands](./README.md#backend-build-and-test-commands).

```powershell
# Real local retrieval and deterministic arithmetic; no provider calls.
.\.venv\Scripts\python.exe -m backend.evaluation --output backend/data/processed/held_out_local.json

# Real FastAPI and Gemini. A provider access/quota blocker stops the run and writes a partial report.
.\.venv\Scripts\python.exe -m backend.evaluation --live --output backend/data/processed/held_out_live.json

# Repeat the development retrieval and visual coverage checks with the current index.
.\.venv\Scripts\python.exe -m backend.evaluation.development --output backend/data/processed/development_evaluation.json

# Run unit and API integration tests, plus frontend build and controlled browser checks.
.\.venv\Scripts\python.exe -m pytest -W error
npm.cmd --prefix .\frontend run build
npm.cmd --prefix .\frontend run test:e2e
```

To rescore saved answers without new Gemini calls, provide a JSON object keyed by case ID whose entries have `response_sha256` from the result, `reason`, and an `answer_correct` or `citation_correct` Boolean where review is requested. Run `python -m backend.evaluation --rescore <recorded-run.json> --reviews <reviews.json> --output <graded-run.json>` with the same dataset and corpus. A stale reply hash is rejected.

## Final local verification, 9 December 2026

- Backend: **217 tests passed** with warnings treated as errors.
- Dependency check: `pip check` found no broken requirements.
- Frontend production build: succeeded.
- Controlled Playwright: **6 passed**, **1 live test skipped**.
- Frontend production dependency audit: **0 vulnerabilities**.
- Held-out local run: 50 cases processed; 39 of 40 answerable cases found every expected canonical evidence record in top 7 (98.75% mean recall@7). Nine numeric cases matched independent Python references; C10 requires clarification.
- Live Gemini: blocked after the first held-out case by `provider_access_denied`. No live answer accuracy or live citation grade is claimed.
