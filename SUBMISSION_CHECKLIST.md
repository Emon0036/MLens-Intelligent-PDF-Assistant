# MLens submission checklist

## Prepared locally

- [x] [README.md](./README.md) covers Windows and macOS/Linux commands, configuration, corpus and index rebuilds, API, tests, and observed limitations.
- [x] [ARCHITECTURE.md](./ARCHITECTURE.md) documents ingestion, retrieval, answering, calculation, citations, and the UI with Mermaid diagrams.
- [x] [TEST_REPORT.md](./TEST_REPORT.md) distinguishes actual live outcomes, local measurements, controlled outputs, and provider errors without linking to raw answer artifacts.
- [x] [AI_USAGE.md](./AI_USAGE.md) records the applicant-confirmed AI tools, contributions, design choices, permissions, and a verified implementation mistake without claiming personal manual coding or testing.
- [x] [.env.example](./.env.example) has blank Groq and Gemini credentials. [The frontend template](./frontend/.env.example) contains only a local API URL. The source paths, branch/tag history and frontend bundle had no matching credentials or textbook PDF in the migration audit.
- [x] The textbook, generated extraction and page/crop data, model cache, index, and local environment files are excluded from Git. The README binds both servers to loopback. No deployment was performed.
- [x] A clean public-source workspace without the completed ledger extracted all 18 crops and initialized an empty pending ledger. With a separately supplied local completed ledger, the full 18-figure/43-formula knowledge base and index rebuilt without a vision API key. See the [synthetic-only ledger template](./backend/app/ingestion/figure_reviews.template.json) and evaluator workflow in [README.md](./README.md#rebuild-the-knowledge-base-and-index).
- [x] Phase 12 verified a fresh Windows install. After the Groq migration and figure-ledger decoupling, `pip check`, **231 Pytest cases**, the production build, and **six controlled browser tests** passed. See [TEST_REPORT.md](./TEST_REPORT.md) for separately recorded live results.
- [x] The published `/ask` shape was exercised through actual FastAPI and local retrieval with a controlled provider. A valid textbook abstention returns `200` with `sources: []`; provider unavailability remains an HTTP error.
- [x] [DEMO_SCRIPT.md](./DEMO_SCRIPT.md) covers the table, figure, calculation, false-premise, and unsupported examples within 3–5 minutes.
- [x] Earlier live browser runs passed all five acceptance prompts, with first-run failures and retests recorded. The latest exact replay of the four original questions was rate-limited; see [TEST_REPORT.md](./TEST_REPORT.md).

## Still open before submission

- [x] Reviewed the [live evaluation coverage and limitations](./TEST_REPORT.md). The 120B primary scores and quota-limited 20B supplemental run are kept separate; controlled outputs are not counted as live answers.
- [x] The four original company questions were supplied and added only to live evaluation prompts, not runtime code or the held-out 50-case dataset. Their latest exact replay was blocked by HTTP `429`; previous live successes are distinguished in [TEST_REPORT.md](./TEST_REPORT.md).
- [x] Applicant-confirmed tool use, contributions, design choices, and the NidusLab task/demo permission are recorded in [AI_USAGE.md](./AI_USAGE.md).
- [x] Publication: the recruiter changed the requirement to a public repository (2026-12-10), and the applicant authorized pushing to the public `origin`. The textbook PDF, generated data, local figure ledger, and keys remain excluded from Git. Earlier history is unchanged; no history rewrite was made.
- [ ] The applicant requests keeping the current key and never pushing it to GitHub. The separate credential-shaped value in a local IDE checkpoint has not been inspected or verified; if it is valid and exposed, rotation is still recommended. No credential was committed or pushed.
- [x] NidusLab authorized textbook use for development, testing, and demonstration and permitted committing saved descriptions; public redistribution of the full textbook or extracted contents is not authorized.
