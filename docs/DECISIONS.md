# Decisions

Why the project looks the way it does. One entry per choice. Newest last.

Format: **Decision** · **Why** · **Rejected** · **Revisit**.

---

## 1. SQLite plus BM25, not pgvector

**Decision.** Version 1 stores the index in one SQLite file and ranks with BM25 in plain Python.

**Why.** It needs no model, no API key and no second container. It also gives the same score on every machine, so the eval numbers can be reproduced. BM25 already scores Recall@1 0.88 on our 16 questions.

**Rejected.** pgvector with embeddings on day 1. It adds a database server, a model download and a key before the first working tool exists. In a 3-week box, that is most of week 1 gone.

**Revisit.** Roadmap item 1. The change stays inside `retrieval.py`, because `search_code` only calls `BM25Index.search()`.

---

## 2. Symbols for Python only; other files indexed whole

**Decision.** tree-sitter gives symbols for `.py` and `.pyi`. Every other text file becomes one chunk for the whole file.

**Why.** Each tree-sitter grammar has its own node names and its own tests. One language gives a correct parser, not a shallow one. Whole-file chunks still let search find a README, a TOML key or an SQL table.

**Rejected.** All 40 languages from `tree-sitter-language-pack` on day 1. Half-written grammars give wrong line numbers, and a wrong line number is worse than no result.

**Revisit.** Add JavaScript and TypeScript in `parser.py` (roadmap item 2). A test per language, not one big test.

---

## 3. No LLM inside the server

**Decision.** The server returns ranked code with `path::symbol` and line ranges. It never writes an answer.

**Why.** Three wins. The output is the same on every run. The cost per query is zero. And the model that called the tool cannot invent a line number for a file it has not read.

**Rejected.** A "summarise this file" tool with a server-side model. It adds a key, a price and a second way to be wrong. The client model can read `repo_map` and write the summary itself.

**Revisit.** Not planned. If it comes back, it becomes a second server, not a tool in this one.

---

## 4. Five tools, no more

**Decision.** `index_repo`, `repo_map`, `search_code`, `find_definition`, `find_references`.

**Why.** Each one answers a question a developer asks in order: read the folder, see the shape, find the code, read the function, check the callers. Five tools fit in one prompt. A tenth tool makes the model pick the wrong one.

**Rejected.** `list_files`, `read_file`, `get_imports`, `summarise_repo`. The first three are a file system, and the client already has one. The fourth is decision 3.

**Revisit.** The import graph is the next useful one (roadmap item 3).

---

## 5. Tools are plain functions; `server.py` registers them

**Decision.** All logic lives in `tools.py` as functions that take plain values and return a dict. `server.py` does `mcp.tool()(fn)` for each one.

**Why.** A test, the CLI and the MCP client all call the same code path. No network in tests. The docstring of the function becomes the tool description, so the text the AI reads is in the same place as the code it describes.

**Rejected.** Decorators in `server.py` with the logic inline. Tests would then need the MCP layer, and the CLI would import the server.

**Revisit.** No.

---

## 6. `repo_id` is the folder name plus 6 characters of a path hash

**Decision.** `examples/sample_repo` becomes `sample_repo-3a4a57`.

**Why.** The name stays readable in a tool result. The hash stops two folders with the same name from overwriting each other's index. The slug keeps `_` so Python module names stay readable.

**Rejected.** The absolute path as the id (long, ugly in output, breaks when the folder moves) and the bare folder name (collisions).

**Revisit.** No.

---

## 7. Calls inside a nested function belong to the inner function

**Decision.** `_calls_in()` does not descend into nested `def` or `class` nodes.

**Why.** The first version counted an inner call for the outer function, so `find_references` named the wrong caller. A wrong caller is a false answer, and this project promises exact references. A test now covers it.

**Rejected.** "Good enough" attribution. It is the one place where a small bug makes the whole tool untrustworthy.

**Revisit.** No. Only extend it if lambdas and comprehensions need their own owner.

---

## 8. Docs live in the repo, not in a memory service

**Decision.** `docs/WALKTHROUGH.md` and this file. Not Graphify Memory, not a hosted notes app.

**Why.** The notes are versioned with the code, they need no account, and they work offline. A reviewer can read them.

**Rejected.** Graphify Memory (needs a hosted account and an indexed repo; good for a team, heavy for one person) and the AI client's own chat history (not yours, not searchable, not in git).

**Revisit.** If this project gets a team, try Graphify Memory. Its `remember` tool stores notes next to the code graph.

---

## 9. Graphify is prior art, not the engine

**Decision.** Keep our own indexer and search. Cite Graphify in the README as an existing tool with the same idea.

**Why.** Graphify does the same kind of work (tree-sitter, no vector store, MCP tools) and does much more. Swapping our engine for `graphify-mcp` would leave a JSON config file — nothing to show. Ours has an eval table and 900 readable lines.

**Rejected.** Using `graphify-mcp` as the engine. Also rejected: pretending it does not exist. A reviewer who uses it will ask.

**Revisit.** Run it on `examples/sample_repo` and put its numbers beside ours. Honest comparison is stronger than a claim.

---

## Still open

- **Docker image.** `docker` is not on this machine, so the build is untested.
- **stdio in a real desktop client.** The HTTP path is checked. The stdio path is not.
- **The one golden miss.** A query that says "replaces" against code that says `re.sub`. BM25 needs a shared word. Fix: embeddings (decision 1, roadmap item 1).
