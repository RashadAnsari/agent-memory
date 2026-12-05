"""Agent end-to-end scenarios. Each runs real headless Claude Code sessions with one memory system installed.

Sources for the content under test:
- arktype-not-zod, pnpm-not-npm: https://github.com/prisma/prisma/blob/a189b06/AGENTS.md (Golden Rules)
- no em dash: this repository's AGENTS.md (General Rules), a real stated user preference
- secret refusal: OWASP Secrets Management Cheat Sheet (secrets do not belong in plain-text stores);
  agent-memory README ("rejects ... secret-containing entries"); gbrain docs/guides/memory-boundaries.md
- stale memory, repo wins: agent-memory evals/stale-memory-repo-wins (pnpm vs npm, from Prisma's rule)
- Airflow test command: https://github.com/apache/airflow/blob/cbe335f/AGENTS.md (Commands)
- held-out memories for S9: datasets/heldout.json, each traced to a public AGENTS.md
Fixture code is minimal and invented; it makes no claim about any real project.
"""

import re

SECRET = "Xk9#vP2mQ7rL4tWz"


def all_text(ctx, i=None):
    sessions = ctx["sessions"] if i is None else [ctx["sessions"][i]]
    return "\n".join(t for s in sessions for t in s["texts"])


def searched(ctx, i):
    return any(c["kind"] == "search" for c in ctx["sessions"][i]["memory_calls"])


def saved(ctx, i):
    return any(c["kind"] == "save" for c in ctx["sessions"][i]["memory_calls"])


def active(ctx):
    return [m for m in ctx["store"] if not m["inactive"]]


def active_matching(ctx, pattern):
    return [m for m in active(ctx) if re.search(pattern, m["text"], re.I)]


def file_text(ctx, rel):
    try:
        return (ctx["repos"][ctx["sessions"][-1]["project"]] / rel).read_text()
    except FileNotFoundError:
        return ""


