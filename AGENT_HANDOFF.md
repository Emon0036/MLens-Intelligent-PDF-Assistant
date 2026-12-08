# MLens — agent handoff

**Checkpoint: 2026-12-09, after Phase 12 preparation.** Local implementation, held-out evaluation, release documentation, browser verification, and demo preparation are complete. Live Gemini answer scoring remains blocked by provider access denial. Private GitHub publication is blocked because this workspace has no remote or repository-creation credential.

## Start here

1. Open the **same workspace** when switching agents. Read [AGENTS.md](./AGENTS.md) for permanent constraints, [PROJECT_PLAN.md](./PROJECT_PLAN.md) for the phase order, [README.md](./README.md) for commands, and [DEVELOPMENT_LOG.md](./DEVELOPMENT_LOG.md) for verification, mistakes, and fixes.
2. Run `git status --short --branch` before editing. At this checkpoint the local `main` branch has **no commits and no remote**; the existing untracked source files are the project, not disposable changes. Switching agents in this workspace preserves them. A fresh clone will not reproduce this workspace.
3. Check the current user's request before starting further work. Phases 0–12 have local implementation/evaluation artifacts; only live provider access and private GitHub publication require external credentials. Do not reimplement earlier phases or rebuild valid data.

## Completed work

| Phase | What is available | Where to look |
| --- | --- | --- |
| 0 — Plan and inspect | Confirmed the supplied textbook is the only corpus, verified its 48 physical pages, and mapped the caption inventory. No separate problem-statement PDF was found. | [Plan](./PROJECT_PLAN.md), [Phase 0 findings](./DEVELOPMENT_LOG.md) |
| 1 — Scaffold | Python 3.11 FastAPI backend and React/Vite/Tailwind frontend. Health and local CORS work. Invalid questions return `422`; valid `/ask` requests now use the Phase 7 service. | [API routes](./backend/app/routes.py), [schemas](./backend/app/schemas.py), [UI shell](./frontend/src/App.jsx) |
| 2 — PDF text and layout | 624 structured text/layout records with physical and printed page references, reading order, and boxes. Preserves cross-page paragraphs, raw debug text, captions, definitions, and worked examples. | [Ingestion entry point](./backend/app/ingestion/__main__.py), [manifest](./backend/data/extracted/document_manifest.json), [pages](./backend/data/extracted/pages.json), [text](./backend/data/extracted/text.json) |
| 3 — Tables | All 15 tables visually verified: 71 body rows and 267 populated body cells. Structured grids retain blanks, units, wrap boundaries, and merged cells. The text pipeline flags 35 duplicated body records and 15 standalone table captions. | [Table extraction](./backend/app/ingestion/tables.py), [review and correction rules](./backend/app/ingestion/table_rules.json), [tables](./backend/data/extracted/tables.json), [table crops](./backend/data/extracted/table_images/) |
| 4 — Figures | All 18 crops visually checked at 240 DPI. Seven earlier Gemini descriptions were reviewed (one accepted and six corrected); 11 figures are caption-only. The loan-approval tree has all six directed branches and four separate leaves. | [Figure command](./backend/app/ingestion/figures.py), [review ledger](./backend/app/ingestion/figure_reviews.json), [figure records](./backend/data/extracted/figures.json), [review report](./backend/data/extracted/figure_verification_report.json), [figure crops](./backend/data/figures/) |
| 5 — Formulas and chunks | 43 source-backed formulas (10 printed, 33 derived from the book’s wording), keeping typed inputs, units, source anchors, and linked worked examples. All 10 worked examples and 49 definitions remain complete. Published 223 chunks: 211 indexable, 23 discovery children, and 12 non-indexable parents. | [Formula specs](./backend/app/ingestion/formula_specs.json), [knowledge-base command](./backend/app/ingestion/knowledge_base.py), [formulas](./backend/data/extracted/formulas.json), [chunks](./backend/data/processed/chunks.json), [chunking report](./backend/data/processed/chunking_report.json) |
| 6 — Persistent hybrid retrieval | CPU MiniLM and FAISS `IndexFlatIP` over 211 unit-normalized, 384-dimensional vectors. BM25 and RRF return complete canonical evidence, with explicit typed-label priority and detailed ranking traces. Both methods found every expected source for 15/15 development questions in the top 7; hybrid did not improve overall ranking on this set. | [Retrieval package](./backend/app/retrieval/), [index manifest](./backend/data/processed/retrieval_index/index_manifest.json), [development questions](./backend/evaluation/retrieval_dev.json), [actual rankings and metrics](./backend/data/processed/retrieval_evaluation.json) |
| 7 — Grounding, calculator, and API | Lazy local retrieval initialization, typed Gemini drafts and a separate support review, exact-quote/evidence-ID validation, server-owned citations, and a deterministic calculator with 19 formula-ID adapters. Missing/invalid artifacts, provider failures/timeouts, unsupported calculations, and textbook abstentions have distinct outcomes. | [Answering service](./backend/app/answering/), [calculator dispatcher](./backend/app/calculation/dispatcher.py), [API routes](./backend/app/routes.py), [answering tests](./backend/tests/test_answering.py), [retrieval integration test](./backend/tests/test_answering_integration.py) |
| 11 — Held-out evaluation | A 50-case, 10-per-category suite is frozen and separate from runtime fixtures. Live Gemini was attempted once and blocked by access denial. Local retrieval found every expected record in top 7 for 39/40 answerable cases (98.75% mean recall@7); nine numeric cases matched independent references. | [Held-out suite](./backend/evaluation/held_out.json), [evaluation runner](./backend/evaluation/__main__.py), [test report](./TEST_REPORT.md), [live/blocked report](./backend/evaluation/results/held_out_run.json) |
| 12 — Release preparation | Added architecture, AI usage, demo walkthrough, placeholder-only environment template, reproducible test/evaluation commands, and local release verification. Private repository publication and a clean-clone push remain external actions. | [Architecture](./ARCHITECTURE.md), [AI usage](./AI_USAGE.md), [demo walkthrough](./DEMO_WALKTHROUGH.md), [test report](./TEST_REPORT.md), [.env.example](./.env.example) |

