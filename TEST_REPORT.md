# MLens test and evaluation report

## Groq migration — 10 December 2026

The original Gemini live run below is historical, not the current provider status. An authenticated minimal completion returned HTTP `200` for both `openai/gpt-oss-120b` (default) and `openai/gpt-oss-20b` (explicit alternative). Live answer verification uses `openai/gpt-oss-120b` unless otherwise marked. The connection returned an 8,000-token-per-minute budget. Requests use Groq Cloud only for inference, with no web or external retrieval tools.

### Required live acceptance checks

Every prior outcome below came through Chromium → React → FastAPI → local FAISS/BM25 → Groq. No provider response was mocked. Full responses are not reproduced here; some response artifacts were committed in prior public history, as noted in the publication audit below.

| Prompt ID | Earlier live outcome | Validation |
| --- | --- | --- |
| Q1 | HTTP 200 | Answer, API shape, and source locator validated |
| Q2 | HTTP 200 | Decision and source locator validated |
| Q3 | HTTP 200 | Deterministic calculation, working, API shape, and formula locators validated |
| Q4 | HTTP 200 | False-premise handling, source locators, and API shape validated |
| Q5 | HTTP 200 | Out-of-book abstention and empty-source contract validated |

Three additional live probes and browser source-preview workflows were exercised. An early request returned a real upstream `502` and one answer was incomplete; later focused retests passed their targeted checks. Detailed prompts and response bodies are retained only in local evaluation artifacts.

### Original NidusLab questions — exact live replay

The applicant supplied the four original questions and confirmed that they are evaluation-only. They are represented as live-test prompts in [the Playwright evaluation](./frontend/tests/live.spec.js), not as runtime logic or retrieval data. The latest exact replay traversed React, FastAPI, local retrieval, and the configured Groq provider. All four requests returned HTTP `429` with the safe rate-limit response and no answer or citations; this replay did not verify them. Raw responses remain in ignored local data and are not part of the public report.

| Prompt ID | Latest exact replay | Earlier live run |
| --- | --- | --- |
| Q1 | `429`; not scored | `200`; acceptance checks passed |
| Q2 | `429`; not scored | `200`; acceptance checks passed |
| Q3 | `429`; not scored | `200` on the same task inputs with an equivalent earlier wording; the exact original wording was not successfully re-confirmed live |
| Q4 | `429`; not scored | `200` on the focused retest; acceptance checks passed |

Earlier successes are historical observations and do not turn the latest rate-limited replay into a pass. Raw answer artifacts are ignored in the current worktree and are not linked from this report, but earlier copies remain in public history. When the provider returns HTTP `200`, the live test asserts the exact API response shape, required source tuples, and calculation working.

### Primary-model held-out run

The 120B primary run recorded 27 successful answers. On case C05, the final request returned `429`; a diagnostic check confirmed the upstream daily limit rather than an unavailable model. Earlier cooldowns were transient. There were 11 FastAPI 429 attempts including recovered cases; they are not counted as refusals. The primary run exceeded the 20-question minimum without counting any browser, mock, or offline reply. Detailed response and review artifacts are not reproduced in this report; earlier Git copies remain part of the publication audit blocker.

| Metric | GPT-OSS 120B on completed primary cases |
| --- | ---: |
| All required facts or valid abstention | 24/27 (88.89%) |
| Text | 4/7 (57.14%) |
| Table | 7/7 |
| Figure | 5/5 |
| Calculation | 4/4 |
| Out-of-book refusal | 4/4 |
| Citation correctness | 25/27 (92.59%) |
| Successful response latency, mean / median | 2.436 s / 2.064 s |
| Raw retrieval recall@7 (40 answerable cases) | 98.75%; 39/40 contained every gold record |

The rubric counts a partially correct answer as incorrect when it omits a required fact. Answer completeness and citation correctness are scored separately.

### Supplemental GPT-OSS 20B run

The supplementary 20B run covered 23 cases not completed in the 120B run. It stopped after a quota/rate-limit response. Thirteen cases returned HTTP `200`, six ended in HTTP errors, and four were not run. Citation correctness was 13/13, but only four answers were automatically gradable; the other nine successful answers need human review. This run does **not** establish prose or calculation accuracy for 20B and must not be merged into the 120B scores. Retrieval found all expected records in the top 7 for its answerable subset; this is a retrieval measure, not an answer score. Raw responses and rubrics are not reproduced here; historical Git copies remain in the audit scope.

### Post-migration local verification — 10 December 2026

- Backend: **226 tests passed** with warnings treated as errors; `pip check` found no broken requirements.
- Frontend production build passed. Controlled Playwright: **6 passed**, with the opt-in live test skipped.
- These are local checks, separate from the live provider and browser outcomes above.

