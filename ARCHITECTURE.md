# MLens architecture

MLens has two paths: an offline pipeline that extracts and verifies evidence, and a local request path that retrieves that evidence and answers one question at a time. The only knowledge source is the supplied 48-page *Machine Learning Essentials* PDF. The PDF is verified by SHA-256 and physical page count before ingestion. Evaluation datasets and any assignment brief are never indexed.

## Offline ingestion

```mermaid
flowchart LR
    PDF["Original PDF: checksum and 48 physical pages"]
    Text["PyMuPDF: page text, blocks, headings, coordinates"]
    Tables["pdfplumber and layout review: structured grids"]
    Figures["Render inspected crops; apply saved figure reviews"]
    Vision["Optional Gemini vision drafts and local cache"]
    Formula["Verified formula registry and worked examples"]
    Chunks["Complete evidence parents and searchable children"]
    Embeddings["Pinned MiniLM tokenizer and normalized embeddings"]
    Index["Persistent FAISS IndexFlatIP and manifest"]
    Keyword["Searchable text for the BM25 index"]
    PDF --> Text
    PDF --> Tables
    PDF --> Figures
    Text --> Tables
    Text --> Figures
    Figures -. "crop and caption" .-> Vision
    Vision -. "review before use" .-> Figures
    Text --> Formula
    Figures --> Formula
    Tables --> Formula
    Text --> Chunks
    Tables --> Chunks
    Figures --> Chunks
    Formula --> Chunks
    Chunks --> Keyword
    Chunks --> Embeddings --> Index
```

| Stage | What happens and why | Trade-off |
| --- | --- | --- |
| Text | [The extractor](./backend/app/ingestion/extract.py) retains raw pages and normalized records. PyMuPDF provides text order, spans, boxes, and drawing information. Layout and structure handling identify headings, captions, worked examples, repeated page furniture, and content spanning pages. Printed page labels are kept separately from one-based physical locations. | PDF geometry helps rebuild the document structure, but there is no universal reading-order or glyph rule. This implementation verifies a fixed edition rather than promising arbitrary PDF uploads. |
| Tables | [Table extraction](./backend/app/ingestion/tables.py) finds captioned tables using PDF coordinates and pdfplumber/PyMuPDF, then reconciles them with crop review and limited, documented [correction rules](./backend/app/ingestion/table_rules.json). Records preserve row and column relationships, spanning headers, blank cells, units, and boxes. Markdown is for evidence; searchable text includes row/column context. Duplicate flattened prose is excluded. | Retains distinctions that would be lost in linear text. Verified template-specific corrections take human/visual review effort when a layout changes. |
| Figures | [Figure layout](./backend/app/ingestion/figure_layout.py) finds caption-anchored vector regions and renders 240-DPI crops. Optional [Gemini vision processing](./backend/app/ingestion/figure_vision.py) drafts structured descriptions and caches them by PDF/crop/model/prompt. A validated, configurable local review ledger binds human-checked descriptions and crop checksums to that PDF. | The completed ledger is excluded from Git because it contains restricted textbook-derived descriptions. A public synthetic-only [template](./backend/app/ingestion/figure_reviews.template.json) documents its schema. Without locally reviewed entries, all 18 crops can still be extracted, but detailed figure evidence remains caption-only and unreviewed crops are not served. Vision API use is optional and may incur charges. |
| Formulas | [Formula specifications](./backend/app/ingestion/formula_specs.json) anchor symbols, units, provenance, and linked worked examples to the original layout. [The registry](./backend/app/ingestion/formula_registry.py) distinguishes printed equations from expressions derived from the book's verbal definitions. Declarative formula metadata is not executable. | Curated metadata is auditable and preserves definitions, but the 43 registry records do not imply 43 executable operations or a general symbolic-math engine. |
| Chunking | [The chunk builder](./backend/app/ingestion/chunking.py) packs prose within sections (target around 200 tokens; overlap where useful), preserving definitions and cross-page locations. Complete tables, figures, formulas, and worked examples remain atomic. Oversize parents get short discovery children. The pinned tokenizer checks the 256-token limit for searchable records. | Prevents truncation and preserves a complete evidence object for answering, at the cost of parent mapping and more search records. |

