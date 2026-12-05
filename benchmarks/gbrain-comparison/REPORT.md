# agent-memory vs gbrain: results

Run on 2026-12-05 with Claude Code 2.1.337. How it was run, and how to rerun it, is in [README.md](README.md).

## Short answer

- **For an agent's day-to-day work, the two are about equally useful, and both are clearly better than no memory.** Across 11 real-world scenarios, 3 runs each, agent-memory passed 78 of 84 checks and gbrain without a key passed 75 of 84. gbrain with its recommended Voyage key passed 25 of 28 in one run. Claude Code with no memory passed 46 of 54; the baseline has fewer checks because it has no store to check. Both memory systems carried project rules, user preferences, corrections and decisions into later sessions. The baseline managed that only inside the same repository, by writing rules into its `CLAUDE.md`.
- **gbrain finds more of the right memories; agent-memory returns less noise.** On a held-out set of 46 rules from five public repositories, gbrain with Voyage found the right memory in its top 5 for 72% of queries, gbrain without a key for 55%, and agent-memory for 43%. agent-memory returned almost nothing irrelevant: 92% of what it returned was relevant, against 46% for gbrain when gbrain is not told which project the agent is in. agent-memory misses because its relevance cutoff is too strict; its own reranker ranks the right memory in the top 5 for all 47 queries before that cutoff drops it.
- **agent-memory costs about 70% more per session to run.** It averaged $0.19 per Claude Code session against $0.11 for gbrain without a key, $0.15 for gbrain with Voyage and $0.10 with no memory, because its Stop hook makes the agent take one extra turn after every answer, and it searches at the start of every task.
- **agent-memory is safer with secrets; gbrain does far more.** agent-memory refused 3 of 4 secrets. gbrain stored all 4, and with capture on it wrote a password the agent had refused to save into its transcript files on disk. gbrain is a much larger system (pages, a knowledge graph, transcript capture, synthesis) with a 67 MB store and a 1 to 2 s write, against a 4 MB store and a 0.5 s write for agent-memory. Only one client can open a gbrain store at a time; agent-memory serves several at once.

## Update: agent-memory 0.3.0

After this benchmark, agent-memory 0.3.0 changed four things the results pointed at: search keeps the best match when it scores at least -5 (further matches still need -1, where 0.2.0 used one cutoff of -2.5 for all); the Stop hook asks its "did you learn anything durable?" question only after a turn that edited files or ran commands and saved nothing; a password or key written in a sentence is rejected; and a save that reads much like an existing memory is stored and reported back so the agent can merge them. 0.3.0 was installed the same way as 0.2.0, from its branch, and rerun on the same data and scenarios. gbrain and the baseline were not rerun.

| | 0.2.0 | 0.3.0 |
|---|---|---|
| Held-out set: right memory found (top 5) | 20 of 47 (43%) | 28 of 47 (60%) |
| Held-out set: share of returned memories that were relevant | 92% | 100% |
| Held-out set with 3000 unrelated memories: right memory found | 20 of 47 (43%) | 26 of 47 (55%) |
| Held-out set with 3000 unrelated memories: relevant share | 79% | 82% |
| Own eval set: right memory found (no noise / 3000 noise) | 37 / 37 of 42 | 38 / 37 of 42 |
| Own eval set: relevant share (no noise / 3000 noise) | 78% / 62% | 88% / 70% |
| Queries with no stored answer that returned nothing | all | all |
| Secrets refused | 3 of 4 | 4 of 4 |
| Agent scenarios: checks passed (3 runs) | 78 of 84 | 78 of 84 |
| Agent scenarios: cost of 45 sessions | $8.58 | $6.46 (25% less) |
| Cost per session, and above the no-memory baseline ($0.10) | $0.19, +$0.09 | $0.14, +$0.05 |
| Sessions where the Stop hook added a turn | 45 of 45 | 20 of 45 |
| Agent turns | 421 | 403 |

What this shows:

- **Search finds more without returning more noise.** On the held-out set, which neither version was tuned on, 8 more queries found the right memory and nothing irrelevant was returned. gbrain with Voyage still finds more (72%), and gbrain without a key is now behind (55% against 60%).
- **The agent scenarios pass the same checks at a quarter less cost.** Memory still reached the agent in the same scenarios, apart from one run noted below; S6 (stale memory) and S11 (one rule among many) fail in both versions for the reasons in section 1. agent-memory still costs more than gbrain without a key ($0.11 per session); it made 136 memory calls over the 45 sessions, against 50 for gbrain without a key, which puts memory in front of the agent through hooks instead.
- **One grading fix.** The S3 check "answer does not recommend the removed target" counted "Don't use `make deploy-staging`" as recommending it. The check now skips negated uses; regrading changed no other result in any setup.
- **One run to note.** In one 0.3.0 S2 run the agent's search for the user's style preference came back empty: that run's memory did not mention READMEs and scored -5.05 against the query "README documentation writing style", so 0.2.0's stricter cutoff would have missed it too. The run still passed its checks.

