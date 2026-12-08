"""Persistent IndexFlatIP with verified corpus identity and position mapping."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import cache
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING
import warnings

import numpy as np

from ..ingestion.artifacts import write_file, write_json
from .corpus import Corpus
from .embeddings import DIMENSIONS, MODEL_METADATA, checked_vectors, get_encoder, prepare_model

DEFAULT_INDEX_DIR = Path("backend/data/processed/retrieval_index")
INDEX_VERSION = 1
MANIFEST_NAME = "index_manifest.json"

if TYPE_CHECKING:
    import faiss


class IndexStateError(ValueError):
    """A local index is missing, stale, incompatible or damaged."""


@cache
def native_faiss():
    try:
        # The working Windows wheel (1.11) uses NumPy's deprecated alias
        # during CPU dispatch. Limit the exception to that import warning.
        with warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore", message=r"numpy\.core\._multiarray_umath is deprecated",
                category=DeprecationWarning, module=r"faiss\.loader",
            )
            import faiss
    except ImportError as error:
        raise IndexStateError(f"Native FAISS is unavailable in this Python runtime: {error}") from error
    return faiss


@dataclass(frozen=True)
class StoredIndex:
    index: faiss.IndexFlatIP
    position_to_chunk_id: tuple[str, ...]
    manifest: dict


def expected_metadata(corpus: Corpus) -> dict:
    return {
        "index_version": INDEX_VERSION,
        "index_type": "IndexFlatIP",
        "metric": "inner_product",
        "embedding_model": MODEL_METADATA,
        "document_sha256": corpus.document_sha256,
        "chunks_sha256": corpus.chunks_sha256,
        "position_to_chunk_id": list(corpus.searchable_ids),
    }


def load_index(directory: Path, corpus: Corpus) -> StoredIndex:
    try:
        manifest = json.loads((directory / MANIFEST_NAME).read_bytes())
    except FileNotFoundError as error:
        raise IndexStateError("FAISS index is missing; run the retrieval build command.") from error
    except (ValueError, OSError) as error:
        raise IndexStateError("FAISS index manifest cannot be read; rebuild the index.") from error
    if not isinstance(manifest, dict) or any(
        manifest.get(key) != value for key, value in expected_metadata(corpus).items()
    ):
        raise IndexStateError("FAISS index is stale or incompatible with the current corpus/model; rebuild it.")
    digest = manifest.get("index_sha256")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise IndexStateError("FAISS index manifest has no valid binary checksum.")
    try:
        data = (directory / f"vectors-{digest}.faiss").read_bytes()
    except OSError as error:
        raise IndexStateError("FAISS vector file is missing or unreadable; rebuild it.") from error
    if sha256(data).hexdigest() != digest:
        raise IndexStateError("FAISS vector file is corrupt (checksum mismatch); rebuild it.")
    faiss = native_faiss()
    try:
        index = faiss.deserialize_index(np.frombuffer(data, dtype=np.uint8))
        if (
            not isinstance(index, faiss.IndexFlatIP) or index.metric_type != faiss.METRIC_INNER_PRODUCT
            or index.d != DIMENSIONS or index.ntotal != len(corpus.searchable_ids)
        ):
            raise ValueError("Index type, dimension or row count does not match.")
        checked_vectors(index.reconstruct_n(0, index.ntotal), index.ntotal)
    except (RuntimeError, ValueError) as error:
        raise IndexStateError("FAISS vectors are incompatible or damaged; rebuild the index.") from error
    return StoredIndex(index, corpus.searchable_ids, manifest)


def save_index(directory: Path, corpus: Corpus, vectors: np.ndarray) -> StoredIndex:
    faiss = native_faiss()
    matrix = checked_vectors(vectors, len(corpus.searchable_ids))
    index = faiss.IndexFlatIP(DIMENSIONS)
    index.add(matrix)
    data = faiss.serialize_index(index).tobytes()
    digest = sha256(data).hexdigest()
    manifest = {
        **expected_metadata(corpus),
        "index_sha256": digest,
        "runtime": {package: version(package) for package in ("faiss-cpu", "sentence-transformers", "torch")},
    }
    # Publish the manifest last. Readers of an earlier manifest can still
    # use its content-addressed vector file until the new generation is ready.
    write_file(directory / f"vectors-{digest}.faiss", data)
    write_json(directory / MANIFEST_NAME, manifest)
    return load_index(directory, corpus)


def build_index(
    directory: Path, corpus: Corpus, model_dir: Path, *, force: bool = False, offline: bool = False,
) -> tuple[StoredIndex, bool]:
    native_faiss()
    if not force:
        try:
            stored = load_index(directory, corpus)
        except IndexStateError:
            pass  # Rebuilding is only permitted through this explicit build command.
        else:
            if not offline:
                prepare_model(model_dir)
            return stored, False
    if not offline:
        prepare_model(model_dir)
    encoder = get_encoder(model_dir)
    records = [corpus.chunks[chunk_id] for chunk_id in corpus.searchable_ids]
    vectors = encoder.encode(
        [record["searchable_text"] for record in records],
        [record["searchable_tokens"] for record in records],
    )
    return save_index(directory, corpus, vectors), True
