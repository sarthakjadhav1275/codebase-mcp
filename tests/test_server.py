"""Server tests: the tools are registered and callable over the MCP layer."""

from __future__ import annotations

import asyncio
import json

from codebase_mcp import tools
from codebase_mcp.server import INSTRUCTIONS, mcp

EXPECTED_TOOLS = {
    "index_repo",
    "repo_map",
    "search_code",
    "find_definition",
    "find_references",
}


def test_expected_tools_are_registered():
    registered = asyncio.run(mcp.list_tools())
    names = {tool.name for tool in registered}
    assert names == EXPECTED_TOOLS


def test_every_tool_has_a_description_and_instructions_are_set():
    registered = asyncio.run(mcp.list_tools())
    for tool in registered:
        assert tool.description, tool.name
        assert tool.input_schema["type"] == "object"
    assert "index_repo" in INSTRUCTIONS


def _call(name: str, arguments: dict) -> dict:
    result = asyncio.run(mcp.call_tool(name, arguments))
    assert result.is_error is False
    payload = result.content[0].text
    return json.loads(payload)


def test_tools_work_over_mcp(indexed):
    found = _call("search_code", {"repo_id": "sample", "query": "slugify a title", "k": 3})
    assert found["count"] > 0
    assert found["results"][0]["ref"] == "notes/utils.py::slugify"

    definition = _call("find_definition", {"repo_id": "sample", "name": "parse_tags"})
    assert definition["matches"][0]["ref"] == "notes/utils.py::parse_tags"

    mapping = _call("repo_map", {"repo_id": "sample"})
    assert mapping["file_count"] == 6


def test_index_repo_tool_returns_a_repo_id(indexed):
    assert indexed["repo_id"] == "sample"
    assert indexed["root"].endswith("sample_repo")
    assert tools.search_code("sample", "note")["count"] > 0