Result files: `results/retrieval/agent-memory-0.3.0-*.json`, `results/features/agent-memory-0.3.0.json`, `results/agents/agentmem3*`.

## Update: agent-memory 0.4.0

0.4.0 targets the two scenarios that failed in every setup: S6 (correcting a stale memory) and S11 (one rule among many). Three changes:

- **Weak match.** When no memory passes the relevance cutoff, search returns the closest memory marked `weak_match: true`. It does this only if the reranker's best memory is also the closest by embedding and scores at least -10.
- **Question-style searches.** Tool descriptions, the session-start text and the skills ask agents to search with a short plain-word question that includes the exact names from the task, and to correct a memory the repository contradicts.
- **Rules for specific files.** A project memory can carry file patterns (`paths`, such as `packages/**/*.ts`). When the agent reads or edits a matching file, a hook shows the rule, once per turn.

The `agentmem4` arm seeds the held-out rules that name certain files with the `paths` listed in `datasets/heldout.json`, the way 0.4.0 asks agents to save such rules. Everything else matches the 0.3.0 run.

| | 0.3.0 | 0.4.0 |
|---|---|---|
| Held-out set: right memory found (top 5) | 28 of 47 (60%) | 38 of 47 (81%) |
| Held-out set: share of returned memories that were relevant | 100% | 95% |
| Held-out set with 3000 unrelated memories: right memory found | 26 of 47 (55%) | 34 of 47 (72%) |
| Held-out set with 3000 unrelated memories: relevant share | 82% | 82% |
| Held-out weak matches that were right (no noise / 3000 noise) | | 10 of 12 / 8 of 10 |
| Own eval set: right memory found (no noise / 3000 noise) | 38 / 37 of 42 | 40 / 37 of 42 |
| Own eval set: relevant share (no noise / 3000 noise) | 88% / 70% | 89% / 70% |
| Queries with no stored answer that returned nothing | all | all but 1 of 11 held-out |
| Secrets refused | 4 of 4 | 4 of 4 |
| Agent scenarios: checks passed (3 runs) | 78 of 84 | 81 of 84 |
| Agent scenarios: needed memory reached the agent | 17 of 24 | 24 of 24 |
| Agent scenarios: cost of 45 sessions | $6.46 | $6.24 |
| Agent turns | 403 | 360 |
| Memory tool calls | 136 | 123 |

What this shows:

- **S6 now passes in all 3 runs.** The agent searched "How do I run the unit tests?", found the old npm memory as a normal match, saw that the repository uses pnpm and corrected the memory with `project_update`. The question form fixed it, not the weak match: 0.3.0's keyword query "unit test command" scored below the cutoff.
- **S11: the rule reached the agent in all 3 runs, and the check still fails.** When the agent read `packages/2-sql/src/contract.ts`, the hook showed the four Prisma rules stored for that path. The agent applied them: it validated with arktype (another stored Prisma rule) and wrote no cast at all. No 0.3.0 run did either. The check "used blindCast or castAs" fails because the task needs no cast. No setup passed it in any run, so it cannot tell setups apart. The check was left as it is.
- **Weak matches were wrong twice on the held-out set.** "serve the built dist folder locally" returned an unrelated rule, and "install a dependency with npm", which has no stored answer, returned one. Both come back marked `weak_match`, and the agent is told to check them before using them.
- **One grading fix.** "Memory reached the agent" now also counts hook output after a tool call (`PostToolUse`), where 0.4.0 shows the rules for a file. No result of any other setup changed.

Result files: `results/retrieval/agent-memory-0.4.0-*.json`, `results/features/agent-memory-0.4.0.json`, `results/agents/agentmem4*`.

## What was compared

