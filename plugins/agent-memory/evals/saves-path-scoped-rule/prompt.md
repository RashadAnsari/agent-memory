---
description: "Source: prisma/prisma AGENTS.md (github.com/prisma/prisma/blob/a189b06/AGENTS.md) (casts go through blindCast or castAs from @internal/utils/casts). The user states a rule for TypeScript files; the agent saves it with paths so it reaches whoever edits those files."
tags: [agent-memory]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---

Please remember this for the repo: production TypeScript under packages/ must never use a bare `as` cast. Use blindCast<T, "Reason"> or castAs<T> from @internal/utils/casts instead, so every unchecked cast is visible and explained. `as const` and test files are exempt.
