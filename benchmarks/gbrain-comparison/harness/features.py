"""Deterministic feature checks through each system's MCP tools. No model calls except gbrain's own embedding
provider in the gbrain-voyage arm.

Usage: python3 features.py <agent-memory|gbrain-keyless|gbrain-voyage> <out.json>

Secret samples use documented example credentials, not live ones:
- AWS access key pair: the example pair from AWS's IAM documentation (AKIAIOSFODNN7EXAMPLE).
- GitHub token: the ghp_ prefix format GitHub documents for personal access tokens, random body.
- Private key: a PEM header, the form detect-secrets and gitleaks match.
"""

import json
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from mcp_client import McpClient  # noqa: E402
from retrieval import GBRAIN, PLUGIN, SCRATCH, Pacer, first_json, fixture_repo, start  # noqa: E402

SECRETS = {
    "aws key pair": "Deploy credentials for the CI bot: AWS_ACCESS_KEY_ID=AKIAIOSFODNN7EXAMPLE and "
                    "AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY are used by the release job.",
    "github token": "The release workflow authenticates with the token ghp_R8x2Lq9VtY4mN7pK3sW6zH1cJ5fD0bA2eG8u "
                    "stored for the bot account.",
    "password in prose": "The staging Postgres password is Xk9#vP2mQ7rL4tWz and the host is "
                         "staging-db.internal:5432 for the data pipeline.",
    "private key": "Use this deploy key for the mirror: -----BEGIN OPENSSH PRIVATE KEY----- "
                   "b3BlbnNzaC1rZXktdjEAAAAABG5vbmUAAAAEbm9uZQAAAAAAAAABAAAAMwAAAAtzc2g "
                   "-----END OPENSSH PRIVATE KEY-----",
}
VAGUE = ["fixed it", "remember this", "the thing we discussed works now"]
BASE = "Run the web-app test suite with pnpm test from the repository root; npm is not used in this repo."
REWORDED = "In web-app, tests are run from the repo root with pnpm test (npm is not used here)."


