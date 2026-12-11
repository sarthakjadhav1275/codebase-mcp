"""The five MCP tools. Plain functions, so tests can call them directly."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from codebase_mcp import store
from codebase_mcp.config import db_path
from codebase_mcp.indexer import index_repo as run_index
from codebase_mcp.models import SearchHit
from codebase_mcp.retrieval import BM25Index

_MAX_SOURCE_LINES = 60
_MAX_REFERENCES = 50

# repo_id -> (database mtime, index). Cleared on every re-index.
_index_cache: dict[str, tuple[float, BM25Index]] = {}


def index_repo(path: str, repo_id: str | None = None) -> dict:
    """Index a repository folder so the other tools can answer questions about it.

    Run this once per repo, and again after large changes. The walk skips
    virtual envs, node_modules, .git and files over 512 KB. Python files get
    symbols, call sites and one chunk per function or class. Other text files
    are indexed whole, so search still works across docs and config.

    Args:
        path: Folder to index. It must be inside the allowed roots; the default
            allowed root is the current working directory.
        repo_id: Optional short id. Default is the folder name plus a path hash.
    """
    try:
        result = run_index(path, repo_id)
    except ValueError as exc:
        return {"error": str(exc), "hint": "Index a folder inside the allowed roots."}
    _index_cache.clear()
    return {
        "repo_id": result.repo_id,
        "root": result.root,
        "files": result.files,
        "skipped": result.skipped,
        "symbols": result.symbols,
        "chunks": result.chunks,
        "calls": result.calls,
        "seconds": result.seconds,
        "next": f'Call search_code with repo_id="{result.repo_id}".',
    }


def repo_map(repo_id: str, max_files: int = 40) -> dict:
    """Show the file tree with top level classes and functions.

    Use this first to understand the architecture of a repo: which files exist,
    what each file defines, and on which line. Cheap to call.

    Args:
        repo_id: Id returned by index_repo.
        max_files: How many files to include, in path order.
    """
    max_files = max(1, min(max_files, 200))
    with store.connect() as conn:
        repo = store.get_repo(conn, repo_id)
        if repo is None:
            return _missing(repo_id, conn)
        files = store.file_rows(conn, repo_id)
        symbols = store.list_symbols(conn, repo_id)

    by_path: dict[str, list] = {}
    for symbol in symbols:
        by_path.setdefault(symbol.path, []).append(symbol)

    entries: list[dict] = []
    markdown: list[str] = [
        f"repo: {repo['repo_id']} ({repo['root']})",
        f"files: {repo['files']} | symbols: {repo['symbols']} | chunks: {repo['chunks']}",
        "",
    ]
    for row in files[:max_files]:
        top_level = [s for s in by_path.get(row["path"], []) if s.parent is None]
        entries.append(
            {
                "path": row["path"],
                "lines": row["lines"],
                "symbols": [
                    {"kind": s.kind, "name": s.name, "line": s.start_line}
                    for s in top_level
                ],
            }
        )
        if not top_level:
            markdown.append(f"- {row['path']} ({row['lines']} lines)")
            continue
        markdown.append(f"- {row['path']} ({row['lines']} lines)")
        for symbol in top_level:
            methods = [s for s in by_path.get(row["path"], []) if s.parent == symbol.qualname]
            label = "method" if len(methods) == 1 else "methods"
            suffix = f" ({len(methods)} {label})" if methods else ""
            markdown.append(
                f"  - {symbol.kind} {symbol.name} line {symbol.start_line}{suffix}"
            )
    if len(files) > max_files:
        markdown.append(f"- ... {len(files) - max_files} more files")

    return {
        "repo_id": repo["repo_id"],
        "root": repo["root"],
        "file_count": repo["files"],
        "symbol_count": repo["symbols"],
        "files": entries,
        "markdown": "\n".join(markdown),
        "truncated": len(files) > max_files,
    }


def search_code(repo_id: str, query: str, k: int = 8) -> dict:
    """Search the indexed code with keywords and get file plus line references.

    Ranking is BM25 over code chunks, with a boost when the query matches a
    function or class name. Good queries name the behaviour you want, for
    example "archive a note" or "parse tags from a string". The snippets are
    short; use find_definition to read a whole function.

    Args:
        repo_id: Id returned by index_repo.
        query: Words to search for. Use the words a developer would write.
        k: How many results to return (1 to 25).
    """
    k = max(1, min(k, 25))
    query = (query or "").strip()
    if not query:
        return {"error": "query is empty", "hint": "Pass a few words to search for."}
    with store.connect() as conn:
        repo = store.get_repo(conn, repo_id)
        if repo is None:
            return _missing(repo_id, conn)
        index = _load_index(conn, repo_id)
    hits = index.search(query, limit=k)
    return {
        "repo_id": repo_id,
        "query": query,
        "count": len(hits),
        "results": [_hit_dict(hit) for hit in hits],
    }


def find_definition(repo_id: str, name: str) -> dict:
    """Find where a function, method or class is defined, with its source.

    Accepts a plain name ("save"), a qualified name
    ("InMemoryRepository.save") or part of a name ("repos"). The first match is
    the best match. Source is included when the body is short.

    Args:
        repo_id: Id returned by index_repo.
        name: Symbol name to look for.
    """
    name = (name or "").strip()
    if not name:
        return {"error": "name is empty", "hint": "Pass a function or class name."}
    with store.connect() as conn:
        repo = store.get_repo(conn, repo_id)
        if repo is None:
            return _missing(repo_id, conn)
        rows = store.match_symbols(conn, repo_id, name)
    root = repo["root"]
    matches = []
    for row in rows:
        body_lines = row["end_line"] - row["start_line"] + 1
        source = None
        if body_lines <= _MAX_SOURCE_LINES:
            lines = _read_lines(root, row["path"])
            source = "\n".join(lines[row["start_line"] - 1 : row["end_line"]])
        matches.append(
            {
                "ref": f"{row['path']}::{row['qualname']}",
                "path": row["path"],
                "name": row["name"],
                "qualname": row["qualname"],
                "kind": row["kind"],
                "lines": f"{row['start_line']}-{row['end_line']}",
                "signature": row["signature"],
                "docstring": row["docstring"],
                "source": source,
            }
        )
    return {"repo_id": repo_id, "query": name, "count": len(matches), "matches": matches}


def find_references(repo_id: str, name: str) -> dict:
    """Find every call site of a function or method.

    Use this to trace how a symbol is used before changing it. Each reference
    gives the calling symbol and the source line. The tool matches both
    "save" and "self.repository.save".

    Args:
        repo_id: Id returned by index_repo.
        name: Function or method name to trace.
    """
    name = (name or "").strip()
    if not name:
        return {"error": "name is empty", "hint": "Pass a function name to trace."}
    with store.connect() as conn:
        repo = store.get_repo(conn, repo_id)
        if repo is None:
            return _missing(repo_id, conn)
        definitions = [row["qualname"] for row in store.match_symbols(conn, repo_id, name)]
        rows = store.match_calls(conn, repo_id, name, limit=_MAX_REFERENCES + 1)

    root = repo["root"]
    line_cache: dict[str, list[str]] = {}
    references = []
    for row in rows[:_MAX_REFERENCES]:
        lines = line_cache.get(row["path"])
        if lines is None:
            lines = _read_lines(root, row["path"])
            line_cache[row["path"]] = lines
        code = lines[row["line"] - 1].strip() if 0 < row["line"] <= len(lines) else ""
        references.append(
            {
                "path": row["path"],
                "line": row["line"],
                "from_symbol": row["from_symbol"],
                "callee": row["callee"],
                "code": code[:200],
            }
        )
    return {
        "repo_id": repo_id,
        "name": name,
        "definitions": definitions,
        "count": len(references),
        "references": references,
        "truncated": len(rows) > _MAX_REFERENCES,
    }


def _load_index(conn: sqlite3.Connection, repo_id: str) -> BM25Index:
    """Build the search index once per repo per database version."""
    try:
        stamp = db_path().stat().st_mtime
    except OSError:
        stamp = 0.0
    cached = _index_cache.get(repo_id)
    if cached is not None and cached[0] == stamp:
        return cached[1]
    index = BM25Index(store.load_chunks(conn, repo_id))
    _index_cache[repo_id] = (stamp, index)
    return index


def _missing(repo_id: str, conn: sqlite3.Connection) -> dict:
    return {
        "error": f"Unknown repo_id: {repo_id}",
        "available_repos": [row["repo_id"] for row in store.list_repos(conn)],
        "hint": "Call index_repo with the folder path first.",
    }


def _hit_dict(hit: SearchHit) -> dict:
    return {
        "ref": f"{hit.path}::{hit.symbol}" if hit.symbol else hit.path,
        "path": hit.path,
        "symbol": hit.symbol,
        "kind": hit.kind,
        "lines": f"{hit.start_line}-{hit.end_line}",
        "score": hit.score,
        "snippet": hit.snippet,
    }


def _read_lines(root: str, rel_path: str) -> list[str]:
    try:
        return (Path(root) / rel_path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
