---
name: remember
description: Save something to agent memory - picks project or user scope automatically from context
argument-hint: '[what to remember]'
allowed-tools: [Bash, mcp__plugin_agent-memory_agent-memory__project_search, mcp__plugin_agent-memory_agent-memory__user_search, mcp__plugin_agent-memory_agent-memory__project_remember, mcp__plugin_agent-memory_agent-memory__user_remember, mcp__plugin_agent-memory_agent-memory__project_update, mcp__plugin_agent-memory_agent-memory__user_update]
---

## Task

Save one or more durable memories using the agent-memory MCP server.

Subject: $ARGUMENTS

If the line above still shows a placeholder instead of a value, this platform does not pass arguments to skills: take the value from the user's message instead, and treat it as empty when the message gives none. Read every later mention of the placeholder as that value.

## Step 1: Determine what to remember

**If `$ARGUMENTS` is not empty**, use it as the subject. Enrich it with any relevant details from the current conversation: decisions made, conventions stated, preferences expressed, gotchas discovered, or architecture facts established. Produce a concrete, specific memory content (at least 40 characters) - do not store the raw argument text verbatim if it is vague.

**If `$ARGUMENTS` is empty**, scan the full conversation history and identify every durable learning from this session worth storing. A learning is durable if a future agent in a fresh session would benefit from it. Skip anything temporary, vague, or already obvious from reading the code. If nothing qualifies, tell the user and stop.

## Step 2: Classify each item as project or user memory

For each item, decide scope using this rule:

- **Project memory** - the fact is meaningful only in this repository: architecture decisions, code conventions, non-obvious workflow steps, dependency quirks, recurring bug root causes, gotchas, testing requirements, or handoff notes.
- **User memory** - the fact applies regardless of which project you are in: coding preferences, global conventions, background context, tool choices, communication style, or recurring behavioral patterns.

When in doubt: if removing the project would make the fact meaningless, it is project memory. If it still applies anywhere, it is user memory.

## Step 3: Get the project root (for project memories only)

If any item is classified as project memory, run:

```bash
git rev-parse --show-toplevel
```

Store as `PROJECT_ROOT`.

## Step 4: Write each memory so a later search finds it

Search matches the words in a memory, so write each item as:

- One fact per memory. Split an item that holds two facts.
- Self-contained: name the subject, with no "this", "it", or references to the conversation.
- The exact identifiers a future search will use: file paths, function names, error messages, commands, config keys.
- The plain words for the topic next to any opaque identifier, so a search for either finds it.
- The rule and the reason: what to do or avoid, and why.
- At least 40 characters, no secrets, no command output.

Example: "TestOrderSync in orders/sync_test.go fails when run in parallel because it shares the orders_test schema; keep it out of t.Parallel()." rather than "Fixed the flaky test by not running it in parallel."

## Step 5: Check for an existing memory

For each item, call `project_search` or `user_search` with its key terms. If a result already states the same fact, call `project_update` or `user_update` on that memory with the more complete wording instead of saving a new one. The duplicate check only rejects identical text, so a reworded copy would otherwise be saved twice.

## Step 6: Store each new memory

For **project memory**, call `project_remember` (agent-memory MCP server) with:
- `project_root`: value of `PROJECT_ROOT`
- `content`: the memory written as in Step 4
- `source`: `"user"` if the user explicitly told you, `"agent"` if you inferred it
- `paths`: only when the fact is a rule for certain files or file types, glob patterns relative to the project root such as `["packages/**/*.ts"]`; the memory is then shown to any agent that reads or edits a matching file

For **user memory**, call `user_remember` (agent-memory MCP server) with:
- `content`: the memory written as in Step 4
- `source`: `"user"` if explicitly stated, `"agent"` if inferred

If a call returns a `MemoryQualityError` with reason `duplicates`, note that the memory already exists and skip it. Do not retry.

## Step 7: Report

After all calls complete, tell the user what was saved. For each saved or updated memory show: scope (project or user), whether it was new or an update, and a brief description of the content. If a duplicate was detected, say so. If nothing qualified to save, explain briefly.