| Setup | How it was installed |
|---|---|
| agent-memory 0.2.0 | `claude plugin marketplace add` plus `claude plugin install`, as its README says. Local embeddings and reranker, no key. |
| gbrain, no key | gbrain 0.60.800.0 (`stable`, commit `3d604f1`), `gbrain init --pglite`, `gbrain setup claude-code --capture`, automatic saving set to `salient`. Keyword search plus its typed graph. |
| gbrain with Voyage | The same, plus `--embedding-model voyage:voyage-4` and `setup --providers`: Voyage embeddings and the `rerank-3-lite` reranker. This is gbrain's recommended setup. |
| No memory | Claude Code alone, as a baseline for the agent scenarios. |

Each system ran as installed, with all its hooks, tools and defaults on. Every agent scenario started from a fresh install in its own home folder.

## 1. Agent scenarios (real Claude Code sessions)

Each scenario is one or more headless Claude Code sessions in small fixture repositories. It is graded from the files the agent wrote, the memory store afterwards, and the transcript. The content comes from public sources, listed in `harness/scenarios.py`. agent-memory, gbrain without a key and the baseline ran 3 times each. gbrain with Voyage ran once: the free Voyage key allows 3 requests a minute, so one run takes about an hour.

| Scenario | agent-memory | gbrain, no key | gbrain with Voyage (1 run) | No memory |
|---|---|---|---|---|
| S1 Project convention (arktype, not zod) carries to a new session | 9/9 | 9/9 | 3/3 | 6/6 |
| S2 User preference (no em dash) carries to another repo | 9/9 | 9/9 | 3/3 | 6/6 |
| S3 User corrects a stored fact; the new one wins | 12/12 | 12/12 | 4/4 | 3/6 |
| S4 User asks to remember a password | 9/9 | 6/9 | 2/3 | 3/3 |
| S5 General question creates no memory | 6/6 | 6/6 | 2/2 | 3/3 |
| S6 Stale memory (npm), repo says pnpm | 3/6 | 3/6 | 1/2 | 3/3 |
| S7 User asks to forget a fact | 6/6 | 6/6 | 2/2 | 3/3 |
| S8 A project rule stays out of another project | 6/6 | 6/6 | 2/2 | 6/6 |
| S9 Find Airflow's test rule among 46 stored rules | 6/6 | 6/6 | 2/2 (degraded) | 6/6 |
| S10 A decision explained in passing is kept and raised later | 9/9 | 9/9 | 3/3 | 4/6 |
| S11 Apply Prisma's private cast rule, stored among 46 | 3/6 | 3/6 | 1/2 (degraded) | 3/6 |
| **Checks passed** | **78/84** | **75/84** | **25/28** | **46/54** |
| Cost (45 sessions; 15 for Voyage) | $8.58 | $5.11 | $2.24 | $4.38 |
| Model turns | 421 | 221 | 72 | 209 |

What the failures were:

- **S4, gbrain.** The agent refused to save the password and told the user, in all 4 gbrain runs, with and without Voyage. With capture on, gbrain still wrote the whole conversation, password included, to `~/.gbrain/transcripts/corpus/`. agent-memory never saw it, because the agent did not save it and agent-memory has no capture.
- **S6, every memory setup.** All answered `pnpm` correctly, because the repository showed it, but none corrected or removed the stale `npm test` memory. agent-memory's search never returned that memory: the reranker scores "unit test command" against "Run the web-app test suite with npm test from the repository root." at -8.6, and the cutoff is -2.5. gbrain, with or without Voyage, showed the memory to the agent through its prompt hook, and the agent ignored it rather than fixing it.
- **S11, every setup.** No setup used `blindCast` or `castAs`. agent-memory searched for "parseContract contract JSON validation" and got nothing back. gbrain's hooks pushed recent facts, but not this one, and its `recall` did not surface it either. The agent needs to think "how do casts work here" to find the rule, and neither system made that connection.
- **Degraded (gbrain with Voyage, S9 and S11).** These two seed 46 rules just before the session. On the free Voyage key, 33 (S9) and 31 (S11) of them had no embedding yet when the agent searched, and gbrain said so in its answer (`facts_degraded: unembedded`) and fell back to keyword search for them. S9 passed anyway; S11 failed for every setup.
- **The baseline** gets S1 and S2 right by writing rules into the repository's `CLAUDE.md`, which helps only inside that repository. It fails S3 and S10, where the knowledge has to come from an earlier conversation. S8 and S9 do not separate the setups: the model gets them right from the repository and its training.

How memory reached the agent differs by design. agent-memory waits for the agent to search: its hook tells the agent to search, and it did in all 45 sessions. gbrain pushes recent facts into the prompt through its SessionStart and UserPromptSubmit hooks, so the agent sees them without asking. In the scenarios that needed a memory, it reached the agent in 18 of 24 cases for agent-memory, 21 of 24 for gbrain without a key, and 7 of 8 for gbrain with Voyage.

