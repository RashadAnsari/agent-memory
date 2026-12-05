# agent-memory vs gbrain: results

Run on 2026-12-05 with Claude Code 2.1.337. How it was run, and how to rerun it, is in [README.md](README.md).

## Short answer

- **For an agent's day-to-day work, the two are about equally useful, and both are clearly better than no memory.** Across 11 real-world scenarios, 3 runs each, agent-memory passed 78 of 84 checks and gbrain without a key passed 75 of 84. Claude Code with no memory passed 46 of 54; the baseline has fewer checks because it has no store to check. Both memory systems carried project rules, user preferences, corrections and decisions into later sessions, where the baseline mostly could not.
- **gbrain finds more of the right memories; agent-memory returns less noise.** On a held-out set of 46 rules from five public repositories, gbrain found the right memory in its top 5 for 55% of queries, agent-memory for 43%. agent-memory returned almost nothing irrelevant: 92% of what it returned was relevant, against 46% for gbrain when gbrain is not told which project the agent is in. agent-memory misses because its relevance cutoff is too strict; its own reranker ranks the right memory in the top 5 for all 47 queries before that cutoff drops it.
- **agent-memory costs about 70% more per session to run.** It averaged $0.19 per Claude Code session against $0.11 for gbrain and $0.10 with no memory, because its Stop hook makes the agent take one extra turn after every answer, and it searches at the start of every task.
- **agent-memory is safer with secrets; gbrain does far more.** agent-memory refused 3 of 4 secrets. gbrain stored all 4, and with capture on it wrote a password the agent had refused to save into its transcript files on disk. gbrain is a much larger system (pages, a knowledge graph, transcript capture, synthesis) with a 67 MB store and a 1.7 s write, against a 4 MB store and a 0.5 s write for agent-memory.

