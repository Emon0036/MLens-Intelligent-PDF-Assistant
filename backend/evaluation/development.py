"""Record development-only retrieval and visual evidence coverage before or after a change."""

import argparse
import json
from pathlib import Path
from statistics import mean

from backend.app.config import PROJECT_ROOT, Settings
from backend.app.ingestion.artifacts import write_json
from backend.app.retrieval.corpus import load_corpus
from backend.app.retrieval.embeddings import DEFAULT_MODEL_DIR
from backend.app.retrieval.evaluation import score
from backend.app.retrieval.index import DEFAULT_INDEX_DIR
from backend.app.retrieval.search import RetrievalOptions, Retriever

EVALUATION_DIR = Path(__file__).resolve().parent


def open_retriever(settings: Settings, *, options: RetrievalOptions | None = None) -> Retriever:
    processed = PROJECT_ROOT / settings.processed_dir
    corpus = load_corpus(processed, PROJECT_ROOT / settings.pdf_path)
    return Retriever.open(
        corpus, processed / DEFAULT_INDEX_DIR.name, PROJECT_ROOT / DEFAULT_MODEL_DIR,
        options or RetrievalOptions(**{
            name: getattr(settings, f"retrieval_{name}") for name in RetrievalOptions.model_fields
        }),
    )


def evidence_ranking(result: dict) -> list[dict]:
    return [{key: hit[key] for key in ("rank", "evidence_id", "pdf_page", "section", "type", "label",
                                       "semantic_parent_rank", "keyword_parent_rank")}
            for hit in result["fused_ranking"]]


def run_development(retriever: Retriever) -> dict:
    cases = [case for name in ("retrieval_dev.json", "phase11_retrieval_dev.json")
             for case in json.loads((EVALUATION_DIR / name).read_bytes())]
    rows = []
    for case in cases:
        result = retriever.search(case["question"])
        expected = case["expected_evidence_ids"]
        if any(retriever.corpus.canonical_id(identifier) != identifier for identifier in expected):
            raise ValueError(f"Noncanonical evidence for {case['id']}.")
        ranking = evidence_ranking(result)
        evidence = [record for record in result["evidence"] if record["id"] in expected]
        fragments = case.get("expected_fragments", [])
        missing = [fragment for fragment in fragments if not any(
            fragment.casefold() in record["content"].casefold() for record in evidence
        )]
        rows.append({
            **case, "ranking": ranking, "retrieval": score(ranking, expected),
            **({"visual_coverage": {"complete": not missing, "missing_fragments": missing,
                                    "retrieved_scopes": [record.get("evidence_scope") for record in evidence]}}
               if fragments else {}),
        })
    visual = [row["visual_coverage"] for row in rows if "visual_coverage" in row]
    return {
        "suite": "development", "mode": "live_local_retrieval_no_answer_generation",
        "document_sha256": retriever.corpus.document_sha256,
        "chunks_sha256": retriever.corpus.chunks_sha256,
        "index_sha256": retriever.stored.manifest["index_sha256"],
        "settings": retriever.options.model_dump(),
        "summary": {
            "questions": len(rows),
            "all_evidence_count": sum(row["retrieval"]["all_expected_in_top_k"] for row in rows),
            "mean_recall": mean(row["retrieval"]["recall"] for row in rows),
            "mean_reciprocal_rank": mean(row["retrieval"]["reciprocal_rank"] for row in rows),
            "visual_fragments_complete": sum(item["complete"] for item in visual),
            "visual_cases": len(visual),
        },
        "results": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = run_development(open_retriever(Settings()))
    write_json(args.output, report)
    print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    main()
