# MLens — Intelligent PDF Assistant

MLens is a document-grounded question-answering application for the NidusLab AI Software Engineer Intern take-home. It works from the supplied *Machine Learning Essentials* textbook, not from web search or a general-purpose answer bank. The interface connects each cited answer to its physical PDF page, table, or figure.

## Problem and features

A reader should be able to ask about prose, table entries, diagrams, or worked examples without searching the textbook by hand. The answer should show where it came from, correct a false premise only when the book supports a correction, and distinguish “the book doesn't say” from a service failure.

- Offline ingestion verifies the supplied textbook and extracts text, **15 tables**, **18 figure crops**, and formula records. Figure descriptions come only from the evaluator's locally generated and visually reviewed ledger.
- Retrieval combines sentence embeddings and keyword matches, then supplies complete evidence rather than fragments. The pinned model and index are reused between requests.
- Groq drafts answers or proposes an approved calculation; Gemini is an optional text provider. FastAPI validates evidence and citations. A registry of **22 Python operations** performs and renders supported calculations independently of the model.
- The React interface displays Markdown, KaTeX, and structured evidence previews. Conversation history stays in the current browser; each request sends only the current question.

## Stack and architecture

| Layer | Technology |
| --- | --- |
| Web | React, Vite, Tailwind CSS, Lucide, Framer Motion, React Markdown, KaTeX |
| API | Python, FastAPI, Pydantic, Uvicorn |
| Ingestion | PyMuPDF, pdfplumber, JSON metadata, Google Gen AI SDK for optional offline figure jobs |
| Retrieval | Sentence Transformers `all-MiniLM-L6-v2`, FAISS `IndexFlatIP`, BM25, reciprocal rank fusion |
| Answers and verification | Official Groq Python SDK (GPT-OSS 120B by default), optional Gemini Interactions adapter, deterministic Python, Pytest, Playwright |

The ingestion CLI publishes verified evidence and a persistent search index. FastAPI opens those artifacts at startup and sends only the current question and selected evidence to the configured provider. No search, external retrieval, or model tools are enabled. The server validates claim quotes, or runs a typed calculation, and resolves its own citations. See [ARCHITECTURE.md](./ARCHITECTURE.md) for diagrams and trade-offs.

## Prerequisites

- Python **3.11** recommended and Node.js **22.12+** with npm. The release checks used Windows, Python 3.11.9, and Node.js 26.13.1. The macOS/Linux commands below were not executed for this release.
- The original `Machine_Learning_Essentials.pdf`, supplied separately. Place your authorized copy at the repository root or set `MLENS_PDF_PATH`. It must match the pinned SHA-256 and have 48 physical pages. It is not included in Git. The completed development review ledger is also excluded; each evaluator must create or supply a local ledger from their authorized textbook copy.
- Package registry access for first-time installation, network access to fetch the pinned MiniLM files on the first build, and a backend-only Groq key with model access for live answers (or a Gemini key if selected). No provider key is needed for local extraction, indexing, document browsing, or controlled tests.

## Install

Run all commands from the repository root.

**Windows PowerShell**

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\backend\requirements.txt
npm.cmd --prefix .\frontend ci
```

If `py` is not installed, use your Python 3.11 executable with `-m venv .venv`. The Windows FAISS pin was selected after newer native wheels were blocked on the development host. Use a permitted Python and dependency installation rather than changing host security settings.

**macOS / Linux (Bash or equivalent)**

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
npm --prefix frontend ci
```

## Configure

Copy [.env.example](./.env.example) to `.env` in the repository root for backend overrides. For frontend overrides, copy [frontend/.env.example](./frontend/.env.example) to `frontend/.env.local`. Only the frontend API address is public. Never put provider keys in `VITE_*` variables or Git.

