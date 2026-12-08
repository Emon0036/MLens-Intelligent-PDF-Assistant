"""Measure semantic-only and hybrid rankings on one shared development set."""

import json
from pathlib import Path

from ..ingestion.artifacts import write_json
from .search import Retriever

DEFAULT_CASES = Path("backend/evaluation/retrieval_dev.json")
DEFAULT_REPORT = Path("backend/data/processed/retrieval_evaluation.json")


def score(ranking: list[dict], expected: list[str]) -> dict:
    wanted = set(expected)
    found = [
        (rank, item["evidence_id"]) for rank, item in enumerate(ranking, start=1)
        if item["evidence_id"] in wanted
    ]
    return {
        "any_expected_in_top_k": bool(found),
        "all_expected_in_top_k": len(found) == len(wanted),
        "recall": len(found) / len(wanted),
        "reciprocal_rank": 1 / found[0][0] if found else 0,
        "expected_retrieved": [identifier for _, identifier in found],
    }


def aggregate(rows: list[dict], method: str) -> dict:
    scores = [row[method] for row in rows]
    return {
        "questions": len(scores),
        "any_hit_count": sum(item["any_expected_in_top_k"] for item in scores),
        "all_hit_count": sum(item["all_expected_in_top_k"] for item in scores),
        "mean_recall": sum(item["recall"] for item in scores) / len(scores),
        "mean_reciprocal_rank": sum(item["reciprocal_rank"] for item in scores) / len(scores),
    }


def evaluate(retriever: Retriever, case_path: Path, output_path: Path) -> dict:
    cases = json.loads(case_path.read_bytes())
    if not cases or len({case["id"] for case in cases}) != len(cases):
        raise ValueError("Development cases must be nonempty and have unique IDs.")
    rows = []
    for case in cases:
        expected = case["expected_evidence_ids"]
        if not expected or any(
            identifier not in retriever.corpus.chunks or retriever.corpus.canonical_id(identifier) != identifier
            for identifier in expected
        ):
            raise ValueError(f"Development case {case['id']} has missing or noncanonical evidence IDs.")
        result = retriever.search(case["question"])
        rows.append({
            **case,
            "expected_sources": [
                {"evidence_id": identifier, **retriever.locator(identifier)} for identifier in expected
            ],
            "semantic_ranking": result["semantic_ranking"],
            "keyword_ranking": result["keyword_ranking"],
            "semantic_only_top": result["semantic_only"],
            "fused_ranking": result["fused_ranking"],
            "semantic_only": score(result["semantic_only"], expected),
            "hybrid": score(result["fused_ranking"], expected),
        })
    methods = ("semantic_only", "hybrid")
    report = {
        "evaluation": "Textbook retrieval development set (not the final scored evaluation)",
        "comparison": "Same queries and budget; hybrid uses RRF with explicit label priority.",
        "document_sha256": retriever.corpus.document_sha256,
        "chunks_sha256": retriever.corpus.chunks_sha256,
        "index_sha256": retriever.stored.manifest["index_sha256"],
        "embedding_model": retriever.stored.manifest["embedding_model"],
        "settings": retriever.options.model_dump(),
        "overall": {method: aggregate(rows, method) for method in methods},
        "by_category": {
            category: {
                method: aggregate([row for row in rows if row["category"] == category], method)
                for method in methods
            }
            for category in sorted({row["category"] for row in rows})
        },
        "results": rows,
    }
    write_json(output_path, report)
    return report
