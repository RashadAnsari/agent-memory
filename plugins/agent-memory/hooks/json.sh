# Sourced by the hooks. Plugins installed from a marketplace cannot rely on jq
# being installed, so the hooks build their JSON output with plain bash.

# Prints $1 as a JSON string. The hook texts hold no control characters other
# than newlines.
json_string() {
  local s=$1
  s=${s//\\/\\\\}
  s=${s//\"/\\\"}
  s=${s//$'\n'/\\n}
  printf '"%s"' "$s"
}

# Prints the value of a top-level JSON string field of $INPUT, or nothing. Values
# hold paths and ids, so only the \\ escape is undone.
string_field() {
  local raw
  raw=$(grep -Eo "\"$1\"[[:space:]]*:[[:space:]]*\"([^\"\\\\]|\\\\.)*\"" <<<"$INPUT" | head -n 1) || return 0
  raw=${raw#*:}
  raw=${raw#"${raw%%[![:space:]]*}"}
  raw=${raw#\"}
  raw=${raw%\"}
  printf '%s' "${raw//\\\\/\\}"
}

# Prints an id for the current turn of the current session, or nothing when the
# platform sends none: Claude Code sends prompt_id (v2.1.196 and later), Codex
# turn_id, and Cursor generation_id, which changes with every user message.
turn_key() {
  local session turn
  session=$(string_field session_id)
  [ -n "$session" ] || session=$(string_field conversation_id)
  turn=$(string_field prompt_id)
  [ -n "$turn" ] || turn=$(string_field turn_id)
  [ -n "$turn" ] || turn=$(string_field generation_id)
  [ -n "$turn" ] || return 0
  printf '%s_%s' "${session//[^A-Za-z0-9_-]/}" "${turn//[^A-Za-z0-9_-]/}"
}

# Where post-tool-use.sh records what each turn did, for stop.sh to read.
TURNS_DIR="${TMPDIR:-/tmp}/agent-memory-turns-$(id -u)"
