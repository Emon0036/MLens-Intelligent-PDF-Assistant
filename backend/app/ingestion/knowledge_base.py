"""Build a validated textbook knowledge base without embedding or answering."""

import argparse
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path
from statistics import median

from ..config import PROJECT_ROOT, Settings
from .artifacts import write_json
from .chunking import OVERLAP_RANGE, PROSE_MIN, PROSE_TARGET, build_chunks, validate_chunks
from .embedding_tokens import EMBEDDING_LIMIT, MODEL, REVISION, TOKENIZER_SHA256, EmbeddingTokens
from .formula_registry import build_registry
from .knowledge_sources import load_sources

DEFAULT_TOKENIZER = Path(".cache/mlens/minilm/tokenizer.json")


def distribution(lengths: list[int]) -> dict:
    return {
        "count": len(lengths),
        "min": min(lengths, default=0),
        "median": median(lengths) if lengths else 0,
        "max": max(lengths, default=0),
        "buckets": {
            "under_150": sum(value < 150 for value in lengths),
            "150_to_200": sum(150 <= value <= 200 for value in lengths),
            "201_to_256": sum(201 <= value <= 256 for value in lengths),
            "over_256": sum(value > 256 for value in lengths),
        },
    }


def build_knowledge_base(
    pdf: Path, extracted: Path, processed: Path, tokenizer_path: Path, *, download: bool = False,
) -> dict:
    sources = load_sources(extracted, pdf)
    tokenizer = EmbeddingTokens(tokenizer_path, download=download)
    formulas = build_registry(sources)
    chunks = build_chunks(sources, formulas, tokenizer)
    validation = validate_chunks(chunks, sources, formulas, tokenizer)
    indexed = [chunk for chunk in chunks if chunk["indexable"]]
    canonical = [chunk for chunk in chunks if not chunk["parent_id"]]
    prose = [chunk for chunk in chunks if chunk["record_kind"] == "general_text"]
    report = {
        "schema_version": 1,
        "source_sha256": sources.pdf_sha256,
        "input_sha256": sources.input_sha256,
        "tokenizer": {
            "model": MODEL, "revision": REVISION, "sha256": TOKENIZER_SHA256,
            "embedding_limit_including_special_tokens": EMBEDDING_LIMIT,
            "prose_target": [PROSE_MIN, PROSE_TARGET], "optional_overlap": list(OVERLAP_RANGE),
        },
        "counts": {
            "all_chunks": len(chunks),
            "indexable_chunks": len(indexed),
            "non_indexable_canonical_parents": len(chunks) - len(indexed),
            "discovery_children": len(chunks) - len(canonical),
            "all_by_type": dict(Counter(chunk["type"] for chunk in chunks)),
            "canonical_by_type": dict(Counter(chunk["type"] for chunk in canonical)),
            "indexable_by_type": dict(Counter(chunk["type"] for chunk in indexed)),
            "formulas_by_origin": dict(Counter(formula["origin"] for formula in formulas)),
            "figure_evidence_scopes": dict(Counter(
                chunk["evidence_scope"] for chunk in canonical if chunk["type"] == "figure"
            )),
            "excluded_layout_records": sum(record["content_type"] == "layout_text" for record in sources.text),
            "excluded_table_duplicates_and_captions": sum(
                bool(record.get("exclude_from_general_text")) for record in sources.text
            ),
            "prose_with_overlap": sum(chunk["overlap_tokens"] > 0 for chunk in prose),
        },
        "token_lengths": {
            "indexable_searchable": distribution([chunk["searchable_tokens"] for chunk in indexed]),
            "prose_searchable": distribution([chunk["searchable_tokens"] for chunk in prose]),
            "canonical_content_by_type": {
                kind: distribution([chunk["content_tokens"] for chunk in canonical if chunk["type"] == kind])
                for kind in ("text", "table", "figure", "formula")
            },
        },
        "validation": validation,
    }
    paths = {"formulas": extracted / "formulas.json", "chunks": processed / "chunks.json"}
    write_json(paths["formulas"], formulas)
    write_json(paths["chunks"], chunks)
    report["output_sha256"] = {key: sha256(path.read_bytes()).hexdigest() for key, path in paths.items()}
    write_json(processed / "chunking_report.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the offline textbook formula registry and chunks.")
    parser.add_argument("--pdf", type=Path)
    parser.add_argument("--extracted-dir", type=Path, default=Path("backend/data/extracted"))
    parser.add_argument("--processed-dir", type=Path, default=Path("backend/data/processed"))
    parser.add_argument("--tokenizer", type=Path, default=DEFAULT_TOKENIZER)
    parser.add_argument("--offline", action="store_true", help="Do not download a missing tokenizer.")
    args = parser.parse_args()
    try:
        result = build_knowledge_base(
            PROJECT_ROOT / (args.pdf or Settings().pdf_path), PROJECT_ROOT / args.extracted_dir,
            PROJECT_ROOT / args.processed_dir, PROJECT_ROOT / args.tokenizer, download=not args.offline,
        )
    except (ValueError, OSError, KeyError) as error:
        print(f"Knowledge-base build failed: {error}", file=sys.stderr)
        return 1
    counts = result["counts"]
    print(f"Built {counts['all_chunks']} chunks ({counts['indexable_chunks']} searchable without truncation).")
    print(f"Verified source records: {result['validation']['protected_records']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
