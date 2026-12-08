"""Validate Phase 5 artifacts without reopening extraction or calling Gemini."""

import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from ..ingestion.embedding_tokens import EMBEDDING_LIMIT, MODEL, REVISION, TOKENIZER_SHA256
from ..ingestion.extract import TEXTBOOK_SHA256
from .embeddings import sha256_file


@dataclass(frozen=True)
class Corpus:
    chunks: dict[str, dict]
    searchable_ids: tuple[str, ...]
    document_sha256: str
    chunks_sha256: str

    def canonical_id(self, chunk_id: str) -> str:
        return self.chunks[chunk_id]["parent_id"] or chunk_id


def load_corpus(processed_dir: Path, pdf: Path) -> Corpus:
    report = json.loads((processed_dir / "chunking_report.json").read_bytes())
    contents = (processed_dir / "chunks.json").read_bytes()
    checksum = sha256(contents).hexdigest()
    document_sha = sha256_file(pdf)
    if not document_sha == TEXTBOOK_SHA256 == report["source_sha256"]:
        raise ValueError("The chunking report and the supplied textbook do not match.")
    if report["schema_version"] != 1 or report["validation"]["status"] != "passed":
        raise ValueError("The chunking report is incompatible or unverified.")
    if checksum != report["output_sha256"]["chunks"]:
        raise ValueError("Stale or corrupted chunks.json; regenerate Phase 5 artifacts.")
    tokenizer = report["tokenizer"]
    if (
        tokenizer["model"] != MODEL or tokenizer["revision"] != REVISION
        or tokenizer["sha256"] != TOKENIZER_SHA256
        or tokenizer["embedding_limit_including_special_tokens"] != EMBEDDING_LIMIT
    ):
        raise ValueError("Chunk tokenizer is incompatible with the pinned MiniLM model.")
    records = json.loads(contents)
    chunks = {record["id"]: record for record in records}
    ids = tuple(record["id"] for record in records if record["indexable"] is True)
    if len(records) != len(chunks) or len(ids) != report["counts"]["indexable_chunks"] or not ids:
        raise ValueError("Invalid searchable chunk inventory.")
    for record in records:
        if record["type"] not in {"text", "table", "figure", "formula"} or not (
            type(record["pdf_page"]) is int and 1 <= record["pdf_page"] <= 48
            and record["section"] and record["source_refs"]
        ):
            raise ValueError(f"Invalid evidence metadata for {record['id']}.")
        if record["indexable"] and not (
            record["searchable_text"].strip() and 0 < record["searchable_tokens"] <= EMBEDDING_LIMIT
        ):
            raise ValueError(f"Searchable chunk is empty or would be truncated: {record['id']}.")
        if parent_id := record["parent_id"]:
            parent = chunks.get(parent_id)
            if not parent or parent["parent_id"] or parent["indexable"] or any(
                parent[key] != record[key] for key in ("type", "label", "section", "pdf_page", "source_refs")
            ):
                raise ValueError(f"Invalid discovery parent for {record['id']}.")
    return Corpus(chunks, ids, document_sha, checksum)
