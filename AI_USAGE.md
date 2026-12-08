# AI Usage

## Development assistance

AI coding agents contributed planning, implementation, test scaffolding, debugging, and
documentation. Their work included extraction review support, FastAPI and React implementation,
numeric validation, retrieval integration, browser tests, and evaluation scripts.

Human and independent verification includes:

- Opening the source PDF and inspecting rendered pages and crops.
- Checking table grids and cross-cell relationships against source images.
- Reviewing figure captions and transcribed visual details.
- Verifying physical citation pages rather than printed labels.
- Running the repository's Python, build, and browser test commands.
- Independently checking arithmetic expectations against textbook formulas.

AI-generated code was not accepted solely on generated output. It was checked with Pylance
diagnostics where available, focused tests, full pytest runs, visual inspection, and HTTP checks.

## Runtime Gemini usage

Gemini is used for two runtime roles:

1. Answer drafting and claim support review from retrieved textbook evidence.
2. Figure description during offline ingestion, with cache and visual review.

Gemini does not execute calculations and does not own the final citation objects. The backend
requires exact evidence membership and performs a separate support review. The calculator
accepts only a named allowlisted operation and operands; Python executes the calculation.

Provider access is not assumed. Configuration is server-side. A provider 401/403 is a
`503` operational failure in the API, distinct from a valid out-of-book response.

## Observed live limitations

The live provider has been blocked by access denial. The browser and API live checks confirmed
document routes and the provider error path but did not produce successful Gemini answers.
Successful answer-generation quality therefore remains unmeasured and must not be described
as achieved.

## Evaluation integrity

The held-out cases and reference facts are separate from the runtime code and corpus. The
evaluation runner uses independent source checks and deterministic arithmetic. Development
fixtures may guide implementation but held-out answers are not special-cased in runtime code.
