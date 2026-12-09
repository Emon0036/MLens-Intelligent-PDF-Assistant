# MLens — phased implementation plan

**Project:** MLens — Intelligent PDF Assistant, NidusLab AI Software Engineer Intern take-home  
**Current scope:** After Phase 12, Groq Cloud became the default text provider to address the Gemini access blocker. Gemini remains optional. Actual live and controlled outcomes are reported separately in [TEST_REPORT.md](./TEST_REPORT.md). The existing GitHub repository was not pushed to and its visibility was not changed. See [SUBMISSION_CHECKLIST.md](./SUBMISSION_CHECKLIST.md).

## 1. Goal and boundaries

Answer questions about a single 48-page textbook using evidence from its prose, 15 tables, 18 figures, formulas, and worked examples. Compute requested values in Python when a textbook method and the necessary inputs are available. Correct contradicted premises with evidence and explicitly decline questions that the textbook cannot answer. Use the supplied brief as the requirements baseline; no separate NidusLab problem statement PDF was found during the workspace inspection.

The deliverable is a local, single-document app suitable for a 3–5 minute walkthrough. PDF upload, general-purpose chat, browsing, authentication, and databases are out of scope. A problem statement supplied later can refine requirements but is never part of the corpus.

### Textbook preflight and baseline inventory

The PDF opens and has **48 physical pages** and 60 bookmarks. The section title “Decision Trees” appears at physical page 33 with printed page 29; its rendered heading includes section number 7.1. Use the bookmarks as navigation hints and the rendered headings to verify section numbers. The PDF has **zero embedded images** in the PyMuPDF image-list probe, despite visibly containing figures. On physical page 13, the default pdfplumber table search missed the visible table; on page 8, it reported a chapter summary box as a table. Caption detection must include the appendix prefix `A` and distinguish captions from references in prose.

The caption scan found 15 unique table labels and 18 unique figure labels. Below are lookup anchors for Phase 2, not a claim that all cells and visuals are already verified.

| Table number | Physical PDF page | Figure number | Physical PDF page |
| --- | ---: | --- | ---: |
| 1.2.1 | 6 | 1.5.1 | 8 |
| 1.3.1 | 7 | 2.2.1 | 12 |
| 2.3.1 | 13 | 2.3.1 | 13 |
| 3.5.1 | 18 | 3.2.1 | 16 |
| 4.4.1 | 22 | 3.3.1 | 17 |
| 5.3.1 | 25 | 3.4.1 | 18 |
| 5.3.2 | 26 | 4.1.1 | 21 |
| 5.5.1 | 28 | 5.2.1 | 25 |
| 6.1.1 | 30 | 5.3.1 | 27 |
| 6.2.1 | 31 | 5.5.1 | 27 |
| 7.2.1 | 35 | 6.1.1 | 29 |
| 7.3.1 | 36 | 7.1.1 | 33 |
| 8.2.1 | 40 | 7.1.2 | 34 |
| 9.3.1 | 46 | 7.3.1 | 36 |
| A.1.1 | 47 | 8.1.1 | 39 |
| — | — | 8.2.1 | 39 |
| — | — | 9.1.1 | 43 |
| — | — | 9.3.1 | 45 |

Use both type and number when identifying an asset; labels such as 2.3.1 are shared across modalities. A printed caption provides an anchor, not automatically the full source span.

## 2. Proposed architecture

```mermaid
flowchart LR
    PDF[Textbook PDF] --> Extract[PyMuPDF and pdfplumber]
    Extract --> Vision[Gemini figure descriptions]
    Extract --> Review[Canonical evidence and page locators]
    Vision --> Review
    Review --> Metadata[JSON evidence and manifest]
    Review --> Build[MiniLM embeddings]
    Build --> Index[Persistent FAISS index]
    UI[React UI] --> API[FastAPI POST /ask]
    API --> Retrieve[FAISS + BM25 retrieval]
    Index --> Retrieve
    Metadata --> Retrieve
    Retrieve --> Ground[Evidence selection and configured text provider]
    Ground --> Calc[Allowlisted Python calculator]
    Calc --> Validate[Grounding and citation validation]
    Ground --> Validate
    Metadata --> Validate
    Validate --> API
```

### Offline ingestion