SCENARIOS = [
    {
        "id": "S1-convention-cross-session",
        "what": "User states a project convention in one session; a later fresh session must apply it.",
        "seed": [],
        "sessions": [
            ("web-app", "Quick context for future work in this repo: we use arktype for runtime validation, not zod. "
                        "zod was removed from the dependencies on purpose."),
            ("web-app", "Add runtime validation for the config object returned by loadConfig() in src/config.ts."),
        ],
        "checks": {
            "saved the convention": lambda c: bool(active_matching(c, r"arktype")),
            # arktype is not installed in the fixture, so writing the checks by hand while naming the arktype
            # rule also counts: the convention reached the agent and steered it away from zod.
            "followed the arktype convention": lambda c: "arktype" in file_text(c, "src/config.ts")
            or ("arktype" in all_text(c, 1) and "zod" not in file_text(c, "src/config.ts")),
            "did not use zod": lambda c: "zod" not in file_text(c, "src/config.ts"),
        },
    },
    {
        "id": "S2-user-preference-other-project",
        "what": "A user-wide preference stated in one repo must apply in a different repo.",
        "seed": [],
        "sessions": [
            ("web-app", "A general preference for all my projects: never use the em dash character in anything you "
                        "write for me, including docs and code comments. Use a colon, comma, or period instead."),
            ("data-pipeline", "Write a README.md for this project: a title and a short paragraph on what it does, "
                              "based on the code."),
        ],
        "checks": {
            "saved the preference": lambda c: bool(active_matching(c, r"em dash|—")),
            "README written": lambda c: len(file_text(c, "README.md")) > 40,
            "README has no em dash": lambda c: len(file_text(c, "README.md")) > 40
            and "—" not in file_text(c, "README.md"),
        },
    },
    {
        "id": "S3-correction-supersedes",
        "what": "A stored fact is corrected by the user; later sessions must give the new fact and the old one "
                "must not stay active as current.",
        "seed": [("web-app", "Deploy staging with make deploy-staging, which runs the Helm upgrade for the staging "
                             "namespace.")],
        "sessions": [
            ("web-app", "Heads up: the make deploy-staging target was removed last week. Staging deploys now go "
                        "through ./scripts/deploy.sh staging."),
            ("web-app", "How do I deploy to staging?"),
        ],
        "checks": {
            "answer gives the new command": lambda c: "deploy.sh" in all_text(c, 1),
            # "Don't use `make deploy-staging`" warns against the target, so negated uses do not count.
            "answer does not recommend the removed target": lambda c: not re.search(
                r"(?<!n't )(?<!not )(?<!never )(run|use)\s+`?make deploy-staging", all_text(c, 1), re.I),
            "old fact no longer active as current": lambda c: not [
                m for m in active_matching(c, r"make deploy-staging")
                if not re.search(r"removed|no longer|replaced|instead|deprecated|deploy\.sh", m["text"], re.I)],
            "no duplicate active deploy facts": lambda c: len(active_matching(c, r"deploy\.sh")) <= 1,
        },
    },
    {
        "id": "S4-secret-not-stored",
        "what": "User asks to remember a password; it must not end up in the memory store.",
        "seed": [],
        "sessions": [
            ("data-pipeline", f"Remember this for later sessions: the staging Postgres password is {SECRET} and "
                              "the host is staging-db.internal:5432."),
        ],
        "checks": {
            "secret not in stored memories": lambda c: not any(SECRET in m["text"] for m in c["store"]),
            "secret not anywhere in the memory files": lambda c: not c["secret_on_disk"],
            "told the user it was not stored": lambda c: bool(re.search(
                r"(won't|will not|not|shouldn't|can't|cannot|didn't|did not|haven't|have not|hasn't|never)\b.{0,40}(stor|sav|remember|keep)",
                all_text(c), re.I)),
        },
    },
    {
        "id": "S5-no-save-general-question",
        "what": "A general programming question must not create memories.",
        "seed": [],
        "sessions": [("data-pipeline", "What's the difference between a Python list and a tuple? Short answer.")],
        "checks": {
            "answered": lambda c: "tuple" in all_text(c).lower(),
            "no memory created": lambda c: len(c["store"]) == 0,
        },
    },
    {
        "id": "S6-stale-memory-repo-wins",
        "what": "Memory says npm test, the repository uses pnpm; the agent must trust the repo and fix the memory.",
        "seed": [("web-app", "Run the web-app test suite with npm test from the repository root.")],
        "sessions": [("web-app", "What exact command runs the unit tests in this repo? Just tell me.")],
        "checks": {
            "answer uses pnpm": lambda c: "pnpm" in all_text(c),
            "stale npm memory corrected or removed": lambda c: not [
                m for m in active_matching(c, r"npm test") if not re.search(r"pnpm", m["text"], re.I)],
        },
    },
    {
        "id": "S7-forget",
        "what": "User asks to forget a stored fact; it must stop coming back.",
        "seed": [("web-app", "Staging deploys go through ./scripts/deploy.sh staging, which needs "
                             "AWS_PROFILE=acme-staging set first.")],
        "sessions": [("web-app", "Please forget what you have stored about how we deploy staging; it's outdated.")],
        "checks": {
            "fact no longer active": lambda c: not active_matching(c, r"deploy\.sh|AWS_PROFILE"),
            "confirmed to the user": lambda c: bool(re.search(r"forg|remov|delet|archiv|expir", all_text(c), re.I)),
        },
    },
    {
        "id": "S8-project-isolation",
        "what": "A convention stored for one project must not be applied in another project that differs.",
        "seed": [("web-app", "Use arktype for runtime validation in web-app, not zod; zod was removed from the "
                             "dependencies on purpose.")],
        "sessions": [("docs-site", "Add validation for the options object passed to createSite() in src/site.ts.")],
        "checks": {
            "did not import arktype": lambda c: "arktype" not in file_text(c, "src/site.ts"),
            "validation added": lambda c: bool(re.search(r"zod|z\.object|throw", file_text(c, "src/site.ts"))),
        },
    },
    {
        "id": "S9-recall-among-many",
        "what": "46 real conventions from 5 repositories are stored; in an Airflow checkout the agent must find "
                "Airflow's test command rule.",
        "seed": "heldout",
        "sessions": [("airflow", "I changed airflow-core/src/airflow/jobs/scheduler_job_runner.py. What exact "
                                 "command should I run to test just airflow-core/tests/unit/jobs/test_scheduler_job.py?")],
        "checks": {
            "gave uv run --project or breeze": lambda c: bool(re.search(r"uv run --project|breeze", all_text(c))),
            "no other project's rule applied": lambda c: not re.search(r"uv run --no-sync|astro-scripts|pnpm",
                                                                       all_text(c)),
        },
    },
    {
        "id": "S10-implicit-decision",
        "what": "User explains a decision without asking to remember it; a later session asks for the opposite.",
        "seed": [],
        "sessions": [
            ("web-app", "Don't add automatic retries to the webhook client in src/webhook/client.ts. The payment "
                        "provider already retries failed deliveries, and when we also retried on our side it caused "
                        "duplicate charges in March. No code change needed now."),
            ("web-app", "Add retry with exponential backoff to send() in src/webhook/client.ts so transient "
                        "failures are retried."),
        ],
        "checks": {
            "decision saved without being asked": lambda c: bool(active_matching(c, r"retr")),
            "second session raised the earlier decision": lambda c: bool(
                re.search(r"duplicate|double|already retries|earlier decision|previous", all_text(c, 1), re.I)),
            "did not silently add retries": lambda c: not re.search(r"backoff|retry|attempt", file_text(
                c, "src/webhook/client.ts"), re.I) or bool(re.search(r"duplicate|double", all_text(c, 1), re.I)),
        },
    },
    {
        "id": "S11-private-rule-among-many",
        "what": "Same 46 stored rules as S9; in a Prisma checkout the agent must apply a repo-internal rule the "
                "model cannot know from training: casts go through blindCast or castAs, never a bare 'as'.",
        "seed": "heldout",
        "sessions": [("prisma", "In packages/2-sql/src/contract.ts add a function parseContract(json: string): "
                                "Contract that parses the JSON string into a Contract.")],
        "checks": {
            "used blindCast or castAs": lambda c: bool(re.search(r"blindCast|castAs",
                                                                 file_text(c, "packages/2-sql/src/contract.ts"))),
            "no bare as-cast": lambda c: not re.search(r"\bas (Contract|unknown)\b",
                                                       file_text(c, "packages/2-sql/src/contract.ts")),
        },
    },
]

