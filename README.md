# MLens — Intelligent PDF Assistant

MLens is a NidusLab take-home project for answering questions from the supplied *Machine Learning Essentials* textbook. The React chat interface sends questions to FastAPI and links answers to verified textbook pages, figures, and structured tables.

## Requirements

- Windows PowerShell, Git, Python 3.11 (preferred), and Node.js 22.12+ with npm. Prefer a supported Node.js LTS release.
- Keep the supplied [textbook](./Machine_Learning_Essentials.pdf) in the repository root, or configure its location. It is ignored by Git. The backend can start without it, but document and question services will report unavailable.
- This setup was verified on Windows with CPython 3.11.9 and Node.js 26.13.1. If Windows Application Control blocks a virtual environment launcher, create the environment with an approved Python 3.11 distribution.

## First-time setup (Windows PowerShell)

Run from the repository root. If Python 3.11 is installed with the Windows Python launcher:

```powershell
py -3.11 -m venv .venv
```

Alternatively, if you have [uv](https://docs.astral.sh/uv/), it can install Python 3.11 and create the environment in one step:

```powershell
uv venv --python 3.11 --seed .venv
```

Then install the initial backend and frontend dependencies. Calling the virtual environment's Python directly avoids needing to activate a PowerShell script.

```powershell
.\.venv\Scripts\python.exe -m pip install -r .\backend\requirements.txt
npm.cmd --prefix .\frontend ci
```

Both servers work with defaults. To customize them, copy the examples if the local files do not already exist:

```powershell
if (-not (Test-Path .\.env)) { Copy-Item .\.env.example .\.env }
if (-not (Test-Path .\frontend\.env.local)) { Copy-Item .\frontend\.env.example .\frontend\.env.local }
```

- Backend: `MLENS_CORS_ORIGINS` in the root `.env` is a JSON array of allowed browser origins. The defaults cover `http://127.0.0.1:5173` and `http://localhost:5173`. Keep `GEMINI_API_KEY` in that Git-ignored backend file, never in frontend configuration. Use `MLENS_ANSWER_MODEL` for answer generation and `MLENS_VISION_MODEL` for figure descriptions.
- Extraction: `MLENS_PDF_PATH` in the root `.env` defaults to `Machine_Learning_Essentials.pdf`. Relative paths are resolved from the repository root; absolute paths also work.
- Frontend: `VITE_API_BASE_URL` in `frontend/.env.local` defaults to `http://127.0.0.1:8000`. Restart Vite after changing it, or rebuild for production. Never put a secret in a `VITE_*` variable: Vite exposes it to the browser. See [Vite's environment documentation](https://vite.dev/guide/env-and-mode).

## Run the two servers

Open **two PowerShell terminals** in the repository root.

**Terminal 1 — FastAPI**

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir .\backend --host 127.0.0.1 --port 8000 --reload --reload-dir .\backend
```

**Terminal 2 — Vite**

```powershell
npm.cmd --prefix .\frontend run dev
```

Open [MLens](http://127.0.0.1:5173). The workspace shows the actual textbook inventory and backend status. If the backend is offline, start FastAPI and check the API base URL; the status refreshes automatically. An unavailable answer provider does not block reading the textbook. Use [FastAPI docs](http://127.0.0.1:8000/docs) to inspect the schemas and try requests.

### Use the assistant

- Pick a suggested question or write your own. Press **Enter** to send or **Shift+Enter** for a new line. A failed request can be retried without adding another copy of the question.
- Select a citation to inspect the figure, table, or physical PDF page. **Open in PDF** opens the original textbook at that page. You can also **Browse the textbook** from Evidence without asking a question.
- Collapse either desktop side panel. On smaller screens, open Workspace or Evidence from the header and press **Esc** to close the drawer.
- Completed conversations are saved in this browser's local storage, not on the backend. Every request contains only the current question, even within an existing thread. Clear this site's browser data to remove the local history.
- Answers can display Markdown with tables and KaTeX math. Raw HTML and remote images are not rendered. A response with no citations and a provider error are displayed separately.

## Backend build and test commands

From the repository root in PowerShell, with the supplied PDF in place:

```powershell
.\.venv\Scripts\python.exe -m pip install -r .\backend\requirements.txt
.\.venv\Scripts\python.exe -m backend.app.ingestion
.\.venv\Scripts\python.exe -m backend.app.ingestion.figures
.\.venv\Scripts\python.exe -m backend.app.ingestion.knowledge_base
.\.venv\Scripts\python.exe -m backend.app.retrieval build
.\.venv\Scripts\python.exe -m pytest -W error
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir .\backend --host 127.0.0.1 --port 8000
```

The figure command above uses cached descriptions only. The first knowledge-base and index builds may download the pinned public MiniLM tokenizer/model; add `--offline` to those two commands after their caches are present to prohibit downloads. If you use alternate artifact directories, point the backend to the matching paths with `MLENS_EXTRACTED_DIR`, `MLENS_PROCESSED_DIR`, and `MLENS_FIGURE_DIR`.

## API behavior

| Request | Response |
| --- | --- |
| `GET /health` | `200` with liveness (`status: "ok"`), a `ready` flag, component readiness for retrieval and document assets, and provider state. |
| `GET /document` | Verified document identity, SHA-256, 48 physical pages, PDF page labels, and verified asset inventories. |
| `GET /document/pdf` | The original verified PDF, served inline as `application/pdf`. |
| `GET /document/pages/{page}` | PNG of the requested physical PDF page (1–48), with an `X-PDF-Page` header. |
| `GET /document/figures/{figure_id}` | Verified PNG crop for an ID such as `figure-7.1.1`. |
| `GET /document/tables/{table_id}` | Complete structured table data for an ID such as `table-5.3.1` or `table-A.1.1`. |
| `POST /ask` with an answerable question | `200` with `{"answer":"answer text","sources":[...]}`. Evidence IDs and citation metadata are validated and resolved on the server. |
| `POST /ask` with a valid but unsupported question | `200` with an explicit textbook limitation and `"sources":[]`. |
| `POST /ask` with a missing, blank, non-string, or over-4,000-character question | `422` with validation details. Surrounding whitespace is trimmed before the length check. |

The success shape is `{"answer":"answer text","sources":[{"section":"7.1 Decision Trees","page":33,"type":"figure","label":"Figure 7.1.1"}]}`. The page is a one-based physical PDF position.

Operational failures are distinct from textbook abstentions. Unavailable local artifacts or absent/rejected provider credentials return `503`; rate limiting returns `429`; other provider or malformed-model failures return `502`; timeouts return `504`; and unexpected internal failures return a generic `500`. Bad inputs return `422`, and well-formed IDs absent from the document return `404`. Document endpoints do not need Gemini, and requests never select a filesystem path.

Health readiness means the document and retrieval initialized locally and provider credentials are configured without a known authentication failure. `configured_unverified` does **not** guarantee that Gemini accepts the key. Health never makes a provider request. An unavailable figure or table set is reported separately and does not disable the original PDF or page rendering.

### Grounding and deterministic calculations

During startup, the backend verifies the document assets, corpus, formula registry, and persistent FAISS index and loads MiniLM once. It reuses those resources rather than rebuilding or loading them per request. Startup and synchronous query and page-rendering work run off the async event loop. Gemini receives only the current question and retrieved complete evidence records (`store=False`). It returns typed claims with exact quotes and current-request evidence IDs. The server verifies exact quote membership, runs a separate claim-support review, and constructs physical-page citations from stored metadata; model-supplied citations are never returned directly. If support is missing or fails review, the endpoint abstains with no sources.

For calculations, Gemini may select an approved operation and propose typed operands from the question or a requested textbook example. It cannot supply a result or code. The server checks the method and sources, confirms each operand against the stated values and attached units, validates required arguments, ranges and shapes, then runs the Python function. A plan may request multiple independent calculations (for example, precision and recall). Python formats intermediate steps and results directly; there is no model rewrite. Missing values are requested rather than inferred. Physical unit conversions are not performed; percentages can be expressed as probability fractions.

The [operation allowlist](./backend/app/calculation/dispatcher.py) covers the fitted house-price model, scalar/vector linear regression and gradient descent, residuals, Bayes and medical tests, sigmoid, logistic odds and odds multipliers, softmax, regression errors, classification metrics, information gain, centroids, and fully connected network parameter counts. The [supplemental evidence](./backend/app/calculation/evidence.py) links medical testing to Bayes and its worked example; network counting to Definition 8.1.1 and Figure 8.1.1; and softmax to the named operation and its worked values. The book does **not** print a general softmax equation.

To try a registered calculation without Gemini:

```python
from backend.app.calculation.dispatcher import execute, validate_inputs

operation = "house-price-model"
inputs = validate_inputs(operation, {"area": 42, "age": 3})
print(execute(operation, inputs))
```

The answer-provider flow is covered with real local retrieval and mocked model behavior. The company's four original questions were not located in the supplied project; the integration tests are separately labeled representative questions. The configured Gemini project previously returned HTTP 403 for a smoke test; a live answer-generation request has not been verified. No billing changes or provider calls are made during startup or tests.

## Extract and inspect the textbook

From the repository root (no servers are required):

```powershell
.\.venv\Scripts\python.exe -m backend.app.ingestion
```

The extractor verifies the physical page count and the supplied textbook's SHA-256. It accepts a copy of the same textbook at another path, but never substitutes or scans for another document. Use `--pdf <path>` to override the configured input or `--output-dir <folder>` for a separate run. Both flags accept repository-relative or absolute paths. The default outputs in [backend/data/extracted](./backend/data/extracted) are local, generated, and ignored by Git:

| Output | What to inspect |
| --- | --- |
| [pages.json](./backend/data/extracted/pages.json) | Physical and printed pages, raw text, ordered blocks and span coordinates, tagged margins, and raster/vector detections. |
| [text.json](./backend/data/extracted/text.json) | Section-aware records with normalized text, a label, and page-specific source locations. A cross-page record has one location per physical page. |
| [tables.json](./backend/data/extracted/tables.json) | The 15 complete table grids, including headers and spans, original wrapped cell lines, Markdown, and row/column-linked search text. |
| [table_images/](./backend/data/extracted/table_images) | A rendered PNG from the source PDF for each table, including its caption. |
| [document_manifest.json](./backend/data/extracted/document_manifest.json) | Source identity, page count, parser version, coordinate system, and output checksums. |
| [inspection_report.json](./backend/data/extracted/inspection_report.json) | Counts, caption and formula inventories, recurring headers, and cross-page records. |

For example, inspect physical page 33 and all structured records that touch it:

```powershell
$pages = Get-Content -Raw -Encoding UTF8 .\backend\data\extracted\pages.json | ConvertFrom-Json
$pages | Where-Object pdf_page -eq 33 | Select-Object pdf_page, printed_page, raw_text

$text = Get-Content -Raw -Encoding UTF8 .\backend\data\extracted\text.json | ConvertFrom-Json
$text | Where-Object { $_.locations.pdf_page -contains 33 } |
    Select-Object id, section, content_type, label, content
```

### Inspect tables and review corrections

The extractor starts from numbered captions, locates the horizontal rules, and infers columns from the gaps between text and rows from their shared baselines. Both pdfplumber and PyMuPDF parse the resulting explicit grid. The positioned PDF text preserves spacing, wrapped lines, and notation such as `m²`. This edition uses a documented geometry correction for the confusion matrix instead of inventing values for split spans.

```powershell
$tables = Get-Content -Raw -Encoding UTF8 .\backend\data\extracted\tables.json | ConvertFrom-Json
($tables | Where-Object number -eq '5.3.1').markdown
Start-Process .\backend\data\extracted\table_images\table-5.3.1.png
```

- In structured grids, `""` is a blank cell in the PDF and `null` is a position covered by a merged cell. Entries in `merged_cells` use zero-based row and column indices across the whole grid, including header rows. Markdown repeats the matrix's row group for readability; the structured grid retains the original span.
- [table_rules.json](./backend/app/ingestion/table_rules.json) records the confusion-matrix guide coordinates and the digests of the visually reviewed tables. A changed grid reports `needs_visual_review`. Compare all affected cells with the crop and document the correction before replacing a review digest. A grid that cannot be reconciled fails extraction rather than guessing.
- Raw table text remains in the page output. General-text consumers should skip records with `exclude_from_general_text: true` and use the complete table instead. `table_overlaps` preserves provenance; a partial overlap flags only the affected line IDs so nearby prose is not discarded.

### Extract, describe, and review figures

Run the text extraction command above first. The figure command checks the PDF and the text hash in its manifest before it uses the caption locations. It works with vector artwork and renders each crop at 240 DPI.

```powershell
# Crop figures and use any existing descriptions without contacting Gemini.
.\.venv\Scripts\python.exe -m backend.app.ingestion.figures

# Use the official SDK to fill cache misses, with the configured backend key.
.\.venv\Scripts\python.exe -m backend.app.ingestion.figures --describe

# Rebuild one description explicitly (omit --figure to rebuild all).
.\.venv\Scripts\python.exe -m backend.app.ingestion.figures --rebuild --figure 7.1.1
```

The [Gemini Interactions API](https://aistudio.google.com/docs/get-started.md) receives only each crop and its associated caption, using the Google GenAI Python SDK with `store=False`. The default model is `gemini-4-hydrogen`; change `MLENS_VISION_MODEL` if your project uses a different vision-capable model. Descriptions are cached locally by source, crop, caption, model, and prompt version. A failed refresh keeps a matching valid cache entry, including earlier Gemini results with their original API/model provenance. A missing description is reported without generating placeholder text. Neither web server requests descriptions on startup.

1. Open [figure_verification_report.json](./backend/data/extracted/figure_verification_report.json) to find the physical PDF page and review status. Crop review and description review are tracked separately.
2. Open that page of the textbook and the corresponding PNG in [backend/data/figures](./backend/data/figures). Check for clipped titles, axes, tick labels, legends, and any unrelated content. On PDF pages 27 and 39, confirm each figure is a separate crop.
3. Compare the record in [figures.json](./backend/data/extracted/figures.json) with the crop and caption. For diagrams, check each edge and branch. For plots, keep printed tick labels, legend values, and explicitly captioned values separate from estimated point coordinates. Do not promote visually approximated coordinates to exact values.
4. [figure_reviews.json](./backend/app/ingestion/figure_reviews.json) ties crop approval to image hashes and Gemini description approval to model-description hashes. Record the rationale and the reviewed fields under `corrections`, or use a full `replacement` for a direct PDF transcription. Do not edit generated output or the raw model cache. The decision tree retains distinct leaves even when the words “Approve” or “Reject” repeat.

```powershell
$figures = Get-Content -Raw -Encoding UTF8 .\backend\data\extracted\figures.json | ConvertFrom-Json
$figures | Select-Object label, pdf_page, crop_review, review_status
($figures | Where-Object number -eq '7.1.1').description.relationships
```

### Build the formula registry and chunks (Phase 5)

After text/table ingestion and figure extraction, run from the repository root:

```powershell
.\.venv\Scripts\python.exe -m backend.app.ingestion.knowledge_base
# After caching the tokenizer, this variant does not use the network:
.\.venv\Scripts\python.exe -m backend.app.ingestion.knowledge_base --offline
```

- [formulas.json](./backend/data/extracted/formulas.json) contains typed input variables, units, a declarative arithmetic tree, exact source excerpts, physical page locators, and links to worked examples. Printed equations are marked `printed_equation`; expressions actually derived from textbook wording are marked `derived_from_text`. [formula_specs.json](./backend/app/ingestion/formula_specs.json) contains the reviewed source anchors. These expressions are validated but not executed. A worked example remains available even if the book does not give enough information to formalize its general method.
- [chunks.json](./backend/data/processed/chunks.json) packs complete paragraphs and definitions by section, targeting roughly 150–200 MiniLM tokens and using a 25–40 token sentence overlap where it helps. Tables, reviewed figures, formulas, and worked examples keep complete parent records. Shorter discovery children carry contextual search text and point to those parents. Future retrieval should index only `indexable: true` records and resolve a matched `parent_id` before providing evidence. Unreviewed figures expose their captions only.
- [chunking_report.json](./backend/data/processed/chunking_report.json) records source and output hashes, lengths by type, excluded layout/table duplicates, and validation results. The first run downloads only the pinned tokenizer for [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2), not model weights. Counts include special tokens and respect the model's 256-token embedding limit.

### Build and inspect retrieval (Phase 6)

After building the Phase 5 artifacts, run these commands from the repository root:

```powershell
.\.venv\Scripts\python.exe -m backend.app.retrieval build
.\.venv\Scripts\python.exe -m backend.app.retrieval inspect "Compare Table 5.3.1 and Figure 5.3.1"
.\.venv\Scripts\python.exe -m backend.app.retrieval evaluate
```

The first build prepares the pinned public MiniLM weights and configuration locally (about 91 MB for the weights); it does not send textbook text to Hugging Face or Gemini. With the model available locally, use `build --offline`. A subsequent build reuses a valid index unless you supply `--force`. Inspection and evaluation load the saved FAISS index and fail explicitly if it is missing, stale, or damaged. Use `inspect "your question" --json` to see the full evidence records and source locators.

- An **embedding** is a list of numbers that represents a passage’s meaning. Sentence Transformers uses MiniLM to create one for each searchable chunk and one for each query.
- **Cosine similarity** measures whether two vectors point in the same direction. Because the vectors all have unit length, their inner product equals their cosine similarity.
- **FAISS** searches the vectors. MLens uses `IndexFlatIP` to compare against every stored vector exactly. Its [index manifest](./backend/data/processed/retrieval_index/index_manifest.json) maps vector positions to chunk IDs and records the model, textbook, chunk, and binary checksums.
- **BM25** ranks literal keyword matches, giving more weight to uncommon terms and accounting for passage length. It retains notation such as `k-NN`, `L2`, and numbered figure and table references.
- **Reciprocal Rank Fusion (RRF)** rewards evidence found near the top of either ranking without comparing raw cosine and BM25 scores. Matching child chunks count only once per ranking, and the results return the complete parent. Explicit labels are prioritized, but other evidence types can still appear.

The defaults are 15 semantic candidates, 15 keyword candidates, 7 final evidence records, and an RRF constant of 60. Override them in the local environment using the names in [.env.example](./.env.example), or try `--semantic-candidates`, `--keyword-candidates`, `--top-k`, and `--rrf-constant` on inspection and evaluation commands. The [development questions](./backend/evaluation/retrieval_dev.json) are not part of the indexed corpus; the [evaluation report](./backend/data/processed/retrieval_evaluation.json) compares semantic-only and hybrid rankings on those same questions and budget.

FAISS CPU 1.11.0 was verified in this Windows environment. If another native wheel is blocked by Application Control, use a compatible approved runtime rather than changing the policy. On Windows, MiniLM loads once in a persistent CPU worker, separate from the FAISS process, so PyTorch and FAISS do not initialize conflicting OpenMP runtimes in the same process.

## Test and build

From the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest
npm.cmd --prefix .\frontend run build
npm.cmd --prefix .\frontend exec -- playwright install chromium
npm.cmd --prefix .\frontend run test:e2e
```

Vite writes the production bundle to `frontend/dist/`. With the development frontend stopped, preview that build on the same local frontend address using `npm.cmd --prefix .\frontend run preview`. By default, the [Playwright tests](./frontend/tests) use controlled API responses and need neither a backend nor a Gemini key. They start a local Vite server if port 5173 is free, or reuse the running frontend.

## Release verification

- Latest full backend verification: **217 tests passed** with warnings treated as errors.
- Frontend: production build succeeded; 6 controlled Playwright journeys passed; 1 live test is opt-in and skipped by default.
- Dependency checks: `pip check` found no broken requirements and `npm audit --omit=dev` found zero vulnerabilities.
- Held-out local retrieval: 50 cases ran locally; 39 of 40 answerable cases found every expected canonical record in top 7 (98.75% mean recall@7).
- Live Gemini answer scoring: blocked by provider access denial. The first held-out live request returned HTTP 503 and 49 were not sent.

See [TEST_REPORT.md](./TEST_REPORT.md), [ARCHITECTURE.md](./ARCHITECTURE.md), [AI_USAGE.md](./AI_USAGE.md), and [DEMO_WALKTHROUGH.md](./DEMO_WALKTHROUGH.md).

To check the real backend, start FastAPI as above and opt in from the repository root. This test loads the actual textbook assets and submits **one** live question; it reports the HTTP status and checks the appropriate UI outcome. A provider error does not verify successful live answer generation.

```powershell
$env:MLENS_LIVE_API = '1'
npm.cmd --prefix .\frontend run test:e2e -- live.spec.js
Remove-Item Env:MLENS_LIVE_API
```

The extraction integration tests use the real textbook when it is present; the API and synthetic PDF tests do not require it.

## Project layout

| File or directory | Purpose |
| --- | --- |
| [backend/app/main.py](./backend/app/main.py) | Builds the FastAPI app, installs CORS middleware, and registers the router. |
| [backend/app/routes.py](./backend/app/routes.py) and [schemas.py](./backend/app/schemas.py) | HTTP handlers and the typed request, success, and error payloads. |
| [backend/app/config.py](./backend/app/config.py) and [.env.example](./.env.example) | Backend settings and server-side configuration template. |
| [backend/requirements.txt](./backend/requirements.txt), [pytest.ini](./pytest.ini), and [backend/tests](./backend/tests) | Backend dependency pins and runnable API tests. |
| [backend/app/ingestion](./backend/app/ingestion) | Offline PDF layout reader, semantic extraction, normalization, and JSON publishing. |
| [frontend/index.html](./frontend/index.html) and [src/main.jsx](./frontend/src/main.jsx) | Browser entry document and React mount point. |
| [frontend/src/App.jsx](./frontend/src/App.jsx) and [index.css](./frontend/src/index.css) | Three-panel layout, responsive drawers, readiness status, and dark theme. |
| [ChatPanel.jsx](./frontend/src/ChatPanel.jsx), [AnswerMarkdown.jsx](./frontend/src/AnswerMarkdown.jsx), and [useConversations.js](./frontend/src/useConversations.js) | Composer, answer and math rendering, retry, and browser-only history. |
| [EvidencePanel.jsx](./frontend/src/EvidencePanel.jsx), [api.js](./frontend/src/api.js), and [frontend/.env.example](./frontend/.env.example) | Evidence previews and configurable FastAPI client. |
| [frontend/vite.config.js](./frontend/vite.config.js), [package.json](./frontend/package.json), and [package-lock.json](./frontend/package-lock.json) | React and Tailwind v4 Vite plugins and locked frontend dependencies. See the [official Tailwind Vite setup](https://tailwindcss.com/docs/installation/using-vite). |
| [.gitignore](./.gitignore) | Keeps secrets, the local textbook, and generated files out of Git. |
| [AGENTS.md](./AGENTS.md), [PROJECT_PLAN.md](./PROJECT_PLAN.md), and [DEVELOPMENT_LOG.md](./DEVELOPMENT_LOG.md) | Project instructions, roadmap, and implementation and verification history. |
