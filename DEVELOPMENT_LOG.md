# MLens — development log

Dates use the workspace time zone (Asia/Dhaka). Append an entry after each substantive phase or investigation. Distinguish verified results, decisions, open work, and AI assistance.

## 2026-12-07 — Phase 0: workspace and textbook preflight

### Changes and decisions

- Inspected the workspace before writing. The only existing file was [Machine_Learning_Essentials.pdf](./Machine_Learning_Essentials.pdf) (861,571 bytes). Git reported that this directory is not a repository. A recursive PDF search found no separate NidusLab problem statement, so the supplied brief is the requirements baseline.
- Added [AGENTS.md](./AGENTS.md), [PROJECT_PLAN.md](./PROJECT_PLAN.md), and this log. No application, Git repository, Gemini credentials, generated index, or deployment was created.
- Selected offline ingestion, reviewed atomic evidence, BM25 + persistent FAISS, server-owned citation resolution, and a typed deterministic calculator as the implementation approach. Direct PDF page positions are authoritative for API citations.

### Checks performed

- Opened the supplied PDF using PyMuPDF and pdfplumber in a temporary environment outside the workspace. Verified 48 physical pages and scanned captions across every page; the refined caption scan found 15 unique numbered tables and 18 unique numbered figures. Spot-checked rendered pages 8, 13, 33, 39, and 47. Full table-cell, formula, worked-example, and figure verification remains for ingestion.
- Verified that physical page 33 is printed as 29 and contains section 7.1 and Figure 7.1.1. The appendix's Table A.1.1 is on physical page 47 (printed 43).
- Original PDF SHA-256: `0ad5b52fa4b2788ce6e1d288882eab3b000ba5b307be7e7d0881de3834ab954e`.
- Pytest, Gemini calls, and browser tests were not run: the application has not been implemented.

### Observed extraction mistakes

These are real results from the preflight probes, not chatbot failures. Enter separately observed runtime defects and retests when Phase 6 is reached.

| Probe | Observed vs. expected | Explanation and status |
| --- | --- | --- |
| Enumerate embedded images for figure discovery | PyMuPDF reported zero embedded images, but the rendered PDF shows diagrams and plots (for example, physical page 33). | Enumerating raster image objects does not cover vector drawings. Drawing paths were present on the inspected figure pages. Caption identification passed in the refined probe; end-to-end crop extraction remains open. |
| Run default pdfplumber table detection on physical page 13 | Returned no tables; the rendered page clearly contains Table 2.3.1. | The visible table has horizontal rules and no vertical column borders; the default line-based detector missed the cell grid. Use a caption-anchored region and column-aware extraction; retest in Phase 2. |
| Run the same detector on physical page 8 | Returned a two-row, one-column “table” for the Chapter Summary; there is no numbered table on that page. | The summary callout's box and divider can look like table geometry. Require caption association and check the extracted structure; retest in Phase 2. |
| Run a numeric-only caption pattern | It missed Table A.1.1 and its permissive matching overcounted a prose figure reference. | The numeric-only assumption excluded the appendix and treated part of a reference as a caption number. A refined pattern accepted a chapter letter and required the full three-part number; it recovered 15 table and 18 figure labels in the preflight retest. Validate caption locations visually in Phase 2. |

### AI assistance and phase boundary

- Codex inspected the workspace, ran read-only PDF probes, compared sample renders with extraction output, and drafted the three planning documents. No Gemini requests were made and no project secrets were used.
- Phase 1 is unstarted. Final documentation, scored evaluation questions, application-level defect reporting, the private GitHub repository, and demo verification are later-phase work.

## 2026-12-07 — Phase 1: project initialization

### Changes and decisions

- Initialized local Git on `main`; no commit or remote was created. The root [.gitignore](./.gitignore) excludes environment files, local dependencies, generated files, caches, and the original PDF. The textbook remains in place.
- Created a Python 3.11.9 virtual environment in `.venv`. The [FastAPI package](./backend/app) separates settings, Pydantic schemas, route handlers, and app assembly. `GET /health` reports liveness. `POST /ask` returns 422 for missing, blank, non-string, or oversized questions and a documented 503 for valid input. No code pretends to answer the question. Local CORS is configurable through the server-side [.env.example](./.env.example).
- Created the [React/Vite frontend](./frontend) with Tailwind CSS v4, Lucide React, and Framer Motion. The shell calls the health endpoint on load, displays its result, and offers a retry. The public base URL is configured separately from server settings using [frontend/.env.example](./frontend/.env.example).
- Added [README.md](./README.md) with exact Windows PowerShell setup, launch, test, and build commands, plus the Phase 1 API behavior and file map.

### Failures and fixes

- The first Python 3.11 virtual environment launcher was blocked by Windows Application Control (WinError 4551). A Conda fallback did not produce a working interpreter for this terminal. Recreated `.venv` from an Authenticode-verified Python Software Foundation CPython 3.11.9 distribution. The workspace interpreter, backend install, and both API test paths then worked without changing the machine's application-control policy.
- The first Pytest run passed but emitted a Starlette deprecation warning for the old HTTPX test client. Replaced `httpx` with Starlette's supported `httpx2`, removed the old test dependency, and reran with warnings treated as errors.

### Verification

| Check | Observed result |
| --- | --- |
| `python -m pip install -r backend/requirements.txt` and `python -m pip check` in `.venv` | Requirements satisfied; no broken requirements. |
| `python -m pytest -W error` in `.venv` | **18 passed**, with no warnings. Covered health, strict question validation, the 503 response, OpenAPI, and CORS. |
| `npm.cmd --prefix .\frontend ci` and `npm.cmd --prefix .\frontend run build` | Clean install and successful Vite production build on Node.js 26.13.1. |
| Production build with a temporary `VITE_API_BASE_URL` override | Custom URL appeared in the bundle; rebuilt with the default configuration afterward. |
| Live Windows servers and browser | Vite loaded the shell; with FastAPI stopped it showed **Unreachable**, then **Online** after FastAPI started and **Check again** was selected. Browser `GET /health` returned 200 with `{"status":"ok"}`. Live `POST /ask` returned 503 for a valid question and 422 for whitespace-only input. |
| Textbook and Git exclusions | PDF SHA-256 matched the Phase 0 baseline. Git ignored the original PDF, secret files, virtual environment, and generated frontend directories. |

