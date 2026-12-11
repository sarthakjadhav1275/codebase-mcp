"""Paths, limits and the small allow-list that keeps indexing inside the project."""

from __future__ import annotations

import os
from pathlib import Path

MAX_FILE_BYTES = 512 * 1024
MAX_FILES = 20_000


def data_home() -> Path:
    """Folder for the local index database. Override with CODEBASE_MCP_HOME."""
    configured = os.environ.get("CODEBASE_MCP_HOME")
    if configured:
        return Path(configured).expanduser().resolve()
    return (Path.cwd() / ".codebase-mcp").resolve()


def db_path() -> Path:
    return data_home() / "index.db"


def allowed_roots() -> list[Path]:
    """Index only these folders. Default: the current working directory."""
    raw = os.environ.get("CODEBASE_MCP_ROOTS", "")
    parts = [p for p in raw.split(os.pathsep) if p.strip()]
    if not parts:
        return [Path.cwd().resolve()]
    return [Path(p).expanduser().resolve() for p in parts]


def resolve_repo_root(path: str) -> Path:
    """Resolve a path and reject it when it is outside the allow-list."""
    root = Path(path).expanduser().resolve()
    if not root.exists():
        raise ValueError(f"Path does not exist: {root}")
    if not root.is_dir():
        raise ValueError(f"Path is not a folder: {root}")
    roots = allowed_roots()
    if not any(root == allowed or allowed in root.parents for allowed in roots):
        allowed_text = ", ".join(str(r) for r in roots)
        raise ValueError(
            f"Path is outside the allowed roots. Allowed: {allowed_text}. "
            "Set CODEBASE_MCP_ROOTS to add a folder."
        )
    return root
