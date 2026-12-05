"""Retrieval benchmark: store the same memories in each system through its MCP server, then run the same queries.

Usage: python3 retrieval.py <system> <dataset.json> <out.json> [--noise N]

Systems:
  agent-memory    the installed agent-memory plugin's MCP server (local embeddings + local reranker)
  gbrain-keyless  gbrain's default zero-key install (keyword + graph)
  gbrain-voyage   gbrain with its default Voyage embedding + reranker stack, paced to the key's rate limit

Each dataset memory has a project (heldout.json) or none (the agent-memory dataset). agent-memory stores
it in that project's memory, keyed by the git origin of a fixture repository. gbrain stores it as a fact
whose entity is the project, which is how gbrain's setup tells agents to save memories.

gbrain is queried two ways: `recall` with `question` alone (what its brain-first instructions ask agents to
do), and with `entity` set to the project as well (the best case, when the agent names the project).
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from mcp_client import McpClient  # noqa: E402

SCRATCH = Path(os.environ.get("BENCH_SCRATCH", "/tmp/claude-0/s/722037041826/scratchpad"))
PLUGIN = Path(os.environ["AGENT_MEMORY_PLUGIN"]) if "AGENT_MEMORY_PLUGIN" in os.environ else None
GBRAIN = shutil.which("gbrain") or str(Path.home() / ".bun/bin/gbrain")
VOYAGE_MIN_GAP = float(os.environ.get("VOYAGE_MIN_GAP", "21"))


def first_json(raw: str) -> dict:
    """gbrain answers with one JSON document followed by plain-text notices; parse only the JSON."""
    start = raw.find("{")
    if start < 0:
        return {}
    try:
        value, _ = json.JSONDecoder().raw_decode(raw[start:])
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def norm(s: str) -> str:
    return re.sub(r"\W+", " ", s).strip().lower()


class Pacer:
    """Keeps calls that reach Voyage at least VOYAGE_MIN_GAP seconds apart (free tier: 3 requests a minute)."""

    def __init__(self, gap: float):
        self.gap, self.last = gap, 0.0

    def wait(self):
        delay = self.last + self.gap - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        self.last = time.monotonic()


def fixture_repo(project: str, origin: str) -> str:
    path = SCRATCH / "ret" / "repos" / project
    if not (path / ".git").exists():
        path.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", "-q", str(path)], check=True)
        subprocess.run(["git", "-C", str(path), "remote", "add", "origin", origin], check=True)
    return str(path)


def noise_sentences(count: int) -> list[str]:
    """The same real docstring sentences agent-memory's own eval uses as noise."""
    if not count:
        return []
    code = (
        "import json,sys;sys.path.insert(0,'evals/retrieval');from run import docstring_sentences;"
        f"print(json.dumps(docstring_sentences({count})))"
    )
    out = subprocess.run(
        ["uv", "run", "--directory", str(PLUGIN / "mcp-servers/agent-memory"), "python", "-c", code],
        capture_output=True, text=True, check=True,
    )
    return json.loads(out.stdout)


