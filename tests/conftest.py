"""Shared fixtures. Every test runs against a temporary index database."""

from __future__ import annotations

from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_REPO = PROJECT_ROOT / "examples" / "sample_repo"


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Keep the real index out of the project folder and out of other tests."""
    monkeypatch.setenv("CODEBASE_MCP_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CODEBASE_MCP_ROOTS", str(PROJECT_ROOT))
    from codebase_mcp import tools

    tools._index_cache.clear()
    yield
    tools._index_cache.clear()


@pytest.fixture
def indexed():
    """The sample repo, indexed under the id "sample"."""
    from codebase_mcp.tools import index_repo

    result = index_repo(str(SAMPLE_REPO), "sample")
    assert "error" not in result, result
    return result