| Variable | Default or purpose |
| --- | --- |
| `LLM_PROVIDER` | `groq` (default) or `gemini`. Restart FastAPI after changing it. The app does not silently switch providers. |
| `GROQ_API_KEY` | Blank example. Set only on the backend. Uses Groq Cloud at `https://api.groq.com/openai/v1`. |
| `GROQ_MODEL` | `openai/gpt-oss-120b` (default); choose `openai/gpt-oss-20b` explicitly for the alternative. |
| `GROQ_FALLBACK_MODELS` | `["openai/gpt-oss-20b"]`. A JSON list, tried in order when the primary model is rate limited, times out, or returns unusable output; each Groq model has its own free-tier token budget. If every model is rate limited, the backend waits for the reset (at most 30 s in total). An answer that fails validation is regenerated once on the next model, under the same checks. `qwen/qwen3.8-27b` is allowed but not recommended. `[]` disables fallback. |
| `GEMINI_API_KEY` | Optional, for Gemini answering or an explicit offline Gemini vision-generation job. |
| `MLENS_ANSWER_MODEL`, `MLENS_VISION_MODEL` | Both currently default to `gemini-4-hydrogen`. Select a compatible Interactions model available to your project. |
| `MLENS_PDF_PATH` | `Machine_Learning_Essentials.pdf`; relative paths are resolved from the repository root. |
| `MLENS_EXTRACTED_DIR`, `MLENS_PROCESSED_DIR`, `MLENS_FIGURE_DIR` | Default to `backend/data/extracted`, `backend/data/processed`, and `backend/data/figures`. If changed, use matching path flags on the ingestion and retrieval CLIs. |
| `MLENS_FIGURE_REVIEWS_PATH` | `backend/app/ingestion/figure_reviews.json`; private, local review data. Use an ignored path or a location outside the repository. |
| `MLENS_CORS_ORIGINS` | A JSON list, defaulting to `http://127.0.0.1:5173` and `http://localhost:5173`. |
| `MLENS_RETRIEVAL_SEMANTIC_CANDIDATES`, `MLENS_RETRIEVAL_KEYWORD_CANDIDATES`, `MLENS_RETRIEVAL_TOP_K`, `MLENS_RETRIEVAL_RRF_CONSTANT` | `15`, `15`, `7`, and `60`, respectively. Keep these unchanged to reproduce the published evaluation. |
| `VITE_API_BASE_URL` | `http://127.0.0.1:8000`. Restart the frontend or rebuild after changing it. |

## Backend build and test commands

### Rebuild the knowledge base and index

**Windows PowerShell**

```powershell
.\.venv\Scripts\python.exe -m backend.app.ingestion
.\.venv\Scripts\python.exe -m backend.app.ingestion.figures --init-review-ledger
# After completing local visual reviews:
.\.venv\Scripts\python.exe -m backend.app.ingestion.figures
.\.venv\Scripts\python.exe -m backend.app.ingestion.knowledge_base
.\.venv\Scripts\python.exe -m backend.app.retrieval build
```

**macOS / Linux**

```bash
.venv/bin/python -m backend.app.ingestion
.venv/bin/python -m backend.app.ingestion.figures --init-review-ledger
# After completing local visual reviews:
.venv/bin/python -m backend.app.ingestion.figures
.venv/bin/python -m backend.app.ingestion.knowledge_base
.venv/bin/python -m backend.app.retrieval build
```

The public template at `backend/app/ingestion/figure_reviews.template.json` demonstrates the schema with a synthetic flowchart only; it is not a usable ledger and contains no textbook description. The completed ledger is omitted because it contains restricted, textbook-derived visual descriptions. `--init-review-ledger` creates an empty local ledger for all 18 figures and refuses to overwrite an existing file. The default local path is ignored by Git; `--review-ledger PATH` or `MLENS_FIGURE_REVIEWS_PATH` can select another path.

**Manual figure-review workflow (no vision API required):** after initializing the ledger, open every generated PNG in `backend/data/figures` and compare it with the corresponding page and caption in your authorized PDF. In `backend/data/extracted/figures.json`, use that crop's `number` and `image_sha256`; add the matching SHA-256 under `crop_sha256` only after visually checking the crop. Add a `descriptions[number].replacement` object following the public template's `VisionDescription` fields, and describe only visible, verifiable content. Rebuild figures, the knowledge base, and the retrieval index in that order. The pipeline validates the schema, requires the caption to match, and includes only manually checked/corrected descriptions in detailed figure evidence. Missing, stale, or unreviewed entries remain pending/caption-only; no figure description is fabricated. Figure image endpoints expose only crops whose hashes are present in the local ledger. Complete all 18 crop checks before the knowledge-base build: the formula registry deliberately refuses to accept a figure-derived equation whose crop has not been reviewed.

**Optional vision assistance:** `-m backend.app.ingestion.figures --describe` asks Gemini to draft descriptions from each crop and its caption. This requires a compatible `GEMINI_API_KEY`, sends the selected figure images/captions to Google, and may incur provider charges or hit access/quota limits; it is not required for extraction, indexing, tests, or manual review. Generated drafts are not treated as reviewed evidence until a human checks the image and records the review. To approve a draft, copy its local `description` from `backend/data/extracted/figures.json` into the matching ledger entry's `replacement`, and add the crop hash only after checking the image. The default figure command makes no vision requests. Check `description_review_counts` in `backend/data/extracted/figure_verification_report.json` for review coverage. The knowledge-base and index commands may download the pinned tokenizer and model on first use. Add `--offline` to those two commands once their required files are cached. Rerun dependent stages after verified extraction changes; stale artifacts are rejected.