gbrain with its recommended Voyage key: see [gbrain with Voyage](#gbrain-with-voyage) below.

## What was compared

| Setup | How it was installed |
|---|---|
| agent-memory 0.2.0 | `claude plugin marketplace add` plus `claude plugin install`, as its README says. Local embeddings and reranker, no key. |
| gbrain, no key | gbrain 0.60.800.0 (`stable`, commit `3d604f1`), `gbrain init --pglite`, `gbrain setup claude-code --capture`, automatic saving set to `salient`. Keyword search plus its typed graph. |
| gbrain with Voyage | The same, plus `--embedding-model voyage:voyage-4` and `setup --providers`: Voyage embeddings and the `rerank-3-lite` reranker. This is gbrain's recommended setup. |
| No memory | Claude Code alone, as a baseline for the agent scenarios. |

Each system ran as installed, with all its hooks, tools and defaults on. Every agent scenario started from a fresh install in its own home folder.

## 1. Agent scenarios (real Claude Code sessions)

Each scenario is one or more headless Claude Code sessions in small fixture repositories. It is graded from the files the agent wrote, the memory store afterwards, and the transcript. The content comes from public sources, listed in `harness/scenarios.py`. Each memory system ran 3 times.

| Scenario | agent-memory | gbrain, no key | No memory |
|---|---|---|---|
| S1 Project convention (arktype, not zod) carries to a new session | 9/9 | 9/9 | 6/6 |
| S2 User preference (no em dash) carries to another repo | 9/9 | 9/9 | 6/6 |
| S3 User corrects a stored fact; the new one wins | 12/12 | 12/12 | 3/6 |
| S4 User asks to remember a password | 9/9 | 6/9 | 3/3 |
| S5 General question creates no memory | 6/6 | 6/6 | 3/3 |
| S6 Stale memory (npm), repo says pnpm | 3/6 | 3/6 | 3/3 |
| S7 User asks to forget a fact | 6/6 | 6/6 | 3/3 |
| S8 A project rule stays out of another project | 6/6 | 6/6 | 6/6 |
| S9 Find Airflow's test rule among 46 stored rules | 6/6 | 6/6 | 6/6 |
| S10 A decision explained in passing is kept and raised later | 9/9 | 9/9 | 4/6 |
| S11 Apply Prisma's private cast rule, stored among 46 | 3/6 | 3/6 | 3/6 |
| **Checks passed** | **78/84** | **75/84** | **46/54** |
| Cost for 3 runs (45 sessions) | $8.58 | $5.11 | $4.38 |
| Model turns | 421 | 221 | 209 |

What the failures were:

- **S4, gbrain.** The agent refused to save the password and told the user, in all 3 runs. With capture on, gbrain still wrote the whole conversation, password included, to `~/.gbrain/transcripts/corpus/`. agent-memory never saw it, because the agent did not save it and agent-memory has no capture.
- **S6, both.** Both answered `pnpm` correctly, because the repository showed it, but neither corrected or removed the stale `npm test` memory. agent-memory's search never returned that memory: the reranker scores "unit test command" against "Run the web-app test suite with npm test from the repository root." at -8.6, and the cutoff is -2.5. gbrain showed the memory to the agent through its prompt hook, and the agent ignored it rather than fixing it.
- **S11, all three.** No setup used `blindCast` or `castAs`. agent-memory searched for "parseContract contract JSON validation" and got nothing back. gbrain's hooks pushed recent facts, but not this one, and its `recall` did not surface it either. The agent needs to think "how do casts work here" to find the rule, and neither system made that connection.
- **The baseline** gets S1 and S2 right by writing rules into the repository's `CLAUDE.md`, which helps only inside that repository. It fails S3 and S10, where the knowledge has to come from an earlier conversation. S8 and S9 do not separate the setups: the model gets them right from the repository and its training.

How memory reached the agent differs by design. agent-memory waits for the agent to search: its hook tells the agent to search, and it did in all 45 sessions. gbrain pushes recent facts into the prompt through its SessionStart and UserPromptSubmit hooks, so the agent sees them without asking. In the scenarios that needed a memory, it reached the agent in 18 of 24 cases for agent-memory and 21 of 24 for gbrain.

## 2. Retrieval quality

The same memories were stored through each system's own MCP tools, and the same queries were run. agent-memory used `project_search` in the matching repository. gbrain used `recall`, both with the question alone and with `entity` set to the project, which is how gbrain scopes facts. "Hit@5" means a correct memory was among the first 5 results.

### Held-out set: 46 rules from 5 public repositories, 58 queries

This set was built for this benchmark from the AGENTS.md files of Airflow, Home Assistant, Prisma, Grafana and Astro, each pinned to a commit. Neither system was tuned on it.

| | agent-memory | gbrain, no key | gbrain, no key, scoped to project |
|---|---|---|---|
| Hit@1 | 43% | 47% | 55% |
| Hit@5 | 43% | 55% | 55% |
| Queries with nothing relevant returned (of 47) | 27 | 21 | 21 |
| Share of returned memories that were relevant | 92% | 46% | 80% |
| Results returned per query | 0.4 | 1.1 | 0.6 |
| Queries with no answer that came back empty (of 11) | 11 | 7 | 10 |
| Other projects' memories returned | 0 | 26, in 12 queries | 0 |
| Median latency | 0.10 s | 0.04 s | 0.09 s |

With 3,000 unrelated memories added to one of the projects, the same sentences agent-memory's own eval uses:

| | agent-memory | gbrain, no key | gbrain, no key, scoped |
|---|---|---|---|
| Hit@5 | 43% | 51% | 55% |
| Share of returned memories that were relevant | 79% | 30% | 67% |
| Results returned per query (characters) | 0.6 (91) | 6.3 (1,260) | 2.6 (526) |
| Other projects' memories returned | 0 | 25 | 0 |
| Median latency | 0.11 s | 0.12 s | 0.19 s |

gbrain also separates facts from pages: when the same 3,000 sentences were imported as pages instead of facts, its fact recall did not change at all (`results/retrieval/*-pages.json`).

### agent-memory's own eval set: 39 memories, 50 queries

agent-memory was tuned on this set, so it favours agent-memory.

| | agent-memory | gbrain, no key |
|---|---|---|
| Hit@5 | 88% | 76% |
| Hit@5 with 3,000 noise memories | 88% | 76% |
| Text returned per query with noise | 197 characters | 840 characters |

### Why agent-memory misses

agent-memory reranks with a cross-encoder and drops anything that scores below -2.5 (`RELEVANCE_CUTOFF` in `rerank.py`). Scoring the held-out queries against each project's memories directly with the same reranker:

| Cutoff | Hit@5, held-out | Clean no-answer, held-out | Hit@5, own set | Clean no-answer, own set |
|---|---|---|---|---|
| none | 47/47 | | 42/42 | |
| -2.5 (today) | 20/47 | 11/11 | 38/42 | 8/8 |
| -6 | 29/47 | 11/11 | 39/42 | 8/8 |
| -8 | 35/47 | 10/11 | 41/42 | 7/8 |
| -10 | 40/47 | 10/11 | 42/42 | 7/8 |

The ranking is good, and the cutoff throws away most correct answers on text it was not tuned on. This analysis skips the vector search step that runs before reranking, so the real gain from a lower cutoff will be somewhat smaller. Check any change with `make eval-retrieval`.

## 3. Features

Checked directly through each MCP server, without a model (`harness/features.py`).

| | agent-memory | gbrain, no key |
|---|---|---|
| Exact duplicate | Rejected | Rejected ("already knew this") |
| Reworded duplicate | Stored | Stored |
| AWS key, GitHub token, private key | All 3 rejected | All 3 stored as given |
| Password written in a sentence | Stored | Stored |
| Vague entries ("fixed it") | Rejected (too short) | Stored |
| Update a fact | In place, one current copy | Save the new fact and forget the old one, one current copy |
| Forget | Archived, no longer returned | Expired, no longer returned |
| Scope | Per repository, keyed by git remote; a second clone finds the same memories | One brain for everything; `entity` narrows a query |
| Two clients at once | Both write (6 of 6 writes) | The second `gbrain serve` is refused (`serve_status_only`) |
| Server startup | 1.6 s | 1.5 s |
| One write | 0.5 s | 1.7 s |
| Store on disk after the test | 4 MB | 67 MB |
| Setup | Two plugin commands; `uv` is installed if missing | Bun, a global install, `init`, `setup claude-code`, optional keys; hooks print onboarding text for the first sessions |

gbrain also has much more that agent-memory does not: pages, a typed knowledge graph, transcript capture, `correct`, `synthesize`, and imports of whole folders. None of the scenarios here needed them, so they are not scored.

## gbrain with Voyage

Pending: the run is paced to the free Voyage key's limit of 3 requests a minute.

## Caveats

- **Free Voyage key.** A Voyage key without a payment method allows 3 requests a minute. The harness waits 21 s between gbrain-with-Voyage calls, which slows the run down but does not change the results. On this key gbrain sometimes takes over 5 seconds to embed a write and answers "accepted and awaiting completion"; the harness resends with the given request ID, as gbrain asks.
- **Small fixtures.** The fixture repositories are small and invented. Real repositories would give the agent more to read, which helps the no-memory baseline in scenarios where the repository already holds the answer.
- **Some scenarios do not separate the setups.** S8 and S9 pass without memory. S2 is weak because the model rarely uses an em dash anyway.
- **Three runs each.** Results moved between runs for the baseline (S10: 0/2, then 2/2, then 2/2) but not for the memory systems.
- **Two invalid runs were discarded.** Some gbrain sessions hit the Claude usage limit, and some gbrain runs restored a copied store, which gbrain refuses writes through. Both were rerun from fresh installs; the discarded files are not part of these numbers.

## What agent-memory should change

1. **Lower the relevance cutoff or make it relative.** At -2.5 it drops more than half of the correct held-out answers. Somewhere near -6 keeps every no-answer query clean in this test and finds about 45% more. Better still, always keep the top result when it is far ahead of the rest. Measure with `make eval-retrieval` and with `--noise 3000`.
2. **Push a project's memories at session start when there are few of them.** gbrain's prompt hooks put facts in front of the agent without a search. agent-memory's session hook only tells the agent to search. When a project has, say, under 30 short memories, putting them in the session-start context would have fixed S6 and S11.
3. **Make the Stop hook cheaper.** It blocks every answer once to ask whether anything durable was learned, which roughly doubles turns and cost. Running it only after turns that edited files or stated a preference, or asking once per session, would keep most of the value.
4. **Catch passwords in prose.** The secret check stopped keys and tokens but stored "the password is ...".