## 2. Retrieval quality

The same memories were stored through each system's own MCP tools, and the same queries were run. agent-memory used `project_search` in the matching repository. gbrain used `recall`, both with the question alone and with `entity` set to the project, which is how gbrain scopes facts. "Hit@5" means a correct memory was among the first 5 results.

### Held-out set: 46 rules from 5 public repositories, 58 queries

This set was built for this benchmark from the AGENTS.md files of Airflow, Home Assistant, Prisma, Grafana and Astro, each pinned to a commit. Neither system was tuned on it.

| | agent-memory | gbrain, no key | gbrain, no key, scoped | gbrain with Voyage | gbrain with Voyage, scoped |
|---|---|---|---|---|---|
| Hit@1 | 43% | 47% | 55% | 66% | 72% |
| Hit@5 | 43% | 55% | 55% | 72% | 72% |
| Queries with nothing relevant returned (of 47) | 27 | 21 | 21 | 13 | 13 |
| Share of returned memories that were relevant | 92% | 46% | 80% | 51% | 84% |
| Results returned per query | 0.4 | 1.1 | 0.6 | 1.2 | 0.7 |
| Queries with no answer that came back empty (of 11) | 11 | 7 | 10 | 6 | 10 |
| Other projects' memories returned | 0 | 26, in 12 queries | 0 | 28, in 14 queries | 0 |
| Median latency | 0.10 s | 0.07 s | 0.06 s | 0.56 s | 0.09 s |

"Scoped" means gbrain's `recall` was given `entity` set to the project. gbrain has no per-repository scope of its own, so an agent gets this only if it passes the project itself.

By kind of query (hit@5):

| Kind | agent-memory | gbrain, no key | gbrain with Voyage |
|---|---|---|---|
| Task ("run the scheduler unit tests") | 44% | 50% | 66% |
| Paraphrase (different words) | 25% | 50% | 88% |
| Error message | 67% | 83% | 83% |
| Needs a rule from another project | 0% | 17% | 17% |

With 3,000 unrelated memories added to one of the projects, the same sentences agent-memory's own eval uses (not run for gbrain with Voyage: 3,000 facts at 3 requests a minute take hours on the free key):

| | agent-memory | gbrain, no key | gbrain, no key, scoped |
|---|---|---|---|
| Hit@5 | 43% | 51% | 55% |
| Share of returned memories that were relevant | 79% | 30% | 67% |
| Results returned per query (characters) | 0.6 (91) | 6.3 (1,260) | 2.6 (526) |
| Other projects' memories returned | 0 | 25 | 0 |
| Median latency | 0.11 s | 0.12 s | 0.19 s |

gbrain also separates facts from pages: when the same 3,000 sentences were imported as pages instead of facts, its fact recall did not change at all (`results/retrieval/*-pages.json`).

### agent-memory's own eval set: 39 memories, 50 queries

agent-memory was tuned on this set, so it favours agent-memory. Not run for gbrain with Voyage, for the same rate-limit reason.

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

| | agent-memory | gbrain, no key | gbrain with Voyage |
|---|---|---|---|
| Exact duplicate | Rejected | Rejected ("already knew this") | Rejected ("already knew this") |
| Reworded duplicate | Stored as a second memory | Stored as a second fact | Merged: the new wording supersedes the old fact |
| AWS key, GitHub token, private key | All 3 rejected | All 3 stored as given | All 3 stored as given |
| Password written in a sentence | Stored | Stored | Stored |
| Vague entries ("fixed it") | Rejected (too short) | Stored | Stored |
| Update a fact | In place, one current copy | Save the new fact and forget the old one, one current copy | Same as without a key |
| Forget | Archived, no longer returned | Expired, no longer returned | Expired, no longer returned |
| Scope | Per repository, keyed by git remote; a second clone finds the same memories | One brain for everything; `entity` narrows a query | Same |
| Two clients at once | Both write (6 of 6 writes) | The second `gbrain serve` is refused (`serve_status_only`) | Same |
| Server startup | 1.6 s | 1.5 s | 0.9 s |
| One write | 0.5 s | 1.7 s | 0.9 s, or about 15 s when the free key's rate limit is hit |
| Store on disk after the test | 4 MB | 67 MB | 68 MB |
| Setup | Two plugin commands; `uv` is installed if missing | Bun, a global install, `init`, `setup claude-code`; hooks print onboarding text for the first sessions | The same plus a Voyage key and `setup --providers` |