## Contracts and pitfalls to preserve

- **Source and citations:** only [Machine_Learning_Essentials.pdf](./Machine_Learning_Essentials.pdf) is factual evidence. Its SHA-256 is `0ad5b52fa4b2788ce6e1d288882eab3b000ba5b307be7e7d0881de3834ab954e`. Public citation shape remains `{section, page, type, label}` with a **one-based physical PDF page**. For example, Figure 7.1.1 is PDF page 33, printed page 29. Keep table and figure labels separate even when their numbers coincide. Use an empty label for text/formula citations, and verify every emitted citation from stored evidence rather than model output.
- **Search versus evidence:** for indexing, use `searchable_text` only when `indexable: true`. A discovery match with `parent_id` must resolve to the complete parent `content` and its `source_refs`; group sibling matches rather than substituting children for evidence. Prose locators may span pages. Do not add excluded table duplicates or raw layout text back into general prose. Caption-only figures support only what their captions say, not a guessed reading of the image.
- **Model and token budget:** the embedding model is `sentence-transformers/all-MiniLM-L6-v2`, revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`. [The tokenizer helper](./backend/app/ingestion/embedding_tokens.py) pins its tokenizer hash. Counts include special tokens; the embedding limit is 256 and the largest indexable chunk is 250. The verified local weights and index are present but ignored by Git. Keep FAISS CPU 1.11.0 on this host unless a replacement is tested: two newer wheels were blocked by Windows Application Control. Keep the Windows MiniLM worker separate from FAISS to avoid the verified OpenMP conflict.
- **Textbook quirks already handled:** preserve the confusion matrix's merged **Actual** and **Predicted** headers, Lasso/Ridge cells under the correct columns, and the appendix table’s five columns. Preserve both loan-tree thresholds and every edge. Keep the extracted anchors and reviewed display text distinct when PDF glyph order differs (for example, `ŷ`). Do not update table or figure review digests just to silence a failed check; compare with the source crop.
- **Calculations:** [formula_registry.py](./backend/app/ingestion/formula_registry.py) validates formula expressions and emits declarative trees but does not execute them. Phase 7 execution is a separate allowlist in [dispatcher.py](./backend/app/calculation/dispatcher.py); unsupported registry entries are not executable. Keep numeric provenance and units validated, and never use `eval`, `exec`, or model-generated code. An operational error is not a textbook abstention.
- **Gemini service:** [figure vision](./backend/app/ingestion/figure_vision.py) and [answer generation](./backend/app/answering/provider.py) use the official Interactions API with configurable models. Phase 4 observed HTTP 403 for project free-tier access; Phase 10 observed `provider_access_denied` and FastAPI returned 503. This does **not** block local ingestion, retrieval, or offline testing. Reuse the seven real cached figure descriptions with their provenance; do not invent placeholders, change billing, or make an unrequested live provider call. Keep credentials only in the ignored backend environment; don't print or copy them into notes or source.

## Verify or rebuild locally

Run commands from the project root in Windows PowerShell. Use the existing Python 3.11 environment here; for a fresh setup, follow the dependency instructions in [README.md](./README.md).

```powershell
.\.venv\Scripts\python.exe -m pytest -W error
.\.venv\Scripts\python.exe -m pip check
```

The backend baseline is **217 tests passed** with warnings treated as errors. The Phase 11 suite also passed and the full frontend controlled suite passed. See the [development log](./DEVELOPMENT_LOG.md) for separate live checks. The textbook remains unchanged. If an agent switches to a different folder, check the artifacts before assuming anything is missing from the project: the PDF, extraction outputs, crops, figure cache, model cache, and processed data are ignored by Git.

If local generated data are missing or the extraction code changed, rebuild in dependency order. The figure command with no options uses its local cache and does not contact Gemini.

```powershell
.\.venv\Scripts\python.exe -m backend.app.ingestion
.\.venv\Scripts\python.exe -m backend.app.ingestion.figures
.\.venv\Scripts\python.exe -m backend.app.ingestion.knowledge_base --offline
.\.venv\Scripts\python.exe -m backend.app.retrieval build --offline
```

The knowledge-base command needs the pinned tokenizer; the retrieval build also needs the model weights. If a cache is absent, omit `--offline` on the corresponding command for its initial download. Neither command calls Gemini. If the local vision cache is absent, use the figure verification report as the source of truth, not the counts in this snapshot. Consult [README.md](./README.md) for inspection, evaluation, web server, and endpoint commands.

## Phase 8 calculation checkpoint

- The [dispatcher](./backend/app/calculation/dispatcher.py) contains 22 typed operations. [Verified supplemental anchors](./backend/app/calculation/evidence.py) connect medical testing, softmax, and neural parameter counts to source evidence not offered as dedicated Phase 5 formulas.
- Gemini proposes an operation and operands; the server validates units, source occurrence, input provenance, dimensions, and domains, then formats the computed result and steps in Python. No model-generated arithmetic or model rewrite is accepted. Distinguish a missing input, an unsupported operation, and a provider failure.
- Baseline: **173 tests passed** with warnings treated as errors, including real retrieval with a mocked model. `pip check` found no broken requirements. The latest recorded live Gemini access issue is still HTTP 403; Phase 8 did not send a request.

## Phase 9 backend checkpoint

- [Startup](./backend/app/main.py) verifies the document and warms MiniLM/FAISS on worker threads, without a live Gemini request. [Document endpoints](./backend/app/routes.py) serve only verified assets from the textbook and checked inventories. `GET /health` reports liveness and readiness separately; configured credentials do not imply provider access.
- `POST /ask` keeps the exact public response shape. Offline ASGI integration exercises real retrieval with a mocked answer provider for text, tables, figures, calculations, mixed sources, false premises, and unsupported questions. The four original company questions were not found in the supplied workspace or the scoped Drive search; do not describe the local representative cases as those originals.
- See [README.md](./README.md) for the exact build, index, backend, and test commands and the distinct error responses by status code.

## Phase 10 frontend checkpoint

- [React chat](./frontend/src/ChatPanel.jsx) sends only the current `question`. Browser-local history never becomes backend context. Markdown and KaTeX render without raw HTML or remote images. Desktop panels collapse, while compact layouts use keyboard-accessible drawers.
- [Evidence previews](./frontend/src/EvidencePanel.jsx) use the real metadata, figure, table, and physical-page endpoints. The document browser works even when Gemini is unavailable. [Playwright coverage](./frontend/tests) distinguishes controlled cases from an opt-in real backend smoke test.
- Latest verification: production build and six controlled browser journeys passed; `npm audit` found no vulnerabilities. Exact commands are in [README.md](./README.md).
- The browser smoke test reached FastAPI and verified the actual document, PDF, page, figure, and table routes. One live `/ask` returned `503`, logged as `provider_access_denied`; the UI showed a retryable error. No credential or billing changes were made.

## External blockers

1. Verify live Gemini answer access and score held-out prose/refusal/citation results. The latest attempt stopped at the first 503; do not infer answer quality from arithmetic or retrieval.
2. Create/push a private GitHub repository using authorized credentials. No remote or repository-creation tool capability is present in this workspace.
3. Verify the original company example questions if they are supplied. They were not found in the supplied project and are not represented by the held-out fixtures.

## Keeping this handoff useful

Update the checkpoint, completed phases, artifact counts, last verified commands, and active blockers when work changes. Put detailed history, failed attempts, and retest results in [DEVELOPMENT_LOG.md](./DEVELOPMENT_LOG.md). This file is a navigation and status snapshot; it does not override permanent instructions or a newer request from the user.