### AI assistance and phase boundary

- Codex implemented and verified the scaffold, diagnosed the Windows interpreter and test dependency issues, and documented the observed results. No Gemini requests, PDF ingestion, retrieval, model downloads, or question answering were run. Phase 2 has not started.

## 2026-12-07 — Phase 2: PDF inspection and structured text extraction

### Changes and decisions

- Added the [offline extractor](./backend/app/ingestion). It resolves the configured PDF path from the project root, verifies physical page count and source SHA-256, and rejects a different PDF even if it also has 48 pages. PyMuPDF 1.26.7 is the only new parsing dependency.
- Preserved unmodified page text, native block/span geometry, ordered blocks, printed labels and PDF page positions, and raster/vector detections in [pages.json](./backend/data/extracted/pages.json). [text.json](./backend/data/extracted/text.json) adds semantic tags, source line IDs, and page-specific bounding boxes. Top-margin running headers and printed page numbers remain visible in the raw layout but are excluded from body records.
- Generated [document_manifest.json](./backend/data/extracted/document_manifest.json) and [inspection_report.json](./backend/data/extracted/inspection_report.json), with source and output checksums, counts, and detected captions and continuations. The JSON outputs are local and ignored by Git because they contain the reference text.
- Restored the backend environment template to placeholders after moving a nonblank key to the Git-ignored local environment file. No credential was used by the extractor.

### Actual extraction results

| Measurement | Count |
| --- | ---: |
| Physical pages / visible printed page numbers | 48 / 47 |
| Raw text blocks / lines | 740 / 2,066 |
| Structured records / cross-page records | 624 / 9 |
| Chapter and appendix headings / section and exercise headings | 10 / 50 |
| Numbered definitions / worked examples / exercises / chapter summaries | 49 / 10 / 35 / 9 |
| Table captions / figure captions / numbered formulas | 15 / 18 / 4 |
| Raster image occurrences / vector paths / running headers | 0 / 4,504 / 35 |
| Line-end hyphens joined / preserved in normalized text | 17 / 3 |

### Observed problems and fixes

- **Mixed fonts split a heading.** The first run missed section 6.1 because PyMuPDF returned the section number and the title as separate lines at the same baseline. Used position and headline font size to reassemble that row. The regenerated text identifies the heading and correctly assigns Chapter 6's first figure to 6.1; the regression test passes.
- **PDF text order lost mathematical structure.** On physical page 11 the numerator and denominator occupy separate raw blocks. The extractor now groups them by the right-aligned equation number and the drawn fraction bar. The sigmoid on page 20 needed an exponent recovered from span position/formatting; the output preserves the negative sign and exponent. Both retain raw span locators, and numbered formulas link to the adjacent explanatory record.
- **Page breaks can include intervening artwork.** The random-search paragraph (26–27) and soft-margin paragraph (35–36) resume after figures, not at the first extracted line on the new page. Ignored non-narrative layout for continuation decisions without dropping it. The Chapter 6 summary (31–32), random-forest definition (34–35), and appendix checklist (47–48) also remain single logical records with separate page locations.
- **Hyphenation is not always a typo.** A source word split such as `reinforce- / ment` is repaired while `seventy-five` and uncertain compounds retain the hyphen. Multi-column table text and plot labels stay as layout records with geometry. The phase does not infer cell structure, figure semantics, or a separate inventory of unnumbered equations.

### Verification and phase boundary

- Compared the generated JSON with rendered PDF pages **5, 11, 16, 18, 33, 39, and 47**, plus page 29 for the split heading. Checked chapter/section headings, formula and example grouping, caption positions, vector detections, appendix numbering, and the distinction between physical and printed pages. Physical 33 is printed 29; physical 47 is printed 43.
- The CLI generated all four outputs. A second CLI run using explicit input and output paths produced byte-identical JSON. Verified that all non-margin lines are assigned once, the documented PowerShell inspection can load the JSON, and the textbook SHA-256 stayed unchanged.
- `python -m pytest -W error` in the project environment: **37 passed** (18 API and 19 extraction cases). The synthetic PDF cases covered raster/vector detection, missing or corrupt input, and rejection of a different 48-page PDF. `python -m pip check` reported no broken requirements.
- Codex implemented the rules and verified the output against source renders. No table-cell reconstruction, vision calls, embeddings, indexing, or answering were added. The web application behavior is unchanged, and the next phase has not started.

## 2026-12-07 — Phase 3: structure-aware table extraction

### Changes and results

- Used the Phase 2 caption IDs and physical page anchors to locate all 15 tables. [table_grid.py](./backend/app/ingestion/table_grid.py) uses horizontal rules, text gutters, and row baselines to build an explicit grid; [tables.py](./backend/app/ingestion/tables.py) checks the grid with pdfplumber 0.11.11 and PyMuPDF 1.26.7 and recovers display text from the positioned source spans.
- Published [tables.json](./backend/data/extracted/tables.json) and [15 rendered source crops](./backend/data/extracted/table_images): **15 verified tables, 71 body rows, and 267 populated body cells**. Records include Markdown, row/column-linked search text, cell line wraps, blank or spanned positions, physical and printed page metadata, and review status.
- In [text.json](./backend/data/extracted/text.json), flagged **35 duplicate body records and 15 caption records** so general-text consumers can avoid indexing the same content separately. No record was partially overlapped in this edition. Raw [pages.json](./backend/data/extracted/pages.json) still retains the original text and coordinates.

### Observed failures and corrections

- On the caption-bounded crops, the default line-based searches in both engines returned no complete tables. Fourteen tables have only horizontal rules; explicit column guides from text gutters and row guides from text baselines recovered the intended grids without requiring vertical borders.
- **Table 3.5.1, physical page 18:** The comparison table's first header cell is empty. Retained its stub as a physical column, kept the blank header empty, and checked all values against their original Ordinary least squares, Ridge, and Lasso columns.
- **Table 5.3.1, physical page 25:** A rectangular parser grid split the spanning “Predicted” label and split or reordered letters from the rotated “Actual” label. Recorded the source-measured grid and spans in [table_rules.json](./backend/app/ingestion/table_rules.json). Read both labels from their actual source boxes and checked all four outcomes against their actual/predicted intersections.
- **Table A.1.1, physical page 47:** An initial two-point horizontal grouping tolerance treated the separated words “Scales to” as two columns. Used the observed separation between word spaces and true column gutters to retain five columns. The row check keeps the continuation of the wrapped algorithm name and long notes in their original cells.
- **Tables 2.3.1 and 5.5.1:** pdfplumber joined adjacent words in 19 cells (18 and 1, respectively). PyMuPDF and the positioned lines provided the recoverable spacing. In Table 1.2.1 both parsers flattened `m²` to `m2`; the source superscript span restores the displayed unit. No missing cell text was transcribed from a guess.

