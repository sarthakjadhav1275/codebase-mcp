"""Measure search quality on eval/golden.jsonl.

Run it with:

    .venv/Scripts/python.exe eval/run_eval.py

It indexes the sample repo into a throw-away database, runs every question with
k=5, and prints Recall@1, Recall@5 and MRR. Paste the table into the README.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

os.environ.setdefault("CODEBASE_MCP_HOME", tempfile.mkdtemp(prefix="codebase-mcp-eval-"))
os.environ.setdefault("CODEBASE_MCP_ROOTS", str(ROOT))

from codebase_mcp import tools  # noqa: E402

K = 5


def load_cases() -> list[dict]:
    path = ROOT / "eval" / "golden.jsonl"
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def main() -> int:
    index = tools.index_repo(str(ROOT / "examples" / "sample_repo"), "sample")
    if "error" in index:
        print("index failed:", index["error"])
        return 1
    print(
        f"indexed: files={index['files']} symbols={index['symbols']} "
        f"chunks={index['chunks']} calls={index['calls']} in {index['seconds']}s\n"
    )

    cases = load_cases()
    rows: list[tuple[str, str, int | None, str]] = []
    reciprocal = 0.0
    hits_at_1 = 0
    hits_at_k = 0

    for case in cases:
        result = tools.search_code("sample", case["query"], k=K)
        refs = [hit["ref"] for hit in result["results"]]
        rank = next(
            (position + 1 for position, ref in enumerate(refs) if ref in case["expect"]),
            None,
        )
        if rank is not None:
            hits_at_k += 1
            reciprocal += 1 / rank
            if rank == 1:
                hits_at_1 += 1
        rows.append((case["query"], " | ".join(case["expect"]), rank, refs[0] if refs else "-"))

    total = len(cases)
    print("| # | Query | Expected | Rank | Top hit |")
    print("|---|---|---|---|---|")
    for position, (query, expected, rank, top) in enumerate(rows, start=1):
        shown = str(rank) if rank is not None else "miss"
        print(f"| {position} | {query} | `{expected}` | {shown} | `{top}` |")

    print()
    print("| Metric | Value |")
    print("|---|---|")
    print(f"| Cases | {total} |")
    print(f"| Recall@1 | {hits_at_1 / total:.2f} |")
    print(f"| Recall@{K} | {hits_at_k / total:.2f} |")
    print(f"| MRR | {reciprocal / total:.3f} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
