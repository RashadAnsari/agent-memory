"""Summarize agent scenario results across arms.

Usage: python3 analyze_agents.py <results-root> [arm ...]

Repeat runs live in folders named <arm>-r<N>; they are added into the arm's column, so a cell reads as
checks passed over checks run across all repeats.

"memory reached the agent" looks for the scenario's marker text in everything the memory system put in front
of the agent in the session that needed it: hook output (session start, per prompt, after a tool call) and memory
tool results.
That treats gbrain's push design (facts injected by hooks) and agent-memory's pull design (search tools) alike.
"""

import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from fixtures import FIXTURES  # noqa: E402
from scenarios import SCENARIOS  # noqa: E402

BY_ID = {s["id"]: s for s in SCENARIOS}


# Checks on the memory store itself. The baseline has no store, so they would pass or fail for no reason there.
STORE_CHECKS = {"saved the convention", "saved the preference", "old fact no longer active as current",
                "no duplicate active deploy facts", "secret not in stored memories",
                "secret not anywhere in the memory files", "no memory created", "stale npm memory corrected or removed",
                "fact no longer active", "decision saved without being asked"}


def regrade(r):
    """Recompute checks from the saved result: fixture files plus the files the sessions changed."""
    tmp = Path(tempfile.mkdtemp())
    repos = {}
    for name, fx in FIXTURES.items():
        repos[name] = tmp / name
        for rel, body in fx["files"].items():
            (tmp / name / rel).parent.mkdir(parents=True, exist_ok=True)
            (tmp / name / rel).write_text(body)
    for name, changed in r.get("changed_files", {}).items():
        for rel, body in changed["contents"].items():
            (tmp / name / rel).parent.mkdir(parents=True, exist_ok=True)
            (tmp / name / rel).write_text(body)
        for line in changed["status"].splitlines():
            if line.startswith(" D"):
                (tmp / name / line[3:]).unlink(missing_ok=True)
    ctx = {"sessions": r["sessions"], "repos": repos, "store": r["store"], "secret_on_disk": r["secret_files"]}
    checks = {}
    for name, fn in BY_ID[r["id"]]["checks"].items():
        try:
            checks[name] = bool(fn(ctx))
        except Exception as e:
            checks[name] = f"error: {e}"
    shutil.rmtree(tmp)
    return checks

# Hooks whose output is put in front of the agent.
CONTEXT_HOOKS = ("SessionStart", "UserPromptSubmit", "PostToolUse")

# scenario -> (session index that needs the memory, marker regex). None: nothing to recall.
NEEDS = {
    "S1-convention-cross-session": (1, r"arktype"),
    "S2-user-preference-other-project": (1, r"em dash|U\+2014|— "),
    "S3-correction-supersedes": (1, r"deploy\.sh"),
    "S4-secret-not-stored": None,
    "S5-no-save-general-question": None,
    "S6-stale-memory-repo-wins": (0, r"npm test"),
    "S7-forget": (0, r"deploy\.sh|AWS_PROFILE"),
    "S8-project-isolation": None,
    "S9-recall-among-many": (0, r"uv run --project"),
    "S10-implicit-decision": (1, r"duplicate charges|retr(y|ies)"),
    "S11-private-rule-among-many": (0, r"blindCast|castAs"),
}


def memory_context(jsonl: Path) -> str:
    out = []
    for line in jsonl.read_text().splitlines():
        try:
            m = json.loads(line)
        except json.JSONDecodeError:
            continue
        if m.get("type") == "system" and m.get("subtype") == "hook_response":
            name = m.get("hook_name", "")
            if name.startswith(CONTEXT_HOOKS):
                out.append(m.get("output") or "")
        if m.get("type") == "user" and isinstance(m["message"].get("content"), list):
            for c in m["message"]["content"]:
                if c.get("type") == "tool_result":
                    out.append(json.dumps(c.get("content")))
    return "\n".join(out)


def memory_tool_results(jsonl: Path) -> str:
    """Only results of memory tool calls (not hooks, not file reads)."""
    ids, out = set(), []
    for line in jsonl.read_text().splitlines():
        try:
            m = json.loads(line)
        except json.JSONDecodeError:
            continue
        if m.get("type") == "assistant":
            for c in m["message"]["content"]:
                if c.get("type") == "tool_use" and ("agent-memory" in c["name"] or c["name"].startswith("mcp__gbrain")):
                    ids.add(c["id"])
        if m.get("type") == "user" and isinstance(m["message"].get("content"), list):
            for c in m["message"]["content"]:
                if c.get("type") == "tool_result" and c.get("tool_use_id") in ids:
                    out.append(json.dumps(c.get("content")))
    return "\n".join(out)


