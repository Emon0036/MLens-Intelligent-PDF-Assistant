# MLens Architecture

## Scope and source of truth

MLens answers only about `Machine_Learning_Essentials.pdf`. The PDF is verified by SHA-256
and physical page count. Printed labels are retained for diagnostics, while API citation pages
are always one-based physical PDF positions.

The system has no database or upload path. JSON extraction artifacts, the persistent FAISS
index, reviewed table grids, figure crops, and the original PDF are local inputs.

## Ingestion

```text
PDF
  -> PyMuPDF and pdfplumber
  -> 624 structured text/layout records
  -> 15 verified tables
  -> 18 inspected figure crops
  -> 43 formula records and worked-example links
  -> complete evidence records and section-aware chunks
  -> BM25 corpus + 213 searchable chunk records
  -> persistent FAISS IndexFlatIP
```

Table records preserve headers, spans, blank cells, units, notes, Markdown, and source boxes.
Figure records separate reviewed crop evidence from captions. The chunk builder publishes
complete parents and short discovery children; search resolves children to canonical evidence.

## Retrieval

The request path loads one corpus and index snapshot. Retrieval combines:

- `all-MiniLM-L6-v2` dense vectors with exact FAISS inner product.
- BM25 for exact terminology and numbered assets.
- Reciprocal rank fusion.
- Exact table/figure label priority.
- Canonical-parent deduplication.

The loader rejects missing, stale, damaged, or incompatible corpus/index artifacts. Retrieval
does not prove sufficiency or truth; the grounded answer service performs the support checks.

## Answer generation

```text
POST /ask
  -> validate and trim question
  -> hybrid retrieval of complete evidence
  -> Gemini typed draft with only current evidence IDs
  -> exact quote/evidence-ID validation
  -> separate claim support review
  -> server-owned citation resolution
  -> response or explicit abstention
```

Gemini is instructed not to calculate and not to invent citations. `store=False` prevents provider
conversation storage. The server accepts only quote strings that occur verbatim in the current
retrieval evidence and only evidence IDs supplied for that request.

## Calculator

Calculation plans are not executable model output. Gemini selects an allowlisted operation and
provides typed operands. The server:

1. Resolves the formula or supplemental textbook evidence.
2. Validates the formula ID, evidence ID, operand fields, units, and provenance.
3. Validates counts, probabilities, dimensions, bounds, and mathematical domains.
4. Runs a named Python operation.
5. Formats intermediate steps and the final deterministic result.

The implementation never uses `eval`, `exec`, model-generated code, or unit conversion. Missing
values are requested; unsupported operations return a validation error.

## Document and API surfaces

FastAPI verifies startup assets and serves:

- `GET /health`
- `GET /document`
- `GET /document/pdf`
- `GET /document/pages/{page}`
- `GET /document/figures/{figure_id}`
- `GET /document/tables/{table_id}`
- `POST /ask`

Document paths derive only from verified inventories. PDF page rendering is serialized and cached.
Startup document and retrieval work runs in thread pools; Gemini credentials are checked only for
configuration state and are never queried during startup.

## Error semantics

- `422`: invalid question or invalid/undefined calculation.
- `429`: provider rate limit.
- `502`: provider or malformed-model failure.
- `503`: unavailable local artifacts, provider credentials, or authentication rejection.
- `504`: provider timeout.
- `500`: unexpected internal failure.

Valid textbook insufficiency is a `200` response with an answer limitation and `sources: []`.

## Frontend

React/Vite sends only the current question. Browser local storage keeps completed turns only;
earlier turns are never replayed as backend evidence. Citations open verified figure crops,
structured tables, physical-page PNGs, or the original PDF. Answer Markdown and KaTeX are
rendered without raw HTML or remote answer images.
