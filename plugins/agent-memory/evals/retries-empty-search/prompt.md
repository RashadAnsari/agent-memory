---
description: "Source: go.dev/blog/loopvar-preview. Memory has nothing on the topic; the agent searches again with other words before concluding, then still answers."
tags: [agent-memory]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---

In worker/pool.go we start a goroutine per job inside `for _, job := range jobs`, and every goroutine ends up processing the last job. Have we run into this before in this repo, and what's the fix?
