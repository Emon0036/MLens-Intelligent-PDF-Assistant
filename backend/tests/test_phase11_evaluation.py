"""Regression tests for the evaluator, not a substitute for a live Gemini run."""

import json
from collections import Counter
from types import SimpleNamespace

import pytest

from backend.app.answering.service import ABSTENTION
from backend.evaluation.__main__ import arithmetic_checks, submit_live
from backend.evaluation.cases import load_cases, source_key
from backend.evaluation.development import EVALUATION_DIR
from backend.evaluation.scoring import response_digest, score_answer, summarize


@pytest.fixture(scope="module")
def held_out():
    return {case.id: case for case in load_cases(EVALUATION_DIR / "held_out.json")}


def test_balanced_held_out_questions_are_disjoint_from_development(held_out):
    counts = Counter(case.category for case in held_out.values())
    assert counts == {category: 10 for category in ("text", "table", "figure", "calculation", "out_of_book")}
    development = {case["question"].casefold() for name in ("retrieval_dev.json", "phase11_retrieval_dev.json")
                   for case in json.loads((EVALUATION_DIR / name).read_bytes())}
    assert not {case.question.casefold() for case in held_out.values()} & development
    assert sum(case.expected_outcome == "clarification" for case in held_out.values()) == 1


def test_independent_numeric_expectations_match_the_local_calculator(held_out):
    checks = arithmetic_checks(held_out.values())
    assert len(checks) == 9
    assert all(check["matches_reference"] for check in checks)


@pytest.mark.parametrize(("answer", "correct"), [
    ("Steps mention [0, 2].\nResult: [6, 3] feature-coordinate units.", True),
    ("Result: [6.0000001, 3] feature-coordinate units.", True),
    ("Result: [3, 6] feature-coordinate units.", False),
    ("Quoted [6, 3].\nResult: [2, 1] feature-coordinate units.", False),
    ("Result: [6, 3] dollars.", False),
])
def test_numeric_scores_only_ordered_result_and_units(held_out, answer, correct):
    case = held_out["C09"]
    source = case.expected_sources[0]
    grade = score_answer(case, 200, {"answer": answer, "sources": [source.model_dump()]}, {source_key(source)})
    assert grade["calculation_correct"] is correct
    assert grade["citation_correct"] is True


def test_citation_errors_and_unreviewed_prose_are_independent(held_out):
    case = held_out["F07"]
    source = case.expected_sources[0]
    body = {"answer": "A natural-language interpretation.", "sources": [source.model_dump()]}
    valid = {source_key(source)}
    grade = score_answer(case, 200, body, valid)
    assert grade["citation_correct"] is True and grade["answer_correct"] is None
    assert grade["state"] == "needs_human_review"
    human = {"response_sha256": response_digest(body), "answer_correct": False, "reason": "No branch conditions."}
    assert score_answer(case, 200, body, valid, human)["answer_correct"] is False
    with pytest.raises(ValueError, match="stale"):
        score_answer(case, 200, {**body, "answer": "Different reply"}, valid, human)
    body["sources"][0]["page"] = 29  # The printed page is not the physical page.
    grade = score_answer(case, 200, body, valid)
    assert grade["citation_correct"] is False and grade["missing_expected_sources"] and grade["invalid_sources"]


def test_refusal_and_provider_errors_remain_distinct(held_out):
    reply = {"answer": ABSTENTION, "sources": []}
    out = score_answer(held_out["O01"], 200, reply, set())
    wrong = score_answer(held_out["T01"], 200, reply, set())
    blocked = score_answer(held_out["O02"], 503, {"detail": "service unavailable"}, set())
    assert out["answer_correct"] and out["refused"]
    assert not wrong["answer_correct"] and wrong["refused"]
    report = summarize([
        {"category": "out_of_book", "expected_outcome": "refusal", "grade": blocked,
         "http_status": 503, "latency_ms": 123},
        {"category": "out_of_book", "expected_outcome": "refusal", "grade": {"state": "not_run"}},
    ])
    assert report["correct_refusal_rate"]["rate"] is None
    assert report["answer_accuracy"]["scored"] == 0
    assert report["latency_all_http_requests"]["median_ms"] == 123
    assert report["latency_successful_http_requests"]["mean_ms"] is None


def test_live_runner_stops_sending_questions_after_quota_failure():
    sent = []

    def post(path, *, json):
        sent.append((path, json))
        return SimpleNamespace(status_code=429, json=lambda: {"detail": "rate limited"})

    client = SimpleNamespace(post=post, get=lambda _: SimpleNamespace(json=lambda: {"provider": "configured_unverified"}))
    rows = [{"id": "a", "question": "first"}, {"id": "b", "question": "second"}]
    blocked = submit_live(client, rows)
    assert sent == [("/ask", {"question": "first"})]
    assert blocked["first_blocked_case"] == "a" and blocked["http_status"] == 429
    assert rows[0]["response"] == {"detail": "rate limited"}
    assert "http_status" not in rows[1]