### Release check — 10 December 2026 (later)

- Backend: **231 tests passed** with warnings treated as errors; `pip check` clean. Frontend build passed; `npm audit` 0 vulnerabilities; controlled Playwright **6 passed**, live test skipped.
- Live API: one text question returned HTTP 200 with a correct, correctly cited answer. Other category checks were blocked by Groq `429` (`Retry-After` up to 2,073 s); they are not counted as passes.

### How to reproduce the current live checks

Start the local API and frontend with [README.md](./README.md#run-the-two-servers). Run one quota-heavy job at a time:

```powershell
# Real FastAPI and Groq, with incremental checkpoints and a bounded token-rate cooldown.
.\.venv\Scripts\python.exe -m backend.evaluation --live --pace 20 --max-rate-wait 60 --output backend/data/processed/groq_live.json

# Resume after a quota interruption without resending completed cases.
.\.venv\Scripts\python.exe -m backend.evaluation --live --pace 20 --max-rate-wait 60 --resume backend/data/processed/groq_live.json --output backend/data/processed/groq_live.json

# Optional separate-model run for unanswered cases only; does not change the application default.
$env:GROQ_MODEL = 'openai/gpt-oss-20b'
.\.venv\Scripts\python.exe -m backend.evaluation --live --pace 18 --max-rate-wait 60 --unanswered-from backend/data/processed/groq_live.json --output backend/data/processed/groq_20b_remaining.json
Remove-Item Env:GROQ_MODEL

# Live browser acceptance test. Omit MLENS_LIVE_API for controlled browser tests.
$env:MLENS_LIVE_API = '1'
npm.cmd --prefix frontend run test:e2e -- tests/live.spec.js --workers=1
Remove-Item Env:MLENS_LIVE_API
```

Raw responses and detailed rubrics are not reproduced in this report. The summary metrics distinguish provider responses, HTTP errors, citation checks, and human-reviewed prose scores. FastAPI attempt counts include 429 attempts recorded by the evaluator, not every internal Groq call; answer latency excludes inter-question pacing but includes any in-request provider cooldown. Prior raw artifacts in Git history are a release blocker.

### Prior Gemini benchmark (historical)

**Run date:** 9 December 2026 · **Live answer evaluation:** blocked by Gemini access denial.

## Dataset and method

The held-out dataset contains **50 questions: 10 each for text, tables, figures, calculations, and out-of-book requests**. The reference facts, labels, and physical page numbers were checked against the 48-page original PDF. Table answers were read by row and column; visual details were checked against the rendered PDF figures. Numerical expectations were derived separately from the printed formulas and worked examples before comparing them with Python. For out-of-book cases, the relevant sections were checked alongside a full-document text search for the requested details. The underlying evaluation files are not linked here and remain a publication blocker.

The cases exercise paraphrases, false premises, comparisons, multi-source answers, new calculation inputs, missing inputs, and attempts to force unsupported claims. The dataset is separate from the development fixtures. Only development results were used to change figure evidence. The four original company questions were later supplied and are run as separate live-only prompts; they are not represented as part of this 50-case set.

The [evaluation runner](./backend/evaluation/__main__.py) measures retrieval locally against canonical evidence IDs and submits only the question to the actual FastAPI `/ask` when `--live` is enabled. It records HTTP status, body, latency, and separate retrieval rankings. This report does not reproduce raw response bodies; some result artifacts remain tracked or historically reachable and are included in the publication audit blocker.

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

Unavailable rates are recorded as `null`, not zero. Latency is measured from request dispatch to response through the in-process FastAPI test client, after startup. It includes the provider call but not browser or socket overhead.

### Held-out local retrieval and arithmetic

The real local MiniLM, FAISS, BM25, and RRF retriever processed all 50 questions. The 10 out-of-book cases have no gold evidence and are excluded from recall. Scores below use the top 7 canonical records **before** calculation-specific companion expansion.

| Category | All expected records in top 7 | Mean recall@7 |
| --- | ---: | ---: |
| Text | 10/10 | 100% |
| Table | 10/10 | 100% |
| Figure | 10/10 | 100% |
| Calculation | 9/10 | 95% |
| **Overall** | **39/40** | **98.75%** |

One multi-record case did not retrieve every expected record in the top seven. Correct record retrieval also does not guarantee a complete or correct generated answer.

The **nine numeric cases** matched independently calculated reference values when given the declared inputs directly to the real Python calculation registry. This is an arithmetic check, not a result for Gemini tool selection or a live calculation accuracy claim. `C10` requires a clarification rather than a numeric result.

## Development failures, improvements, and retests

The baseline retriever found the target figure at **rank 1** on all three development failures, but caption-only records did not support the visual details required by the questions. Source-verified descriptions were added to the local review ledger; no evaluation questions or answer keys are consulted at runtime. The ledger's public distribution remains unresolved and it is not approved for a public push.

The controlled regression repeated three development cases through real FastAPI grounding with model drafts and reviews held constant. The pre-change replies failed validation when captions lacked the necessary visual details; after the ledger update, those controlled cases passed. Fixture outputs and detailed answer keys are not reproduced here; some evaluation fixtures/results remain tracked and are a publication blocker.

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

## Phase 12 release verification

| Check | Observed result |
| --- | --- |
| Fresh Windows installation | Installed from an isolated Git archive of `HEAD` with the Phase 12 figure-ledger/test changes applied locally. The archive started without project environments, generated data, or model/vision caches. `pip install -r backend/requirements.txt`, `pip check`, and `npm ci` succeeded. The original textbook was supplied separately, locally. |
| Clean knowledge base | Regenerated 624 layout/text records, 15 verified tables, 18 PNG crops and 43 formula records. Ten reviewed figure descriptions were restored without a Gemini request or a vision cache. Generated 228 chunks, of which 213 were indexed into FAISS (384 dimensions). Both the chunks and the FAISS index matched the Phase 11 evaluation hashes. |
| Backend | `python -m pytest -W error`: **217 passed**, including real-retriever API tests with a controlled Gemini boundary. |
| Frontend | `npm run build` passed on fresh dependencies; `npm audit --omit=dev` found zero vulnerabilities. The built frontend contained no PDF or checked credential patterns. |
| Browser | **6 controlled Playwright tests** and **1 real-backend smoke test** passed against the production preview. The live check loaded real document assets, then observed HTTP `503` and the expected retry UI. Its pass did not verify answer generation. |
| Documentation | All three Mermaid diagrams parsed and rendered in Chromium. |

The clean environment repeated all 50 local evaluation cases: every expected record was found in 39 of 40 answerable cases (98.75% mean recall@7). No provider call was made by that repeat run.

### Controlled API contract checks

The controlled end-to-end suite exercised supported answers, deterministic calculations, false-premise handling, and abstention through real FastAPI and local retrieval. It verified the exact `{"answer", "sources"}` response keys and citation-field shape; controlled model replies are not counted as live provider results. Raw response examples are not reproduced here.

## Local figure-ledger workflow and publication audit — 10 December 2026

### Rebuild verification

- The completed development ledger remains on the developer's machine, is ignored by Git, and is staged for removal from the next tree. Its local bytes were verified unchanged. The tracked public template contains only a synthetic flowchart and is rejected as a runtime ledger because its example identifier is not part of the supplied document.
- In a clean temporary workspace created from the public source tree without the completed ledger, a separately supplied textbook completed text/table extraction and produced **18 crops**. `--init-review-ledger` created an empty ledger; all 18 figure descriptions remained pending and no placeholder description was created.
- An empty review ledger is not sufficient for a complete knowledge-base build: the formula registry deliberately blocks a figure-derived equation until that crop has been checked. After supplying the local completed ledger, the clean workspace rebuilt all **18 reviewed figures**, **43 formulas**, **237 chunks**, and a **214-vector** FAISS index without a vision API request.
- Fresh Windows backend dependencies installed successfully and `pip check` was clean. In the clean workspace, **231 backend tests passed**, including **7 controlled end-to-end API cases** covering text, tables, figures, calculations, and out-of-book questions. The fresh frontend install reported zero npm audit vulnerabilities; the production build passed and controlled Playwright passed **6 tests** with the opt-in live test skipped.
- The project working copy also passed **231 backend tests**, `pip check`, and the frontend production build. No live Groq or Gemini request was made for this workflow.

### Publication audit result: blocked

- The public `origin/main` and remote `main` both pointed to `10009d1cf2d9cd4f37636aee10fa4bd4492fac00` during this audit. Its reachable history already contains the completed figure ledger (including commit `2a96d70`) and prior evaluation/response artifacts. Removing the ledger from the next tree cannot remove those existing public blobs.
- The current source tree also tracks textbook-derived formula/table specifications and evaluation fixtures/results, including expected-fact fields and saved response fields. They require separate redistribution authorization or a separately scoped local-generation/redaction plan before a public release.
- A scan of **356 unique reachable Git blobs** found no high-confidence credential or private-key patterns. The original PDF and generated `backend/data` indexes were not tracked in the current tree/history; only placeholder environment examples and a benign VS Code setting were found among the inspected configuration paths.
- No history rewrite, commit, push, force-push, or deployment was performed. Because the existing public history and current tracked evaluation/formula data are not cleared for redistribution, **the release is not publication-safe**. The requested source changes and tests are local only; do not push until the historical and current-tree content blockers are separately resolved.
