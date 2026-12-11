# Walkthrough: how this server works, step by step

Read this next to the code. Each step names the file and says why it is written that way.

## The idea in one line

The server reads a code folder once, saves a map of it, and then answers five questions about that code. Every answer comes with a file path and line numbers.

```
folder  ->  parser  ->  SQLite  ->  search  ->  5 MCP tools  ->  AI client
```

## Words used below

| Word | Simple meaning |
| --- | --- |
| MCP | A protocol. It lets an AI client call functions in your program. |
| tool | One function the AI client may call. |
| AST | The structure of a file, as a tree. Not the text. |
| tree-sitter | A library that builds an AST for many languages. |
| chunk | One piece of text that search can look at. |
| BM25 | A ranking formula. It gives a score to each chunk for one query. |
| index | The saved map. Here: rows in a SQLite file. |

---

## Step 1 — The server door (`src/codebase_mcp/server.py`)

MCP is a protocol. An MCP server is a normal program that offers tools to an AI client such as Claude Desktop or Cursor.

- `MCPServer("codebase-intelligence")` creates the server.
- `INSTRUCTIONS` tells the client the order to use the tools.
- `mcp.tool()(fn)` registers each function. The docstring of the function becomes the tool description. So the docstring is not a comment for humans. It is the text the AI reads.
- `main()` picks one of two doors:
  - `stdio`: the client starts the server as a child process. This is the default.
  - `streamable-http`: the server listens on a port. Good for Docker and for tests.

Why is this file thin? All the logic lives in `tools.py`. This file only joins the protocol to the logic. That is why the tests never need a network.

## Step 2 — Where data lives, and what is allowed (`config.py`)

- `data_home()` returns the folder for the database. Default is `./.codebase-mcp`. Set `CODEBASE_MCP_HOME` to change it.
- `allowed_roots()` returns the folders we may read. Default is the current folder. Set `CODEBASE_MCP_ROOTS` to add more.
- `resolve_repo_root()` rejects any path outside the allow-list. A server that reads your disk needs a fence. This function is the fence.
- `MAX_FILE_BYTES` (512 KB) and `MAX_FILES` (20,000) stop one big file or one big repo from freezing the server.

## Step 3 — Walk the folder (`indexer.py`)

- `_iter_files()` walks the tree with `os.walk`.
- It skips noise: `.git`, `.venv`, `node_modules`, `__pycache__`, `build`, lock files.
- It keeps only known suffixes: `.py`, `.md`, `.toml`, `.yaml`, `.sql`, and more. See `INDEXED_SUFFIXES`.
- It skips files over 512 KB and skips symlinks.
- `repo_id_for()` builds an id like `sample_repo-3a4a57`: the folder name plus 6 characters of a hash of the full path. Two folders with the same name get different ids.
- `index_repo()` deletes the old rows for that id first, then writes new rows. A second run never leaves stale data.
- One bad file cannot stop the run. The `except` counts it as `skipped` and moves on.

## Step 4 — Understand one file (`parser.py`)

This is the heart of the project.

tree-sitter reads the source and gives a **syntax tree**. That is real structure, not text matched by regex. Regex fails on a `def` inside a string, or on a decorated function. A tree does not.

1. Loop over the top-level nodes of the file.
2. For a class or a function, `_visit_definition()` builds a `Symbol`: name, kind, file, start line, end line, signature, docstring, decorators.
3. It also builds a `Chunk`. The chunk text is `qualname + signature + decorators + docstring + body`. So a function is found by its name, by its words, or by its body.
4. Methods go under their class: `parent` is set, so the full name is `NoteService.archive_note`.
5. `_calls_in()` records each call: the callee text, the caller symbol, and the line. It **stops at nested definitions**. So a call inside an inner function belongs to the inner function. This is why `find_references` names the right caller.
6. A file that is not Python gets one chunk for the whole file. That is why search also finds text in a README or a config file.

## Step 5 — Save the map (`store.py`)

