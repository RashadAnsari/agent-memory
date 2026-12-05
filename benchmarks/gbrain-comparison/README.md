# agent-memory vs gbrain benchmark

Compares this repository's `agent-memory` plugin with [gbrain](https://github.com/garrytan/gbrain), each installed the way its README says, on the same data and the same agent scenarios. Results and conclusions are in [REPORT.md](REPORT.md).

## What runs

| Part | What it measures | Model calls |
|------|------------------|-------------|
| `harness/retrieval.py` | Store the same memories through each system's MCP server, run the same queries, score hit@1, hit@5, MRR, missed queries, noise returned, cross-project leaks, latency | none (gbrain-voyage calls Voyage) |
| `harness/features.py` | Duplicates, secrets, vague entries, update, forget, per-project scope, clone identity, two clients at once, store size | none (gbrain-voyage calls Voyage) |
| `harness/agent_run.py` + `harness/scenarios.py` | Real headless Claude Code sessions with each system installed, graded from the final files, the memory store and the transcript | Claude Code |

## Systems

- `agent-memory` 0.2.0 (commit `c674e4a`), installed with `claude plugin marketplace add` and `claude plugin install agent-memory@agent-memory`. The `agentmem3` arm and the `agent-memory-0.3.0-*` result files are agent-memory 0.3.0 (branch `claude/agent-memory-improvements`, commit `5cf4dc3`), installed the same way; `agent_run.py agentmem3` runs it. The `agentmem4` arm and the `agent-memory-0.4.0-*` result files are agent-memory 0.4.0 (branch `claude/agent-memory-improvements`), installed the same way; `agent_run.py agentmem4` runs it. That arm seeds the held-out rules that apply to certain files with the `paths` listed for them in `datasets/heldout.json`, the way 0.4.0 asks agents to save such rules; the other arms ignore `paths`.
- gbrain `0.60.800.0` from the `stable` branch (commit `3d604f1`), installed with `bun install -g` and wired with `gbrain setup claude-code --capture`, automatic saving set to `salient` (the setting gbrain recommends). Two configurations:
  - `gbrain-voyage`: `gbrain init --pglite --embedding-model voyage:voyage-4` and `setup --providers`, gbrain's default keyed stack (Voyage embeddings plus the `rerank-3-lite` reranker).
  - `gbrain-keyless`: gbrain's default zero-key install (keyword search plus typed graph).
- `none`: Claude Code with no memory system, as a baseline for the agent scenarios.

## Data

- `datasets/heldout.json`: 46 memories from the AGENTS.md of five public repositories (Airflow, Home Assistant, Prisma, Grafana, Astro), each pinned to a commit, and 58 queries. Built for this benchmark, so neither system was tuned on it.
- `datasets/agent-memory-own.json`: a copy of agent-memory's own retrieval eval set (real sources, but agent-memory was tuned on it).
- Noise: the 3000 docstring sentences agent-memory's eval uses (`--noise 3000`).

## Reproduce

Paths in the harness point at this session's scratch folder; edit `SCRATCH`/`S` first. Then:

```bash
python3 harness/retrieval.py agent-memory datasets/heldout.json results/retrieval/agent-memory-heldout.json
python3 harness/features.py gbrain-keyless results/features/gbrain-keyless.json
python3 harness/agent_run.py agentmem <out-dir>
python3 harness/score.py results/retrieval/*.json
python3 harness/analyze_agents.py results/agents agentmem agentmem3 agentmem4 gbrainkl gbrain none
```

A Voyage key without a payment method is limited to 3 requests a minute; `VOYAGE_MIN_GAP` (default 21 s) paces gbrain-voyage to it. A retrieval run saves a checkpoint after every query and resumes from it when restarted.

`results/agents/` holds each scenario's result (checks, store, changed files, cost); folders ending in `-r2` and `-r3` are repeat runs. The full transcripts are not committed (17 MB), so `analyze_agents.py` on that folder leaves out the "memory reached" column; `results/agents/summary.md` is the table with it.
