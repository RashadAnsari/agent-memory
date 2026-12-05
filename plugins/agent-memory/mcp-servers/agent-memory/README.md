# Agent Memory MCP Server

Local MCP server for durable memory. It stores two kinds of memory:

- **Project memory**: knowledge scoped to a specific codebase (decisions, conventions, gotchas).
- **User memory**: cross-project knowledge about the person you are working with (preferences, behaviors, context).

Both are local-first:

- Runs over MCP stdio.
- Stores memory in SQLite at `~/.agent-memory/memory.sqlite`.
- Searches by meaning (`sqlite-vec`) and by keyword (SQLite FTS5), then reranks and keeps only relevant results.
- Rejects noisy, vague, duplicate, and secret-looking memories.
- Exposes tools through MCP.

## Startup

The agent-memory plugin registers this server in `plugins/agent-memory/.mcp.json`.

The MCP host runs the `agent-memory` entrypoint via `run-with-uv.sh`:

```bash
scripts/run-with-uv.sh run --directory mcp-servers/agent-memory agent-memory
```

`run-with-uv.sh` locates or installs `uv`, then delegates to it. `uv` auto-syncs the virtual environment on first run and starts the server over stdio. No separate install step required.

## Storage

Default database path:

```text
~/.agent-memory/memory.sqlite
```

Override the storage directory with:

```bash
AGENT_MEMORY_DIR=/custom/memory/dir
```

When set, the database path becomes:

```text
/custom/memory/dir/memory.sqlite
```

The database files are ignored by git.

## Configuration

| Variable | Default | Description |
| --- | --- | --- |
| `AGENT_MEMORY_DIR` | `~/.agent-memory` | Directory where `memory.sqlite` is stored. |
| `DISABLE_PROJECT_MEMORY` | unset | Set to `true`, `1`, or `yes` to disable all project memory tools at startup. When set, `project_remember`, `project_search`, `project_update`, `project_forget`, and `project_purge` are not registered and will not appear in the tool list. User memory tools are unaffected. Useful for clients that have no project context, where project-scoped memory is not wanted. |
| `AGENT_MEMORY_EMBEDDING_MODEL` | `BAAI/bge-small-en-v1.5` | `fastembed` model used to embed memories and queries. It must produce 384-dimension vectors, the size the vector tables are created with, and switching models on an existing database leaves older memories embedded with the previous model. |

## Project Memory

Project memory is scoped to a single repository. The repository is identified by the SHA256 fingerprint of its normalized `origin` remote URL (e.g. `https://github.com/org/repo`). This means memories are shared across all clones of the same repo, regardless of local path or device. For repos with no git remote, the local root path is used as the fallback identity.

### What Gets Stored

Good project memory:

- Stable project conventions.
- Decisions that affect future implementation.
- Non-obvious architecture facts.
- Repeated gotchas.
- Recurring bug root causes.
- Important user preferences for this project.
- Setup or workflow details that are hard to rediscover.

Bad project memory:

- Secrets, tokens, credentials, cookies, private keys, or `.env` values.
- Raw command output.
- Temporary task state.
- Vague summaries like "fixed the issue".
- Facts already obvious from current files unless the memory adds durable interpretation.

### Project Memory Tools

- `project_remember`: Store durable project memory after quality and secret checks. Idempotent by content: a duplicate raises an error rather than creating a second record. When an active memory of the project is at least `SIMILAR_THRESHOLD` (0.85 cosine similarity of the embeddings, in `memory_service.py`) close to the new one, the result adds `similar_memories` and a `note` asking the agent to merge them if they state the same fact. Embeddings alone cannot tell a reworded copy from a closely related fact, so the save is never rejected for this. Optional `paths`, glob patterns relative to the project root such as `packages/**/*.ts`, mark the memory as a rule for those files: the plugin's `post-tool-use` hook shows it to the agent when it reads or edits a matching file. `*` stays within one folder, `**` crosses folders, `?` matches one character, `{a,b}` lists alternatives, and a pattern without a `/` matches the file name in any folder. Absolute paths, `..`, and `[`, `]`, or `\` are rejected.
- `project_search`: Search project memory, returning only relevant memories, most relevant first. Supports `offset` for pagination. Set `all_projects: true` to search the memories of all known projects instead of only the current one; results then include `project_name` and `project_root` showing which project each memory belongs to.
- `project_update`: Correct, refine, or archive an existing memory, or replace its `paths` (`[]` removes them).
- `project_forget`: Archive by default or hard-delete when requested.
- `project_purge`: Hard-delete archived project memories older than N days to prevent unbounded growth. Audit events are always preserved.

## User Memory

User memory is global: it is not scoped to any project. It stores stable facts about the person you are working with so agents can apply them across all sessions and repositories.

### What Gets Stored

Good user memory:

- Consistent coding and style preferences.
- Recurring behavioral patterns.
- Background context (role, team, domain, experience level).
- Global conventions the user applies everywhere.
- Preferred tools, frameworks, or configurations.
- Communication and explanation style preferences.

Bad user memory:

- Secrets, tokens, credentials, or `.env` values.
- Project-specific knowledge: use project memory instead.
- One-off task details or temporary opinions.
- Anything that does not help future agents understand this person.

### User Memory Tools

