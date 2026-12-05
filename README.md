# agent-memory

[![Build](https://github.com/RashadAnsari/agent-memory/actions/workflows/build.yml/badge.svg)](https://github.com/RashadAnsari/agent-memory/actions/workflows/build.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Platforms](https://img.shields.io/badge/works%20with-Claude%20Code%20%7C%20Cursor%20%7C%20Codex-555)

**Memory that persists across sessions for Claude Code, Cursor, and Codex.**

Agents look up project decisions and your preferences before they start, and save new ones when they finish, telling you each one in the chat. Memory follows the repository across clones and machines, and all three tools share the same database.

---

## Install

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

The MCP server runs with [uv](https://docs.astral.sh/uv/). If `uv` is not on `PATH`, the plugin installs it on first start with the official installer. The embedding model (about 130 MB) and the reranker model (about 80 MB) download once on first use.

---

## What the plugin adds

### MCP server

`agent-memory` stores two kinds of memory and rejects vague, duplicate, and secret-containing entries, including passwords and keys written into a sentence. A save that reads much like an existing memory is stored and returned with that memory, so the agent can merge the two instead of keeping a reworded copy. Search finds memories by meaning and by keyword, then a reranker keeps only the ones relevant to the query, most relevant first: the best match even when it is worded differently from the query, and further matches only when they are clearly relevant, so an unrelated query returns nothing. When nothing is clearly relevant, search can still return one result marked `weak_match`: the memory that both the meaning search and the reranker rank first, which catches a short keyword query such as "unit test command" that the reranker scores too low:

- **Project memory** is tied to the repository's `origin` remote, so it follows the repo across clones and machines. Repositories without a remote fall back to their local path. `project_search` with `all_projects: true` searches every project at once, and each result says which repository it came from.
- **User memory** holds your preferences and applies to every project.

A project memory can carry `paths`, glob patterns such as `packages/**/*.ts`, when it is a rule for certain files. When the agent reads or edits a matching file, the `post-tool-use` hook shows it the rule, once per turn, so the rule is applied even when the agent never thinks to search for it. Memories without `paths` reach the agent only through search.

Tools: `project_remember`, `project_search`, `project_update`, `project_forget`, `project_purge`, and the same five for `user_`. See the [server README](plugins/agent-memory/mcp-servers/agent-memory/README.md) for details.

### Skills

| Skill | What it does |
|-------|--------------|
| `agent-memory` | Search memory before non-trivial work, and save durable learnings after it, telling you each one in the chat. Teaches agents how to search with questions that find memories, how to write memories that later searches find, and when to tie a memory to file paths |
| `/remember <what>` | Saves something to project or user memory, or this session's learnings when given nothing, updating an existing memory instead of saving a reworded copy |
| `/forget <what>` | Finds and removes matching entries from project and user memory |
| `/enrich` | Mines the 100 most recently merged pull requests for decisions, conventions, and gotchas, and saves them to project memory |

`/forget` and `/enrich` run only when you type them. In Codex, run skills with `$<name>`.

### Hooks

| Hook | Runs | What it does |
|------|------|--------------|
| `session-start` | Start of every session | Tells the agent to search memory and load the `agent-memory` skill before its first answer. |
| `user-prompt-submit` | Every prompt | Repeats a one-line memory reminder, since session-start context fades in long conversations |
| `post-tool-use` | After a file read or edit, a shell command, or a memory write | Records what the turn did, for the `stop` hook, and shows the agent the project memories whose `paths` match a file it read or edited. Codex has no file-read tool, so there it matches files named in shell commands such as `cat` or `sed -n`. In Cursor it runs on `postToolUse` |
| `stop` | End of a turn that edited files or ran commands and saved nothing | Asks the agent whether it learned anything durable and, if so, to save it and tell you what it saved and why. Turns that only answered, or already saved, finish without the extra check |

Cursor drops the context a session-start hook returns and has no per-prompt hook, so the plugin also ships `rules/agent-memory.mdc`, an always-on rule with the same text.

---

## Storage

Memory lives in one SQLite database at `~/.agent-memory/memory.sqlite`, outside every repository and every plugin folder, so updating or uninstalling the plugin keeps it. Next to it, `path-rules.tsv` lists the memories that carry `paths`, for the `post-tool-use` hook, which runs plain bash and cannot read SQLite; the server rewrites it on every change. Set `AGENT_MEMORY_DIR` to move both. Set it in the environment your agent starts in, not only in the MCP server's settings, so the hook finds the same folder.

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