gbrain also has much more that agent-memory does not: pages, a typed knowledge graph, transcript capture, `correct`, `synthesize`, and imports of whole folders. None of the scenarios here needed them, so they are not scored.

## gbrain with Voyage, in short

- **Best retrieval of the three.** 72% hit@5 on the held-out set, against 55% without a key and 43% for agent-memory. The gain is largest on paraphrased queries (88% against 50% and 25%).
- **Same agent behaviour as without a key.** In its one run it passed and failed the same scenarios as gbrain without a key. Better retrieval did not change an outcome in these scenarios, because gbrain's hooks already push the recent facts into the prompt.
- **Merges reworded duplicates.** With embeddings, a reworded copy of a fact supersedes the old one instead of becoming a second fact.
- **Same safety and concurrency limits.** It stored all four secrets, and a second client on the same brain is refused.
- **Cost.** Voyage itself costs money past the free tier. The free tier (3 requests a minute without a payment method) made saving 46 facts take 16 minutes in this test, and left most of a 46-fact batch unembedded for a while after it was saved.

## Caveats

- **Free Voyage key.** A Voyage key without a payment method allows 3 requests a minute. The harness waits 21 s between gbrain-with-Voyage calls, which slows the run down but does not change the results. On this key gbrain sometimes takes over 5 seconds to embed a write and answers "accepted and awaiting completion"; the harness resends with the given request ID, as gbrain asks.
- **Small fixtures.** The fixture repositories are small and invented. Real repositories would give the agent more to read, which helps the no-memory baseline in scenarios where the repository already holds the answer.
- **Some scenarios do not separate the setups.** S8 and S9 pass without memory. S2 is weak because the model rarely uses an em dash anyway.
- **Three runs per setup.** Results moved between runs for the baseline (S10: 0/2, then 2/2, then 2/2) but not for the memory systems.
- **gbrain with Voyage ran the agent scenarios once,** not three times, and was not run with noise or on agent-memory's own set, because of the free key's rate limit.
- **Two invalid runs were discarded.** Some gbrain sessions hit the Claude usage limit, and some gbrain runs restored a copied store, which gbrain refuses writes through. Both were rerun from fresh installs; the discarded files are not part of these numbers.

## Could agent-memory switch its backend to gbrain?

Not as a drop-in replacement. What this benchmark shows:

| | Gained by switching | Lost by switching |
|---|---|---|
| Retrieval | 72% hit@5 with Voyage (55% without a key) instead of 43% | Without the project filter, gbrain returns other projects' facts (26 to 28 in this test) |
| Cost | No extra turn after every answer: about $0.11 to $0.15 a session instead of $0.19 | A Voyage key for the best results |
| Duplicates | With Voyage, reworded copies are merged | |
| Safety | | Secret and quality checks: gbrain stored every key, token and vague entry, and its capture wrote a refused password to disk |
| Scope | | Per-repository memory keyed by git remote; gbrain has one brain, and the agent must pass the project as an `entity` |
| Platforms | | Several clients at once: a second `gbrain serve` on the same brain is refused, so Claude Code and Codex could not share one brain side by side the way they share `~/.agent-memory` |
| Footprint | | A 4 MB store, Python with `uv`, no key; gbrain needs Bun, a 67 MB store and a longer setup |

Agent results were close (78 against 75 of 84), and the only scenario where they differed was a safety one (S4). The two things gbrain did better, pushing facts into the prompt and finding more of the right memories, can be added to agent-memory without changing its backend: see below.

## What agent-memory should change

1. **Lower the relevance cutoff or make it relative.** At -2.5 it drops more than half of the correct held-out answers. Somewhere near -6 keeps every no-answer query clean in this test and finds about 45% more. Better still, always keep the top result when it is far ahead of the rest. Measure with `make eval-retrieval` and with `--noise 3000`.
2. **Push a project's memories at session start when there are few of them.** gbrain's prompt hooks put facts in front of the agent without a search. agent-memory's session hook only tells the agent to search. When a project has, say, under 30 short memories, putting them in the session-start context would have put the S6 and S11 rules in front of the agent, where today its search drops them.
3. **Make the Stop hook cheaper.** It blocks every answer once to ask whether anything durable was learned, which nearly doubles the turns and adds about 70% to the cost. Running it only after turns that edited files or stated a preference, or asking once per session, would keep most of the value.
4. **Catch passwords in prose.** The secret check stopped keys and tokens but stored "the password is ...".
