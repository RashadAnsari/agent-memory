# agent-memory

[![Build](https://github.com/RashadAnsari/agent-memory/actions/workflows/build.yml/badge.svg)](https://github.com/RashadAnsari/agent-memory/actions/workflows/build.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Platforms](https://img.shields.io/badge/works%20with-Claude%20Code%20%7C%20Cursor%20%7C%20Codex-555)

**Your coding agent forgets everything when the session ends. agent-memory fixes that, for Claude Code, Codex, and Cursor at once.**

Every new session starts from zero. You explain the test command again, correct the same mistake again, and repeat your preferences in every tool you use. With agent-memory, agents fill their memory themselves as you work with them: they check memory before they start, save what they learn when they finish, and tell you in the chat every memory they save. You never have to sit down and teach them. All three tools read and write the same memory, so a fix you teach Claude Code on Monday is something Cursor already knows on Tuesday.

Everything runs on your machine: no account, no API key, no cloud service.

---

## See it work

Monday, in Claude Code:

```text
You:    The webhook tests fail with "address already in use".
Agent:  The tests start servers on a fixed port 8080. I changed them to port 0
        so the OS picks a free port, and the suite passes.

        Saved to project memory: integration tests in this repository must start
        servers with port 0, never a fixed port, because CI runs test files in
        parallel and fixed ports collide with "address already in use".
```

Tuesday, a new session in Cursor:

```text
You:    Add a test for the refund webhook.
Agent:  Project memory says integration tests must start servers with port 0,
        so the new test does that. Added tests/webhooks/refund.test.ts.
```

Nobody repeated the rule. The second agent found it before it wrote a line.

---

## Why agent-memory

- **It learns while you work.** You do not write memories by hand. When you correct the agent, it fixes a gotcha, or you settle on a decision, the agent saves it on its own, and the next session starts with it. Memory grows from normal work, and `/remember` is there only for the times you want to save something yourself.
- **One memory for three agents.** Claude Code, Codex, and Cursor share one database, so switching tools does not mean starting over.
- **Memory belongs to the repository.** Project memory is keyed to the repository's `origin` remote, so every clone of the same repo shares it, wherever it sits on disk. Your personal preferences live in user memory and apply to every project.
- **Rules appear when the file is touched.** A memory can carry file patterns such as `migrations/**/*.sql`. When the agent reads or edits a matching file, the rule is shown to it, even if it never thought to search.
- **Search that returns nothing when nothing fits.** Search combines meaning and keywords, then a reranker drops anything that does not answer the question, so the agent's context does not fill up with loosely related notes. On a benchmark of 50 queries built from the real agent instructions of projects such as Sentry, Bun, Deno, Temporal, and Ruff, search finds 87% of the right memories at 89% precision and returns nothing for every unrelated query.
- **Memory stays clean.** Vague notes, exact duplicates, and anything that looks like a secret are rejected, including a password written into a sentence. A new memory that reads like an existing one comes back next to it, so the agent can merge the two instead of keeping both.
- **You see every save.** Agents tell you what they saved and why. `/forget` removes anything you do not want kept.
- **Start with what your team already knows.** `/enrich` reads your 100 most recently merged pull requests and saves the decisions, conventions, and gotchas from their descriptions and reviews.

---

## Install

Pick your tool. Each install takes one or two commands.

### Claude Code

```bash
claude plugin marketplace add RashadAnsari/agent-memory
claude plugin install agent-memory@agent-memory
```

Or run `/plugin marketplace add RashadAnsari/agent-memory` inside a session and install `agent-memory` from `/plugin`. Restart open sessions to load it. Update with `claude plugin marketplace update agent-memory`.

### Codex

```bash
codex plugin marketplace add RashadAnsari/agent-memory
codex plugin add agent-memory@agent-memory
```

Restart Codex, then run `/hooks` once to trust the plugin's hooks. Codex ships plugin hooks as untrusted, so they do not run until you review them.

### Cursor

Copy the plugin into Cursor's local plugins folder:

```bash
git clone --depth 1 https://github.com/RashadAnsari/agent-memory /tmp/agent-memory
mkdir -p ~/.cursor/plugins/local
rm -rf ~/.cursor/plugins/local/agent-memory
cp -R /tmp/agent-memory/plugins/agent-memory ~/.cursor/plugins/local/agent-memory
rm -rf /tmp/agent-memory
```

Run **Developer: Reload Window** to load it. Run the same commands again to update. On Enterprise plans, an admin must turn on **Allow Local Plugin Imports** first.

On a team plan, an admin can instead import `https://github.com/RashadAnsari/agent-memory` under **Plugins** > **Team Marketplaces** in the Cursor dashboard, and members install `agent-memory` from there.

### Requirements

None to install by hand. The MCP server runs with [uv](https://docs.astral.sh/uv/), and if `uv` is not on `PATH`, the plugin installs it on first start with the official installer. The embedding model (about 130 MB) and the reranker model (about 80 MB) download once on first use.

---

## Commands

| Command | What it does |
|---------|--------------|
| `/remember <what>` | Saves something to project or user memory, or this session's learnings when given nothing, updating an existing memory instead of saving a reworded copy |
| `/forget <what>` | Finds and removes matching entries from project and user memory |
| `/enrich` | Mines the 100 most recently merged pull requests for decisions, conventions, and gotchas, and saves them to project memory |

`/forget` and `/enrich` run only when you type them. In Codex, run skills with `$<name>`. You do not need any of them day to day: the agent searches and saves on its own.

---

## How it works

```mermaid
flowchart LR
    A[Session starts] --> B[Agent searches memory]
    B --> C[Agent works]
    C -->|reads or edits a file| D[Matching file rules shown]
    D --> C
    C --> E[Turn ends]
    E -->|learned something durable| F[Agent saves it and tells you]
    F --> G[(~/.agent-memory)]
    G --> B
```

### MCP server

`agent-memory` stores two kinds of memory:

- **Project memory** is tied to the repository's `origin` remote, so every clone of the repo shares it. Repositories without a remote fall back to their local path. `project_search` with `all_projects: true` searches every project at once, and each result says which repository it came from.
- **User memory** holds your preferences and applies to every project.

Search finds memories by meaning and by keyword, then a reranker keeps only the ones relevant to the query, most relevant first: the best match even when it is worded differently from the query, and further matches only when they are clearly relevant. When nothing is clearly relevant, search can still return one result marked `weak_match`: the memory that both the meaning search and the reranker rank first, which catches a short keyword query such as "unit test command" that the reranker scores too low.

A project memory can carry `paths`, glob patterns such as `packages/**/*.ts`, when it is a rule for certain files. When the agent reads or edits a matching file, the `post-tool-use` hook shows it the rule, once per turn. Memories without `paths` reach the agent only through search.

Tools: `project_remember`, `project_search`, `project_update`, `project_forget`, `project_purge`, and the same five for `user_`. See the [server README](plugins/agent-memory/mcp-servers/agent-memory/README.md) for details.

### Skills

| Skill | What it does |
|-------|--------------|
| `agent-memory` | Search memory before non-trivial work, and save durable learnings after it, telling you each one in the chat. Teaches agents how to search with questions that find memories, how to write memories that later searches find, and when to tie a memory to file paths |
| `remember`, `forget`, `enrich` | The [commands](#commands) above |

### Hooks

| Hook | Runs | What it does |
|------|------|--------------|
| `session-start` | Start of every session | Tells the agent to search memory and load the `agent-memory` skill before its first answer |
| `user-prompt-submit` | Every prompt | Repeats a one-line memory reminder, since session-start context fades in long conversations |
| `post-tool-use` | After a file read or edit, a shell command, or a memory write | Records what the turn did, for the `stop` hook, and shows the agent the project memories whose `paths` match a file it read or edited. Codex has no file-read tool, so there it matches files named in shell commands such as `cat` or `sed -n`. In Cursor it runs on `postToolUse` |
| `stop` | End of a turn that edited files or ran commands and saved nothing | Asks the agent whether it learned anything durable and, if so, to save it and tell you what it saved and why. Turns that only answered, or already saved, finish without the extra check |

Cursor drops the context a session-start hook returns and has no per-prompt hook, so the plugin also ships `rules/agent-memory.mdc`, an always-on rule with the same text.

### Storage

Memory lives in one SQLite database at `~/.agent-memory/memory.sqlite`, outside every repository and every plugin folder, so updating or uninstalling the plugin keeps it. Next to it, `path-rules.tsv` lists the memories that carry `paths`, for the `post-tool-use` hook, which runs plain bash and cannot read SQLite; the server rewrites it on every change. Set `AGENT_MEMORY_DIR` to move both. Set it in the environment your agent starts in, not only in the MCP server's settings, so the hook finds the same folder.

---

## FAQ

**Does it send my code or memories anywhere?**
No. The database is a local SQLite file, and the embedding and reranker models run on your machine. The only downloads are `uv` (when it is missing) and the two models, once.

**Will it fill my agent's context with noise?**
Search returns only memories that answer the query, and an unrelated query returns nothing. The per-prompt reminder is one line, and the end-of-turn check runs only after turns that edited files or ran commands without saving anything.

**What if a memory is wrong or out of date?**
The agent is told to trust the repository over memory and to correct a memory the code contradicts. You can also run `/forget` or `/remember` with the correction.

**Can it store my API keys by accident?**
Saves that look like secrets are rejected, including keys and passwords written inside a sentence.

---

## Contributing

Repository rules for contributors and agents are in [`AGENTS.md`](AGENTS.md). Run `make local` before opening a pull request.

### Evals

Two eval suites check that behavior holds across changes. Neither runs in CI or in `make local`.

- `make eval-retrieval` measures search precision and recall on a dataset built from real sources: conventions from public repositories' agent instructions and contributing guides, and documented gotchas with the error messages people search for. It exits 1 when F1 falls below the recorded baseline or an unrelated query returns anything. `ARGS="--noise 3000"` adds 3000 real docstring sentences as unrelated memories, and `ARGS="--save-baseline"` records a new baseline.
- `make eval-agents` runs [`claude plugin eval`](https://code.claude.com/docs/en/plugin-evals): real Claude Code sessions with the plugin loaded and the memory server mocked, checking that agents search before acting, search with specific terms, retry with other words, save one self-contained fact per memory in the right scope, update instead of duplicating, never store secrets, and trust the repository over stale memory. It uses model credits. `ARGS="--ablation none"` scores every check in one arm; the default also runs without the plugin and reports the difference. After changing a tool's description or parameters, run `uv run python evals/export_tools.py` in the server folder so the mocks carry the new text.

---

## License

[MIT](LICENSE) © Rashad Ansari
