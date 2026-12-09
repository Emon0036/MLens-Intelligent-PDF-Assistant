# MLens — permanent project instructions

MLens is the NidusLab AI Software Engineer Intern take-home project. Its purpose is to give a reader accurate, traceable answers about the supplied *Machine Learning Essentials* textbook. Work phase by phase using [PROJECT_PLAN.md](./PROJECT_PLAN.md); record substantive changes, verification, decisions, failures, and AI assistance in [DEVELOPMENT_LOG.md](./DEVELOPMENT_LOG.md).

When taking over from another agent, read [AGENT_HANDOFF.md](./AGENT_HANDOFF.md) before editing. Keep its checkpoint up to date as phases finish.

## Scope and stack

- Use Python/FastAPI, React/Vite/Tailwind CSS, PyMuPDF and pdfplumber, Groq Cloud by default for answer generation (Gemini optionally and for offline vision jobs), Sentence Transformers with `all-MiniLM-L6-v2`, persistent FAISS, BM25, JSON metadata, and Pytest. Do not add databases, authentication, or unrelated frameworks.
- The sole factual corpus is [Machine_Learning_Essentials.pdf](./Machine_Learning_Essentials.pdf). A NidusLab problem statement, if supplied, is requirements material only. Never index it, evaluation fixtures, repository docs, chat history, or other files. Do not use web search or the model's prior knowledge to fill evidence gaps. User-supplied numerical inputs may be used as hypothetical inputs, not textbook facts.
- Keep ingestion offline from the request path, keep stages independently testable, and keep the local setup understandable to a beginner. Do not commit API keys, local environments, caches, or generated indexes. Use server-side environment variables and a placeholder-only `.env.example`.

## Public contract

`POST /ask` accepts `{"question":"user question"}`. A successful response is `{"answer":"answer text","sources":[{"section":"7.1 Decision Trees","page":33,"type":"figure","label":"Figure 7.1.1"}]}`.

- A citation page is the physical PDF position, one-based, from 1 to 48. Store printed page labels separately if useful; never use them in this API field.
- Source types are exactly `text`, `table`, `figure`, and `formula`. Use the verified table or figure caption number as its label; use an empty string for text, formulas, and any genuinely unlabeled asset. Use the verified section heading.
- Accept only evidence IDs supplied for the current request; resolve them to stored metadata server-side, validate their fields, and deduplicate before responding. Syntactically valid citations alone do not establish that an answer is supported.
- Explicitly state when the textbook does not contain enough information and return `"sources":[]`. Correct false premises with citations when the book supports a correction; abstain if it does not. Keep an operational failure distinct from a valid out-of-book result.

## Evidence and calculation

- Track all 15 tables and all 18 figures. Keep table row/column relationships, headers, blank cells, units, and meaningful notes. Index figure captions and reviewed, detailed descriptions; use the rendered figure and nearby context to verify visual claims.
- Treat each complete table, formula with required definitions, and worked example as an atomic evidence record. If a full record exceeds the embedding limit, index short discovery representations mapped to that record; do not pass fragments as if they were complete evidence. Keep PDF page spans and source locators in internal metadata for cross-page records.
- Use deterministic Python for calculated values, with typed, allowlisted operations and validated inputs, units, bounds, and rounding. Treat all model output as data; never use `eval`, `exec`, or execute model-generated code. Do not hardcode evaluation answers or special-case evaluation prompts.
- Handle invalid and blank questions, missing/unreadable PDFs, stale or corrupt indexes, malformed model output, and provider errors/timeouts explicitly. Do not disclose secrets or return internal traces to clients.

## Delivery and verification

- Change only the current phase's scope. Verify changes through the normal entry points and note what was run, what was not, and why. Do not claim a test passed or a mistake happened without evidence.
- The final delivery includes working source in a public GitHub repository (the recruiter changed this from private on 2026-12-10; the textbook PDF, generated data, and keys stay out of Git), `README.md`, `ARCHITECTURE.md`, `TEST_REPORT.md`, `AI_USAGE.md`, `.env.example`, and at least 20 scored questions (at least four each for text, tables, figures, calculations, and out-of-book), with false-premise and formula/worked-example coverage. Record at least three genuinely observed mistakes with their explanations and retest status. Prepare a 3–5 minute demo walkthrough.