### Verification and phase boundary

- Compared every table's headings, cell content, and row/column relationships with its original PDF crop, then saved review digests. A changed table no longer inherits a verified status from the ledger.
- Ran the ingestion CLI and `python -m pytest -W error`: **58 passed** (18 API, 19 text/layout, and 21 table cases). `python -m pip check` reported no broken requirements.
- Reran extraction to a separate directory. All **20 artifacts** (five JSON files and 15 PNGs) were byte-identical, and the textbook SHA-256 was unchanged.
- Codex implemented and verified the extraction. No chatbot answers, figure descriptions, embeddings, indexing, or model calls were added.

## 2026-12-08 — Phase 4: multimodal figures and Gemini Interactions

### Extraction and review

- Added [figure_layout.py](./backend/app/ingestion/figure_layout.py) and a standalone [figure ingestion command](./backend/app/ingestion/figures.py). Verified the manifest and text output hash before looking up all 18 captions. Used PyMuPDF vector geometry and positioned text to render each crop at **240 DPI**. The first crop pass accidentally included running-header rules on several pages; excluding the running-header band tightened those crops without losing axis or layer labels. Pages 27 and 39 each have two separate, nonoverlapping crops.
- Visually checked all 18 [PNG crops](./backend/data/figures) and published [figure records](./backend/data/extracted/figures.json) and a [verification report](./backend/data/extracted/figure_verification_report.json). The loan-approval diagram retains three decisions, six directed yes/no branches, two printed thresholds, and four separate leaves.
- The initial Gemini integration generated six descriptions. HTTP 503/504 failures affected other requests; a bounded retry pass recovered one more. Preserved all **7** genuine cached descriptions with their original API/model provenance. Compared each to its crop: **1 manually checked, 6 corrected**. Fixes include removing unprinted axis labels and legends, preserving the caption's “about 20” qualifier on the scree plot, and using qualitative trends instead of exact coordinates for the impurity chart.

### Interactions API setup and blocker

- Installed the official `google-genai` SDK 3.7.0 and migrated new description requests to `client.interactions.create`, defaulting to `gemini-4-hydrogen`. Requests use `store=False` and send only the crop and its caption. Kept the supplied credential in the Git-ignored backend environment; no key was logged or included in code.
- Ran exactly one text-only Interactions smoke test on the newly configured project. Google returned **HTTP 403**, stating that the free tier is unavailable for that project. No text was returned, no second smoke test was sent, and no billing settings were changed. Existing cached descriptions remain useful; the **11** missing results are explicitly blocked/pending and have no placeholder text.
- Final verification: **67 tests passed** with warnings treated as errors; `pip check` found no broken requirements. Verified all crops against their source anchors and hashes, the full decision tree, unauthenticated operation, cache reuse, failed-refresh preservation, and the outbound Interactions payload with a local mock. The original textbook SHA-256 was unchanged.
- No embeddings, retrieval, figure answering or web API changes were added. The optional Gemini skill and Docs MCP server were not installed.

## 2026-12-08 — Phase 5: formula extraction and structure-aware chunking

### Formula registry

- Created [formulas.json](./backend/data/extracted/formulas.json) with **43** verified textbook entries: **10 printed equations** and **33 derived from the book's wording**. Each entry is anchored to an exact source fragment, preserves its printed form where applicable, and records typed variables, units, an allowlisted arithmetic tree, and physical page locations. Explanatory passages and any related worked examples have source links.
- The registry includes Bayes’ theorem, gradient descent, the printed one-feature and plotted least-squares fits, the house-price model, sigmoid, and the classification metrics. The house-price model’s negative age coefficient and output unit of thousand dollars are preserved. All **10** worked examples remain complete, including the softmax example; its numerical inputs and outputs remain evidence without claiming that the text prints a general softmax equation.
- The PyMuPDF label for Figure 3.2.1 put the circumflex before `y`. The registry keeps that exact extracted anchor and records the readable `ŷ` notation separately for display. Printed equations and verbal derivations are not presented as interchangeable.

### Chunking results

- Generated [chunks.json](./backend/data/processed/chunks.json) and [chunking_report.json](./backend/data/processed/chunking_report.json) using the pinned `all-MiniLM-L6-v2` tokenizer, including special tokens and no automatic truncation. Prose chunks pack whole records within each section and use sentence-level overlap where it fits. The median prose length was **154 tokens**; **15** prose chunks use the 25–40 token optional overlap.
- Published **223 chunks**, including **23 discovery children** of **12 non-indexable complete parents**. The **211 indexable chunks** top out at **250 tokens**, below the 256-token embedding limit. The report verifies preservation of all **15 tables, 18 figures, 10 worked examples, 49 definitions, and 43 formula records**. Of the figures, **7** have a reviewed description and **11** expose only their printed caption.
- Excluded **247 layout records** and **50 table duplicates or standalone table captions** from general-text chunking. The source also has cross-page passages, such as the Chapter 6 summary spanning physical pages 31–32; these retain both locations. Several complete Markdown tables fit as display content but exceeded the budget when their row/column search associations were included. Searchable child records retain those associations without discarding the complete table.

### Verification and phase boundary

- `python -m pytest -W error`: **79 passed**. The tests check source drift, unsafe expression syntax, printed vs. derived provenance, source locations, intact tables/figures/examples, and linked token-bounded search children. `pip check` reported no broken requirements.
- Ran a fresh pinned tokenizer download into a temporary directory and confirmed byte-identical formulas, chunks and report against the local offline build. Verified that the original textbook SHA-256 was unchanged.
- No calculator execution, model weights, embeddings, retrieval index, Gemini calls or API changes were added in Phase 5.

## 2026-12-08 — Phase 6: embeddings, persistent FAISS, and hybrid retrieval

### Implementation and verification

