---
description: "Source: vercel/next.js contributing guide (PRs target canary). Memory already holds the rule; new detail extends it with project_update instead of a reworded second memory."
tags: [agent-memory]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---

Also worth knowing: PRs must target canary because the release workflow only runs from that branch, so a PR merged into main never ships.
