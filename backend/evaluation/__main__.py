"""Run the held-out local retriever or opt into real FastAPI/provider requests."""

import argparse
import json
import math
import sys
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter, sleep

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


def submit_live(client: TestClient, rows: list[dict], *, pace: float = 0,
                max_rate_wait: int = 0, on_result=None) -> dict | None:
    last_started = 0.0
    for row in rows:
        attempts = list(row.get("attempts", []))
        for attempt in range(2):
            delay = last_started + pace - perf_counter()
            if delay > 0:
                sleep(delay)
            last_started = perf_counter()
            reply = client.post("/ask", json={"question": row["question"]})
            elapsed = round((perf_counter() - last_started) * 1000, 3)
            attempts.append({"http_status": reply.status_code, "latency_ms": elapsed})
            if attempt or reply.status_code != 429 or not max_rate_wait:
                break
            retry_after = reply.headers.get("Retry-After", "")
            if not retry_after.isascii() or not retry_after.isdecimal() or int(retry_after) > max_rate_wait:
                break
            wait = max(1, int(retry_after))
            attempts[-1]["retry_wait_seconds"] = wait
            sleep(wait)
        try:
            body = reply.json()
        except ValueError:
            body = None
        row.update(http_status=reply.status_code, response=body, latency_ms=elapsed, attempts=attempts)
        if on_result is not None:
            on_result(row)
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


def run(cases_path: Path, settings: Settings, live: bool, *, pace: float = 0,
        max_rate_wait: int = 0, checkpoint: Path | None = None, resume: Path | None = None,
        unanswered_from: Path | None = None) -> dict:
    cases = load_cases(cases_path)
    dataset_sha = sha256_file(cases_path)
    earlier = None
    if unanswered_from:
        earlier = json.loads(unanswered_from.read_bytes())
        if earlier.get("dataset_sha256") != dataset_sha:
            raise ValueError("The earlier evaluation used a different dataset.")
        completed = {row["id"] for row in earlier["results"] if row["http_status"] == 200}
        cases = [case for case in cases if case.id not in completed]
        if not cases:
            raise ValueError("No unanswered cases remain in this dataset.")
    started = datetime.now(timezone.utc).isoformat()
    session = TestClient(create_app(settings), raise_server_exceptions=False) if live else nullcontext()
    with session as client:
        service = client.app.state.answer_service if client is not None else None
        retriever = service.retriever if service is not None else open_retriever(settings)
        validate_evidence(cases, retriever.corpus)
        if earlier and earlier.get("chunks_sha256") != retriever.corpus.chunks_sha256:
            raise ValueError("The earlier evaluation used a different corpus.")
        rows = retrieval_rows(retriever, cases)
        report = {
            "schema_version": 1,
            "suite": "held_out_remaining" if earlier else "held_out",
            "mode": "real_fastapi_provider" if live else "live_local_retrieval_no_answer_generation",
            "status": "running" if live else "finished",
            "started_at_utc": started,
            "dataset_sha256": dataset_sha,
            "document_sha256": retriever.corpus.document_sha256,
            "chunks_sha256": retriever.corpus.chunks_sha256,
            "index_sha256": retriever.stored.manifest["index_sha256"],
            "settings": retriever.options.model_dump(),
            "answer_provider": settings.llm_provider if live else None,
            "answer_model": settings.active_answer_model if live else None,
            "blocker": None,
            "offline_deterministic_checks": arithmetic_checks(cases),
            "results": rows,
        }
        if earlier:
            report["earlier_answer_model"] = earlier.get("answer_model")
        if client is not None:
            if resume:
                previous = json.loads(resume.read_bytes())
                state_keys = ("dataset_sha256", "chunks_sha256", "index_sha256", "settings", "answer_provider", "answer_model")
                if any(previous.get(key) != report[key] for key in state_keys):
                    raise ValueError("Cannot resume with a different dataset, corpus, index, or provider configuration.")
                for current, saved in zip(rows, previous["results"], strict=True):
                    if (current["id"], current["question"]) != (saved["id"], saved["question"]):
                        raise ValueError("Cannot resume a checkpoint with different questions.")
                    current.update({key: saved[key] for key in ("http_status", "response", "latency_ms", "attempts")
                                    if key in saved})
                report["started_at_utc"] = previous["started_at_utc"]
                report["resumed_at_utc"] = [*previous.get("resumed_at_utc", []), started]
            groups = {}
            for row in rows:
                if row["http_status"] in {None, 429, 503}:
                    groups.setdefault(row["category"], []).append(row)
            ordered = [group[index] for index in range(max(map(len, groups.values()), default=0))
                       for group in groups.values() if index < len(group)]

            def save_progress(row):
                print(f"{row['id']}: HTTP {row['http_status']}", file=sys.stderr, flush=True)
                if checkpoint:
                    finish_grading(report, cases, retriever.corpus)
                    write_json(checkpoint, report)

            report["blocker"] = submit_live(client, ordered, pace=pace, max_rate_wait=max_rate_wait,
                                           on_result=save_progress)
            report["status"] = "blocked" if report["blocker"] else "finished"
        finish_grading(report, cases, retriever.corpus)
    return report


def rescore(recorded: Path, cases_path: Path, reviews_path: Path, settings: Settings) -> dict:
    report = json.loads(recorded.read_bytes())
    corpus = load_corpus(PROJECT_ROOT / settings.processed_dir, PROJECT_ROOT / settings.pdf_path)
    if (report["dataset_sha256"], report["chunks_sha256"]) != (sha256_file(cases_path), corpus.chunks_sha256):
        raise ValueError("The recorded run belongs to a different dataset or corpus snapshot.")
    cases = load_cases(cases_path)
    if report["suite"] == "held_out_remaining":
        selected = {row["id"] for row in report["results"]}
        cases = [case for case in cases if case.id in selected]
    finish_grading(report, cases, corpus, json.loads(reviews_path.read_bytes()))
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="Send each question through FastAPI and the configured provider.")
    mode.add_argument("--rescore", type=Path, help="Grade saved replies without resending questions.")
    parser.add_argument("--reviews", type=Path, help="Human review JSON for --rescore.")
    parser.add_argument("--resume", type=Path, help="With --live, resume a provider-blocked checkpoint.")
    parser.add_argument("--unanswered-from", type=Path,
                        help="With --live, start a separate run for cases without a 200 in an earlier report.")
    parser.add_argument("--cases", type=Path, default=EVALUATION_DIR / "held_out.json")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--pace", type=float, default=0, help="Minimum seconds between live request starts.")
    parser.add_argument("--max-rate-wait", type=int, default=0,
                        help="Retry one 429 if Retry-After is within this many seconds; zero disables retries.")
    args = parser.parse_args()
    if bool(args.rescore) != bool(args.reviews):
        parser.error("--rescore and --reviews are required together.")
    if (args.resume or args.unanswered_from) and not args.live:
        parser.error("--resume and --unanswered-from require --live.")
    if not math.isfinite(args.pace) or args.pace < 0 or not 0 <= args.max_rate_wait <= 120:
        parser.error("--pace must be nonnegative and finite; --max-rate-wait must be 0–120.")
    settings = Settings()
    report = (rescore(args.rescore, args.cases, args.reviews, settings) if args.rescore
              else run(args.cases, settings, args.live, pace=args.pace,
                       max_rate_wait=args.max_rate_wait, checkpoint=args.output, resume=args.resume,
                       unanswered_from=args.unanswered_from))
    write_json(args.output, report)
    print(json.dumps({"status": report["status"], "blocker": report["blocker"],
                      "summary": report["summary"]}, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())
