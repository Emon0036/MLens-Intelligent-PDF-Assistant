from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from hashlib import sha256

import numpy as np
import pytest

from app.config import PROJECT_ROOT
from app.ingestion.artifacts import write_json
from app.retrieval import embeddings
from app.retrieval.corpus import Corpus
from app.retrieval.embeddings import DEFAULT_MODEL_DIR, DIMENSIONS, checked_vectors
from app.retrieval.index import (
    MANIFEST_NAME, IndexStateError, build_index, expected_metadata, load_index, native_faiss, save_index,
)
from app.retrieval.keyword import BM25, exact_labels, terms
from app.retrieval.search import RankedHit, RetrievalOptions, Retriever, parent_ranks


def record(identifier, text, kind="text", label="", page=1, parent=None, indexable=True):
    return {
        "id": identifier, "parent_id": parent, "type": kind, "label": label,
        "section": "Example section", "pdf_page": page, "source_refs": [{"pdf_page": page}],
        "indexable": indexable, "searchable_text": text, "searchable_tokens": 8, "content": text,
    }


@pytest.fixture
def corpus():
    rows = [
        record("table", "Complete confusion matrix", "table", "Table 5.3.1", 25, indexable=False),
        record("table-a", "Table 5.3.1 confusion matrix", "table", "Table 5.3.1", 25, "table"),
        record("table-b", "Table 5.3.1 true positive", "table", "Table 5.3.1", 25, "table"),
        record("figure", "Figure 5.3.1 ROC curves", "figure", "Figure 5.3.1", 27),
        record("formula", "Accuracy is correct predictions divided by total", "formula", page=26),
    ]
    return Corpus({row["id"]: row for row in rows},
                  tuple(row["id"] for row in rows if row["indexable"]), "source-checksum", "chunk-checksum")


def test_keyword_preserves_book_identifiers_and_negative_numbers():
    text = "Figure 7.1.1, k–NN, ℓ₂, Table A.1.1 and −1.5"
    assert {"figure:7.1.1", "7.1.1", "k-nn", "l2", "table:a.1.1", "a.1.1", "-1.5"} <= set(terms(text))
    assert exact_labels(text) == [("figure", "7.1.1"), ("table", "a.1.1")]
    assert exact_labels("Figure 7.1.1 and Table 7.1.1. Figure 7.1.1.") == [
        ("figure", "7.1.1"), ("table", "7.1.1"),
    ]


def test_bm25_ranks_notation_and_ignores_documents_with_no_match():
    ranking = BM25({"a": "Decision tree Table A.1.1", "b": "Decision tree", "c": "Unrelated"}).rank(
        "Table A.1.1", 10
    )
    assert [identifier for identifier, _ in ranking] == ["a"]
    assert all(score > 0 for _, score in ranking)


def test_rrf_deduplicates_and_keeps_both_types_for_an_exact_number_collision(corpus, monkeypatch):
    retrieval = Retriever(corpus, None, None, RetrievalOptions(top_k=4))
    semantic = [
        RankedHit("table-a", "table", 0.8), RankedHit("table-b", "table", 0.79),
        RankedHit("formula", "formula", 0.7),
    ]
    monkeypatch.setattr(retrieval, "semantic_hits", lambda _: semantic)
    result = retrieval.search("Compare Figure 5.3.1 and Table 5.3.1 on accuracy")
    assert parent_ranks(semantic) == {"table": 1, "formula": 2}
    assert [row["evidence_id"] for row in result["semantic_only"]] == ["table", "formula"]
    first, second, last = result["fused_ranking"]
    assert [row["evidence_id"] for row in (first, second, last)] == ["figure", "table", "formula"]
    assert first["exact_label_match"] and second["exact_label_match"] and not last["exact_label_match"]
    assert second["rrf_score"] == pytest.approx(1 / 61 + 1 / (60 + second["keyword_parent_rank"]))
    assert second["matched_chunk_ids"] == ["table-a", "table-b"]
    assert result["evidence"][1]["content"] == "Complete confusion matrix"
    assert second["source_refs"] == [{"pdf_page": 25}]


