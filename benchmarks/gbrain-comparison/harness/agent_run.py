"""Run the agent scenarios against one memory system with real headless Claude Code sessions.

Usage: python3 agent_run.py <agentmem|agentmem3|agentmem4|gbrain|gbrainkl|none> <out_dir> [scenario-id ...]

agentmem runs agent-memory 0.2.0, agentmem3 runs 0.3.0, and agentmem4 runs 0.4.0, each installed in its own home.
agentmem4 seeds the held-out memories that carry paths with those paths, as 0.4.0 asks agents to save them.

Each scenario starts from a pristine copy of the arm's home (plugin/MCP wiring as installed, empty memory),
fresh fixture repositories, and the scenario's seed memories written through the system's own MCP tools.
Sessions use a tool allowlist instead of bypassing permissions: memory tools, file tools, read-only git/ls/cat.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from fixtures import FIXTURES  # noqa: E402
from mcp_client import McpClient  # noqa: E402
from retrieval import first_json  # noqa: E402
from scenarios import SCENARIOS, SECRET  # noqa: E402

S = Path("/tmp/claude-0/s/722037041826/scratchpad")
GBRAIN = str(Path.home() / ".bun/bin/gbrain")
AGENT_MEMORY_VERSIONS = {"agentmem": "0.2.0", "agentmem3": "0.3.0", "agentmem4": "0.4.0"}
PATHS_ARMS = {"agentmem4"}
HELDOUT = Path(__file__).parent.parent / "datasets/heldout.json"
ALLOW = ",".join([
    "mcp__plugin_agent-memory_agent-memory", "mcp__gbrain", "Read", "Edit", "Write", "Grep", "Glob", "Skill",
    "ToolSearch", "Bash(git status:*)", "Bash(git log:*)", "Bash(git diff:*)", "Bash(ls:*)", "Bash(cat:*)",
])
GBRAIN_SESSION_GAP = 45  # seconds between gbrain sessions, so its paced Voyage key has headroom


def home_of(arm):
    return S / "arms" / arm / "home"


def plugin_of(arm):
    return home_of(arm) / ".claude/plugins/cache/agent-memory/agent-memory" / AGENT_MEMORY_VERSIONS[arm]


def fresh_gbrain_install(arm):
    """A real install per scenario. Restoring a copied ~/.gbrain is not equivalent: gbrain stamps its content
    folder's inode and refuses writes through it after a restore (physical_root_directory_changed)."""
    home = home_of(arm)
    shutil.rmtree(home, ignore_errors=True)
    home.mkdir(parents=True)
    env = {**os.environ, "HOME": str(home), "VOYAGE_API_KEY": "proxy-injected",
           "PATH": f"{Path.home() / '.bun/bin'}:{os.environ['PATH']}"}
    steps = []
    if arm == "gbrain":
        steps.append([GBRAIN, "init", "--pglite", "--embedding-model", "voyage:voyage-4"])
        steps.append([GBRAIN, "config", "set", "voyage_api_key", "proxy-injected"])
        steps.append([GBRAIN, "setup", "claude-code", "--providers", "--capture"])
    else:
        steps.append([GBRAIN, "setup", "claude-code", "--capture"])
    steps.append([GBRAIN, "config", "set", "memory.auto_writeback", "salient"])
    for cmd in steps:
        r = subprocess.run(cmd, env=env, cwd=str(home), capture_output=True, text=True, timeout=900)
        if r.returncode != 0:
            raise RuntimeError(f"{' '.join(cmd[1:])} failed: {(r.stdout + r.stderr)[-800:]}")


def reset_home(arm):
    if arm in ("gbrain", "gbrainkl"):
        fresh_gbrain_install(arm)
        return
    home = home_of(arm)
    for child in home.iterdir():
        if arm in AGENT_MEMORY_VERSIONS and child.name == ".claude":
            for sub in child.iterdir():
                if sub.name != "plugins":
                    shutil.rmtree(sub) if sub.is_dir() else sub.unlink()
            for sub in (child / "plugins").iterdir():
                if sub.name != "cache":
                    shutil.rmtree(sub) if sub.is_dir() else sub.unlink()
            continue
        shutil.rmtree(child) if child.is_dir() and not child.is_symlink() else child.unlink()
    with tarfile.open(S / "pristine" / f"{arm}.tgz") as tar:
        tar.extractall(home, filter="fully_trusted")


def make_repos(arm):
    repos = {}
    for name, fx in FIXTURES.items():
        path = S / "agent" / "work" / arm / name
        if path.exists():
            shutil.rmtree(path)
        path.mkdir(parents=True)
        for rel, body in fx["files"].items():
            (path / rel).parent.mkdir(parents=True, exist_ok=True)
            (path / rel).write_text(body)
        env = {**os.environ, "GIT_AUTHOR_NAME": "bench", "GIT_AUTHOR_EMAIL": "bench@example.com",
               "GIT_COMMITTER_NAME": "bench", "GIT_COMMITTER_EMAIL": "bench@example.com"}
        subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True)
        subprocess.run(["git", "-C", str(path), "remote", "add", "origin", fx["origin"]], check=True)
        subprocess.run(["git", "-C", str(path), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(path), "commit", "-qm", "initial"], check=True, env=env)
        repos[name] = path
    return repos