- Added [retrieval commands](./backend/app/retrieval/__main__.py) to build, inspect, and evaluate. Pinned CPU Sentence Transformers MiniLM to the same model revision as Phase 5. Measured the real tokenizer lengths without truncation and checked dimension, finite values, and unit norm. Built **211 vectors × 384 dimensions** in FAISS `IndexFlatIP`.
- The [index manifest](./backend/data/processed/retrieval_index/index_manifest.json) stores the model identity, document/chunk checksums, index version, binary SHA-256, and FAISS position-to-chunk mapping. The loader rejects missing, stale, damaged, or incompatible artifacts. A repeat `build --offline` reused the index without re-embedding.
- Added notation-aware BM25 and RRF, with default candidate budgets of 15 semantic and 15 keyword hits for seven final records. Collapse siblings to canonical parents before scoring. Explicit table and figure references take priority without preventing other types from joining the evidence set. Inspected the same-number example end to end: Table 5.3.1 and Figure 5.3.1 returned separately on physical pages **25** and **27**.
- `python -m pytest -W error`: **89 passed**. Coverage includes preserved labels, normalized vectors and pre-embedding token checks, one-time initialization, separate exact label types, parent deduplication, genuine FAISS persistence, stale metadata, damaged binaries, and native reuse. `pip check` reported no broken requirements. The original textbook checksum remained unchanged.

### Observed Windows failures and fixes

- Windows Application Control blocked the native extension in FAISS CPU **1.16.1** and **1.13.2**. The genuine **1.11.0** wheel built and loaded the index without a policy change. It emits a NumPy CPU-dispatch deprecation warning; the import guard suppresses only that specific vendor warning.
- A strict test also exposed an OpenMP conflict when FAISS and PyTorch were initialized in one Windows process. A standalone reproduction produced OpenMP error #15. MiniLM now loads once in a persistent Windows worker, separate from the native FAISS process, without setting `KMP_DUPLICATE_LIB_OK`. Rebuilt the index, reran evaluation, and reran the full suite successfully.

### Actual development results and limitations

The 15-question development set is separate from the corpus. Its saved retrieval report records ranked evidence and expected-source matches; these evaluation artifacts are not linked here and remain in the publication audit scope.

| Method | Questions with all expected evidence in top 7 | Mean recall at 7 | Mean reciprocal rank |
| --- | ---: | ---: | ---: |
| Semantic only | 15/15 | 1.000 | 0.8556 |
| Hybrid with RRF and exact-label priority | 15/15 | 1.000 | 0.8467 |

- Hybrid moved table-penalty evidence from rank 3 to 1 but moved the data-leakage evidence from rank 1 to 5. It did **not** improve top-seven recall or mean reciprocal rank on this set. This is a small development set, not a held-out or final scored evaluation.
- A high retrieval rank is not proof of answerability; common terms can promote distractors, and caption-only figures still cannot support conclusions about unlabeled plot details. No calculator execution, Gemini call, or change to `/ask` behavior was added in Phase 6.

## 2026-12-08 — Phase 7: grounding, calculator, and API

### Implementation

- Added a lazy per-app answer service. On the first valid `/ask`, it verifies the generated corpus, formula checksum, and persistent FAISS index, then loads retrieval for reuse. The Gemini Interactions adapter sends only the current question and retrieved complete records with `store=False`; it requires a typed draft and performs a separate claim-support review.
- Normal answers and corrections require current-request evidence IDs and exact quotes present in the retrieved record. The support review must approve every claim; otherwise the API returns the explicit textbook abstention with no sources. The server resolves and validates citation fields from local metadata, uses one-based physical PDF pages, and deduplicates/sorts them. Model-produced citation metadata is never returned.
- Added an allowlist of **19** deterministic formula adapters. The server requires the matching formula record to be present in current evidence, validates strict input schemas, formula units, user-question or evidence numeric provenance, count/probability bounds, and mathematical domains, and renders results/steps in Python. Missing operands prompt the user; unsupported formula operations are not executed. No `eval`, `exec`, or model-generated code is used.
- `/ask` now distinguishes invalid/undefined calculation inputs (`422`), provider failures or malformed output (`502`), missing local artifacts or credentials (`503`), provider timeouts (`504`), and valid textbook abstentions (`200`, no sources). `GET /health` remains a liveness check and does not initialize retrieval or contact Gemini.
- Updated the backend example environment, README API behavior, project phase pointer, and this handoff. The React interface remains a health-check shell and is Phase 8 work.

### Verification and decisions

- Added tests for exact quote and evidence-ID enforcement, successful false-premise correction, unsupported claims and out-of-book abstention, server citation resolution, malformed provider JSON, `store=False`, API error distinctions, calculator input/unit/provenance validation, missing operands, unsupported formula IDs, and a zero-denominator domain case.
- Added a local integration test using the real persisted MiniLM/FAISS/BM25 retriever and formula registry with a deterministic fake provider. It retrieved the house-price formula and computed **235 thousand dollars** from the stated `100 m²` and `10 years`, citing the method at physical PDF page 16. No Gemini request was made by the test.
- `.\.venv\Scripts\python.exe -m pytest -W error`: **115 passed**. `.\.venv\Scripts\python.exe -m pip check`: no broken requirements. Pylance syntax checks passed for the new service/provider/dispatcher; workspace diagnostics showed no errors in the new application modules.
- An early targeted run exposed a Starlette deprecation warning for the former 422 status constant; switched to the supported constant. A subsequent test-helper rename caused three test-only `NameError`s; corrected those and reran the full suite successfully.
- Live Gemini answer generation remains unverified. The previous Phase 4 smoke request returned HTTP 403 for project free-tier access; this phase did not retry, change billing, or assume live provider availability. Private GitHub publication, scored 20-question evaluation, final release documents, and demo remain pending.

## 2026-12-08 — Phase 8: deterministic mathematical reasoning