- `user_remember`: Store durable user memory after quality and secret checks. Idempotent by content. Reports close user memories in `similar_memories`, as `project_remember` does.
- `user_search`: Search user memory, returning only relevant memories, most relevant first. Supports `offset` for pagination.
- `user_update`: Correct, refine, or archive an existing user memory.
- `user_forget`: Archive by default or hard-delete when requested.
- `user_purge`: Hard-delete archived user memories older than N days to prevent unbounded growth. Audit events are always preserved.

## Search

A search runs in three steps:

1. **Meaning.** The query is embedded with `BAAI/bge-small-en-v1.5` (384 dimensions, via `fastembed`) and the nearest memories are read from the `sqlite-vec` tables `project_memory_vec` and `user_memory_vec`. The project and the archived state are columns of those tables (a partition key and a metadata column), so the nearest-neighbour query itself skips other projects and archived memories instead of filtering them out afterwards.
2. **Keyword.** The query's words are matched against the FTS5 tables `project_memory_fts` and `user_memory_fts` with BM25 ranking and Porter stemming. This finds exact identifiers such as `ERR_CONN_RESET` or `resolve_tenant_id` that embeddings rank poorly. Triggers keep these tables in sync with every insert, update, and delete.
3. **Rerank.** Each candidate from both steps (at least 20 from each) is scored against the query by the cross-encoder `Xenova/ms-marco-MiniLM-L-6-v2`. The best candidate is kept when it scores at least `TOP_CUTOFF` in `rerank.py`, and each other candidate when it scores at least `EXTRA_CUTOFF`; they are returned best first, up to `k`. The lower bar for the best match keeps a relevant memory worded differently from the query, and the higher bar for the rest keeps loosely related memories out.
4. **Weak match.** When no candidate reaches `TOP_CUTOFF`, the reranker's best candidate is still returned, alone and with `weak_match: true`, if it scores at least `WEAK_CUTOFF` and is also the memory nearest to the query by embedding. Short keyword queries score the memory that answers them low (the query "unit test command" scores "Run the web-app test suite with npm test from the repository root." at -8.6); requiring both models to agree keeps this from returning noise. The reason for each value is in `rerank.py`.

An unrelated query therefore returns an empty list. The reranker depends on the words a query shares with a memory: short synonym-only queries such as "authentication failures" miss a memory that says "users cannot sign in". The `agent-memory` skill teaches agents to search with short questions that use the terms a memory would contain, and to write memories that include them.

`evals/retrieval/` holds a labeled set of real-world memories and queries and the script that measures search quality on it, with and without thousands of unrelated memories mixed in.

**Atomicity**

`remember()` computes the embedding before writing anything to the database. If embedding fails, the database is never touched and no cleanup is needed. The row insert, vector insert, and keyword index update are committed in a single transaction, so there are no half-written records.

**Path rules index**

The hooks run plain bash and cannot read SQLite, so the server also writes `path-rules.tsv` next to the database: one line per project checkout, pattern, and memory, holding the checkout's root, the pattern as a POSIX extended regular expression, the memory id, and the content on one line. It is rewritten in one step (a temporary file, then a rename) after every change to a memory with `paths` and when a project gains a new checkout location, and once at startup.

**Schema at startup**

On startup the server applies pending migrations, which create the keyword tables and their triggers and add `paths_json` to project memories, then compares each vector table's stored definition with the one in `agent_store.py`. A table whose definition differs is rebuilt from its stored embeddings, taking each memory's project and archived state from the memory tables. Nothing is re-embedded.

**Models and caching**

The embedding model (about 130 MB) and the reranker (about 80 MB) download once on first use. `fastembed` caches them in `fastembed_cache` under the system temp directory; set `FASTEMBED_CACHE_PATH` to keep them elsewhere. Starts that find them in the cache need no network access.

## Evals

Neither suite runs in CI or `make local`.

- `uv run python evals/retrieval/run.py` measures search precision and recall on `evals/retrieval/dataset.json`, a set of real conventions and gotchas from public sources with queries labeled by the memories that answer them. It exits 1 when F1 drops more than 0.03 below `evals/retrieval/baseline.json` or an unrelated query returns anything. `--noise N` adds N docstring sentences from the installed packages as unrelated memories; `--save-baseline` records the current result.
- `uv run python evals/export_tools.py` writes this server's tool list to the plugin's agent evals (`../../evals/mocks/agent-memory/_tools.json`), so mocked tools show agents the real descriptions. Run it after changing a tool's description or parameters.

## Development

From the repository root:

```bash
make format
make lint
make test
```

From this directory:

```bash
uv sync
uv run ruff format src tests evals
uv run ruff check src tests evals
uv run pytest
```

Smoke test the stdio server:

```bash
printf '%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"smoke","version":"0.0.0"}}}' \
  | AGENT_MEMORY_DIR=/tmp/agent-memory-smoke uv run --directory . agent-memory
```

## Important Behavior

- Memory is a hint, not authority. Current user instructions, repo files, tests, and official docs override memory.
- Archived memories are excluded from normal search; pass `include_archived=True` to include them.
- Hard delete removes the memory row but always keeps an audit event.
- `remember()` is embed-first: the embedding is computed before any DB write, so a failed embedding leaves the database untouched.
- `AGENT_MEMORY_DIR` overrides the storage directory; the database is placed inside it as `memory.sqlite`.
