"""Fuse semantic and keyword rankings, then return complete evidence records."""

from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, Field

from .corpus import Corpus
from .embeddings import checked_vectors, get_encoder
from .index import StoredIndex, load_index
from .keyword import BM25, exact_labels


class RetrievalOptions(BaseModel):
    semantic_candidates: int = Field(default=15, ge=1)
    keyword_candidates: int = Field(default=15, ge=1)
    top_k: int = Field(default=7, ge=1)
    rrf_constant: int = Field(default=60, ge=1)


@dataclass(frozen=True)
class RankedHit:
    chunk_id: str
    evidence_id: str
    score: float


def parent_ranks(hits: list[RankedHit]) -> dict[str, int]:
    """A table's discovery siblings earn only one vote in each ranking."""
    order = dict.fromkeys(hit.evidence_id for hit in hits)
    return {identifier: rank for rank, identifier in enumerate(order, start=1)}


class Retriever:
    def __init__(self, corpus: Corpus, stored: StoredIndex, encoder, options: RetrievalOptions | None = None):
        self.corpus = corpus
        self.stored = stored
        self.encoder = encoder
        self.options = options or RetrievalOptions()
        self.keyword = BM25({
            identifier: corpus.chunks[identifier]["searchable_text"] for identifier in corpus.searchable_ids
        })
        self._labels = {}
        for record in corpus.chunks.values():
            if record["label"] and not record["parent_id"]:
                for label in exact_labels(record["label"]):
                    self._labels[label] = record["id"]

    @classmethod
    def open(cls, corpus: Corpus, index_dir: Path, model_dir: Path, options: RetrievalOptions) -> "Retriever":
        stored = load_index(index_dir, corpus)
        return cls(corpus, stored, get_encoder(model_dir), options)

    def semantic_hits(self, query: str) -> list[RankedHit]:
        vector = checked_vectors(self.encoder.encode([query]), 1)
        limit = min(self.options.semantic_candidates, self.stored.index.ntotal)
        scores, positions = self.stored.index.search(vector, limit)
        pairs = [
            (self.stored.position_to_chunk_id[int(position)], float(score))
            for position, score in zip(positions[0], scores[0], strict=True) if position >= 0
        ]
        return self.hits(sorted(pairs, key=lambda item: (-item[1], item[0])))

    def hits(self, scores: list[tuple[str, float]]) -> list[RankedHit]:
        return [
            RankedHit(chunk_id, self.corpus.canonical_id(chunk_id), score) for chunk_id, score in scores
        ]

    def locator(self, identifier: str) -> dict:
        record = self.corpus.chunks[identifier]
        return {
            "section": record["section"], "pdf_page": record["pdf_page"],
            "type": record["type"], "label": record["label"], "source_refs": record["source_refs"],
        }

    def trace(self, hits: list[RankedHit]) -> list[dict]:
        return [
            {
                "rank": rank, "chunk_id": hit.chunk_id, "evidence_id": hit.evidence_id,
                "score": hit.score, **self.locator(hit.chunk_id),
            }
            for rank, hit in enumerate(hits, start=1)
        ]

    def search(self, question: str) -> dict:
        query = question.strip()
        if not query:
            raise ValueError("Enter a nonblank search question.")
        semantic = self.semantic_hits(query)
        keyword = self.hits(self.keyword.rank(query, self.options.keyword_candidates))
        semantic_ranks, keyword_ranks = parent_ranks(semantic), parent_ranks(keyword)
        matched = exact_labels(query)
        exact_order = {
            self._labels[label]: order for order, label in enumerate(matched) if label in self._labels
        }
        identifiers = semantic_ranks.keys() | keyword_ranks.keys() | exact_order.keys()
        constant = self.options.rrf_constant
        rrf = {
            identifier: sum(
                1 / (constant + ranks[identifier])
                for ranks in (semantic_ranks, keyword_ranks) if identifier in ranks
            )
            for identifier in identifiers
        }
        # An explicit label anchors evidence, not a modality filter. Separate
        # that priority from RRF so the reported fused score stays meaningful.
        ordered = sorted(
            identifiers, key=lambda identifier: (
                exact_order.get(identifier, len(matched)), -rrf[identifier], identifier
            )
        )[:self.options.top_k]
        matched_ids = {
            identifier: list(dict.fromkeys(
                hit.chunk_id for hit in [*semantic, *keyword] if hit.evidence_id == identifier
            ))
            for identifier in ordered
        }
        return {
            "question": query,
            "settings": self.options.model_dump(),
            "semantic_ranking": self.trace(semantic),
            "keyword_ranking": self.trace(keyword),
            "semantic_only": [
                {"rank": rank, "evidence_id": identifier, **self.locator(identifier)}
                for identifier, rank in list(semantic_ranks.items())[:self.options.top_k]
            ],
            "fused_ranking": [
                {
                    "rank": rank, "evidence_id": identifier, "rrf_score": rrf[identifier],
                    "semantic_parent_rank": semantic_ranks.get(identifier),
                    "keyword_parent_rank": keyword_ranks.get(identifier),
                    "exact_label_match": identifier in exact_order,
                    "matched_chunk_ids": matched_ids[identifier],
                    **self.locator(identifier),
                }
                for rank, identifier in enumerate(ordered, start=1)
            ],
            "unmatched_exact_labels": [f"{kind.title()} {number.upper()}" for kind, number in matched if (kind, number) not in self._labels],
            "evidence": [self.corpus.chunks[identifier] for identifier in ordered],
        }