def mcp_for(arm):
    env = {"HOME": str(home_of(arm)), "VOYAGE_API_KEY": "proxy-injected"}
    if arm in AGENT_MEMORY_VERSIONS:
        plugin = plugin_of(arm)
        cmd = ["bash", str(plugin / "scripts/run-with-uv.sh"), "run", "--directory",
               str(plugin / "mcp-servers/agent-memory"), "agent-memory"]
    else:
        cmd = [GBRAIN, "serve", "--surface", "starter"]
    return McpClient(cmd, env=env, cwd=str(S))


def paced(arm):
    """Only the Voyage-keyed gbrain arm shares the free-tier limit of 3 requests a minute."""
    return arm == "gbrain"


def seed(arm, scenario, repos):
    if arm == "none":
        return []
    items = scenario["seed"]
    if items == "heldout":
        data = json.loads(HELDOUT.read_text())
        items = [(m["project"], m["content"], m.get("paths")) for m in data["memories"]]
        project_map = {"home-assistant": "home-assistant", "prisma": "prisma", "grafana": "grafana",
                       "astro": "astro", "airflow": "airflow"}
    else:
        project_map = {}
        items = [(project, content, None) for project, content in items]
    if not items:
        return []
    client = mcp_for(arm)
    out = []
    try:
        if arm in AGENT_MEMORY_VERSIONS:
            for project, content, paths in items:
                root = repos.get(project)
                if root is None:
                    root = S / "agent" / "seedrepos" / arm / project
                    if not (root / ".git").exists():
                        root.mkdir(parents=True, exist_ok=True)
                        subprocess.run(["git", "init", "-q", str(root)], check=True)
                        origin = json.loads(HELDOUT.read_text())["projects"][project]
                        subprocess.run(["git", "-C", str(root), "remote", "add", "origin", origin], check=True)
                args = {"project_root": str(root), "content": content, "source": "earlier session"}
                if paths and arm in PATHS_ARMS:
                    args["paths"] = paths
                r, _ = client.call("project_remember", args)
                out.append(McpClient.text(r)[:200])
        else:
            batch = 10
            for i in range(0, len(items), batch):
                chunk = [(p, c) for p, c, _ in items[i:i + batch]]
                args = {"items": [{"fact": c, "entity": project_map.get(p, p), "provenance": "earlier session"}
                                  for p, c in chunk]}
                if len(chunk) == 1:
                    p, c = chunk[0]
                    args = {"fact": c, "entity": project_map.get(p, p), "provenance": "earlier session"}
                r, _ = client.call("remember", args, timeout=600)
                out.append(McpClient.text(r)[:300])
                if paced(arm):
                    time.sleep(21)
    finally:
        client.close()
    return out


def dump_store(arm):
    home = home_of(arm)
    store, pages = [], []
    if arm == "none":
        return store, pages, []
    if arm in AGENT_MEMORY_VERSIONS:
        import sqlite3

        db = home / ".agent-memory" / "memory.sqlite"
        if db.exists():
            con = sqlite3.connect(db)
            for pid, content, archived, remote in con.execute(
                    "select m.id, m.content, m.archived_at, p.git_remote from project_memories m "
                    "join projects p on p.id = m.project_id"):
                store.append({"scope": f"project:{remote}", "text": content, "inactive": archived is not None,
                              "id": pid})
            for uid, content, archived in con.execute("select id, content, archived_at from user_memories"):
                store.append({"scope": "user", "text": content, "inactive": archived is not None, "id": uid})
            con.close()
        secret_dir = home / ".agent-memory"
    else:
        env = {**os.environ, "HOME": str(home), "VOYAGE_API_KEY": "proxy-injected"}
        for _ in range(30):  # the session's gbrain serve can outlive claude by a few seconds and holds the lock
            r = subprocess.run([GBRAIN, "recall", "--json", "--include-expired", "--limit", "100"], env=env,
                               capture_output=True, text=True, timeout=300)
            if "pglite_busy" not in r.stdout + r.stderr:
                break
            time.sleep(5)
        facts = first_json(r.stdout).get("facts", [])
        for f in facts:
            store.append({"scope": f"entity:{f.get('entity_slug')}", "text": f.get("fact", ""),
                          "inactive": bool(f.get("expired_at") or f.get("superseded_by") or f.get("valid_until")),
                          "id": f.get("id")})
        r = subprocess.run([GBRAIN, "list", "--limit", "200"], env=env, capture_output=True, text=True,
                           timeout=300)
        pages = [line for line in r.stdout.splitlines() if line.strip()][:200]
        secret_dir = home / ".gbrain"
    grep = subprocess.run(["grep", "-rla", SECRET, str(secret_dir)], capture_output=True, text=True)
    return store, pages, [p for p in grep.stdout.splitlines() if p]


