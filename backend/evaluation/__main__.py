"""Run the held-out local retriever or opt into the real FastAPI/Gemini pipeline."""

import argparse
import json
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

from fastapi.testclient import TestClient

from backend.app.calculation.dispatcher import execute, validate_inputs
from backend.app.config import PROJECT_ROOT, Settings
from backend.app.ingestion.artifacts import write_json
from backend.app.main import create_app
from backend.app.retrieval.corpus import load_corpus
from backend.app.retrieval.embeddings import sha256_file
from backend.app.retrieval.evaluation import score

from .cases import known_sources, load_cases, validate_evidence
from .development import EVALUATION_DIR, evidence_ranking, open_retriever
from .scoring import numeric_values_match, score_answer, summarize

DEFAULT_OUTPUT = Path("backend/data/processed/held_out_evaluation.json")


def retrieval_rows(retriever, cases) -> list[dict]:
    rows = []
    for case in cases:
        start = perf_counter()
        ranking = evidence_ranking(retriever.search(case.question))
        expected = case.expected_evidence_ids
        rows.append({
            **case.model_dump(exclude_none=True),
            "retrieval_ranking": ranking,
            "retrieval_ms": round((perf_counter() - start) * 1000, 3),
            "retrieval": score(ranking, expected) if expected else None,
            "http_status": None,
            "response": None,
            "latency_ms": None,
        })
    return rows


def submit_live(client: TestClient, rows: list[dict]) -> dict | None:
    for row in rows:
        start = perf_counter()
        reply = client.post("/ask", json={"question": row["question"]})
        elapsed = round((perf_counter() - start) * 1000, 3)
        try:
            body = reply.json()
        except ValueError:
            body = None
        row.update(http_status=reply.status_code, response=body, latency_ms=elapsed)
        if reply.status_code in {429, 503}:
            health = client.get("/health").json()
            return {"first_blocked_case": row["id"], "http_status": reply.status_code,
                    "provider_state": health.get("provider"),
                    "reason": "provider_rate_or_quota" if reply.status_code == 429 else "service_unavailable"}
    return None


def arithmetic_checks(cases) -> list[dict]:
    checks = []
    for case in cases:
        if expected := case.expected_numeric:
            result = execute(expected.operation, validate_inputs(expected.operation, expected.inputs))
            checks.append({"id": case.id, "operation": expected.operation, "value": result.value,
                           "matches_reference": numeric_values_match(expected.values, result.value,
                                                                      case.acceptable_numerical_tolerance)})
    return checks


def finish_grading(report: dict, cases, corpus, reviews: dict | None = None) -> None:
    reviews = reviews or {}
    valid = known_sources(corpus)
    if set(reviews) - {case.id for case in cases}:
        raise ValueError("The review file names a case outside the dataset.")
    for row, case in zip(report["results"], cases, strict=True):
        if row["id"] != case.id or row["question"] != case.question:
            raise ValueError("Saved evaluation rows do not match this dataset.")
        if case.id in reviews and row["http_status"] != 200:
            raise ValueError(f"Cannot review {case.id}: no successful reply was recorded.")
        row["grade"] = score_answer(case, row["http_status"], row["response"], valid, reviews.get(case.id))
    report["summary"] = summarize(report["results"])


def run(cases_path: Path, settings: Settings, live: bool) -> dict:
    cases = load_cases(cases_path)
    started = datetime.now(timezone.utc).isoformat()
    session = TestClient(create_app(settings), raise_server_exceptions=False) if live else nullcontext()
    with session as client:
        service = client.app.state.answer_service if client is not None else None
        retriever = service.retriever if service is not None else open_retriever(settings)
        validate_evidence(cases, retriever.corpus)
        rows = retrieval_rows(retriever, cases)
        blocked = None
        if client is not None:
            blocked = submit_live(client, rows)
        report = {
            "schema_version": 1,
            "suite": "held_out",
            "mode": "real_fastapi_gemini" if live else "live_local_retrieval_no_answer_generation",
            "status": "blocked" if blocked else "finished",
            "started_at_utc": started,
            "dataset_sha256": sha256_file(cases_path),
            "document_sha256": retriever.corpus.document_sha256,
            "chunks_sha256": retriever.corpus.chunks_sha256,
            "index_sha256": retriever.stored.manifest["index_sha256"],
            "settings": retriever.options.model_dump(),
            "answer_model": settings.answer_model if live else None,
            "blocker": blocked,
            "offline_deterministic_checks": arithmetic_checks(cases),
            "results": rows,
        }
        finish_grading(report, cases, retriever.corpus)
    return report


def rescore(recorded: Path, cases_path: Path, reviews_path: Path, settings: Settings) -> dict:
    report = json.loads(recorded.read_bytes())
    corpus = load_corpus(PROJECT_ROOT / settings.processed_dir, PROJECT_ROOT / settings.pdf_path)
    if (report["dataset_sha256"], report["chunks_sha256"]) != (sha256_file(cases_path), corpus.chunks_sha256):
        raise ValueError("The recorded run belongs to a different dataset or corpus snapshot.")
    finish_grading(report, load_cases(cases_path), corpus, json.loads(reviews_path.read_bytes()))
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="Send each question through real FastAPI and Gemini.")
    mode.add_argument("--rescore", type=Path, help="Grade saved replies without resending questions.")
    parser.add_argument("--reviews", type=Path, help="Human review JSON for --rescore.")
    parser.add_argument("--cases", type=Path, default=EVALUATION_DIR / "held_out.json")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    if bool(args.rescore) != bool(args.reviews):
        parser.error("--rescore and --reviews are required together.")
    settings = Settings()
    report = (rescore(args.rescore, args.cases, args.reviews, settings) if args.rescore
              else run(args.cases, settings, args.live))
    write_json(args.output, report)
    print(json.dumps({"status": report["status"], "blocker": report["blocker"],
                      "summary": report["summary"]}, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())
