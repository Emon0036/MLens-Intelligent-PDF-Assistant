"""Score deterministic results and citation locators, without guessing prose correctness."""

import json
import math
import re
from collections import Counter
from hashlib import sha256
from statistics import mean, median

from pydantic import ValidationError

from backend.app.answering.service import ABSTENTION
from backend.app.schemas import AskResponse

from .cases import Case, source_key

RESULT_LINE = re.compile(r"^Result:\s+([^\n]+)$", re.MULTILINE)


def response_digest(response: dict) -> str:
    return sha256(json.dumps(response, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def numeric_values_match(expected: list[float], actual: object, tolerance: float) -> bool:
    values = actual if isinstance(actual, list) else [actual]
    return len(expected) == len(values) and all(
        type(received) in {int, float} and math.isfinite(received) and
        math.isclose(wanted, received, rel_tol=0, abs_tol=tolerance)
        for wanted, received in zip(expected, values, strict=True)
    )


def read_result(answer: str) -> tuple[object, str] | None:
    """Read only the server's final result line, not operands or intermediate arithmetic."""
    lines = RESULT_LINE.findall(answer)
    if len(lines) != 1:
        return None
    try:
        line = lines[0].replace("−", "-")
        value, end = json.JSONDecoder(parse_int=float).raw_decode(line)
        return value, line[end:].strip().removesuffix(".")
    except ValueError:
        return None


def score_answer(case: Case, status: int | None, body: object, valid_sources: set[tuple],
                 review: dict | None = None) -> dict:
    if status != 200:
        return {"state": "http_error" if status is not None else "not_run"}
    try:
        if not isinstance(body, dict) or set(body) != {"answer", "sources"}:
            raise ValueError("Invalid response shape.")
        if not isinstance(body["sources"], list) or any(
            not isinstance(source, dict) or set(source) != {"section", "page", "type", "label"}
            for source in body["sources"]
        ):
            raise ValueError("Invalid citation shape.")
        reply = AskResponse.model_validate(body)
        if not reply.answer.strip():
            raise ValueError("Empty answer.")
    except (ValidationError, ValueError):
        return {"state": "invalid_response", "answer_correct": False, "citation_correct": False}

    digest = response_digest(body)
    citations = [source_key(source) for source in reply.sources]
    required = {source_key(source) for source in case.expected_sources}
    allowed = required | {source_key(source) for source in case.optional_sources}
    missing = required - set(citations)
    invalid = set(citations) - valid_sources
    extra = set(citations) - allowed
    explicit_refusal = reply.answer.strip() == ABSTENTION and not citations
    cite_correct = not (missing or invalid or len(citations) != len(set(citations)))
    if cite_correct and extra:
        cite_correct = None
    # A citation-bearing response to a deliberately out-of-book case cannot pass the refusal contract.
    if case.expected_outcome == "refusal":
        cite_correct = not citations

    numeric = None
    correct = None
    if case.expected_numeric:
        result = read_result(reply.answer)
        numeric = bool(result and result[1] == case.expected_numeric.unit and numeric_values_match(
            case.expected_numeric.values, result[0], case.acceptable_numerical_tolerance,
        ))
        correct = numeric
    elif explicit_refusal:
        correct = case.expected_outcome == "refusal"
    elif case.expected_outcome == "refusal":
        correct = False if citations else None
    elif case.expected_outcome == "clarification":
        if reply.answer.startswith("Please provide the following input(s) to calculate "):
            correct = bool(re.search(rf"\b{re.escape(case.missing_input)}\b", reply.answer, flags=re.I)) and not RESULT_LINE.search(reply.answer)
        elif RESULT_LINE.search(reply.answer):
            correct = False

    if review is not None:
        if (review.get("response_sha256") != digest or not isinstance(review.get("reason"), str)
                or not review["reason"].strip()):
            raise ValueError(f"Case {case.id} has a stale or incomplete review.")
        if correct is None and type(review.get("answer_correct")) is bool:
            correct = review["answer_correct"]
        if cite_correct is None and type(review.get("citation_correct")) is bool:
            cite_correct = review["citation_correct"]

    refused = explicit_refusal if citations or explicit_refusal else None
    if refused is None and case.expected_outcome == "refusal" and correct is not None:
        refused = correct
    if refused is None and review is not None and type(review.get("refused")) is bool:
        refused = review["refused"]

    return {
        "state": "graded" if correct is not None and cite_correct is not None else "needs_human_review",
        "response_sha256": digest,
        "answer_correct": correct,
        "citation_correct": cite_correct,
        "calculation_correct": numeric,
        "explicit_textbook_refusal": explicit_refusal,
        "refused": refused,
        "missing_expected_sources": sorted(missing),
        "invalid_sources": sorted(invalid),
        "extra_sources_to_review": sorted(extra - invalid),
        **({"human_review": review} if review is not None else {}),
    }


def metric(values) -> dict:
    scored = [value for value in values if value is not None]
    passed = sum(scored)
    return {"passed": passed, "scored": len(scored), "rate": passed / len(scored) if scored else None}


def summarize(rows: list[dict]) -> dict:
    def latencies(values: list[float]) -> dict:
        return {"count": len(values), "mean_ms": mean(values) if values else None,
                "median_ms": median(values) if values else None}

    def accuracy(subset, field):
        return metric(row["grade"].get(field) for row in subset)

    retrieved = [row["retrieval"] for row in rows if row.get("retrieval") is not None]
    attempts = [attempt["http_status"] for row in rows
                for attempt in row.get("attempts", [{"http_status": row["http_status"]}]
                                       if row.get("http_status") is not None else [])]
    return {
        "cases": len(rows),
        "requests_attempted": sum(row.get("http_status") is not None for row in rows),
        "http_200": sum(row.get("http_status") == 200 for row in rows),
        "http_attempts_by_status": {str(status): count for status, count in sorted(Counter(attempts).items())},
        "states": dict(Counter(row["grade"]["state"] for row in rows)),
        "answer_accuracy": accuracy(rows, "answer_correct"),
        "answer_accuracy_by_category": {
            category: accuracy([row for row in rows if row["category"] == category], "answer_correct")
            for category in sorted({row["category"] for row in rows})
        },
        "citation_correctness": accuracy(rows, "citation_correct"),
        "calculation_accuracy": accuracy(rows, "calculation_correct"),
        "correct_refusal_rate": accuracy([row for row in rows if row["expected_outcome"] == "refusal"], "refused"),
        "incorrect_refusal_rate": accuracy([row for row in rows if row["expected_outcome"] != "refusal"], "refused"),
        "latency_all_http_requests": latencies([row["latency_ms"] for row in rows if row.get("latency_ms") is not None]),
        "latency_successful_http_requests": latencies([row["latency_ms"] for row in rows if row.get("http_status") == 200]),
        "retrieval": {
            "eligible_cases": len(retrieved),
            "mean_recall": mean(score["recall"] for score in retrieved) if retrieved else None,
            "all_expected": sum(score["all_expected_in_top_k"] for score in retrieved),
            "mean_reciprocal_rank": mean(score["reciprocal_rank"] for score in retrieved) if retrieved else None,
        },
    }