SQLite. One file. No server to install.

| Table | Holds |
| --- | --- |
| `repos` | one row per indexed folder: counts and time |
| `files` | path, language, line count |
| `symbols` | every function and class, with lines and signature |
| `chunks` | the text that search reads |
| `calls` | every call site |

- `PRAGMA journal_mode=WAL` lets a reader and a writer work at the same time.
- Three indexes make name lookups fast: `idx_symbols_name`, `idx_calls_callee`, `idx_chunks_repo`.
- `match_symbols()` tries an exact full name first, then an exact short name, then a "contains" search. The order is in the SQL `CASE`.

## Step 6 — Rank the results (`retrieval.py`)

BM25 is a classic ranking formula. This version is about 100 lines of plain Python.

- A **rare** word is worth more than a common word. That is `idf()`.
- A chunk does not win only because it is long. Length is divided out. That is `B` and `avgdl`.
- If all the query words sit in the function name, the score is multiplied by `NAME_BOOST = 1.8`. A query "archive note" then beats a long docstring that mentions both words once.

The tokenizer is what makes this work on code:

- `archive_note` becomes `archive`, `note`.
- `NoteService` becomes `note`, `service`.
- Stopwords such as "the", "how" and "in" are dropped. In code they match almost everything.

There is no model, no API key and no embeddings. Every score is the same on every machine. That is a feature, not a shortcut.

`tools._load_index()` caches the BM25 index per repo. The cache key is the modification time of the database file. Re-index the repo and the cache drops by itself.

## Step 7 — The five tools (`tools.py`)

Each tool is a plain function that returns a dict. `server.py` then registers it. Plain functions mean the tests and the CLI call the same code as the AI client.

| Tool | Answers |
| --- | --- |
| `index_repo` | "read this folder" |
| `repo_map` | "show me the layout". Cheap. Call it first. |
| `search_code` | "where is the code that does X". Ranked list. |
| `find_definition` | "show me this function", with its source |
| `find_references` | "who calls this". Run it before you change a function. |

Two habits from good API design:

- An error is a dict with a `hint`, for example `{"error": "Unknown repo_id", "available_repos": [...], "hint": "Call index_repo first."}`. The AI can heal itself from that.
- Every result carries `ref`, `path` and `lines`. The AI can quote proof, so it cannot invent an answer.

## Step 8 — Prove it works

- `tests/` has 27 tests. They call the tool functions on a throwaway database. The `conftest.py` fixture points `CODEBASE_MCP_HOME` at a temp folder, so your real index is never touched.
- `eval/golden.jsonl` has 16 questions, each with the correct file and symbol. `eval/run_eval.py` prints a score table.
- Current scores: Recall@1 **0.88**, Recall@5 **0.94**, MRR **0.896**.
- A live MCP client listed the 5 tools and called two of them over HTTP.

The eval file is the strongest part of this project. A demo shows that it works. A score table shows how well.

## What was cut, and why

- **Symbols for Python only.** The grammar for a tree is per language. Python first keeps the scope small. Other text files are still indexed whole, so search covers them.
- **pgvector and embeddings.** They need a model, a key and another container. BM25 needs nothing. Roadmap item 1 adds embeddings inside `retrieval.py` only, so the rest of the code does not change.
- **No LLM inside the server.** The server returns ranked code with line numbers. The client writes the answer. So the output is the same every time and costs nothing.

## How to run each step yourself

```bash
python -m pytest                                  # the 27 tests
./.venv/Scripts/python.exe eval/run_eval.py       # the score table
codebase-mcp index examples/sample_repo           # step 3 to 5, by hand
codebase-mcp map sample_repo-<hash>               # step 7, repo_map
codebase-mcp search sample_repo-<hash> "archive a note"
codebase-mcp serve --transport http --port 8765   # step 1, HTTP
```

On Linux or macOS, replace `./.venv/Scripts/python.exe` with `./.venv/bin/python`.