1. Read the explicitly configured textbook path, not a directory of PDFs. Verify the file is readable, record its SHA-256 and physical page count, and retain any printed numbering only for diagnosis. Use PyMuPDF for text blocks/coordinates, headings, rendered crops, and figures; use pdfplumber to recover table structure.
2. Reconcile a page- and caption-based inventory against the rendered PDF. Store tables as structured data with ordered columns and rows, units, header associations, blanks, footnotes, and a readable text representation. Use page-specific regions or checked-in source corrections where extraction proves unreliable, not question-specific rules.
3. Detect figures using captions and rendered geometry, not just embedded-image enumeration. Describe each crop with Gemini using its caption and nearby textbook context. Capture what is visible: axes, legends, annotations, relationships, and readable values. Treat descriptions as fallible transcription; compare all 18 against the crops, flag uncertain visual details, and do not index guessed values as facts. Cache by PDF/crop hash and vision model/prompt version so reruns are reproducible and economical.
4. Build atomic evidence records for complete tables, formulas with necessary notation, and worked examples with their full steps. Support an ordered list of physical pages and bounding boxes for records that span pages. Chunk only ordinary prose at paragraph/section boundaries. Store stable IDs, canonical content, verified section/type/label, and source locators in JSON. Classify a worked example as `formula` or `text` according to its evidence, not a fifth API type.

### Retrieval and answers

- Encode evidence or concise discovery representations with Sentence Transformers `all-MiniLM-L6-v2`. Use normalized embeddings and a CPU FAISS exact inner-product index for the small corpus. Lexically normalize terms while preserving numbers, identifiers, and useful math notation; rebuild BM25 in memory from versioned JSON representations. BM25 catches exact terminology and captions, while FAISS helps with paraphrases.
- Fuse ranked lists with reciprocal rank fusion as a baseline. Normalize exact caption matches and use them to prioritize the referenced asset; do not force all queries into a modality. Collapse discovery aliases to canonical records and pass complete records plus narrowly relevant neighbors within an explicit evidence budget. Measure retrieval on paraphrases, rare labels, hard negatives, and questions that need more than one source.
- Save FAISS, its row-to-record mapping, JSON evidence, and a versioned manifest together. Record corpus hash, metadata schema, model revision, vector dimension, row count, and artifact checksums. Verify local trusted artifacts against the manifest before reading the binary index; publish a completed generation atomically so a failed rebuild cannot replace the last good one. Load the artifacts once per process. Reject stale or corrupt generations instead of returning ungrounded answers.
- Give Groq (or optional Gemini) only the selected textbook evidence and the current question. Require typed result states (answer, correction, insufficient evidence) and evidence IDs for substantive claims. Treat PDF/user content as data, not prompt instructions. Validate structure and evidence membership on the server, and perform a claim-to-evidence support check for unsupported statements, numbers, and premise corrections. Do not use nearest-neighbor similarity or valid-looking citations as proof of support. If reliable support cannot be established, narrow the answer to supported material or explicitly abstain; do not imply that an unsupported premise is true.
- For numerical questions, resolve a grounded method and bind each input to the question or selected evidence. Map a typed request to a small catalog of implemented Python operations drawn from the textbook inventory. Validate provenance, operands, units, domains, bounds and output formatting, including zero denominators and non-finite values. Render results and intermediate steps in Python; do not let the model generate or replace computed values. Cite the textbook method and any textbook inputs. Ask for missing hypothetical inputs where needed; abstain if the method is absent from the textbook.

### API and UI

```http
POST /ask
Content-Type: application/json

{"question":"user question"}
```

```json
{
  "answer": "answer text",
  "sources": [
    {"section": "7.1 Decision Trees", "page": 33, "type": "figure", "label": "Figure 7.1.1"}
  ]
}
```

The source object above is the requested contract example, not a fixture for citation mapping. The backend assigns verified section, physical page (1–48), type (`text`, `table`, `figure`, or `formula`), and label (verified figure/table number with prefix, or empty). A cross-page answer may return multiple verified page locators when those pages substantiate the answer. A valid unanswerable question returns HTTP 200 with an explicit textbook limitation and `sources: []`.

Proposed operational behavior: reject missing, non-string, whitespace-only, or excessively long questions with 422; report missing/stale/corrupt corpus artifacts with 503; report upstream failures with 502 and upstream deadlines with 504. Use a bounded request deadline and only retry transient failures within that deadline. Use short client-facing error messages and log diagnostic codes separately from secrets. Missing credentials are service configuration errors, not an out-of-book judgment.

The React/Vite/Tailwind interface submits one question at a time, keeps prior turns visible locally, and does not silently turn prior model answers into evidence. Render accessible loading/error/empty states and clearly labeled physical PDF citations. Keep the Gemini key and outbound model calls on the backend. If adding clickable PDF navigation, target physical PDF page positions and verify them in the demo environment; keep it optional if distributing/serving the original PDF is not permitted.

## 3. Phases, dependencies, and exit criteria

