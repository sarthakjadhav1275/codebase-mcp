"""SQLite storage for the repo index."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from codebase_mcp.models import Chunk, IndexResult, ParsedFile, Symbol

SCHEMA = """
CREATE TABLE IF NOT EXISTS repos (
    repo_id    TEXT PRIMARY KEY,
    root       TEXT NOT NULL,
    indexed_at TEXT NOT NULL,
    files      INTEGER NOT NULL,
    symbols    INTEGER NOT NULL,
    chunks     INTEGER NOT NULL,
    calls      INTEGER NOT NULL,
    seconds    REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS files (
    repo_id TEXT NOT NULL,
    path    TEXT NOT NULL,
    lang    TEXT NOT NULL,
    lines   INTEGER NOT NULL,
    PRIMARY KEY (repo_id, path)
);
CREATE TABLE IF NOT EXISTS symbols (
    repo_id    TEXT NOT NULL,
    path       TEXT NOT NULL,
    name       TEXT NOT NULL,
    qualname   TEXT NOT NULL,
    kind       TEXT NOT NULL,
    parent     TEXT,
    start_line INTEGER NOT NULL,
    end_line   INTEGER NOT NULL,
    signature  TEXT NOT NULL,
    docstring  TEXT,
    PRIMARY KEY (repo_id, path, qualname, start_line)
);
CREATE TABLE IF NOT EXISTS chunks (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    repo_id    TEXT NOT NULL,
    path       TEXT NOT NULL,
    symbol     TEXT,
    kind       TEXT NOT NULL,
    start_line INTEGER NOT NULL,
    end_line   INTEGER NOT NULL,
    text       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS calls (
    repo_id     TEXT NOT NULL,
    path        TEXT NOT NULL,
    callee      TEXT NOT NULL,
    from_symbol TEXT NOT NULL,
    line        INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_symbols_name ON symbols (repo_id, name);
CREATE INDEX IF NOT EXISTS idx_calls_callee ON calls (repo_id, callee);
CREATE INDEX IF NOT EXISTS idx_chunks_repo ON chunks (repo_id);
"""


@contextmanager
def connect(path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Open the index database. Creates it on first use."""
    from codebase_mcp.config import db_path

    target = Path(path) if path is not None else db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def clear_repo(conn: sqlite3.Connection, repo_id: str) -> None:
    for table in ("files", "symbols", "chunks", "calls", "repos"):
        conn.execute(f"DELETE FROM {table} WHERE repo_id = ?", (repo_id,))


def save_index(conn: sqlite3.Connection, result: IndexResult, indexed_at: str) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO repos "
        "(repo_id, root, indexed_at, files, symbols, chunks, calls, seconds) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            result.repo_id,
            result.root,
            indexed_at,
            result.files,
            result.symbols,
            result.chunks,
            result.calls,
            result.seconds,
        ),
    )


def get_repo(conn: sqlite3.Connection, repo_id: str) -> sqlite3.Row | None:
    cur = conn.execute("SELECT * FROM repos WHERE repo_id = ?", (repo_id,))
    return cur.fetchone()


def list_repos(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return list(conn.execute("SELECT * FROM repos ORDER BY indexed_at DESC"))


def insert_file(conn: sqlite3.Connection, repo_id: str, parsed: ParsedFile) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO files (repo_id, path, lang, lines) VALUES (?, ?, ?, ?)",
        (repo_id, parsed.path, parsed.lang, parsed.lines),
    )


def insert_parsed(conn: sqlite3.Connection, repo_id: str, parsed: ParsedFile) -> None:
    """Store one parsed file: its symbols, chunks, calls and imports."""
    insert_file(conn, repo_id, parsed)
    if parsed.symbols:
        conn.executemany(
            "INSERT OR REPLACE INTO symbols "
            "(repo_id, path, name, qualname, kind, parent, start_line, end_line, "
            " signature, docstring) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    repo_id,
                    s.path,
                    s.name,
                    s.qualname,
                    s.kind,
                    s.parent,
                    s.start_line,
                    s.end_line,
                    s.signature,
                    s.docstring,
                )
                for s in parsed.symbols
            ],
        )
    if parsed.chunks:
        conn.executemany(
            "INSERT INTO chunks (repo_id, path, symbol, kind, start_line, end_line, text) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (repo_id, c.path, c.symbol, c.kind, c.start_line, c.end_line, c.text)
                for c in parsed.chunks
            ],
        )
    if parsed.calls:
        conn.executemany(
            "INSERT INTO calls (repo_id, path, callee, from_symbol, line) "
            "VALUES (?, ?, ?, ?, ?)",
            [(repo_id, c.path, c.callee, c.from_symbol, c.line) for c in parsed.calls],
        )


def load_chunks(conn: sqlite3.Connection, repo_id: str) -> list[Chunk]:
    rows = conn.execute(
        "SELECT path, symbol, kind, start_line, end_line, text FROM chunks "
        "WHERE repo_id = ? ORDER BY id",
        (repo_id,),
    )
    return [
        Chunk(
            path=row["path"],
            symbol=row["symbol"],
            kind=row["kind"],
            start_line=row["start_line"],
            end_line=row["end_line"],
            text=row["text"],
        )
        for row in rows
    ]


def list_symbols(conn: sqlite3.Connection, repo_id: str) -> list[Symbol]:
    rows = conn.execute(
        "SELECT * FROM symbols WHERE repo_id = ? ORDER BY path, start_line", (repo_id,)
    )
    return [
        Symbol(
            name=row["name"],
            kind=row["kind"],
            path=row["path"],
            start_line=row["start_line"],
            end_line=row["end_line"],
            parent=row["parent"],
            signature=row["signature"],
            docstring=row["docstring"],
        )
        for row in rows
    ]


def match_symbols(
    conn: sqlite3.Connection, repo_id: str, name: str, limit: int = 10
) -> list[sqlite3.Row]:
    """Match on exact qualname, exact name, then a contains search."""
    sql = (
        "SELECT * FROM symbols WHERE repo_id = ? AND "
        "(qualname = ? OR name = ? OR qualname LIKE ? OR name LIKE ?) "
        "ORDER BY CASE WHEN qualname = ? THEN 0 WHEN name = ? THEN 1 ELSE 2 END, "
        "path, start_line LIMIT ?"
    )
    like = f"%{name}%"
    return list(
        conn.execute(sql, (repo_id, name, name, like, like, name, name, limit))
    )


def match_calls(
    conn: sqlite3.Connection, repo_id: str, name: str, limit: int = 50
) -> list[sqlite3.Row]:
    """Find call sites. `name` matches the full callee or its last segment."""
    return list(
        conn.execute(
            "SELECT path, callee, from_symbol, line FROM calls "
            "WHERE repo_id = ? AND (callee = ? OR callee LIKE ?) "
            "ORDER BY path, line LIMIT ?",
            (repo_id, name, f"%.{name}", limit),
        )
    )


def file_rows(conn: sqlite3.Connection, repo_id: str) -> list[sqlite3.Row]:
    return list(
        conn.execute(
            "SELECT path, lang, lines FROM files WHERE repo_id = ? ORDER BY path",
            (repo_id,),
        )
    )