def test_corpus_identity_and_missing_index_rejected_before_inference(tmp_path, corpus):
    with pytest.raises(IndexStateError, match="missing"):
        load_index(tmp_path, corpus)
    write_json(tmp_path / MANIFEST_NAME, expected_metadata(corpus))
    with pytest.raises(IndexStateError, match="stale or incompatible"):
        load_index(tmp_path, replace(corpus, chunks_sha256="different-hash"))


def test_index_checksum_rejects_corruption_before_deserializing(tmp_path, corpus):
    digest = sha256(b"original").hexdigest()
    write_json(tmp_path / MANIFEST_NAME, {**expected_metadata(corpus), "index_sha256": digest})
    (tmp_path / f"vectors-{digest}.faiss").write_bytes(b"corrupt")
    with pytest.raises(IndexStateError, match="checksum mismatch"):
        load_index(tmp_path, corpus)


def test_embedding_vectors_require_finite_normalized_384_dimensions():
    vector = np.eye(1, DIMENSIONS, dtype=np.float32)
    assert checked_vectors(vector, 1).shape == (1, 384)
    for matrix in (vector * 2, vector[:, :-1], vector * np.nan):
        with pytest.raises(ValueError):
            checked_vectors(matrix, 1)


def test_runtime_input_lengths_prevent_truncation_and_detect_tokenizer_drift():
    class TestModel:
        def tokenizer(self, batch, **options):
            assert options["truncation"] is False
            return {"input_ids": [[0] * len(text) for text in batch]}

        def encode(self, *args, **kwargs):
            pytest.fail("Invalid inputs must be detected before embedding.")

    encoder = object.__new__(embeddings.MiniLMEncoder)
    encoder.model = TestModel()
    with pytest.raises(ValueError, match="truncated"):
        encoder.encode(["x" * 257])
    with pytest.raises(ValueError, match="disagrees"):
        encoder.encode(["xxx"], [4])


def test_encoder_is_initialized_once_when_requested_concurrently(monkeypatch, tmp_path):
    created = []
    sentinel = object()

    def construct(path):
        created.append(path)
        return sentinel

    monkeypatch.setattr(embeddings, "_encoder", None)
    monkeypatch.setattr(embeddings, "_encoder_dir", None)
    monkeypatch.setattr(embeddings, "_create_encoder", construct)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(embeddings.get_encoder, [tmp_path] * 12))
    assert created == [tmp_path.resolve()]
    assert all(result is sentinel for result in results)


def test_native_faiss_persistence_and_reuse_do_not_call_encoder(tmp_path, corpus, monkeypatch):
    try:
        native_faiss()
    except IndexStateError as error:
        pytest.skip(str(error))
    vectors = np.eye(len(corpus.searchable_ids), DIMENSIONS, dtype=np.float32)
    saved = save_index(tmp_path, corpus, vectors)
    reloaded = load_index(tmp_path, corpus)
    assert reloaded.position_to_chunk_id == corpus.searchable_ids
    scores, positions = reloaded.index.search(vectors[:1], 1)
    assert positions[0, 0] == 0 and scores[0, 0] == pytest.approx(1.0)
    assert reloaded.manifest == saved.manifest
    monkeypatch.setattr("app.retrieval.index.get_encoder", lambda _: pytest.fail("Re-embedding a current index"))
    _, rebuilt = build_index(tmp_path, corpus, tmp_path, offline=True)
    assert rebuilt is False


def test_real_minilm_cpu_if_weights_are_prepared():
    cache = PROJECT_ROOT / DEFAULT_MODEL_DIR
    if not cache.is_dir():
        pytest.skip("Run the retrieval build command once to prepare the real model files.")
    encoder = embeddings.get_encoder(cache)
    vectors = encoder.encode(["Precision", "Recall"])
    assert vectors.shape == (2, 384)
    assert not np.allclose(vectors[0], vectors[1])