Generated extraction metadata lives in `backend/data/extracted`, PNG crops in `backend/data/figures`, and formulas' processed evidence and the persistent index in `backend/data/processed`. They are regenerated locally rather than committed. The completed figure review ledger is also local and ignored; `MLENS_FIGURE_REVIEWS_PATH` selects its location. The public template contains only a synthetic example and is not accepted as a runtime ledger. The complete PDF, extracted full-text records, images, and completed review ledger are not release assets.

On a clean checkout, run text/table extraction, then `python -m backend.app.ingestion.figures --init-review-ledger`. This creates an empty ledger for the detected 18-figure inventory and refuses to overwrite an existing one. Review each local crop against the supplied PDF, add its exact `image_sha256` to `crop_sha256` only after inspection, and add a `replacement` matching the schema in the public template. Re-run figure extraction, knowledge-base construction, and retrieval-index construction. Gemini can optionally draft descriptions from an image and its caption, but drafts are not indexed as reviewed evidence; manual visual verification is supported and no vision API is required. If Gemini is used, access, quotas, and charges depend on the user's Google project.

## Retrieval and ranking

```mermaid
flowchart LR
    Q["Current question"] --> Dense["MiniLM query vector"] --> V["FAISS cosine ranking"]
    Q --> Sparse["Tokenize terms and citation labels"] --> B["BM25 term ranking"]
    Sparse --> L["Explicit table or figure label match"]
    V --> C["Collapse discovery hits by canonical parent"]
    B --> C
    C --> R["Reciprocal rank fusion"]
    L --> F["Exact labels first, then fused rank"]
    R --> F
    F --> E["Top evidence and verified calculation companions"]
```

- [MiniLM embeddings](./backend/app/retrieval/embeddings.py) are 384-dimensional unit vectors. The checkpoint, tokenizer, and revision are pinned and local loads do not execute model repository code. The model is reused per process; on Windows an encoder subprocess keeps PyTorch's OpenMP runtime separate from FAISS. It is compact and handles paraphrases but cannot guarantee mathematical or lexical precision.
- [FAISS](./backend/app/retrieval/index.py) persists an exact `IndexFlatIP` over normalized vectors, so inner product equals cosine similarity. A sidecar records the chunk mapping, model/index version, and checksums. Exact search is simple and fast for this fixed small corpus; it would cost more at large scale than an approximate index.
- [BM25](./backend/app/retrieval/keyword.py) supplies lexical recall for distinctive terms and labels. Uppercase appendix notation and modality-specific labels are kept distinguishable, for example Table 5.3.1 and Figure 5.3.1. BM25 can rank common nearby terminology highly and often misses paraphrases.
- [Reciprocal rank fusion](./backend/app/retrieval/search.py) merges the two ranked lists without assuming their score scales agree: each retriever contributes `1 / (60 + rank)` for a parent it found. Defaults are 15 dense candidates, 15 lexical candidates, and seven final records. Each parent votes once per list; an explicit table/figure label gets priority, without restricting results to that modality. Fusion is easy to audit, but rank and label matches do not prove content sufficiency.
- The verified corpus and artifacts initialize at startup, off the event loop. Missing, stale, or incompatible artifacts are rejected; requests do not rebuild an index. Approved calculation companions can be added after raw retrieval to provide the formula and worked-example context together.

## Grounded answering and deterministic calculation

