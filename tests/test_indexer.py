"""Indexer tests: counts, ignored folders, re-index and the allow-list."""

from __future__ import annotations

import pytest

from codebase_mcp import store, tools
from tests.conftest import SAMPLE_REPO


def test_sample_repo_is_indexed(indexed):
    assert indexed["files"] == 6  # 5 python files plus README.md
    assert indexed["symbols"] == 17
    assert indexed["chunks"] > indexed["symbols"]
    assert indexed["calls"] > 0
    assert indexed["repo_id"] == "sample"


def test_reindex_replaces_instead_of_appending(indexed):
    before = indexed
    again = tools.index_repo(str(SAMPLE_REPO), "sample")
    assert again["symbols"] == before["symbols"]
    with store.connect() as conn:
        repos = store.list_repos(conn)
        assert len(repos) == 1
        assert repos[0]["chunks"] == before["chunks"]
        assert len(store.load_chunks(conn, "sample")) == before["chunks"]


def test_repo_id_is_stable_without_an_explicit_id():
    first = tools.index_repo(str(SAMPLE_REPO))["repo_id"]
    second = tools.index_repo(str(SAMPLE_REPO))["repo_id"]
    assert first == second
    assert first.startswith("sample_repo-")


def test_skipped_folders_are_not_indexed(tmp_path, monkeypatch):
    project = tmp_path / "project"
    (project / ".venv" / "lib").mkdir(parents=True)
    (project / "node_modules" / "pkg").mkdir(parents=True)
    (project / "app").mkdir()
    (project / "app" / "main.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    (project / ".venv" / "lib" / "vendored.py").write_text("def hidden(): pass\n", encoding="utf-8")
    (project / "node_modules" / "pkg" / "index.js").write_text("module.exports = {}\n", encoding="utf-8")
    monkeypatch.setenv("CODEBASE_MCP_ROOTS", str(tmp_path))

    result = tools.index_repo(str(project), "demo")
    assert result["files"] == 1
    with store.connect() as conn:
        paths = [row["path"] for row in store.file_rows(conn, "demo")]
    assert paths == ["app/main.py"]


def test_folder_outside_allowed_roots_is_rejected(tmp_path, monkeypatch):
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "a.py").write_text("x = 1\n", encoding="utf-8")
    monkeypatch.setenv("CODEBASE_MCP_ROOTS", str(tmp_path / "inside"))

    result = tools.index_repo(str(outside), "nope")
    assert "error" in result
    assert "allowed roots" in result["error"]


def test_unknown_repo_id_gives_a_helpful_error():
    result = tools.search_code("does-not-exist", "anything")
    assert "error" in result
    assert result["available_repos"] == []
    assert "index_repo" in result["hint"]
