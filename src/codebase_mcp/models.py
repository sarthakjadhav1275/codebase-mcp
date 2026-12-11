"""Data types shared by the parser, store and tools."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Symbol:
    """One function, method or class found in a file."""

    name: str
    kind: str
    path: str
    start_line: int
    end_line: int
    parent: str | None = None
    signature: str = ""
    docstring: str | None = None
    decorators: tuple[str, ...] = ()

    @property
    def ref(self) -> str:
        """Stable reference used by the eval set, for example `a.py::Foo.bar`."""
        return f"{self.path}::{self.qualname}"

    @property
    def qualname(self) -> str:
        return f"{self.parent}.{self.name}" if self.parent else self.name


@dataclass(frozen=True)
class CallRef:
    """One call site."""

    callee: str
    from_symbol: str
    path: str
    line: int

    @property
    def short_callee(self) -> str:
        return self.callee.rsplit(".", 1)[-1]


@dataclass(frozen=True)
class Chunk:
    """Text unit used by the search index."""

    path: str
    symbol: str | None
    kind: str
    start_line: int
    end_line: int
    text: str


@dataclass(frozen=True)
class ParsedFile:
    """Result of parsing one file."""

    path: str
    lang: str
    lines: int
    symbols: tuple[Symbol, ...] = ()
    calls: tuple[CallRef, ...] = ()
    imports: tuple[str, ...] = ()
    module_docstring: str | None = None
    chunks: tuple[Chunk, ...] = field(default=())


@dataclass(frozen=True)
class IndexResult:
    """Summary returned by `index_repo`."""

    repo_id: str
    root: str
    files: int
    skipped: int
    symbols: int
    chunks: int
    calls: int
    seconds: float


@dataclass(frozen=True)
class SearchHit:
    """One ranked search result."""

    path: str
    symbol: str | None
    kind: str
    start_line: int
    end_line: int
    score: float
    snippet: str
