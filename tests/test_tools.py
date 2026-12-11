"""Search, definition and reference tests against the sample repo."""

from __future__ import annotations

from codebase_mcp import tools
from codebase_mcp.retrieval import tokenize


def test_tokenizer_splits_snake_case_and_camel_case():
    assert tokenize("InMemoryRepository.save") == ["memory", "repository", "save"]
    assert tokenize("parse_tags") == ["parse", "tags"]
    assert tokenize("slugify") == ["slugify"]
    assert "the" not in tokenize("the note")


def test_search_finds_the_helper_by_behaviour(indexed):
    result = tools.search_code("sample", "slugify a title into a lowercase id")
    assert result["count"] > 0
    assert result["results"][0]["ref"] == "notes/utils.py::slugify"


def test_search_finds_the_service_method(indexed):
    result = tools.search_code("sample", "archive a note", k=5)
    refs = [hit["ref"] for hit in result["results"]]
    assert "notes/service.py::NoteService.archive_note" in refs


def test_search_results_carry_file_and_line_references(indexed):
    hit = tools.search_code("sample", "delete a note", k=1)["results"][0]
    assert hit["path"].endswith(".py")
    assert "::" in hit["ref"]
    first, last = hit["lines"].split("-")
    assert int(first) >= 1
    assert int(last) >= int(first)
    assert hit["snippet"]


def test_search_rejects_an_empty_query(indexed):
    assert "error" in tools.search_code("sample", "   ")


def test_find_definition_prefers_the_exact_qualified_name(indexed):
    result = tools.find_definition("sample", "InMemoryRepository.save")
    assert result["count"] >= 1
    best = result["matches"][0]
    assert best["ref"] == "notes/repository.py::InMemoryRepository.save"
    assert best["signature"] == "def save(self, note: Note) -> Note"
    assert "self._items[note.id] = note" in best["source"]


def test_find_definition_works_with_a_plain_name(indexed):
    result = tools.find_definition("sample", "truncate")
    refs = [match["ref"] for match in result["matches"]]
    assert "notes/utils.py::truncate" in refs


def test_find_references_lists_call_sites(indexed):
    result = tools.find_references("sample", "slugify")
    assert result["definitions"] == ["slugify"]
    callers = {(ref["from_symbol"], ref["line"]) for ref in result["references"]}
    assert ("NoteService.create_note", 17) in callers
    assert all(ref["code"] for ref in result["references"])


def test_find_references_matches_a_dotted_call(indexed):
    result = tools.find_references("sample", "list_all")
    callees = {ref["callee"] for ref in result["references"]}
    assert "self.repository.list_all" in callees


def test_repo_map_lists_files_with_symbols(indexed):
    result = tools.repo_map("sample")
    paths = [entry["path"] for entry in result["files"]]
    assert "notes/service.py" in paths
    assert "class NoteService line 8" in result["markdown"]
    assert result["file_count"] == 6
