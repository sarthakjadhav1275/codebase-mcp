"""MCP server entry point. Registers the tools and starts a transport."""

from __future__ import annotations

import os

from mcp.server import MCPServer

from codebase_mcp import __version__, tools

INSTRUCTIONS = """\
This server answers questions about a local code repository. It does not guess:
every answer comes with a file path and line numbers.

Work in this order:
1. index_repo("<folder>") once to build the index.
2. repo_map(repo_id) to see the architecture of the repo.
3. search_code(repo_id, "<behaviour in words>") to find the code.
4. find_definition(repo_id, "<name>") to read one function.
5. find_references(repo_id, "<name>") before you change or remove a function.

Quote the file paths and line numbers from the tool output in your answer.
"""

mcp = MCPServer(
    "codebase-intelligence",
    version=__version__,
    instructions=INSTRUCTIONS,
)

for _tool in (
    tools.index_repo,
    tools.repo_map,
    tools.search_code,
    tools.find_definition,
    tools.find_references,
):
    mcp.tool()(_tool)


def main() -> None:
    """Start the server over stdio (default) or Streamable HTTP."""
    transport = os.environ.get("MCP_TRANSPORT", "stdio").strip().lower()
    if transport in {"http", "streamable-http"}:
        mcp.run(
            transport="streamable-http",
            host=os.environ.get("MCP_HOST", "127.0.0.1"),
            port=int(os.environ.get("MCP_PORT", "8000")),
        )
        return
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