The [architecture guide](./ARCHITECTURE.md#offline-ingestion) describes the generated artifacts. `-m backend.app.retrieval inspect "your question"` shows semantic, keyword, and fused rankings without invoking a provider.

### Run the two servers

Use separate terminals for the API and frontend. Both use loopback only.

| Service | Windows PowerShell | macOS / Linux |
| --- | --- | --- |
| FastAPI | `.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir .\backend --host 127.0.0.1 --port 8000` | `.venv/bin/python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000` |
| Vite | `npm.cmd --prefix .\frontend run dev` | `npm --prefix frontend run dev` |

Open [MLens](http://127.0.0.1:5173) and the [FastAPI reference](http://127.0.0.1:8000/docs). Press **Enter** to submit or **Shift+Enter** for a new line. Click a citation to inspect the source, or use **Browse the textbook** without sending a question. A live `200` answer confirms provider access; a configured-key status alone does not.

## API documentation

`POST /ask` accepts a single nonblank string of at most 4,000 characters after trimming:

```json
{"question":"What threshold appears at the root of the loan decision tree in Figure 7.1.1?"}
```

Example of the exact successful response shape, using synthetic locators:

```json
{"answer":"The reviewed diagram shows the verified flow between its labeled steps.","sources":[{"section":"Example section","page":1,"type":"figure","label":"Figure 1.1.1"}]}
```

`page` is one-based and **physical** (1–48); printed page labels are not used for this field. `type` is `text`, `table`, `figure`, or `formula`. Text and formula labels are empty. If evidence is insufficient, the response is `200` with `{"answer":"The textbook does not contain enough information to answer this question.","sources":[]}`. Operational errors are not abstentions: `422` invalid input or undefined calculation; `429` rate limit; `502` provider or response failure; `503` unavailable assets or provider access; `504` timeout; `500` unexpected failure.

| Route | Purpose |
| --- | --- |
| `GET /health` | Liveness and readiness, including retrieval, document assets, and provider configuration state. Does not call the provider. |
| `GET /document` | Verified textbook metadata and source inventory. |
| `GET /document/pdf` | Original PDF for local viewing. |
| `GET /document/pages/{page}` | Rendered PNG of a physical page. |
| `GET /document/figures/{figure_id}` | Verified figure crop, e.g. `figure-7.1.1`. |
| `GET /document/tables/{table_id}` | Structured table data, e.g. `table-5.3.1`. |

The PDF and page endpoints are deliberately local, not access-controlled distribution endpoints. Do not expose them via a public server, tunnel, or reverse proxy without permission to share the textbook. CORS is not access control.

## Test and build

**Windows PowerShell**

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -W error
npm.cmd --prefix .\frontend run build
npm.cmd --prefix .\frontend exec -- playwright install chromium
npm.cmd --prefix .\frontend run test:e2e
```

**macOS / Linux**

```bash
.venv/bin/python -m pip check
.venv/bin/python -m pytest -W error
npm --prefix frontend run build
npm --prefix frontend exec -- playwright install chromium
npm --prefix frontend run test:e2e
```

Build the local corpus and index first to run the real-retriever API tests. Playwright uses controlled browser responses by default. The live browser test (`MLENS_LIVE_API=1`) requires a running, configured backend and checks actual answers. For the production bundle run `npm run preview` from the frontend directory. Run the live evaluator separately from other quota-heavy jobs, e.g. `python -m backend.evaluation --live --pace 18 --max-rate-wait 60`. Groq `429` responses remain operational errors and can include `Retry-After`.

## Evaluation and limitations

- The latest local verification passed **231 backend tests**, the frontend production build, and **six controlled browser tests**. The five mandatory live prompts passed across the real browser run and its focused retest. See [TEST_REPORT.md](./TEST_REPORT.md#required-live-acceptance-checks) for the individual outcomes and early failures.
- The held-out evaluation summary and current release limitations are documented in [TEST_REPORT.md](./TEST_REPORT.md). Earlier runs measured **98.75% mean recall@7** for 39 of 40 answerable cases; these results are not answer-generation accuracy. Evaluation fixtures and raw results remain within the publication audit scope.
- Phase 11 Gemini access was denied; Groq was introduced for live text answering. See [TEST_REPORT.md](./TEST_REPORT.md) for live results, separate controlled tests, recorded responses, and exact reproduction commands.
- All 18 figures have source-checked descriptions, but the text models cannot inspect arbitrary unlabeled details beyond those descriptions. Retrieval can miss companion records, and provider outputs can fail support checks even when retrieval finds the right section.
- The four original company questions were later supplied and exist only as live Playwright prompts, not in runtime code or the held-out set. See [TEST_REPORT.md](./TEST_REPORT.md#original-niduslab-questions--exact-live-replay) for their live status. Local browser history does not provide conversation memory to the backend.

Next improvements: evaluate more difficult multi-source questions on a new held-out set and reduce quota pressure without dropping necessary evidence. See [SUBMISSION_CHECKLIST.md](./SUBMISSION_CHECKLIST.md) and [DEMO_SCRIPT.md](./DEMO_SCRIPT.md) for release and demo gates.