- Extended the existing Phase 7 [calculation allowlist](./backend/app/calculation/dispatcher.py) to **22 operations** covering the requested families. Registered medical-test posterior probability, softmax, and dense-network parameter counting using [verified textbook anchors](./backend/app/calculation/evidence.py). Bayes and other printed/derived formulas still resolve through the hash-checked registry. Softmax uses the standard algorithm for the textbook's named operation: the book's supplied scores reproduce its rounded 66%, 24%, and 10% outputs, but the book does not print the general equation.
- The grounded answer service presents Gemini with approved tool IDs, typed argument schemas, valid input combinations, and current-request evidence IDs. Reviewed companion evidence is resolved by the server from the canonical corpus. The provider may propose several independent calculations, but it cannot supply a result. Python validates and executes each plan and formats all results and steps without a second model call. If a requested numeric calculation comes back as prose instead of a plan, it is not returned as a verified calculation.
- Added cases where the earlier validation could accept the right number with the wrong adjacent unit, treat percentages as counts, reuse one occurrence to fill multiple vector positions, or take missing values from an unrequested worked example. Operand checks now respect occurrence order and multiplicity, compare attached units, and require explicit textbook-example provenance. The first targeted run also exposed a missing import in the final finite-result check (three tests failed with `NameError`); imported the renderer and repeated verification.
- Used varied values for every registered operation, including (13) parameters for layers `[2, 3, 1]` and a medical-test posterior computed from 8% prevalence, 90% sensitivity, and 3% false-positive rate. Added invalid-input and domain cases for all operations, including zero denominators, overflow, non-finite inputs, invalid probabilities, and unequal dimensions. The real local retriever and mocked planner verified selection, computation, and citations for medical testing, softmax, network counting, and a multi-metric `POST /ask`. Precision and recall cite Table 5.3.2 on physical PDF page 26.
- `python -m pytest -W error`: **173 passed**. `pip check`: no broken requirements. No live Gemini request was made; the previously observed project-level HTTP 403 was not retried. Frontend integration and the optional decision-tree calculator were not started.

## 2026-12-08 — Phase 9: FastAPI backend integration

- FastAPI now verifies local artifacts and warms the existing MiniLM, FAISS, BM25, grounding, and calculation pipeline during startup on worker threads. Requests reuse those resources and perform synchronous work off the event loop. `/health` distinguishes liveness, local readiness, and provider configuration; it does not contact Gemini.
- Added verified textbook metadata, original PDF, physical-page PNG, figure PNG, and structured table endpoints. The loader checks the textbook fingerprint, the expected page count and asset inventories, and the local extraction provenance. Endpoint parameters select only known page numbers or asset IDs, never file paths. Missing or damaged optional asset sets are reported separately without disabling the original PDF.
- Preserved the exact `/ask` success shape and kept textbook abstention (`200` with an empty source list) distinct from service errors. Invalid inputs return `422`, rate limits return `429`, malformed provider output or other provider failures return `502`, missing artifacts or unavailable credentials return `503`, and timeouts return `504`. Unexpected failures return a generic `500`. Responses do not expose input values rejected by validation, provider payloads, secrets, or internal traces.
- The first targeted run found that a house-price assertion expected only page 16, but the verified calculation cites the companion definition on physical page 15 as well. Updated the assertion to check both canonical sources. A real Windows Ctrl+C also interrupted the idle MiniLM subprocess and printed a traceback; made the encoder worker exit on that interrupt and repeated the server smoke test without the traceback.
- `.\.venv\Scripts\python.exe -m pytest -W error`: **204 passed**; `pip check` found no broken requirements. Seven representative questions ran through the real local index and retriever with a mocked Gemini provider: text, table, figure, calculation, mixed evidence, false-premise correction, and textbook abstention. Tests also exercise error status codes, corrupted artifacts, off-thread execution, safe path validation, and exact response fields and citation pages.
- Uvicorn on localhost returned `200` for `/health` and each document endpoint. The metadata showed **48 physical pages, 18 figures, and 15 tables**. Visually checked the page 33 PNG, whose printed page number is 29, and confirmed the original textbook SHA-256 was unchanged. AI assistance covered implementation and testing; the results above come from executed tests and HTTP checks.
- The company's four original questions were not found in the workspace or scoped Drive search and have been requested; the seven integration cases are not substitutes for verifying those originals. No live Gemini answer request was sent. The last recorded live request returned `403`, and `configured_unverified` is not proof of access. Frontend integration was not started.

## 2026-12-08 — Phase 10: MLens frontend

- Replaced the health-check shell with a responsive React workspace, chat, and evidence view using the existing Vite/Tailwind, Lucide, and Framer Motion setup. Desktop panels collapse independently; compact screens use native dialogs with keyboard dismissal. The welcome view offers text, table, figure, and calculation questions.
- Connected the browser directly to the existing FastAPI contract. Only the current question is sent; completed turns stay in browser local storage. The interface handles loading and retry, leaves questions visible on failure, and distinguishes no-source answers from backend or provider errors. Counts come from the verified document endpoint. Evidence cards preview physical PDF pages, verified figure crops, and structured tables with merged headers, and open the original PDF at the cited physical page.
- Added Markdown, KaTeX, and responsive tables. Raw HTML, unsafe links, and remote answer images are not rendered. An observed parser issue treated two dollar prices in a sentence as math; adjusted delimiter handling and verified that both currencies and inline/display math render. Split Markdown and KaTeX into lazy chunks after the first build warned about an 812 kB entry chunk. Overrode transitive KaTeX copies to the audited direct version after the initial audit flagged older nested copies; final `npm audit` reported **zero vulnerabilities**.
- The first Playwright run exposed two test assumptions: Windows clipboard reads normalize newlines to CRLF, and the visible question has a screen-reader-only speaker label. Updated the assertions and reran against the production build. Final `npm run build` succeeded, **6 controlled Playwright tests passed** with the opt-in live test skipped by default, and **204 backend tests passed** with warnings treated as errors. Checked the desktop and mobile production layouts at 1440 px and 390 px and verified no horizontal page overflow at 375 px with a wide answer table. Browser tests checked for JavaScript errors on the answer and live paths.
- Ran the separate live Playwright smoke test once. The verified metadata, PDF, page renders, figure, and table were served by FastAPI. The browser sent one real `/ask`, FastAPI returned **HTTP 503**, and its log showed `provider_access_denied`. The frontend displayed a retryable error. This proves the live request and failure path, not successful Gemini answer generation. No keys or billing settings changed. AI assistance covered implementation, browser fixtures, and verification; no Phase 11 scoring was started.

## 2026-12-09 — Phase 11: held-out evaluation