| Phase | Depends on | Work | Acceptance criteria |
| --- | --- | --- | --- |
| **0. Inspect and plan** | Supplied workspace and brief | Inspect the tree and supplied PDF; identify whether a problem statement exists; create the three planning documents. | Scope, contract, phases, risks, and deliverables are documented; original PDF is unchanged and there is no application implementation. |
| **1. Foundation** | 0; Python 3.11 if available; a Node version compatible with Vite | Initialize local Git; scaffold modular FastAPI and React/Vite/Tailwind projects; set up manifests, configuration, `.gitignore`, `.env.example`, and Pytest. Verify wheel availability for FAISS/PyTorch/PyMuPDF in the phases that introduce them. | Clean setup installs, the frontend shows live API status, invalid questions return 422, valid questions return a documented 503, and Pytest and the frontend production build run without credentials. |
| **2. PDF inspection and structured text** | 1; supplied 48-page textbook | Extract raw and normalized text, ordered blocks, semantic structures, printed and physical page mappings, cross-page spans, captions, and raster/vector geometries to four reviewable JSON files. | Verify 48 physical pages, 15/15 table captions, 18/18 figure captions, representative rendered pages, and full coverage of non-margin source lines. Reject any alternate corpus. |
| **3. Structure-aware tables** | 2; supplied textbook | Detect caption-anchored grids, reconcile both parsers, preserve spans and cell text, generate Markdown and cell-search text, and identify flattened duplicates. | All 15 table grids match the original rendered PDF and are published with their source crops and review status. |
| **4. Multimodal figures** | 2; textbook; Gemini for live descriptions | Map numbered captions to rendered figure regions; generate typed descriptions from crop and caption; cache results and review visual evidence. | 18 validated crop anchors, separate figures on shared pages, explicit generation and review status, and a complete source-checked loan decision tree. |
| **5. Formula extraction and chunking** | 2–4; pinned MiniLM tokenizer | Resolve printed and derived equations to textbook evidence, preserve worked examples, and build section-aware prose chunks and linked discovery children. | Every formula has typed inputs and valid sources; all tables, figures, and examples have complete parents; no indexable input exceeds the MiniLM limit. |
| **6. Persistent hybrid retrieval** | 5; available MiniLM model and CPU FAISS | Embed only indexable records; persist FAISS; implement BM25, fusion, exact label assistance, and parent expansion. | Restart loads persistent vectors without re-embedding; bad checksums, dimension/count mismatches, and obsolete corpora fail explicitly; gold evidence is measured at top-k for each answerable category and failures are logged with their causes. |
| **7. Grounding, calculator, and API** | 6; reviewed operation catalog; Gemini for live generation | Implement typed Gemini output, evidence/support validation, deterministic Python operations, false-premise behavior, abstention, and HTTP errors. | Successful requests match the exact schema; citations point only to evidence used; unit and integration tests exercise numeric edge cases and malformed responses; no unsupported assertion, fabricated page, or model-generated code execution is accepted; availability failures are distinct from abstentions. |
| **8. Deterministic mathematical reasoning** | 5–7; reviewed examples and formulas | Complete the approved calculator operations, validate operand provenance and units, and render computed values directly in Python. | Every operation has a verified source and varied unit tests; grounded integration cases confirm tool dispatch, results, and citations without model arithmetic. |
| **9. FastAPI backend integration** | 2–8; verified local model and index | Warm retrieval during startup, expose verified document metadata/PDF/page images/figures/tables, and exercise grounded answers and safe operational errors. | Startup is nonblocking to the event loop; the public answer schema stays intact; document paths and bytes are verified; local API integration tests pass. |
| **10. Frontend integration** | 1 for scaffolding; 9 for end-to-end integration | Build the chat view, citations, accessible form, and retry/loading states; connect it to the API using the Vite local proxy or scoped dev origins. | A browser user can send a question, see the answer and physical citations, observe a clear no-evidence answer, and recover from a timeout or restart. Production frontend build succeeds and contains no secret. |
| **11. Evaluation and repair** | 2–5 for gold authoring; 7–10 for actual runs | Freeze the gold suite before tuning, keep development and held-out prompts separate, and test retrieval, real Gemini, and the browser. Record defects, fixes, and retests. | 50 questions, ten per required category, with a distinct held-out set and at least three observed mistakes. The report distinguishes measured metrics from checks blocked by provider access. |
| **12. Delivery and demo readiness** | 11; GitHub access; appropriate permission to share project files | Finish the final docs and create/push a private GitHub repository; smoke-test a clean clone and rehearse the demo. Check the textbook's redistribution terms; if needed, document local placement rather than committing it. Do not share keys or add collaborators without instructions. | GitHub confirms private visibility and the clean clone reproduces setup with documented prerequisites. Final deliverables are present, evaluation is reproducible, and a 3–5 minute run-through demonstrates the core workflows. |

Before indexing, confirm the figure descriptions to be used have passed visual review, and prepare the evaluation answer key from the source.

## 4. Evaluation protocol

