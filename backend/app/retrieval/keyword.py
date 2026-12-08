"""BM25 with notation-aware tokenization for textbook search."""

import re
from collections import Counter, defaultdict
from math import log1p
from unicodedata import normalize

_DASHES = str.maketrans("‐‑‒–—−", "------")
_LABEL = re.compile(r"\b(table|figure)\s+((?:[a-z]|\d+)\.\d+\.\d+)(?!\w|\.\d)")
_TOKEN = re.compile(
    r"(?<![\w.])(?:[a-z]\.\d+(?:\.\d+)+|[+-]?\d+(?:\.\d+)+|[+-]?\d+(?!\w))"
    r"|[^\W_]+(?:-[^\W_]+)*"
)


def normalize_query(text: str) -> str:
    folded = normalize("NFKC", text).casefold().translate(_DASHES)
    return re.sub(r"\bk\s*-\s*nn\b", "k-nn", folded)


def exact_labels(text: str) -> list[tuple[str, str]]:
    return list(dict.fromkeys(_LABEL.findall(normalize_query(text))))


def terms(text: str) -> list[str]:
    normalized = normalize_query(text)
    tokens = _TOKEN.findall(normalized)
    tokens.extend(f"{kind}:{number}" for kind, number in _LABEL.findall(normalized))
    return tokens


class BM25:
    def __init__(self, documents: dict[str, str], k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.lengths: dict[str, int] = {}
        self.postings: dict[str, dict[str, int]] = defaultdict(dict)
        for identifier, content in documents.items():
            tokens = terms(content)
            self.lengths[identifier] = len(tokens)
            for token, frequency in Counter(tokens).items():
                self.postings[token][identifier] = frequency
        self.average_length = sum(self.lengths.values()) / len(documents) if documents else 0

    def rank(self, query: str, limit: int) -> list[tuple[str, float]]:
        scores: dict[str, float] = defaultdict(float)
        for token in dict.fromkeys(terms(query)):
            matches = self.postings.get(token)
            if not matches:
                continue
            found = len(matches)
            idf = log1p((len(self.lengths) - found + 0.5) / (found + 0.5))
            for identifier, frequency in matches.items():
                length_adjustment = self.k1 * (1 - self.b + self.b * self.lengths[identifier] / self.average_length)
                scores[identifier] += idf * frequency * (self.k1 + 1) / (frequency + length_adjustment)
        return sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:limit]
