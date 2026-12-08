"""Build, inspect and evaluate local retrieval without changing /ask."""

import argparse
import json
import sys
from pathlib import Path

from ..config import PROJECT_ROOT, Settings
from .corpus import load_corpus
from .embeddings import DEFAULT_MODEL_DIR
from .evaluation import DEFAULT_CASES, DEFAULT_REPORT, evaluate
from .index import DEFAULT_INDEX_DIR, build_index
from .search import RetrievalOptions, Retriever


def retrieval_options(args, settings: Settings) -> RetrievalOptions:
    return RetrievalOptions(**{
        field: value if value is not None else getattr(settings, f"retrieval_{field}")
        for field, value in vars(args).items() if field in RetrievalOptions.model_fields
    })


def print_ranks(result: dict) -> None:
    for title, rows in (
        ("Semantic (cosine)", result["semantic_ranking"]),
        ("Keyword (BM25)", result["keyword_ranking"]),
        ("Fused (RRF, explicit labels first)", result["fused_ranking"]),
    ):
        print(f"\n{title}")
        for row in rows:
            identifier = row.get("chunk_id", row["evidence_id"])
            score = row.get("score", row.get("rrf_score", 0))
            parent = f" -> {row['evidence_id']}" if identifier != row["evidence_id"] else ""
            exact = " [exact label]" if row.get("exact_label_match") else ""
            print(f"  {row['rank']:2}. {identifier}{parent}{exact} | {score:.5f} | PDF {row['pdf_page']} | {row['section']}")
    if result["unmatched_exact_labels"]:
        print("\nUnmatched explicit labels:", ", ".join(result["unmatched_exact_labels"]))


def main() -> int:
    parser = argparse.ArgumentParser(description="Offline MiniLM, FAISS and BM25 textbook retrieval.")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--pdf", type=Path)
    common.add_argument("--processed-dir", type=Path, default=Path("backend/data/processed"))
    common.add_argument("--index-dir", type=Path, default=DEFAULT_INDEX_DIR)
    common.add_argument("--model-dir", type=Path, default=DEFAULT_MODEL_DIR)
    ranking = argparse.ArgumentParser(add_help=False)
    ranking.add_argument("--semantic-candidates", type=int)
    ranking.add_argument("--keyword-candidates", type=int)
    ranking.add_argument("--top-k", type=int)
    ranking.add_argument("--rrf-constant", type=int)

    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build", parents=[common], help="Build or reuse the persistent FAISS index.")
    build.add_argument("--force", action="store_true")
    build.add_argument("--offline", action="store_true", help="Do not download missing model files.")
    inspect = commands.add_parser("inspect", parents=[common, ranking], help="Show the rankings for one question.")
    inspect.add_argument("question")
    inspect.add_argument("--json", action="store_true", help="Include the complete evidence in JSON.")
    evaluation = commands.add_parser("evaluate", parents=[common, ranking], help="Compare semantic-only and hybrid retrieval.")
    evaluation.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    evaluation.add_argument("--output", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args()
    try:
        settings = Settings()
        corpus = load_corpus(PROJECT_ROOT / args.processed_dir, PROJECT_ROOT / (args.pdf or settings.pdf_path))
        index_dir = PROJECT_ROOT / args.index_dir
        model_dir = PROJECT_ROOT / args.model_dir
        if args.command == "build":
            stored, built = build_index(index_dir, corpus, model_dir, force=args.force, offline=args.offline)
            print(f"{'Built' if built else 'Reused'} FAISS index: {stored.index.ntotal} vectors, {stored.index.d} dimensions.")
            print(index_dir)
        else:
            retriever = Retriever.open(corpus, index_dir, model_dir, retrieval_options(args, settings))
            if args.command == "inspect":
                result = retriever.search(args.question)
                if args.json:
                    print(json.dumps(result, indent=2, ensure_ascii=True))
                else:
                    print_ranks(result)
            else:
                output = PROJECT_ROOT / args.output
                report = evaluate(retriever, PROJECT_ROOT / args.cases, output)
                print(json.dumps(report["overall"], indent=2))
                print(f"Saved detailed rankings: {output}")
    except (OSError, ValueError, KeyError, ImportError, RuntimeError) as error:
        print(f"Retrieval failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
