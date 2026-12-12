"""Start the server over stdio and call it, the way a desktop client does.

A desktop client reads a JSON file, starts the server as a child process, and
talks to it over stdin and stdout. This script does the same thing, so a broken
stdio setup shows up here before you open the client.

Run: ./.venv/Scripts/python.exe eval/stdio_check.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

from mcp import Client, StdioServerParameters

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT / "examples" / "sample_repo"


def _unwrap(result):
    """mcp returns either a result object or a (result, meta) tuple."""
    return result[0] if isinstance(result, tuple) else result


def _payload(result) -> dict:
    """Read the JSON text a tool returned."""
    content = _unwrap(result).content
    return json.loads(content[0].text)


def _parameters(home: str) -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "codebase_mcp", "serve"],
        cwd=str(ROOT),
        env={
            "PYTHONPATH": str(ROOT / "src"),
            "CODEBASE_MCP_HOME": home,
            "CODEBASE_MCP_ROOTS": str(REPO.parent),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
            "PATH": os.environ.get("PATH", ""),
        },
    )


async def main() -> int:
    with tempfile.TemporaryDirectory() as home:
        async with Client(_parameters(home)) as client:
            info = client.server_info
            print(f"connected to: {info.name} {info.version}")
            print(f"instructions: {'set' if client.instructions else 'missing'}")

            tools = _unwrap(await client.list_tools()).tools
            for tool in tools:
                print(f"  tool: {tool.name}")

            indexed = _payload(await client.call_tool("index_repo", {"path": str(REPO)}))
            print(f"index_repo -> {indexed['repo_id']} "
                  f"{indexed['files']} files {indexed['symbols']} symbols "
                  f"in {indexed['seconds']} s")

            repo_id = indexed["repo_id"]
            found = _payload(
                await client.call_tool(
                    "search_code", {"repo_id": repo_id, "query": "archive a note", "k": 3}
                )
            )
            print(f"search_code -> {found['count']} hits")
            for position, hit in enumerate(found["results"], start=1):
                print(f"  {position}. {hit['ref']} lines {hit['lines']} score {hit['score']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
