"""Walk a repository, parse each file and write the index."""

from __future__ import annotations

import hashlib
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from codebase_mcp import store
from codebase_mcp.config import MAX_FILE_BYTES, MAX_FILES, resolve_repo_root
from codebase_mcp.models import IndexResult
from codebase_mcp.parser import parse_source

IGNORED_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "env",
        "node_modules",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".tox",
        ".idea",
        ".vscode",
        ".next",
        ".nuxt",
        "dist",
        "build",
        "target",
        "vendor",
        ".codebase-mcp",
    }
)

INDEXED_SUFFIXES = frozenset(
    {
        ".py",
        ".pyi",
        ".md",
        ".txt",
        ".rst",
        ".toml",
        ".cfg",
        ".ini",
        ".yaml",
        ".yml",
        ".json",
        ".sql",
        ".sh",
        ".js",
        ".ts",
        ".tsx",
        ".jsx",
        ".go",
        ".rs",
        ".java",
        ".html",
        ".css",
    }
)

IGNORED_FILES = frozenset({".DS_Store", "package-lock.json", "poetry.lock", "uv.lock"})


def repo_id_for(root: Path, explicit: str | None = None) -> str:
    """Stable id for a folder: readable name plus a short path hash."""
    if explicit:
        return re.sub(r"[^a-z0-9_.-]+", "-", explicit.strip().lower()).strip("-")
    slug = re.sub(r"[^a-z0-9_]+", "-", root.name.lower()).strip("-") or "repo"
    digest = hashlib.sha1(str(root).encode("utf-8")).hexdigest()[:6]
    return f"{slug}-{digest}"


def index_repo(
    path: str,
    repo_id: str | None = None,
    *,
    db: Path | None = None,
    max_file_bytes: int = MAX_FILE_BYTES,
) -> IndexResult:
    """Index one folder. Re-indexing the same folder replaces the old index."""
    started = time.perf_counter()
    root = resolve_repo_root(path)
    resolved_id = repo_id_for(root, repo_id)

    files = 0
    skipped = 0
    symbols = 0
    chunks = 0
    calls = 0

    with store.connect(db) as conn:
        store.clear_repo(conn, resolved_id)
        for rel_path, file_path in _iter_files(root, max_file_bytes):
            if files >= MAX_FILES:
                skipped += 1
                continue
            try:
                source = file_path.read_bytes()
            except OSError:
                skipped += 1
                continue
            try:
                parsed = parse_source(rel_path, source)
            except Exception:  # one bad file must not stop the index
                skipped += 1
                continue
            store.insert_parsed(conn, resolved_id, parsed)
            files += 1
            symbols += len(parsed.symbols)
            chunks += len(parsed.chunks)
            calls += len(parsed.calls)

        result = IndexResult(
            repo_id=resolved_id,
            root=str(root),
            files=files,
            skipped=skipped,
            symbols=symbols,
            chunks=chunks,
            calls=calls,
            seconds=round(time.perf_counter() - started, 2),
        )
        store.save_index(conn, result, datetime.now(timezone.utc).isoformat(timespec="seconds"))
    return result


def _iter_files(root: Path, max_file_bytes: int) -> list[tuple[str, Path]]:
    """Return (relative posix path, absolute path) for indexable files."""
    found: list[tuple[str, Path]] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS and not d.startswith(".git"))
        for name in sorted(filenames):
            if name in IGNORED_FILES:
                continue
            suffix = Path(name).suffix.lower()
            if suffix not in INDEXED_SUFFIXES:
                continue
            file_path = Path(dirpath) / name
            if file_path.is_symlink():
                continue
            try:
                if file_path.stat().st_size > max_file_bytes:
                    continue
            except OSError:
                continue
            rel = file_path.relative_to(root).as_posix()
            found.append((rel, file_path))
    return found
