# MLens — agent handoff

**Checkpoint: 2026-12-10, Groq migration.** The default text provider is Groq `openai/gpt-oss-120b`; Gemini text is opt-in and vision generation remains offline. See [TEST_REPORT.md](./TEST_REPORT.md) for live outputs, quota interruptions, and grades. The recruiter changed the delivery requirement to a **public** repository, and the applicant authorized pushing to the public `origin` on 2026-12-10. The textbook PDF, generated data, local figure ledger, and keys remain ignored by Git.

## Start here

1. Open the **same workspace** when switching agents. Read [AGENTS.md](./AGENTS.md) for permanent constraints, [PROJECT_PLAN.md](./PROJECT_PLAN.md) for the phase order, [README.md](./README.md) for commands, and [DEVELOPMENT_LOG.md](./DEVELOPMENT_LOG.md) for verification, mistakes, and fixes.
2. Run `git status --short --branch` before editing. Local `main` tracks `origin/main`. Ask before each future push. A local copy of the supplied textbook is needed for a rebuild.
3. Check the current user's request before starting further work. Use [SUBMISSION_CHECKLIST.md](./SUBMISSION_CHECKLIST.md) for open release items. Do not reimplement earlier phases or rebuild valid data without a reason.

## Completed work

| Phase | What is available | Where to look |
| --- | --- | --- |
| 0 — Plan and inspect | Confirmed the supplied textbook is the only corpus, verified its 48 physical pages, and mapped the caption inventory. No separate problem-statement PDF was found. | [Plan](./PROJECT_PLAN.md), [Phase 0 findings](./DEVELOPMENT_LOG.md) |
| 1 — Scaffold | Python 3.11 FastAPI backend and React/Vite/Tailwind frontend. Health and local CORS work. Invalid questions return `422`; valid `/ask` requests now use the Phase 7 service. | [API routes](./backend/app/routes.py), [schemas](./backend/app/schemas.py), [UI shell](./frontend/src/App.jsx) |
| 2 — PDF text and layout | 624 structured text/layout records with physical and printed page references, reading order, and boxes. Preserves cross-page paragraphs, raw debug text, captions, definitions, and worked examples. | [Ingestion entry point](./backend/app/ingestion/__main__.py), [manifest](./backend/data/extracted/document_manifest.json), [pages](./backend/data/extracted/pages.json), [text](./backend/data/extracted/text.json) |
| 3 — Tables | All 15 tables visually verified: 71 body rows and 267 populated body cells. Structured grids retain blanks, units, wrap boundaries, and merged cells. The text pipeline flags 35 duplicated body records and 15 standalone table captions. | [Table extraction](./backend/app/ingestion/tables.py), [review and correction rules](./backend/app/ingestion/table_rules.json), [tables](./backend/data/extracted/tables.json), [table crops](./backend/data/extracted/table_images/) |
| 4 — Figures | The pipeline processes all 18 crops. A completed review ledger remains available only in the local working copy; it is ignored and staged for removal from the next tree. The tracked [template](./backend/app/ingestion/figure_reviews.template.json) contains a synthetic example only. | [Figure command](./backend/app/ingestion/figures.py), [local-review workflow](./README.md#rebuild-the-knowledge-base-and-index), [figure records](./backend/data/extracted/figures.json), [figure crops](./backend/data/figures/) |
| 5 — Formulas and chunks | 43 source-backed formulas (10 printed, 33 derived from the book’s wording), keeping typed inputs, units, source anchors, and linked worked examples. All 10 worked examples and 49 definitions remain complete. Current build: 237 chunks, of which 214 are indexable (including 37 discovery children) and 23 are non-indexable complete parents. The original Phase 5 build had 223 chunks; the count grew after the figure-review and formula rebuilds. | [Formula specs](./backend/app/ingestion/formula_specs.json), [knowledge-base command](./backend/app/ingestion/knowledge_base.py), [formulas](./backend/data/extracted/formulas.json), [chunks](./backend/data/processed/chunks.json), [chunking report](./backend/data/processed/chunking_report.json) |
| 6 — Persistent hybrid retrieval | CPU MiniLM and FAISS `IndexFlatIP` over 214 unit-normalized, 384-dimensional vectors. BM25 and RRF return complete canonical evidence, with explicit typed-label priority and detailed ranking traces. Both methods found every expected source for 15/15 development questions in the top 7; hybrid did not improve overall ranking on this set. | [Retrieval package](./backend/app/retrieval/) |
| 7 — Grounding, calculator, and API | Lazy local retrieval initialization, typed Gemini drafts and a separate support review, exact-quote/evidence-ID validation, server-owned citations, and a deterministic calculator with 19 formula-ID adapters. Missing/invalid artifacts, provider failures/timeouts, unsupported calculations, and textbook abstentions have distinct outcomes. | [Answering service](./backend/app/answering/), [calculator dispatcher](./backend/app/calculation/dispatcher.py), [API routes](./backend/app/routes.py), [answering tests](./backend/tests/test_answering.py), [retrieval integration test](./backend/tests/test_answering_integration.py) |
| 11 — Held-out evaluation | A 50-case, 10-per-category suite is separate from runtime fixtures. Live Gemini was attempted once and blocked by access denial. Local retrieval found every expected record in top 7 for 39/40 answerable cases (98.75% mean recall@7); nine numeric cases matched independent references. Evaluation fixtures and raw results remain in the publication audit scope. | [Evaluation runner](./backend/evaluation/__main__.py), [test report](./TEST_REPORT.md) |
| 12 — Release preparation | Added architecture, AI usage, demo walkthrough, placeholder-only environment template, reproducible test/evaluation commands, and local release verification. Published to the public GitHub repository, as the updated requirement asks. | [Architecture](./ARCHITECTURE.md), [AI usage](./AI_USAGE.md), [demo walkthrough](./DEMO_WALKTHROUGH.md), [test report](./TEST_REPORT.md), [.env.example](./.env.example) |

## Contracts and pitfalls to preserve

- **Source and citations:** only the supplied PDF is factual evidence. The public citation shape remains `{section, page, type, label}` with a one-based physical PDF page. Keep labels and printed page labels separate, use empty labels for text/formula citations, and verify each emitted citation from stored evidence rather than model output.
- **Search versus evidence:** for indexing, use `searchable_text` only when `indexable: true`. A discovery match with `parent_id` must resolve to the complete parent `content` and its `source_refs`; group sibling matches rather than substituting children for evidence. Prose locators may span pages. Do not add excluded table duplicates or raw layout text back into general prose. Caption-only figures support only what their captions say, not a guessed reading of the image.
- **Model and token budget:** the embedding model is `sentence-transformers/all-MiniLM-L6-v2`, revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`. [The tokenizer helper](./backend/app/ingestion/embedding_tokens.py) pins its tokenizer hash. Counts include special tokens; the embedding limit is 256 and the largest indexable chunk is 250. The verified local weights and index are present but ignored by Git. Keep FAISS CPU 1.11.0 on this host unless a replacement is tested: two newer wheels were blocked by Windows Application Control. Keep the Windows MiniLM worker separate from FAISS to avoid the verified OpenMP conflict.
- **Layout review:** preserve merged headers, cell relationships, figure branches, units, and glyph order as verified against the locally supplied PDF. Do not update table or figure review digests just to silence a failed check; compare with the source crop.
- **Calculations:** [formula_registry.py](./backend/app/ingestion/formula_registry.py) validates formula expressions and emits declarative trees but does not execute them. Phase 7 execution is a separate allowlist in [dispatcher.py](./backend/app/calculation/dispatcher.py); unsupported registry entries are not executable. Keep numeric provenance and units validated, and never use `eval`, `exec`, or model-generated code. An operational error is not a textbook abstention.
- **Vision service:** [figure vision](./backend/app/ingestion/figure_vision.py) is optional. No paid API is required: reviewers can write descriptions from local crops and verify them against the supplied PDF. If Gemini is unavailable, process all crops and leave unreviewed descriptions pending; never substitute placeholders. Keep credentials only in the ignored backend environment.

## Verify or rebuild locally

Run commands from the project root in Windows PowerShell. Use the existing Python 3.11 environment here; for a fresh setup, follow the dependency instructions in [README.md](./README.md).

```powershell
.\.venv\Scripts\python.exe -m pytest -W error
.\.venv\Scripts\python.exe -m pip check
```

The backend baseline is **217 tests passed** with warnings treated as errors. The Phase 11 suite also passed and the full frontend controlled suite passed. See the [development log](./DEVELOPMENT_LOG.md) for separate live checks. The textbook remains unchanged. If an agent switches to a different folder, check the artifacts before assuming anything is missing from the project: the PDF, extraction outputs, crops, figure cache, model cache, and processed data are ignored by Git.

If local generated data are missing or the extraction code changed, rebuild in dependency order. The figure command with no options uses the configured local ledger and cache and does not contact Gemini. A clean checkout has no completed ledger; initialize an empty one with `.\.venv\Scripts\python.exe -m backend.app.ingestion.figures --init-review-ledger`, then manually review the crops or use optional vision drafts. `MLENS_FIGURE_REVIEWS_PATH` selects the local ledger; the default is ignored by Git.

```powershell
.\.venv\Scripts\python.exe -m backend.app.ingestion
.\.venv\Scripts\python.exe -m backend.app.ingestion.figures
.\.venv\Scripts\python.exe -m backend.app.ingestion.knowledge_base --offline
.\.venv\Scripts\python.exe -m backend.app.retrieval build --offline
```

The knowledge-base command needs the pinned tokenizer; the retrieval build also needs the model weights. If a cache is absent, omit `--offline` on the corresponding command for its initial download. Neither command calls Gemini. Phase 12 verified ten reviewed descriptions rebuild from the source-controlled ledger without a local vision cache. Consult [README.md](./README.md) for inspection, evaluation, web server, and endpoint commands.

## Phase 8 calculation checkpoint

- The [dispatcher](./backend/app/calculation/dispatcher.py) contains 22 typed operations. [Verified supplemental anchors](./backend/app/calculation/evidence.py) connect medical testing, softmax, and neural parameter counts to source evidence not offered as dedicated Phase 5 formulas.
- Gemini proposes an operation and operands; the server validates units, source occurrence, input provenance, dimensions, and domains, then formats the computed result and steps in Python. No model-generated arithmetic or model rewrite is accepted. Distinguish a missing input, an unsupported operation, and a provider failure.
- Baseline: **173 tests passed** with warnings treated as errors, including real retrieval with a mocked model. `pip check` found no broken requirements. The latest recorded live Gemini access issue is still HTTP 403; Phase 8 did not send a request.

## Phase 9 backend checkpoint

- [Startup](./backend/app/main.py) verifies the document and warms MiniLM/FAISS on worker threads, without a live Gemini request. [Document endpoints](./backend/app/routes.py) serve only verified assets from the textbook and checked inventories. `GET /health` reports liveness and readiness separately; configured credentials do not imply provider access.
- `POST /ask` keeps the exact public response shape. Offline ASGI integration exercises real retrieval with a mocked answer provider for text, tables, figures, calculations, mixed sources, false premises, and unsupported questions. The four original company questions were supplied later and live only in the Playwright live test; see the TEST_REPORT section on them.
- See [README.md](./README.md) for the exact build, index, backend, and test commands and the distinct error responses by status code.

## Phase 10 frontend checkpoint

- [React chat](./frontend/src/ChatPanel.jsx) sends only the current `question`. Browser-local history never becomes backend context. Markdown and KaTeX render without raw HTML or remote images. Desktop panels collapse, while compact layouts use keyboard-accessible drawers.
- [Evidence previews](./frontend/src/EvidencePanel.jsx) use the real metadata, figure, table, and physical-page endpoints. The document browser works even when Gemini is unavailable. [Playwright coverage](./frontend/tests) distinguishes controlled cases from an opt-in real backend smoke test.
- Latest verification: production build and six controlled browser journeys passed; `npm audit` found no vulnerabilities. Exact commands are in [README.md](./README.md).
- The browser smoke test reached FastAPI and verified the actual document, PDF, page, figure, and table routes. One live `/ask` returned `503`, logged as `provider_access_denied`; the UI showed a retryable error. No credential or billing changes were made.

## Phase 11–12 release verification

- The pre-Groq Phase 11 report records **98.75% mean retrieval recall@7** and nine direct arithmetic checks; the Gemini live run stopped at the first HTTP 503 and measured no Gemini answer accuracy. Current Groq live outcomes are in the [Groq section of TEST_REPORT.md](./TEST_REPORT.md#groq-migration--10-december-2026).
- The prior clean Windows archive rebuilt the corpus and index with a locally supplied review ledger. The current release change additionally verifies a clean setup with no ledger, initializes an empty local ledger for all 18 crops, and keeps detailed figure evidence pending until human review. See the latest [TEST_REPORT.md](./TEST_REPORT.md) section for current results.
- Latest local verification (10 December 2026, after the figure-ledger decoupling): **231 backend tests passed**, `pip check` found no broken requirements, the frontend production build passed, and controlled Playwright passed **6 tests** with the opt-in live test skipped. The 120B primary run has 27 successful responses and one quota-blocked response. The separate 20B run stopped at F10: 13 HTTP 200 responses, six errors, and four unrun cases; nine successful answers still need human review.
- [AI_USAGE.md](./AI_USAGE.md) now reflects the applicant's confirmed AI use, contribution, design choices, and NidusLab permissions. [DEMO_SCRIPT.md](./DEMO_SCRIPT.md) distinguishes controlled API outcomes from live provider results.

## External blockers

1. The 120B primary run exceeds the 20-answer minimum and is scored in [TEST_REPORT.md](./TEST_REPORT.md). The quota-limited 20B run is supplementary, partially unreviewed, and reported separately. Do not combine model scores or infer answer accuracy from arithmetic or retrieval alone. Gemini live verification is optional and remains unverified.
2. The four original NidusLab questions are now in the live-only evaluation prompts. Their latest exact replay returned HTTP 429 for all four; older successful outputs and the new failures are separated in [TEST_REPORT.md](./TEST_REPORT.md#original-niduslab-questions--exact-live-replay). Do not count the latest rate-limited run as a pass.
3. Resolved 2026-12-10: the recruiter now requires a public repository and the applicant authorized the push. Earlier history still contains the figure ledger and evaluation artifacts; do not rewrite history without approval. Keep the textbook PDF and generated data out of Git.
4. NidusLab permits task development, testing, demonstration, and committing saved figure descriptions, but not public redistribution of the full textbook or extracted contents. The applicant requests keeping the current key out of Git. A separate credential-shaped value in a local IDE checkpoint has not been inspected or verified; do not expose it or rewrite checkpoint/history.

## Keeping this handoff useful

Update the checkpoint, completed phases, artifact counts, last verified commands, and active blockers when work changes. Put detailed history, failed attempts, and retest results in [DEVELOPMENT_LOG.md](./DEVELOPMENT_LOG.md). This file is a navigation and status snapshot; it does not override permanent instructions or a newer request from the user.