```mermaid
sequenceDiagram
    participant UI as React browser
    participant API as FastAPI
    participant R as Hybrid retriever
    participant G as Groq or optional Gemini
    participant P as Python calculator
    UI->>API: POST /ask with the current question
    API->>R: Retrieve canonical evidence
    R-->>API: Evidence, IDs, and source metadata
    API->>G: Current question, evidence, and allowed operations
    G-->>API: Typed claims, insufficiency, or calculation plan
    alt Claims or false-premise correction
        API->>API: Check exact quotes belong to supplied evidence IDs
        API->>G: Separate claim-support check
        G-->>API: Support decisions
        API->>API: Build citations from verified locators or abstain
    else Supported calculation plan
        API->>API: Validate operation, input fields, units, and provenance
        API->>P: Execute named operation on typed inputs
        P-->>API: Validated result and steps
        API->>API: Format response and attach verified method sources
    else Insufficient evidence
        API->>API: Return explicit textbook limitation without sources
    end
    API-->>UI: Exact answer and sources schema, or an HTTP error
```

[The shared provider interface](./backend/app/answering/provider.py) builds the draft and support review payloads. [Groq](./backend/app/answering/groq_provider.py) is the default. It uses the official SDK with a typed final JSON response, without reading reasoning fields and without providing web or tool definitions. Existing Pydantic validators enforce schema and reject malformed responses. Calculations have a plan-only response shape. Gemini remains selectable and uses Interactions with `store=False`; this is not a promise about all provider processing or retention. Only the current question and selected textbook records are sent for chat. Explicit, optional Gemini vision jobs send the selected crop and caption.

[The answer service](./backend/app/answering/service.py) rejects unknown evidence IDs, non-verbatim quote strings, and invalid metadata. Groq can reference numbered passages scoped to each retrieved record; the server resolves IDs to literal source strings before the existing quote check. A separate support review checks whether accepted quotes substantiate each claim. The server builds and deduplicates citations. This adds latency, and the review can still abstain on a true but unsupported answer; it is not a fact oracle. False premises are corrected only when supported by the book.

[The calculator dispatcher](./backend/app/calculation/dispatcher.py) allows only 22 named operations. A model plan is validated against the retrieved formula, typed fields, units, numeric ranges, provenance, and mathematical domains. Missing inputs prompt for clarification rather than borrowing numbers from a worked example. Python executes the operation and formats the answer; numeric results do not pass through a model rewrite. There is no arbitrary expression evaluator and no general unit conversion. Arithmetic is deterministic, but the model can still choose an incorrect plan or fail to route a request.

The backend returns `200` for an answer, clarification, or textbook abstention. Abstentions have an empty citation array. Invalid inputs, provider failures, and timeouts are operational HTTP errors. Groq tries an ordered model list (`GROQ_MODEL`, then the allowlisted `GROQ_FALLBACK_MODELS`, default `gpt-oss-120b` then `gpt-oss-20b`). Each model has its own free-tier token budget. A rate limit, timeout, server error, or malformed output moves to the next model. If every model is limited, the backend waits for the advertised reset, at most 30 s in total. If a complete draft fails server-side validation, it is regenerated once from the next model under the same checks. An exhausted limit still returns `429` with `Retry-After` when available, not an answer. Provider calls stay server-side.

## React and FastAPI integration

The [frontend API client](./frontend/src/api.js) sends `{question}` to FastAPI. [Browser-local history](./frontend/src/useConversations.js) groups completed turns for navigation; the server does not remember earlier questions. [The evidence panel](./frontend/src/EvidencePanel.jsx) uses verified endpoint IDs and physical PDF positions to display figures, structured tables, and page previews. [The answer renderer](./frontend/src/AnswerMarkdown.jsx) supports Markdown and KaTeX without rendering raw HTML or fetching remote answer images.

[The document store](./backend/app/document.py) validates asset inventories and checksums. It serves the original PDF and page PNGs separately from `/ask`, so those routes work even when a text provider is unavailable. Rendering is serialized and cached. Loopback is the intended access boundary: the application has no authentication, and anyone who can reach those routes can retrieve textbook content. Do not publicly host or tunnel them without the textbook owner's permission and a suitable access design.

See [README.md](./README.md#api-documentation) for the full API and [TEST_REPORT.md](./TEST_REPORT.md) for measured retrieval, controlled coverage, and live outcomes.
