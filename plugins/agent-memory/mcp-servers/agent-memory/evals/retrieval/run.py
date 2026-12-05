"""Measure search quality on dataset.json through the real store, embedding model, and reranker.

Run from the server directory:

    uv run python evals/retrieval/run.py              # compare with baseline.json
    uv run python evals/retrieval/run.py --noise 3000 # add 3000 unrelated real sentences
    uv run python evals/retrieval/run.py --save-baseline

--noise adds the first paragraph of docstrings from the installed packages as extra
memories, which tests search in a large store full of text that shares words with
the queries. The exit code is 1 when F1 drops more than 0.03 below the baseline for
the same noise level, or when an unrelated query returns anything other than a weak match.

Weak matches (results marked weak_match, returned only when nothing passes the relevance
cutoff) are left out of precision, recall, and F1, and counted on their own: how many
named a memory the query expected, and how many did not.
"""

import argparse
import ast
import asyncio
import json
import random
import re
import sys
import sysconfig
import tempfile
from collections import defaultdict
from pathlib import Path

from agent_memory.db import AgentMemoryStore
from agent_memory.embedding import embed
from agent_memory.memory_service import UserMemoryService

HERE = Path(__file__).parent
BASELINE = HERE / "baseline.json"
F1_TOLERANCE = 0.03


def docstring_sentences(count: int) -> list[str]:
    found = set()
    for path in sorted(Path(sysconfig.get_paths()["purelib"]).rglob("*.py")):
        try:
            tree = ast.parse(path.read_text(errors="ignore"))
        except (SyntaxError, ValueError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                doc = ast.get_docstring(node)
                if doc:
                    text = re.sub(r"\s+", " ", doc.split("\n\n")[0]).strip()
                    if 60 <= len(text) <= 220 and len(text.split()) >= 9:
                        found.add(text)
    return random.Random(7).sample(sorted(found), min(count, len(found)))


async def evaluate(noise: int) -> dict:
    data = json.loads((HERE / "dataset.json").read_text())
    texts = [m["content"] for m in data["memories"]] + docstring_sentences(noise)

    # User memory goes through the same search pipeline as project memory and needs no git repository.
    store = AgentMemoryStore(str(Path(tempfile.mkdtemp()) / "memory.sqlite"))
    ids = {}
    for text, vector in zip(texts, await embed(texts), strict=True):
        ids[store.create_user_memory(text, None, None, vector).id] = text
    memory_ids = {m["content"]: m["id"] for m in data["memories"]}
    service = UserMemoryService(store)

    by_kind = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0, "queries": 0})
    weak = {"right": 0, "wrong": 0}
    problems = []
    for q in data["queries"]:
        found = await service.search(query=q["query"])
        relevant = set(q["relevant"])
        for r in found:
            if r.weak_match:
                weak["right" if memory_ids.get(ids[r.id]) in relevant else "wrong"] += 1
        results = [r for r in found if not r.weak_match]
        got = [memory_ids.get(ids[r.id], "noise: " + ids[r.id][:60]) for r in results]
        stats = by_kind[q["kind"]]
        stats["queries"] += 1
        stats["tp"] += len(relevant & set(got))
        stats["fp"] += len(set(got) - relevant)
        stats["fn"] += len(relevant - set(got))
        if set(got) != relevant:
            problems.append({"query": q["query"], "expected": sorted(relevant), "got": got})
    store.close()

    def scores(s):
        p = s["tp"] / (s["tp"] + s["fp"]) if s["tp"] + s["fp"] else 1.0
        r = s["tp"] / (s["tp"] + s["fn"]) if s["tp"] + s["fn"] else 1.0
        return {"precision": round(p, 3), "recall": round(r, 3), "f1": round(2 * p * r / (p + r) if p + r else 0, 3)}

    total = {k: sum(s[k] for s in by_kind.values()) for k in ("tp", "fp", "fn")}
    return {
        "noise": noise,
        "overall": scores(total),
        "by_kind": {kind: {"queries": s["queries"], **scores(s)} for kind, s in sorted(by_kind.items())},
        "unrelated_results": by_kind["unrelated"]["fp"],
        "weak_matches": weak,
        "problems": problems,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--noise", type=int, default=0, help="unrelated real sentences to add to the store")
    parser.add_argument("--save-baseline", action="store_true", help="record this run as the baseline")
    args = parser.parse_args()

    result = asyncio.run(evaluate(args.noise))
    print(f"noise={result['noise']} overall {result['overall']}")
    for kind, s in result["by_kind"].items():
        print(f"  {kind:10s} {s}")
    print(f"  weak matches: {result['weak_matches']['right']} right, {result['weak_matches']['wrong']} wrong")
    for p in result["problems"]:
        print(f"  MISMATCH {p['query']!r}: expected {p['expected']}, got {p['got']}")

    baselines = json.loads(BASELINE.read_text()) if BASELINE.exists() else {}
    key = str(args.noise)
    if args.save_baseline:
        baselines[key] = {"overall": result["overall"], "by_kind": result["by_kind"]}
        BASELINE.write_text(json.dumps(baselines, indent=2) + "\n")
        print(f"Saved baseline for noise={key}.")
        return 0

    failed = result["unrelated_results"] > 0
    if key in baselines:
        floor = baselines[key]["overall"]["f1"] - F1_TOLERANCE
        if result["overall"]["f1"] < floor:
            print(f"F1 {result['overall']['f1']} is below the baseline floor {floor:.3f}.")
            failed = True
    else:
        print(f"No baseline for noise={key}; run with --save-baseline to record one.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
