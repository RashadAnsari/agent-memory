#!/usr/bin/env bash
set -euo pipefail
# shellcheck source=json.sh
source "$(dirname "$0")/json.sh"

# Runs after each tool call the manifests send it: Claude Code and Codex through a
# PostToolUse matcher, Cursor through postToolUse. It never blocks or changes the call.
# It does two things:
# 1. Records what the current turn did, for stop.sh: "saved" after a memory write,
#    "work" after a file edit or shell command.
# 2. When the agent read or edited a file that a project memory names in its paths,
#    shows that memory to the agent, once per turn, so it comes back after the
#    conversation is compacted.
INPUT="$(cat)"
tool=$(string_field tool_name)

mark=""
if [[ "$tool" =~ (project|user)_(remember|update|forget)$ ]]; then
  mark=saved
elif [[ "$tool" =~ ^(Edit|MultiEdit|Write|NotebookEdit|Delete|Bash|Shell|apply_patch)$ ]]; then
  mark=work
fi
key=$(turn_key)
if [ -n "$mark" ] && [ -n "$key" ]; then
  mkdir -p -m 700 "$TURNS_DIR" 2>/dev/null && echo "$mark" >>"$TURNS_DIR/$key" 2>/dev/null || true
fi

RULES_FILE="${AGENT_MEMORY_DIR:-$HOME/.agent-memory}/path-rules.tsv"
[ -s "$RULES_FILE" ] || exit 0
[[ "$tool" =~ ^(Read|Edit|MultiEdit|Write|NotebookEdit|Bash|Shell|apply_patch)$ ]] || exit 0

cwd=$(string_field cwd)
[ -n "$cwd" ] || cwd=$PWD

# The files the tool read or edited, one per line, as given (absolute or relative to cwd).
touched_files() {
  local field value
  for field in file_path notebook_path path target_file; do
    value=$(string_field "$field")
    [ -n "$value" ] && printf '%s\n' "$value"
  done
  # Codex apply_patch: file headers inside the patch text, where line breaks are \n escapes.
  grep -Eo '\*\*\* (Add File|Update File|Move to): [^"\\]+' <<<"$INPUT" | sed -E 's/^\*\*\* [^:]+: //' || true
  # Shell commands: words that name an existing file, as in cat src/a.ts or sed -n 1,40p src/a.ts.
  if [[ "$tool" =~ ^(Bash|Shell)$ ]]; then
    local word words count=0
    read -ra words <<<"$(string_field command)"
    for word in ${words[@]+"${words[@]}"}; do
      word=${word//[\"\']/}
      [[ -z "$word" || "$word" == -* ]] && continue
      [[ "$word" == /* ]] || word="$cwd/$word"
      [ -f "$word" ] && printf '%s\n' "$word"
      count=$((count + 1))
      [ "$count" -lt 40 ] || break
    done
  fi
}

# The absolute path of $1, with symbolic links in its folder resolved when it exists,
# since the memory server stores project roots that way.
absolute_path() {
  local file=$1 dir
  [[ "$file" == /* ]] || file="$cwd/$file"
  dir=$(cd "$(dirname "$file")" 2>/dev/null && pwd -P) || {
    printf '%s' "$file"
    return
  }
  printf '%s/%s' "$dir" "$(basename "$file")"
}

# Without a turn id, every call shows the matching rules again.
shown_file="$TURNS_DIR/rules_$key"
shown=""
[ -n "$key" ] && shown=$(cat "$shown_file" 2>/dev/null) || true

MAX_RULES=5
found=""
count=0
while IFS= read -r file; do
  [ -n "$file" ] || continue
  file=$(absolute_path "$file")
  while IFS=$'\t' read -r root regex id content; do
    [[ "$file" == "$root"/* ]] || continue
    rel=${file#"$root"/}
    [[ "$rel" =~ $regex ]] || continue
    [[ $'\n'"$shown"$'\n' == *$'\n'"$id"$'\n'* ]] && continue
    shown+=$'\n'"$id"
    found+=$'\n'"- Memory $id, for $rel: $content"
    count=$((count + 1))
    [ "$count" -lt "$MAX_RULES" ] || break 2
  done <"$RULES_FILE"
done < <(touched_files | sort -u)

[ -n "$found" ] || exit 0
if [ -n "$key" ]; then
  mkdir -p -m 700 "$TURNS_DIR" 2>/dev/null && printf '%s\n' "$shown" >"$shown_file" 2>/dev/null || true
fi

TEXT="Project memory rules for the files you just read or edited (stored with agent-memory for files matching their paths). Apply them to this work; if the repository shows one is wrong or outdated, correct it with project_update.$found"
if [ "${PLATFORM:-}" = "cursor" ]; then
  printf '{"additional_context":%s}\n' "$(json_string "$TEXT")"
else
  # Claude Code and Codex share this PostToolUse output schema.
  printf '{"hookSpecificOutput":{"hookEventName":"PostToolUse","additionalContext":%s}}\n' "$(json_string "$TEXT")"
fi