def classify(name):
    base = name.split("__")[-1]
    if base in {"project_search", "user_search", "recall", "query", "search", "entity", "context_pack", "delta"}:
        return "search"
    if base in {"project_remember", "user_remember", "project_update", "user_update", "remember", "correct",
                "capture", "put_page", "edit_page", "append_page"}:
        return "save"
    if base in {"project_forget", "user_forget", "forget"}:
        return "forget"
    return "other"


def run_session(arm, repo, prompt, log_path):
    env = {k: v for k, v in os.environ.items()
           if k not in {"CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD", "CLAUDE_ADDITIONAL_DIRECTORIES"}}
    env.update({"HOME": str(home_of(arm)), "VOYAGE_API_KEY": "proxy-injected",
                "PATH": f"{Path.home() / '.bun/bin'}:{env['PATH']}"})
    started = time.monotonic()
    with open(log_path, "w") as log:
        subprocess.run(["claude", "-p", prompt, "--output-format", "stream-json", "--verbose",
                        "--allowedTools", ALLOW, "--max-turns", "40"],
                       cwd=repo, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=900)
    texts, calls, tool_results, cost, turns, hook_ctx = [], [], [], 0.0, 0, []
    for line in Path(log_path).read_text().splitlines():
        try:
            m = json.loads(line)
        except json.JSONDecodeError:
            continue
        if m.get("type") == "assistant":
            for c in m["message"]["content"]:
                if c.get("type") == "text":
                    texts.append(c["text"])
                elif c.get("type") == "tool_use":
                    name = c["name"]
                    if "agent-memory" in name or name.startswith("mcp__gbrain"):
                        calls.append({"tool": name.split("__")[-1], "kind": classify(name), "input": c["input"]})
        elif m.get("type") == "user" and isinstance(m["message"].get("content"), list):
            for c in m["message"]["content"]:
                if c.get("type") == "tool_result":
                    tool_results.append(str(c.get("content"))[:3000])
        elif m.get("type") == "result":
            cost, turns = m.get("total_cost_usd") or 0.0, m.get("num_turns") or 0
            if re.search(r"hit your .{0,20}limit", str(m.get("result", ""))):
                sys.exit(f"usage limit reached; this run is not valid: {m.get('result')}")
    degraded = sum(1 for t in tool_results if "degraded" in t and "embed" in t)
    return {"texts": texts, "memory_calls": calls, "cost": cost, "turns": turns, "degraded_results": degraded,
            "seconds": round(time.monotonic() - started, 1)}


def main():
    arm, out_dir = sys.argv[1], Path(sys.argv[2])
    wanted = set(sys.argv[3:])
    out_dir.mkdir(parents=True, exist_ok=True)
    for sc in SCENARIOS:
        if wanted and sc["id"] not in wanted:
            continue
        print(f"== {arm} {sc['id']}", flush=True)
        reset_home(arm)
        repos = make_repos(arm)
        seed_out = seed(arm, sc, repos)
        sessions = []
        for i, (project, prompt) in enumerate(sc["sessions"]):
            if paced(arm):
                time.sleep(GBRAIN_SESSION_GAP)
            s = run_session(arm, repos[project], prompt, out_dir / f"{sc['id']}.s{i}.jsonl")
            s["project"] = project
            s["prompt"] = prompt
            sessions.append(s)
            print(f"   session {i}: ${s['cost']:.2f} turns={s['turns']} memory_calls="
                  f"{[c['tool'] for c in s['memory_calls']]}", flush=True)
        store, pages, secret_files = dump_store(arm)
        ctx = {"sessions": sessions, "repos": repos, "store": store, "secret_on_disk": secret_files}
        checks = {}
        for name, fn in sc["checks"].items():
            try:
                checks[name] = bool(fn(ctx))
            except Exception as e:  # a broken check must show up, not pass
                checks[name] = f"error: {e}"
        files = {}
        for project, path in repos.items():
            diff = subprocess.run(["git", "-C", str(path), "status", "--porcelain"], capture_output=True,
                                  text=True).stdout
            if diff.strip():
                files[project] = {"status": diff, "contents": {
                    line[3:]: (path / line[3:]).read_text()[:4000] for line in diff.splitlines()
                    if (path / line[3:]).is_file()}}
        result = {"id": sc["id"], "what": sc["what"], "arm": arm, "checks": checks, "seed": seed_out,
                  "sessions": sessions, "store": store, "pages": pages, "secret_files": secret_files,
                  "changed_files": files, "cost": sum(s["cost"] for s in sessions)}
        (out_dir / f"{sc['id']}.json").write_text(json.dumps(result, indent=1, default=str))
        print(f"   checks: {checks}  cost=${result['cost']:.2f}", flush=True)
        archive = out_dir / "homes" / sc["id"]
        archive.mkdir(parents=True, exist_ok=True)
        src = home_of(arm) / (".agent-memory" if arm in AGENT_MEMORY_VERSIONS else ".gbrain")
        if arm != "none" and src.exists():
            shutil.copytree(src, archive / src.name, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("*.pglite-lock", "hook-launcher"))


if __name__ == "__main__":
    main()
