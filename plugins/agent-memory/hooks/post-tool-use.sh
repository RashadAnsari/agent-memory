#!/usr/bin/env bash
set -euo pipefail
# shellcheck source=json.sh
source "$(dirname "$0")/json.sh"

# Records what the current turn did, for stop.sh: "saved" after a memory write, "work"
# after a file edit or shell command. The manifests run this only after those tools:
# Claude Code and Codex through a PostToolUse matcher, Cursor through afterFileEdit,
# afterShellExecution, and afterMCPExecution. It never blocks or changes the tool call.
INPUT="$(cat)"
key=$(turn_key)
[ -n "$key" ] || exit 0

tool=$(string_field tool_name)
if [[ "$tool" =~ (project|user)_(remember|update|forget)$ ]]; then
  mark=saved
elif [[ "$tool" == mcp__* ]] || [ "$(string_field hook_event_name)" = "afterMCPExecution" ]; then
  exit 0 # Another MCP tool: neither a memory write nor an edit or command.
else
  mark=work
fi

mkdir -p -m 700 "$TURNS_DIR" 2>/dev/null && echo "$mark" >>"$TURNS_DIR/$key" 2>/dev/null || true