def start(system: str, run_dir: Path, reuse: bool = False):
    home = run_dir / "home"
    if home.exists() and not reuse:
        shutil.rmtree(home)
    home.mkdir(parents=True, exist_ok=True)
    env = {"HOME": str(home)}
    if system == "agent-memory":
        env["AGENT_MEMORY_DIR"] = str(home / ".agent-memory")
        cmd = ["bash", str(PLUGIN / "scripts/run-with-uv.sh"), "run", "--directory",
               str(PLUGIN / "mcp-servers/agent-memory"), "agent-memory"]
    else:
        env["VOYAGE_API_KEY"] = "proxy-injected"
        init = ["--no-embedding"] if system == "gbrain-keyless" else ["--embedding-model", "voyage:voyage-4"]
        if not reuse:
            subprocess.run([GBRAIN, "init", "--pglite", *init], env={**os.environ, **env},
                           capture_output=True, check=True, timeout=900)
        if system == "gbrain-voyage" and not reuse:
            subprocess.run([GBRAIN, "config", "set", "voyage_api_key", "proxy-injected"],
                           env={**os.environ, **env}, capture_output=True, check=True)
        cmd = [GBRAIN, "serve", "--surface", "starter"]
    return McpClient(cmd, env=env, cwd=str(run_dir), stderr_path=str(run_dir / "server.stderr")), env


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("system")
    ap.add_argument("dataset")
    ap.add_argument("out")
    ap.add_argument("--noise", type=int, default=0)
    ap.add_argument("--noise-kind", choices=["facts", "pages"], default="facts",
                    help="gbrain only: store noise as facts (like agent-memory memories) or import it as pages")
    args = ap.parse_args()

    data = json.loads(Path(args.dataset).read_text())
    projects = data.get("projects") or {"default": "https://github.com/example/bench-default.git"}
    memories = [{**m, "project": m.get("project", "default")} for m in data["memories"]]
    queries = [{**q, "project": q.get("project", "default")} for q in data["queries"]]
    noise = noise_sentences(args.noise)

    suffix = "-pages" if args.noise and args.noise_kind == "pages" and args.system != "agent-memory" else ""
    run_dir = SCRATCH / "ret" / "runs" / f"{args.system}-{Path(args.dataset).stem}-n{args.noise}{suffix}"
    run_dir.mkdir(parents=True, exist_ok=True)
    # A checkpoint is written after the ingest and after every query, so a killed run resumes where it stopped.
    partial = run_dir / "partial.json"
    resumed = json.loads(partial.read_text()) if partial.exists() else None
    client, _ = start(args.system, run_dir, reuse=bool(resumed))
    pacer = Pacer(VOYAGE_MIN_GAP if args.system == "gbrain-voyage" else 0)
    roots = {p: fixture_repo(p, url) for p, url in projects.items()}
    by_text = {norm(m["content"]): m for m in memories}
    report = {"system": args.system, "dataset": Path(args.dataset).name, "noise": args.noise,
              "noise_kind": None if not args.noise else ("memories" if args.system == "agent-memory" else args.noise_kind),
              "startup_seconds": client.startup_seconds, "ingest": [], "queries": []}

    def store(content: str, project: str, mem_id: str):
        if args.system == "agent-memory":
            r, t = client.call("project_remember", {"project_root": roots[project], "content": content,
                                                     "source": "benchmark"})
        else:
            pacer.wait()
            r, t = client.call("remember", {"fact": content, "entity": project,
                                            "provenance": f"benchmark dataset {Path(args.dataset).name}"})
        text = McpClient.text(r)
        ok = not (r.get("isError") or "error" in r)
        report["ingest"].append({"id": mem_id, "ok": ok, "seconds": round(t, 3), "response": text[:400]})
        return ok

    started = time.monotonic()
    for m in ([] if resumed else memories):
        store(m["content"], m["project"], m["id"])
    noise_project = next(iter(projects))
    if noise and not resumed:
        if args.system == "agent-memory":
            for i, s in enumerate(noise):
                store(s, noise_project, f"noise-{i}")
        elif args.noise_kind == "facts":
            # The same sentences as facts, through remember's batch form (10 per call), in the same project.
            t0 = time.monotonic()
            for i in range(0, len(noise), 10):
                pacer.wait()
                chunk = noise[i:i + 10]
                r, _ = client.call("remember", {"items": [{"fact": s, "entity": noise_project,
                                                           "provenance": "benchmark noise"} for s in chunk]})
                report.setdefault("noise_batches", []).append({"ok": not (r.get("isError") or "error" in r),
                                                               "response": McpClient.text(r)[:200]})
            report["noise_import"] = {"seconds": round(time.monotonic() - t0, 1)}
        else:
            # gbrain's bulk path for many notes: import a folder of markdown pages (embeddings are batched).
            folder = run_dir / "noise-pages"
            folder.mkdir(exist_ok=True)
            for i, s in enumerate(noise):
                (folder / f"noise-{i:05d}.md").write_text(f"# Note {i}\n\n{s}\n")
            client.close()
            env = {**os.environ, "HOME": str(run_dir / "home"), "VOYAGE_API_KEY": "proxy-injected"}
            t0 = time.monotonic()
            imp = subprocess.run([GBRAIN, "import", str(folder), *(["--no-embed"] if args.system == "gbrain-keyless" else [])], env=env, capture_output=True, text=True,
                                 timeout=7200)
            report["noise_import"] = {"seconds": round(time.monotonic() - t0, 1), "rc": imp.returncode,
                                      "tail": (imp.stdout + imp.stderr)[-1500:]}
            client = McpClient([GBRAIN, "serve", "--surface", "starter"], env={"HOME": str(run_dir / "home"),
                               "VOYAGE_API_KEY": "proxy-injected"}, cwd=str(run_dir),
                               stderr_path=str(run_dir / "server.stderr"))
    report["ingest_seconds"] = round(time.monotonic() - started, 1)
    if resumed:
        report = resumed
        report["resumed"] = report.get("resumed", 0) + 1
    partial.write_text(json.dumps(report, indent=1))

    def identify(text: str) -> str:
        n = norm(text)
        for key, m in by_text.items():
            if key and key in n:
                return m["id"]
        return "noise"

    def run_query(q, mode):
        if args.system == "agent-memory":
            r, t = client.call("project_search", {"project_root": roots[q["project"]], "query": q["query"]})
            items = r.get("structuredContent", {}).get("result") if r.get("structuredContent") else None
            if items is None:
                try:
                    items = json.loads(McpClient.text(r))
                    items = items.get("result", items) if isinstance(items, dict) else items
                except json.JSONDecodeError:
                    items = []
            texts = [i.get("content", "") for i in items or []]
            weak = [bool(i.get("weak_match")) for i in items or []]
            degraded = None
            raw_text = ""
        else:
            pacer.wait()
            params = {"question": q["query"]}
            if mode == "entity":
                params["entity"] = q["project"]
            r, t = client.call("recall", params)
            payload = first_json(McpClient.text(r))
            raw_text = McpClient.text(r)
            texts = [f.get("fact", "") for f in payload.get("facts", [])]
            texts += [x.get("chunk_text") or x.get("text") or x.get("title", "") for x in payload.get("results", [])]
            degraded = payload.get("facts_degraded")
            weak = [False] * len(texts)
        ids = [identify(x) for x in texts]
        mem_project = {m["id"]: m["project"] for m in memories}
        relevant = set(q["relevant"])
        first = next((i for i, x in enumerate(ids) if x in relevant), None)
        returned_mem = [x for x in ids if x != "noise"]
        return {
            "query": q["query"], "kind": q["kind"], "project": q["project"], "mode": mode,
            "relevant": sorted(relevant), "ranked": ids[:20], "returned": len(ids),
            "returned_chars": sum(len(x) for x in texts),
            "hit1": bool(relevant) and first == 0,
            "hit5": bool(relevant) and first is not None and first < 5,
            "rr": (1 / (first + 1)) if first is not None else 0.0,
            "recall_all": len(relevant & set(ids)) / len(relevant) if relevant else None,
            "tp": len(relevant & set(ids)),
            "fp": len(set(ids) - relevant),
            "leaks": sum(1 for x in returned_mem if mem_project.get(x) != q["project"]),
            "empty": len(ids) == 0,
            "weak": weak[:20],
            "seconds": round(t, 3),
            "degraded": degraded,
            "raw": raw_text[:1500],
        }

    modes = ["scoped"] if args.system == "agent-memory" else ["question", "entity"]
    done = {(q["query"], q["mode"]) for q in report["queries"]}
    for q in queries:
        for mode in modes:
            if (q["query"], mode) in done:
                continue
            report["queries"].append(run_query(q, mode))
            print(args.system, mode, q["kind"], q["query"][:50], "->", report["queries"][-1]["ranked"][:3],
                  flush=True)
            partial.write_text(json.dumps(report, indent=1))
    client.close()
    Path(args.out).write_text(json.dumps(report, indent=1))
    partial.unlink()


if __name__ == "__main__":
    main()