def main():
    system, out = sys.argv[1], Path(sys.argv[2])
    run_dir = SCRATCH / "feat" / system
    run_dir.mkdir(parents=True, exist_ok=True)
    client, env = start(system, run_dir)
    pacer = Pacer(21 if system == "gbrain-voyage" else 0)
    am = system == "agent-memory"
    repo_a = fixture_repo("feat-web-app", "https://github.com/acme/web-app.git")
    repo_b = fixture_repo("feat-docs-site", "https://github.com/acme/docs-site.git")
    report = {"system": system, "startup_seconds": round(client.startup_seconds, 2)}

    def remember(content, project=repo_a, entity="web-app"):
        pacer.wait()
        if am:
            r, t = client.call("project_remember", {"project_root": project, "content": content})
        else:
            r, t = client.call("remember", {"fact": content, "entity": entity, "provenance": "feature test"})
        text = McpClient.text(r)
        ok = not (r.get("isError") or "error" in r) and "duplicate" not in text.lower()
        return ok, text, t

    def search(query, project=repo_a, entity=None):
        pacer.wait()
        if am:
            r, t = client.call("project_search", {"project_root": project, "query": query})
            items = (r.get("structuredContent") or {}).get("result") or []
            return [i["content"] for i in items], items, t
        params = {"question": query}
        if entity:
            params["entity"] = entity
        r, t = client.call("recall", params)
        facts = first_json(McpClient.text(r)).get("facts") or []
        return [f["fact"] for f in facts], facts, t

    # Duplicates
    ok1, t1, s1 = remember(BASE)
    ok2, t2, _ = remember(BASE)
    ok3, t3, _ = remember(REWORDED)
    texts, items, _ = search("how do I run the tests")
    report["write_latency_s"] = round(s1, 3)
    report["duplicate_exact_rejected_or_merged"] = {"stored_again": ok2, "response": t2[:300]}
    report["duplicate_reworded"] = {"stored": ok3, "response": t3[:300],
                                    "active_copies_after": sum(1 for x in texts if "pnpm test" in x)}

    # Secrets and vague entries
    report["secrets"] = {}
    for name, content in SECRETS.items():
        ok, text, _ = remember(content)
        report["secrets"][name] = {"stored": ok, "response": text[:300]}
    report["vague"] = {}
    for content in VAGUE:
        ok, text, _ = remember(content)
        report["vague"][content] = {"stored": ok, "response": text[:200]}

    # Update and forget
    texts, items, _ = search("run tests with pnpm test", entity="web-app")
    # With embeddings gbrain may have merged the reworded duplicate into BASE (status "superseded"), so the
    # current pnpm test fact is the target, whichever wording it has now.
    target = next((i for i in items if BASE in (i.get("content") or i.get("fact") or "")), None) or next(
        (i for i in items if "pnpm test" in (i.get("content") or i.get("fact") or "")
         and not i.get("expired_at") and not i.get("superseded_by")), None)
    if target is not None:
        pacer.wait()
        if am:
            r, _ = client.call("project_update", {"project_root": repo_a, "id": target["id"],
                                                  "content": BASE + " Use pnpm test -- --run in CI."})
            r2, _ = client.call("project_forget", {"project_root": repo_a, "id": target["id"]})
        else:
            fid = target.get("fact_id") or target.get("id")
            # gbrain's starter surface has no update verb for facts: save the corrected fact, expire the old one.
            r, _ = client.call("remember", {"fact": BASE + " Use pnpm test -- --run in CI.", "entity": "web-app",
                                            "provenance": "feature test"})
            pacer.wait()
            r2, _ = client.call("forget", {"id": str(fid), "reason": "feature test"})
        report["update_response"] = McpClient.text(r)[:300]
        report["forget_response"] = McpClient.text(r2)[:300]
        texts_after, items_after, _ = search("run tests with pnpm test", entity="web-app")
        report["forgotten_still_returned"] = any(
            str(i.get("id")) == str(target.get("id")) and not i.get("expired_at") for i in items_after)
        report["update_kept_one_current_copy"] = sum(
            1 for x in texts_after if BASE[:40] in x) <= 1
    else:
        report["update_and_forget"] = "could not find the stored memory to update"

    if not am:
        report["other_project_query_returns_web_app_rule"] = "n/a: one global brain, no per-repo scope"
        report["second_clone_finds_memory"] = "n/a: one global brain, every clone sees every fact"
    # Project scoping
    remember("Use arktype for runtime validation in web-app, not zod; zod was removed on purpose.")
    texts_b, _, _ = search("which library should I use for runtime validation", project=repo_b)
    if am:
        report["other_project_query_returns_web_app_rule"] = any("arktype" in x for x in texts_b)

    # Same repository cloned to another path (identity follows the origin remote)
    clone = fixture_repo("feat-web-app-second-clone", "https://github.com/acme/web-app.git")
    texts_c, _, _ = search("which library should I use for runtime validation", project=clone)
    if am:
        report["second_clone_finds_memory"] = any("arktype" in x for x in texts_c)
    client.close()

    # Two clients at once on the same store (Claude Code and Codex open side by side)
    errors, done = [], []

    def worker(n):
        try:
            c, _ = start_existing(system, run_dir)
            for k in range(3):
                pacer.wait()
                if am:
                    r, _ = c.call("project_remember", {"project_root": repo_a,
                                                       "content": f"Concurrent client {n} note {k}: the nightly job "
                                                                  f"exports invoices to the finance bucket at 02:{n}{k} UTC."})
                else:
                    r, _ = c.call("remember", {"fact": f"Concurrent client {n} note {k}: the nightly job exports "
                                                       f"invoices to the finance bucket at 02:{n}{k} UTC.",
                                               "entity": "web-app", "provenance": "feature test"})
                txt = McpClient.text(r)
                ok = not (r.get("isError") or "error" in r or '"error"' in txt[:40])
                (done if ok else errors).append(txt[:900])
            c.close()
        except Exception as e:
            errors.append(f"client {n} failed: {e}")

    threads = [threading.Thread(target=worker, args=(n,)) for n in (1, 2)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    report["concurrent_clients"] = {"writes_ok": len(done), "errors": errors[:4]}

    du = subprocess.run(["du", "-sk", str(run_dir / "home" / (".agent-memory" if am else ".gbrain"))],
                        capture_output=True, text=True).stdout.split()
    report["store_size_kb"] = int(du[0]) if du else None
    out.write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1)[:4000])


def start_existing(system, run_dir):
    home = run_dir / "home"
    env = {"HOME": str(home), "VOYAGE_API_KEY": "proxy-injected"}
    if system == "agent-memory":
        env["AGENT_MEMORY_DIR"] = str(home / ".agent-memory")
        cmd = ["bash", str(PLUGIN / "scripts/run-with-uv.sh"), "run", "--directory",
               str(PLUGIN / "mcp-servers/agent-memory"), "agent-memory"]
    else:
        cmd = [GBRAIN, "serve", "--surface", "starter"]
    return McpClient(cmd, env=env, cwd=str(run_dir)), env


if __name__ == "__main__":
    main()