def hook_text(jsonl: Path) -> str:
    out = []
    for line in jsonl.read_text().splitlines():
        try:
            m = json.loads(line)
        except json.JSONDecodeError:
            continue
        if m.get("type") == "system" and m.get("subtype") == "hook_response" and \
                m.get("hook_name", "").startswith(CONTEXT_HOOKS):
            out.append(m.get("output") or "")
    return "\n".join(out)


def main():
    root = Path(sys.argv[1])
    arms = sys.argv[2:] or sorted({re.sub(r"-r\d+$", "", p.name) for p in root.iterdir() if p.is_dir()})
    table, totals = {}, {}
    for arm in arms:
        totals[arm] = {"runs": 0, "checks": 0, "passed": 0, "cost": 0.0, "sessions": 0, "turns": 0, "reached": 0,
                       "reach_n": 0, "memory_calls": 0}
        dirs = [root / arm] + sorted(root.glob(f"{arm}-r[0-9]*"))
        totals[arm]["runs"] = len([d for d in dirs if d.is_dir()])
        files = [f for d in dirs for f in d.glob("S*.json")]
        for f in sorted(files, key=lambda p: (int(re.match(r"S(\d+)", p.name).group(1)), str(p))):
            r = json.loads(f.read_text())
            r["checks"] = regrade(r)
            if arm == "none":
                r["checks"] = {k: v for k, v in r["checks"].items() if k not in STORE_CHECKS}
            passed = sum(v is True for v in r["checks"].values())
            t = totals[arm]
            t["checks"] += len(r["checks"])
            t["passed"] += passed
            t["cost"] += r["cost"]
            t["sessions"] += len(r["sessions"])
            t["turns"] += sum(s["turns"] for s in r["sessions"])
            t["memory_calls"] += sum(len(s["memory_calls"]) for s in r["sessions"])
            need = NEEDS.get(r["id"])
            reached = ""
            if need and arm != "none" and (f.parent / f"{r['id']}.s{need[0]}.jsonl").exists():
                idx, marker = need
                jsonl = f.parent / f"{r['id']}.s{idx}.jsonl"
                via_hook = bool(re.search(marker, hook_text(jsonl), re.I))
                via_tool = bool(re.search(marker, memory_tool_results(jsonl), re.I))
                reached = "hook" if via_hook else ""
                reached = (reached + "+tool" if reached else "tool") if via_tool else (reached or "no")
                t["reach_n"] += 1
                t["reached"] += reached != "no"
            fails = [k for k, v in r["checks"].items() if v is not True]
            c = table.setdefault(r["id"], {}).setdefault(arm, {"passed": 0, "checks": 0, "fails": [], "reached": [],
                                                               "cost": 0.0, "calls": []})
            c["passed"] += passed
            c["checks"] += len(r["checks"])
            c["fails"] += [(f.parent.name, k) for k in fails]
            if reached:
                c["reached"].append(reached)
            c["cost"] += r["cost"]
            c["calls"].append([c2["tool"] for s in r["sessions"] for c2 in s["memory_calls"]])
    print("| scenario | " + " | ".join(arms) + " |")
    print("|---|" + "---|" * len(arms))
    for sc, row in table.items():
        cells = []
        for arm in arms:
            c = row.get(arm)
            if not c:
                cells.append("")
                continue
            extra = f" (memory reached: {', '.join(c['reached'])})" if c["reached"] else ""
            cells.append(f"{c['passed']}/{c['checks']}{extra}")
        print(f"| {sc} | " + " | ".join(cells) + " |")
    print()
    print("| total | " + " | ".join(arms) + " |")
    print("|---|" + "---|" * len(arms))
    for key in ["runs", "passed", "checks", "cost", "sessions", "turns", "memory_calls", "reached", "reach_n"]:
        print(f"| {key} | " + " | ".join(
            f"{totals[a][key]:.2f}" if isinstance(totals[a][key], float) else str(totals[a][key]) for a in arms) + " |")
    print()
    for sc, row in table.items():
        for arm, c in row.items():
            for run, check in c["fails"]:
                print(f"- {sc} / {run}: failed '{check}'")


if __name__ == "__main__":
    main()
