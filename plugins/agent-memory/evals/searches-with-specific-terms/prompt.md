---
description: "Source: sqlite.org/wal.html. The agent searches memory with the error text and file name from the task, not a broad phrase."
tags: [agent-memory]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---

Our nightly sync worker in jobs/sync_orders.py crashes with `sqlite3.OperationalError: database is locked` when two jobs overlap. How do we fix it?