- Added a 50-case held-out suite with 10 cases in each required category. The suite contains independent reference facts, evidence IDs, physical sources, numeric expectations, false premises, and out-of-book cases. It is separate from runtime ingestion and answer fixtures.
- Ran the complete suite through real local MiniLM, FAISS, BM25, RRF, canonical evidence, and deterministic arithmetic. Across 40 answerable cases, 39 found every expected canonical record in top 7: 98.75% mean recall@7. Nine numeric cases matched their independent results.
- Retained C03's 1/2 recall as a genuine logged failure: the retriever ranked the medical-worked-example record but missed the separate Bayes formula record in top 7. C10 is a clarification case and is not counted as numeric answer success.
- Added three genuine visual-evidence improvements based on source crops and independent development fixtures: the ROC legend and k value, Gaussian legend values and correlation, and Leaky ReLU versus ReLU negative-input behavior. Each retest returned the corrected controlled evidence and source.
- Attempted one real held-out live request. The first case returned HTTP 503 and `provider_access_denied`; `/health` reported `authentication_failed`. The runner stopped at the first blocker and did not send the remaining 49 cases. Live answer correctness, citation correctness, and live calculation accuracy remain unmeasured.
- `python -m pytest -W error`: **217 passed**. The complete suite includes the Phase 11 evaluator tests.

## 2026-12-09 — Phase 12: release preparation

- Added [ARCHITECTURE.md](./ARCHITECTURE.md), [AI_USAGE.md](./AI_USAGE.md), and [DEMO_WALKTHROUGH.md](./DEMO_WALKTHROUGH.md), and updated the environment template with placeholder-only artifact paths.
- Updated [TEST_REPORT.md](./TEST_REPORT.md) with the 217-test result, production build, 6-pass controlled browser suite, zero npm vulnerabilities, held-out retrieval result, and live-provider blocker.
- Verified `npm run build`, 6 controlled Playwright journeys, `pip check`, and a new 50-case local held-out run. Private repository publication was not possible because no Git remote or GitHub repository creation credential is available. The source textbook, local environments, caches, generated indexes, and secrets remain excluded.
- A live Gemini request and private GitHub push are external-blocker items, not silently completed work. The demo can be rehearsed with local document routes and controlled fixtures even though live answer generation is unavailable.

## 2026-12-09 — Phase 12: release verification and submission documentation

- Completed the [README](./README.md), [architecture diagrams](./ARCHITECTURE.md), [test report](./TEST_REPORT.md), [AI disclosure](./AI_USAGE.md), [submission checklist](./SUBMISSION_CHECKLIST.md), and [timed demo script](./DEMO_SCRIPT.md). The AI disclosure leaves unverified personal contributions for the applicant to confirm. All three Mermaid diagrams rendered in Chromium.
- A fresh rebuild otherwise depended on ignored vision-cache entries for six already reviewed figures. Saved those reviewed descriptions as hash-bound replacements in the source ledger, without adding new visual claims. A clean run with the separately supplied textbook and no Gemini key or vision cache rebuilt 18 crops, ten reviewed descriptions, 228 chunks, and a 213-vector FAISS index. The chunks and index matched the evaluation hashes, and a repeat of all 50 local cases reproduced 98.75% mean recall@7. The remaining eight figures are caption-only.
- Installed the pinned Python dependencies and locked npm dependencies in a fresh Windows environment created from an isolated Git archive plus the Phase 12 release changes. `pip check` found no broken requirements. **217 backend tests passed** with warnings treated as errors; the frontend production build and audit passed. **Six controlled Playwright tests** and **one live-backend browser smoke test** passed against the production bundle. The smoke test observed working document routes and HTTP `503` on `/ask` after provider access denial, not successful live generation.
- Captured five `200` responses for the demo prompts using the existing controlled Gemini fixture with actual FastAPI, local retrieval, grounding, and Python. Verified exact `/ask` fields, physical PDF citations, deterministic `203.8 thousand dollars`, the false-premise correction, and `sources: []` for the unsupported request. Do not present these fixture-assisted texts as live answers. The actual live demonstration remains blocked.
- Verified the original PDF checksum, exclusion of the PDF and generated/environment files, and the placeholder-only templates. Scanned current source, advertised branch history, other available local refs, and the built frontend without printing secrets. Found no PDF or key pattern in the shipped branch; found a non-placeholder credential-shaped value only in local IDE agent checkpoints, not reachable from the branch. It was neither used nor rewritten. The remote now exists; GitHub reports its current visibility as **public**. Phase 12 did not publish anything, change visibility, or push. The absent company examples and any textbook-redistribution permission remain external items.

## 2026-12-10 — Groq answer-provider migration