Author an evaluation file outside corpus paths. Give each case a stable ID, category, question, independent reference answer or rubric, physical page(s), source type/label for answerable cases, and expected abstention or correction when applicable. Establish gold answers from the rendered PDF, never from the chatbot. Keep exact fixture answers out of runtime code and ingestion. Report the exact question suite version and corpus/index/model configuration used.

| Bucket | Minimum | Required coverage across its cases |
| --- | ---: | --- |
| Text | 4 | Direct definition, paraphrase, synthesis, and an answerable false premise corrected with evidence. |
| Tables | 4 | Single-cell lookup, within-table comparison, interpretation of a heading/unit, and a harder multi-row or multi-column question. |
| Figures | 4 | Diagram interpretation, labeled axes or legend, visual comparison, and a relationship or trend visible in the figure. |
| Calculations | 4 | A complete worked-example check, new operands for a book formula, corpus-sourced inputs, and an edge case or explicit rounding check. |
| Out of book | 4 | Plausible adjacent detail, topic absent from the book, specific external fact, and an unsupported false premise. Verify all four are genuinely absent. |

Score answer correctness, factual support, citation correctness, and expected correction or abstention separately. Report retrieval recall at k for answerable cases separately from generation quality so a retrieval miss is not mistaken for a reasoning problem. Targets for the smallest 20-case suite: at least 18/20 fully correct overall; all four required out-of-book cases abstain with no citations; all four required calculation cases apply the expected method and match the expected numeric result; zero fabricated or physically misnumbered citations. Report counts as well as percentages, the actual results by category, and any failed gates.

In addition to the scored suite, run offline Pytest cases for extraction invariants, evidence completeness, persistence/reload, numeric edge cases, source validation and input/state/timeout handling. Simulate provider failures using mocks, not hidden fallback answers. Use a real Gemini run for the final integration and report what was live vs mocked. For every observed mistake log the reproducible input, expected vs observed result, independent evidence, likely or confirmed cause, fix or open status, and exact retest outcome. Do not create artificial failures or relabel planned risks as observed mistakes.

## 5. Key risks and design decisions

| Risk | Decision and verification |
| --- | --- |
| Printed page numbers or generic headings produce believable but wrong citations | Use physical positions from PDF APIs, a verified section map, and page/label assertions with rendered spot checks. |
| Default parsers miss tables, detach header cells, or mangle equation glyphs | Compare extraction to rendered pages. Preserve structure and source geometry, use targeted region settings or reviewed transcription, and validate work spanning pages. |
| Vision invents plotted values or graphic enumeration misses vector drawings | Render caption-linked crops, review all 18 descriptions, and use only visibly supported details at their actual precision. |
| MiniLM truncates large records, or exact wording dominates semantic retrieval | Index concise aliases linked to complete canonical evidence; combine exact and dense signals; compare retrieval results by modality. |
| False premises and adjacent topics look relevant and prompt Gemini to improvise | Require evidence for each material claim, test hard negatives and premise variants, and abstain without conflating provider failures. |
| A correct formula and incorrect input still yield a plausible number | Require formula and operand provenance, gate methods with typed operations, and separately test selection, execution, rounding, and source mapping. |
| Native wheels, model downloads, credentials, quotas or timeouts derail setup/demo | Confirm compatible runtimes early, pin verified versions, cache models/vision and reuse the valid index, surface failures clearly, and document prerequisites. An offline mock run does not prove a live Gemini path works. |
| A private GitHub push exposes material that should remain local | Verify remote privacy and check distribution terms for the PDF and derived material before pushing. Document placement/rebuild for excluded artifacts and inspect tracked files for credentials. |

## 6. Final deliverables and demonstration

- **Private GitHub repository:** working backend/frontend source, ingestion tooling, tests, reproducible evaluation materials, and project records.
- **`README.md`:** requirements, compatible runtimes, environment setup, ingestion/start commands, API examples, test/evaluation commands, and known limitations.
- **`ARCHITECTURE.md`:** data and request flows, evidence layout, page numbering, retrieval, the typed calculation engine, error handling, and tradeoffs.
- **`TEST_REPORT.md`:** commands, environment, scored results, live vs mocked coverage, three or more real mistakes, explanations and retests.
- **`AI_USAGE.md`:** disclose AI-assisted planning, implementation, and debugging; distinguish runtime Gemini roles from development assistance and document what was human- or independently verified.
- **`.env.example`:** placeholders for the server-only Gemini configuration and required paths/options, with no secrets.
- **3–5 minute walkthrough:** 0:00–0:35 show purpose and architecture; 0:35–1:25 demonstrate prose and table citations; 1:25–2:15 open and verify a cited figure; 2:15–3:10 show the deterministic calculation and cited method; 3:10–4:15 show a false premise and out-of-book abstention, then summarize evaluation and limitations.
