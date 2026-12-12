"""Command line interface: index a repo, then serve or query it."""

from __future__ import annotations

import argparse
import json
import os

from codebase_mcp import store, tools


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="codebase-mcp",
        description="Index a repository and serve it over MCP.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    index_cmd = sub.add_parser("index", help="index a repository folder")
    index_cmd.add_argument("path")
    index_cmd.add_argument("--repo-id", default=None)

    serve_cmd = sub.add_parser("serve", help="start the MCP server")
    # No defaults here: an unset flag falls back to MCP_TRANSPORT, MCP_HOST and
    # MCP_PORT, which is how the Docker image binds 0.0.0.0 inside the container.
    serve_cmd.add_argument("--transport", choices=["stdio", "http"], default=None)
    serve_cmd.add_argument("--host", default=None)
    serve_cmd.add_argument("--port", type=int, default=None)

    map_cmd = sub.add_parser("map", help="print the repo map")
    map_cmd.add_argument("repo_id")

    search_cmd = sub.add_parser("search", help="search the indexed repo")
    search_cmd.add_argument("repo_id")
    search_cmd.add_argument("query")
    search_cmd.add_argument("-k", type=int, default=8)

    sub.add_parser("repos", help="list indexed repos")

    args = parser.parse_args(argv)
    if args.command == "index":
        print(json.dumps(tools.index_repo(args.path, args.repo_id), indent=2))
        return 0
    if args.command == "serve":
        from codebase_mcp.server import main as serve

        if args.transport:
            os.environ["MCP_TRANSPORT"] = args.transport
        if args.host:
            os.environ["MCP_HOST"] = args.host
        if args.port:
            os.environ["MCP_PORT"] = str(args.port)
        serve()
        return 0
    if args.command == "map":
        print(tools.repo_map(args.repo_id)["markdown"])
        return 0
    if args.command == "search":
        print(json.dumps(tools.search_code(args.repo_id, args.query, args.k), indent=2))
        return 0
    if args.command == "repos":
        with store.connect() as conn:
            rows = [
                {
                    "repo_id": row["repo_id"],
                    "root": row["root"],
                    "files": row["files"],
                    "indexed_at": row["indexed_at"],
                }
                for row in store.list_repos(conn)
            ]
        print(json.dumps(rows, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
