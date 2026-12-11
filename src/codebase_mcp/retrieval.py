"""Ranked search over index chunks. BM25 with a code-aware tokenizer."""

from __future__ import annotations

import math
import re
from collections import Counter

from codebase_mcp.models import Chunk, SearchHit

TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]*|\d+")
CAMEL_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")

STOPWORDS = frozenset(
    """
    a an and are as at be by do does for from how i if in into is it its of on or
    that the this to was what when where which who why with does me my we our you
    """.split()
)

K1 = 1.5
B = 0.75
# A chunk whose symbol name holds the whole query is nearly always the right answer.
NAME_BOOST = 1.8


def tokenize(text: str) -> list[str]:
    """Split text into lowercase words. Also split snake_case and camelCase."""
    tokens: list[str] = []
    for raw in TOKEN_RE.findall(text):
        for part in raw.split("_"):
            if not part:
                continue
            for piece in CAMEL_RE.findall(part) or [part]:
                token = piece.lower()
                if len(token) > 1 and token not in STOPWORDS:
                    tokens.append(token)
    return tokens


class BM25Index:
    """In-memory BM25 index built from the chunks of one repo."""

    def __init__(self, chunks: list[Chunk]) -> None:
        self.chunks = chunks
        self.token_counts: list[Counter[str]] = []
        self.lengths: list[int] = []
        postings: dict[str, list[int]] = {}
        for position, chunk in enumerate(chunks):
            counts = Counter(tokenize(chunk.text))
            self.token_counts.append(counts)
            self.lengths.append(sum(counts.values()))
            for token in counts:
                postings.setdefault(token, []).append(position)
        self.postings = postings
        total = sum(self.lengths)
        self.avgdl = total / len(chunks) if chunks else 0.0
        self.size = len(chunks)

    def idf(self, token: str) -> float:
        df = len(self.postings.get(token, ()))
        if df == 0:
            return 0.0
        return math.log(1 + (self.size - df + 0.5) / (df + 0.5))

    def score(self, position: int, query_tokens: list[str]) -> float:
        counts = self.token_counts[position]
        dl = self.lengths[position] or 1
        total = 0.0
        for token in query_tokens:
            tf = counts.get(token, 0)
            if not tf:
                continue
            norm = K1 * (1 - B + B * dl / self.avgdl) if self.avgdl else K1
            total += self.idf(token) * (tf * (K1 + 1)) / (tf + norm)
        return total

    def search(self, query: str, limit: int = 8) -> list[SearchHit]:
        query_tokens = tokenize(query)
        if not query_tokens or not self.chunks:
            return []
        wanted = set(query_tokens)
        scored: list[tuple[float, int]] = []
        for position in range(self.size):
            base = self.score(position, query_tokens)
            if base <= 0:
                continue
            symbol = self.chunks[position].symbol
            if symbol:
                symbol_tokens = set(tokenize(symbol))
                if wanted and wanted <= symbol_tokens:
                    base *= NAME_BOOST
                elif wanted & symbol_tokens:
                    base *= 1.2
            scored.append((base, position))
        scored.sort(key=lambda item: (-item[0], self.chunks[item[1]].path))
        return [
            _to_hit(self.chunks[position], score) for score, position in scored[:limit]
        ]


def _to_hit(chunk: Chunk, score: float) -> SearchHit:
    return SearchHit(
        path=chunk.path,
        symbol=chunk.symbol,
        kind=chunk.kind,
        start_line=chunk.start_line,
        end_line=chunk.end_line,
        score=round(score, 3),
        snippet=_snippet(chunk.text),
    )


def _snippet(text: str, max_lines: int = 8) -> str:
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    picked = lines[:max_lines]
    clipped = [line[:160] for line in picked]
    if len(lines) > max_lines:
        clipped.append("...")
    return "\n".join(clipped)
