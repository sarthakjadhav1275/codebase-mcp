# codebase-mcp

[![tests](https://github.com/sarthakjadhav1275/codebase-mcp/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/sarthakjadhav1275/codebase-mcp/actions/workflows/tests.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

An MCP server that indexes a local Git repository and answers questions about it
with file paths and line numbers. It is built for the "context engineering"
step: instead of pasting files into a chat window, the model asks this server
where the code is.

No LLM calls happen inside the server. It returns ranked code and exact
references, so the answer is reproducible and costs nothing per query.

![Demo: index a repo, print the score table, connect a client](docs/demo.gif)

Three real runs, recorded by `scripts/make_demo_gif.py`: index the sample repo,
print the eval score table, then list the tools over stdio as a desktop client
would. Long lines are cut to fit the frame.

## What it does

| Tool | Question it answers |
|---|---|
| `index_repo(path)` | "Index this folder." |
| `repo_map(repo_id)` | "What is the shape of this repo?" |
| `search_code(repo_id, query)` | "Where is the code that does X?" |
| `find_definition(repo_id, name)` | "Show me the body of `save`." |
| `find_references(repo_id, name)` | "Who calls `slugify` before I change it?" |

Every result carries `path::symbol` and a line range, for example
`notes/service.py::NoteService.archive_note` lines `38-45`.

New to the code? Read [`docs/WALKTHROUGH.md`](docs/WALKTHROUGH.md). It explains
every file, step by step, in plain words. [`docs/DECISIONS.md`](docs/DECISIONS.md)
records why each choice was made, and what was rejected.

## Architecture

```mermaid
flowchart LR
    A[MCP client<br/>Claude Desktop, Cursor, CLI] -->|tools/call| B[server.py<br/>MCPServer]
    B --> C[tools.py<br/>5 tools + validation]
    C --> D[indexer.py<br/>walk + ignore rules]
    D --> E[parser.py<br/>tree-sitter]
    E -->|Symbol, Chunk, CallRef| F[(SQLite index<br/>files, symbols, chunks, calls)]
    C -->|chunks| G[retrieval.py<br/>BM25 + name boost]
    F --> G
    G -->|ranked hits| C
    C -->|JSON with refs| A
```

Flow of one question:

1. `index_repo` walks the folder. It skips `.git`, `.venv`, `node_modules`,
   `dist` and files over 512 KB.
2. `parser.py` parses each Python file with tree-sitter and emits one chunk per
   function or class, plus one module chunk with the imports and module
   docstring. Other text files (`.md`, `.toml`, `.yaml`, `.sql`, ...) become one
   whole-file chunk, so search works across docs and config too.
3. The chunks, symbols and call sites go into SQLite.
4. `search_code` builds a BM25 index over the chunks of that repo, scores the
   query, and boosts chunks whose symbol name contains the whole query.
5. `find_definition` and `find_references` read the symbol table and the call
   table, then slice the source file for the exact lines.

## Score table

Measured with `eval/run_eval.py` on `eval/golden.jsonl`: 16 questions about
`examples/sample_repo`, `k = 5`. Run the script to reproduce.

| Metric | Value | Meaning |
|---|---|---|
| Recall@1 | 0.88 (14/16) | right function ranked first |
| Recall@5 | 0.94 (15/16) | right function in the top five |
| MRR | 0.896 | average of 1/rank |
| Index speed | 0.04 s | 6 files, 17 symbols, 23 chunks, 31 calls |
| Cost per query | $0.00 | no model calls in the server |
| Model calls | 0 | the client model does the writing |

Three cases in the set:

| Query | Expected | Rank |
|---|---|---|
| `slugify a title into a lowercase id` | `notes/utils.py::slugify` | 1 |
| `note with title body author and tags` | `notes/models.py::Note` | 3 |
| `where is the regex that replaces non alphanumeric characters` | `notes/utils.py::slugify` | miss |

The one miss is a real limit, not a bug. The query uses the word "replaces";
the code says `re.sub`. BM25 needs shared words. The fix is a synonym or
embedding step, which is on the roadmap. See "What failed and why" below.

## Quick start

```bash
python -m venv .venv
.venv/Scripts/python.exe -m pip install -e ".[dev]"   # Windows
# source .venv/bin/activate && pip install -e ".[dev]" # macOS and Linux

# Index the sample repo, then ask it something
.venv/Scripts/python.exe -m codebase_mcp index examples/sample_repo --repo-id sample
.venv/Scripts/python.exe -m codebase_mcp map sample
.venv/Scripts/python.exe -m codebase_mcp search sample "archive a note"
```

Start the server:

```bash
.venv/Scripts/python.exe -m codebase_mcp serve                 # stdio, for desktop clients
.venv/Scripts/python.exe -m codebase_mcp serve --transport http --port 8000
```

Add it to an MCP client (Claude Desktop, Cursor, or any MCP host). Change the
paths to match your machine:

```json
{
  "mcpServers": {
    "codebase": {
      "command": "C:/Users/you/projects/MCP/.venv/Scripts/python.exe",
      "args": ["-m", "codebase_mcp", "serve"],
      "env": {
        "CODEBASE_MCP_ROOTS": "C:/Users/you/projects",
        "CODEBASE_MCP_HOME": "C:/Users/you/.codebase-mcp"
      }
    }
  }
}
```

The HTTP transport serves the MCP endpoint at `http://127.0.0.1:8000/mcp`.

### Cursor setup (tested)

This is the path that was tested on Windows, with Cursor installed.

1. Open (or create) `C:\Users\<you>\.cursor\mcp.json`. This file is the global
   MCP config for Cursor. A project can also use `.cursor/mcp.json`.
2. Add the block below. Change the three paths to your machine.
3. Save the file. In Cursor, open **Settings > MCP** and check that `codebase`
   shows as enabled with 5 tools.
4. In a chat, ask: "Index `examples/sample_repo`, then find where a note is
   archived."

```json
{
  "mcpServers": {
    "codebase": {
      "command": "C:/Users/you/projects/MCP/.venv/Scripts/python.exe",
      "args": ["-m", "codebase_mcp", "serve"],
      "cwd": "C:/Users/you/projects/MCP",
      "env": {
        "PYTHONPATH": "C:/Users/you/projects/MCP/src",
        "CODEBASE_MCP_ROOTS": "C:/Users/you/projects",
        "CODEBASE_MCP_HOME": "C:/Users/you/.codebase-mcp"
      }
    }
  }
}
```

Three fields do the real work:

- `command` plus `args` start the server as a child process. `serve` with no
  flag means stdio.
- `cwd` and `PYTHONPATH` point at this project, so `-m codebase_mcp` resolves.
  If you ran `pip install -e .` into that venv, you can drop `PYTHONPATH`.
- `env` sets the folder fence (`CODEBASE_MCP_ROOTS`) and where the index lives
  (`CODEBASE_MCP_HOME`). Keep the index outside the repo you index.

The same handshake can be checked without a client:

```bash
.venv/Scripts/python.exe eval/stdio_check.py
```

It starts the server over stdin and stdout, lists the 5 tools, indexes
`examples/sample_repo`, and prints the top search hits. Use it when the client
shows the server as failed, because it prints the real error.

## Configuration

| Variable | Default | Use |
|---|---|---|
| `CODEBASE_MCP_ROOTS` | current folder | Folders the server may index. Separated by `;` on Windows, `:` elsewhere. |
| `CODEBASE_MCP_HOME` | `./.codebase-mcp` | Where `index.db` lives. |
| `MCP_TRANSPORT` | `stdio` | `stdio` or `http`. |
| `MCP_HOST`, `MCP_PORT` | `127.0.0.1:8000` | HTTP bind address. |

The allow-list matters: a path outside `CODEBASE_MCP_ROOTS` is refused, so a
model cannot read folders you did not name.

## Scope

This is a 3-week project. In scope: Python symbol extraction, BM25 search,
references, SQLite index, tests, eval, Docker, HTTP transport.

Out of scope for version 1, with reasons:

- **Embeddings and pgvector.** BM25 already answers the golden set well, and it
  needs no model, no key and no extra container. Adding vectors is the first
  roadmap item, and `retrieval.py` is the only file it touches.
- **Languages other than Python for symbols.** tree-sitter supports 300+, but
  each grammar needs its own node names and its own tests. Other files are
  still indexed whole, so search covers them.
- **LLM summaries of files.** The client model can read the `repo_map` output
  and write the summary itself. A server-side summary would add an API key,
  cost and a second way to be wrong.

Plan that fits the time box:

| Week | Work | Result |
|---|---|---|
| 1 | Parser, indexer, store | `index_repo` and `repo_map` work |
| 2 | BM25, `search_code`, definitions, references | the five tools work |
| 3 | Tests, eval, Docker, README, demo video | deployable repo |

## Project layout

```
codebase-mcp/
├── src/codebase_mcp/
│   ├── server.py      # MCPServer, tool registration, transports
│   ├── tools.py       # the five tools and their input checks
│   ├── indexer.py     # folder walk, ignore rules, re-index
│   ├── parser.py      # tree-sitter: symbols, calls, imports, chunks
│   ├── retrieval.py   # tokenizer and BM25
│   ├── store.py       # SQLite schema and queries
│   ├── config.py      # paths, limits, allowed roots
│   └── cli.py         # index, serve, map, search, repos
├── tests/             # 27 tests
├── eval/              # golden.jsonl and run_eval.py
├── examples/sample_repo/
├── docs/WALKTHROUGH.md  # step-by-step guide to the code
├── docs/demo.gif        # the demo above, built by scripts/make_demo_gif.py
├── scripts/           # make_demo_gif.py needs pillow and ffmpeg
├── .github/workflows/ # tests.yml on every push, release.yml on a v* tag
├── Dockerfile
└── pyproject.toml
```

## Tests

```bash
.venv/Scripts/python.exe -m pytest
```

27 tests, all passing. They cover symbol extraction and line ranges, the ignore
rules, re-index behaviour, the allow-list, the tokenizer, search ranking,
references, the registered tool list, and one full `call_tool` round trip over
the MCP layer. Every test uses a temporary database, so the project folder is
never touched.

GitHub Actions runs the same command on every push and pull request, on Python
3.13. The workflow is in `.github/workflows/tests.yml`. Its status is the badge
at the top of this page.

## Docker

### Prebuilt image from GitHub

Push a tag that starts with `v` and GitHub Actions builds the image and pushes
it to GitHub Container Registry (GHCR), the registry that comes with GitHub:

```bash
git tag -a v0.1.0 -m "codebase-mcp 0.1.0"
git push origin v0.1.0
```

Then pull it by tag. A tag `v0.1.1` gives the image tags `0.1.1`, `0.1`, `0`
and `latest`:

```bash
docker pull ghcr.io/sarthakjadhav1275/codebase-mcp:0.1.1
docker run --rm -p 8000:8000 -v "$PWD/examples:/data/repos" \
  ghcr.io/sarthakjadhav1275/codebase-mcp:0.1.1
```

The package page is [GHCR: codebase-mcp](https://github.com/sarthakjadhav1275/codebase-mcp/pkgs/container/codebase-mcp).
It lists every tag and both chips.

One image serves two chips: `linux/amd64` for Intel and AMD machines, and
`linux/arm64` for Apple Silicon and ARM servers. Docker picks the right one for
your machine. To force one, add `--platform linux/arm64`.

Two things to know:

- **The package is public**, because the repository is public, so a plain
  `docker pull` works with no login. If it ever goes private, log in first:
  `echo <PAT> | docker login ghcr.io -u sarthakjadhav1275 --password-stdin`.
  The token needs the `read:packages` scope.
- **A re-pushed tag overwrites the image.** Tag a new version; do not move an
  old tag. `latest` follows the newest tag.
- **The ARM64 build runs under emulation** on GitHub's AMD64 runners, so a
  release takes a few minutes longer than an AMD64-only build.
- **Each tag also opens a Release.** The workflow writes the notes, adds the
  pull command and lists the commits since the last tag. See the
  [Releases](https://github.com/sarthakjadhav1275/codebase-mcp/releases) page.

### Build it yourself

```bash
docker build -t codebase-mcp .
docker run --rm -p 8000:8000 -v "$PWD/examples:/data/repos" codebase-mcp
```

The image starts the HTTP server on port 8000 and keeps the index in `/data`.
The build downloads the Python grammar once, so the container does not need the
network at run time.

Inside the image, `CODEBASE_MCP_ROOTS=/data/repos`. That is the fence: a mount
at `/data/repos` is readable, anything else is refused. Mount your repos there.

Tested on Docker 29.10.1, Windows with WSL2. The image builds, the container
answers on `http://127.0.0.1:8000/mcp`, and a real MCP client did this:

```
server: codebase-intelligence 0.1.0
tools: index_repo, repo_map, search_code, find_definition, find_references
index_repo: sample_repo-fcc057 6 files 17 symbols in 3.25 s
  1. notes/service.py::NoteService.archive_note lines 38-45 score 7.867
outside the fence -> Path is outside the allowed roots. Allowed: /data/repos.
```

Git Bash on Windows rewrites arguments that start with `/`. If your mount lands
in the wrong place, run `export MSYS_NO_PATHCONV=1` first. PowerShell does not
need it.

## Roadmap

1. Embeddings plus pgvector for the case where the query shares no words with
   the code (the miss above). Interface stays in `retrieval.py`.
2. JavaScript and TypeScript grammars in `parser.py`.
3. Import graph: "which files import this module", next to `find_references`.
4. Cache the BM25 index on disk for repos over 5k files.

## What failed and why

- **One golden query missed (16/16 → 15/16 at k=5).** The query said "replaces
  non alphanumeric characters"; the code says `re.sub(r"[^a-z0-9]+")`. BM25
  matched no token, so it returned nothing. I did not add a stemmer: it would
  not help here, because no word in the code looks like "replace". The honest
  fix is embeddings or a synonym map, and that is roadmap item 1.
- **`Note` ranked third instead of first** for "note with title body author and
  tags". Every symbol in the file mentions "note", so the ranking is flat. A
  chunk-level idf (rank the file, then the symbol) is the next step.
- **First design used a `parse()` call per file with a new parser.** Moving
  parsers into a cache cut index time by more than half on the sample repo.
- **The container listened on loopback only.** `codebase-mcp serve` had
  `--host 127.0.0.1` as its argparse default, so the Dockerfile's
  `MCP_HOST=0.0.0.0` was ignored and the host got "Server disconnected without
  sending a response". The flags now have no default: an unset flag falls
  through to `server.main()`, which reads `MCP_TRANSPORT`, `MCP_HOST` and
  `MCP_PORT`. Rebuild and it binds `0.0.0.0`.
- **The mounted folder was outside the fence.** `CODEBASE_MCP_ROOTS` defaulted
  to the working folder (`/app`), so `index_repo("/data/repos/...")` was
  refused. The image now sets `CODEBASE_MCP_ROOTS=/data/repos`.
- **Calls inside nested functions were first counted for the outer function.**
  That made `find_references` show wrong callers. The parser now stops at the
  nested definition, and a test covers it.

## License

MIT. See [LICENSE](LICENSE). You may use, change and share this code, also in
commercial work, if you keep the copyright notice.