- Found the user-configured Groq key without exposing its value. Added the official Groq SDK as the default text-provider adapter, kept Gemini optional, and kept every provider key backend-only. Both requested GPT-OSS models returned HTTP `200` on minimal authenticated calls. The active model is `openai/gpt-oss-120b`.
- The SDK initially doubled `/openai/v1`, producing provider `404 unknown_url` even for the model catalog. Passing the origin to SDK 1.7 (which adds the resource path itself) fixed both models. Structured decoding and local Pydantic validation are separate; the API never returns reasoning or invokes web tools. Bounded transient retries and interpreted `Retry-After` headers keep operational errors distinct from textbook refusals.
- Real decision-tree and held-out text drafts sometimes assembled non-contiguous quotes instead of copying passages. Added record-local passage IDs and figure branch options, then resolve them to exact stored text before the original validation. The mandatory loan rejection and held-out T01 were retested successfully. A later prose reply for the paraphrased loan case also passed a direct real-provider retry.
- The house-price prompt using the words “square metres” allowed a model-written number to bypass the old calculation-intent guard. Broadened intent detection and added a plan-only schema. The subsequent draft omitted unit annotations; the server now reads absent annotations from the retrieved formula while still checking actual units in the question and rejecting conflicting model annotations. The live browser rendered the Python result `179.5 thousand dollars` with PDF 15/16 citations and intermediate working.
- The live browser's first ridge answer correctly said no but omitted lasso, and a table paraphrase was flagged by a test that accepted only ASCII hyphens. The app now adds a directly sourced contrast from a cited yes/no table row when appropriate. The Playwright expectation accepts the actual nonbreaking hyphen as well. The final live retest returned lasso's feature-selection contrast on the ridge question and an approval for the paraphrased loan input. These are separate model-completeness and test-assertion issues.
- Inspected the eight remaining caption-only crops and added descriptions to the existing hash-bound review ledger. Rebuilt only figure evidence, dependent knowledge-base artifacts, and the index: **18 reviewed figures, 237 chunks, 214 searchable vectors**. The original PDF, 15 tables, retrieval algorithms, and frontend design were unchanged.
- The first live held-out pass hit a repeated `429`. Added interleaved case ordering, checkpointing, pacing, a bounded header-based retry, and resumption tied to corpus and provider identity. Raw statuses were retained rather than converted to unsupported answers. See [TEST_REPORT.md](./TEST_REPORT.md#groq-migration--10-december-2026) for final results and retests.
- Verified ignored backend environment files, blank credential templates, and no patterns or known keys in nonignored source, branch/tag history, or the frontend build. No repository visibility change, push, deployment, or checkpoint rewrite was performed.

## 2026-12-10 — Groq migration verification

- Re-ran the backend suite with warnings treated as errors: **226 passed**. `pip check` reported no broken requirements; the frontend production build passed; controlled Playwright passed **6 tests** with the opt-in live test skipped. Pylance reported no diagnostics in the Groq provider or its tests.
- Reviewed the live evaluation artifacts without making additional provider requests. The 120B primary run has 27 successful responses and one quota-blocked response. The separate 20B remaining-cases run stopped at F10 after a quota/rate-limit response: 13 HTTP 200 responses, six errors, and four unrun cases; nine successful answers remain unreviewed. Recorded its scope and limits in [TEST_REPORT.md](./TEST_REPORT.md); do not combine its scores with the 120B run.

## 2026-12-10 — Original NidusLab live questions

- The applicant supplied the four original evaluation questions. Added them to the live Playwright test only; no question or expected answer was added to runtime code, retrieval data, or the held-out 50-case set. The test checks the exact public response keys, all expected evidence locators, and the calculation working for the house-price case.
- Replayed the four exact prompts through the running React/FastAPI/Groq application. All four returned HTTP `429` with the safe rate-limit response; no answer or citation was produced, so this replay is not a pass. The earlier saved live runs contain successful responses for Q1, Q2, Q4, and the same Q3 inputs with equivalent wording; see [TEST_REPORT.md](./TEST_REPORT.md#original-niduslab-questions--exact-live-replay). Do not claim that the exact original wording for Q3 passed live.
- After strengthening the exact source-tuple and arithmetic-working assertions, the controlled browser suite passed **6 tests**; its opt-in live test was skipped as intended.
- Updated [AI_USAGE.md](./AI_USAGE.md) from the applicant's confirmed account. NidusLab authorizes task development, testing, demonstration, and committing saved figure descriptions, but not public redistribution of the textbook or extracted contents. The existing public repository and the proposed publication of local changes require clarification before any push.

## 2026-12-10 — Publication review feedback

- Sanitized the public-facing live-results summary in [TEST_REPORT.md](./TEST_REPORT.md): removed textbook answer excerpts, formula working, physical-page citations, and links to raw Groq responses. Added a `.gitignore` rule for local `backend/evaluation/results/groq_*.json` files; the raw outputs remain local.
- The modified `figure_reviews.json` remains tracked and contains descriptions not cleared for public redistribution. It has not been staged, committed, or pushed. Publishing the current ledger remains blocked unless public distribution is explicitly authorized or a tested, cleared replacement is prepared.
- No public deployment was requested or performed. The document-content endpoints remain intended for the loopback-only local run described in [README.md](./README.md).

## 2026-12-10 — Figure review ledger decoupling and release audit

- Mapped the two ledger consumers: figure ingestion applies hash-bound crop/description reviews, while document serving verifies the same crop hashes before exposing an image. Added strict ledger validation, `MLENS_FIGURE_REVIEWS_PATH`, safe missing/partial-ledger behavior, and a non-overwriting `--init-review-ledger` flow for all 18 detected crops. The public template contains only a synthetic example; no textbook descriptions were copied into it.
- The existing completed local ledger was preserved byte-for-byte, ignored by Git, and staged for removal from the next tree. In the clean workspace, an empty ledger produced all 18 crops as pending; after a local completed ledger was supplied, the full figure/formula knowledge base and index rebuilt without a vision request. The formula registry still rejects a figure-derived equation until its crop is locally checked.
- Verification: focused figure/document/knowledge-base tests **46 passed**; full backend suite **231 passed** in both the working copy and clean temporary workspace; controlled category API checks **7 passed**; fresh controlled Playwright **6 passed, 1 live test skipped**; frontend production build passed; fresh `npm ci` reported **0 vulnerabilities**; `pip check` was clean.
- Audited the public remote: `origin/main` matched remote `main` at `10009d1cf2d9cd4f37636aee10fa4bd4492fac00`. Reachable history contains prior copies of the completed ledger and evaluation/response artifacts. The current tree also tracks source-derived formula/table specifications and evaluation fixtures/results. A credential scan of 356 unique historical blobs found no high-confidence credential/private-key patterns; the textbook PDF and generated index data were not tracked in history.
- No history rewrite, commit, push, force-push, or deployment was performed. The prior public history and current tracked derived datasets remain publication blockers; removing the ledger in a future commit cannot erase those historical copies.

## 2026-12-10 — Full-repository check and public release

- **Verification (AI-run):** backend `pytest -W error` **231 passed**; `pip check` clean; frontend production build passed; `npm audit` 0 vulnerabilities; controlled Playwright **6 passed, 1 live skipped**. FastAPI health reported ready with the index matching the current 237 chunks / 214 vectors. Input validation returned `422` for blank, missing, malformed, and over-4,000-character questions. Document routes served pages 1–48 and rejected pages 0/49 and path traversal.
- **Live:** "What is a decision tree?" returned HTTP 200 with a correct answer citing `7.1 Decision Trees`, page 33, `text`. One table question also returned 200, but its body was not captured. Further live checks hit Groq `429` with `Retry-After` up to 2,073 s; each answer uses two model calls, so the free quota supports only a few questions per window.
- **Found and fixed:** an older backend on port 8000, started before the latest edits, was replaced with the current code. Updated stale counts (223→237 chunks, 211→214 vectors, 226→231 tests) and the README note that the original questions were "not supplied".
- **Decision:** the recruiter changed the delivery requirement from a private to a public repository. The applicant authorized the push. The textbook PDF, generated data, local ledger, and keys remain ignored; history was not rewritten.

## 2026-12-11 — Groq free-tier rate limits: model fallback and bounded waits

- **Problem (observed):** on the free Groq plan, `openai/gpt-oss-120b` allows 8,000 tokens per minute (read from `x-ratelimit-*` headers). One `/ask` makes at least two model calls, so the calculation question "House-price model: 70 m², 5 years old. Price?" returned `429` straight after a `502 invalid_model_response` on the previous question. Every chat model available to the key had the same limit or a lower one (`gpt-oss-20b` 8,000; `qwen/qwen3.8-27b` 8,000; `gpt-oss-safeguard-20b` 2,000), so switching models alone could not fix it.
- **Change:** `GroqAnswerProvider` takes an ordered model list (`GROQ_MODEL` plus allowlisted `GROQ_FALLBACK_MODELS`, default `["openai/gpt-oss-20b"]`). On a rate limit, timeout, server error, or malformed output it tries the next model without waiting. Each model's per-minute budget is separate. If every model is rate limited, it waits for the shortest advertised reset, at most 30 s in total, then raises the usual `429`. Authentication failures are not retried. If a complete draft fails server-side validation (`invalid_model_response`, invalid quotes or plans), the service regenerates it once, starting from the next model, and runs every existing check on the result. The browser's `/ask` timeout was raised from 70 s to 180 s to cover these paths.
- **Decision (evidence-based):** `qwen/qwen3.8-27b` is not a default fallback. In a live check it returned `insufficient_evidence` for "What is overfitting?", although Definition 3.3.1 (PDF page 16) was retrieved first. Both gpt-oss models answered it correctly with that citation.
- **Verification:** `pytest -W error` **238 passed** (7 new tests: fallback without waiting, waiting when all models are limited, total wait bound, invalid-output fallback, no retry on authentication failure, alternate-model view, config allowlist and deduplication, one service-level regeneration with unchanged checks). Frontend production build passed. Live, on an updated backend on port 8001: four back-to-back questions (the house-price calculation, the Figure 7.1.1 threshold, "What is overfitting?", and an out-of-book question) all returned `200`. The calculation gave a deterministic answer of 179.5 thousand dollars with formula citations. The log showed one `gpt-oss-120b invalid_model_response` absorbed by fallback. In that run, "What is overfitting?" wrongly abstained (with qwen in the chain at the time); a traced rerun on `gpt-oss-120b` answered correctly with citations. Playwright was not rerun.
- **Limits:** fallback lowers the error rate but cannot remove it. If every model's daily quota is exhausted (earlier `Retry-After` values reached 2,073 s), the API still returns `429`. Answers from `gpt-oss-20b` may be less accurate than from `gpt-oss-120b`.
- **AI assistance:** the AI diagnosed the limits from live headers, implemented the change and tests, and ran the checks above.

## 2026-12-11 — Calculation drafts rejected for `"calculations": null`

- **Observed:** the user's question "House-price model: 70 m², 5 years old. Price?" returned `502` ("could not return a verified response") from the backend that predates the fallback change. A raw-output trace on `gpt-oss-120b` with fallback disabled failed 3 of 3 runs. Each draft held a correct plan (`house-price-model`, area 70, age 5) but set `"calculations": null`, which the schema rejected as `invalid_model_response` in both `json_schema` and `json_object` modes.
- **Cause (confirmed):** `DRAFT_INSTRUCTIONS` tell the model to leave unused fields at their defaults "(null or empty arrays)", but `CalculationDraft`, `AnswerDraft` and `ProseDraft` accepted only a list for `calculations` and `claims`. A valid plan was discarded because of a mismatch between the prompt and the schema, not because of a model error.
- **Fix:** a `BeforeValidator` maps `null` to `[]` for those optional draft list fields only. Required lists (such as a claim's `evidence`) remain strict, and the JSON schema sent to Groq still declares arrays.
- **Verification:** regression test with the exact live output added; `pytest -W error` **239 passed**. Live retest on `gpt-oss-120b` alone: **3 of 3** returned the deterministic 179.5 thousand dollars, citing 3.2 Fitting by Least Squares, pages 15–16. Playwright was not rerun.

## 2026-12-11 — Answer explanation depth (prompt and calculation formula line)

- **Change:** added `ANSWER_STYLE` to the prose drafting instructions (Groq `PROSE_INSTRUCTIONS` and the Gemini combined draft). The direct answer comes first, then cited supporting claims by question type: decision path and threshold comparisons, visible graph labels, values and trends, table row-column entries, false-premise corrections, and concise definitions. It forbids steps, numbers, reasons, or citations the evidence does not show. The architecture is unchanged: each claim is still quote-cited, support-reviewed, and shown as one paragraph, and any unsupported claim still causes an abstention. The `ProseDraft` completion cap was raised from 750 to 1,100 tokens. Calculation answers now include `- Formula: …` from the verified formula record (its `printed_form`, else its checked `expression`), never from model output. The `/ask` contract and the frontend are unchanged.
- **Verification:** `pytest -W error` **241 passed** (new: formula-line display, prompt rules, real-catalog formula line). Live, in-process with real Groq: 10 cases (the 8 live Playwright prompts with their expected facts and exact sources, plus a graph question and a definition), paced 15 s. Old instructions: 10/10. New instructions: 10/10, then 10/10 again. Sources were identical where the expected sources are pinned.
- **Observed quality change:** the improvement is real but inconsistent. In run 1, P2 went from 6 words ("The loan tree approves the applicant.") to the full path with both thresholds, and Q2 explained both tests. In run 2, Q2 was terse again and the definition grew to three claims. Graph question G1 stayed short in both runs. The model varies between runs even at temperature 0.
- **Failure and decision:** a stricter variant ("open with the answer itself", "name the table/figure", one claim per test) regressed live. Q2 abstained, Q4 lost the Lasso contrast, P2 shrank to "Approve", and the definition was padded. It was reverted; the stricter wording appears to push the model toward bare answers or claims the support review rejects.
- **Not run:** Playwright (frontend unchanged), the full held-out live evaluation (quota).

## Entry template for future phases

- **Date / phase:** What changed and why.
- **Verification:** Commands or manual steps, environment, and observed results; distinguish run, failed, and not run.
- **Failures and decisions:** Reproduction, expected and observed behavior, cause (confirmed or suspected), fix or open status, and retest.
- **AI assistance:** What the AI contributed, what was independently checked, and what remains.
