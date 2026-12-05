"""The plugin's hook scripts, run as Claude Code and Cursor run them: JSON on stdin, JSON on stdout."""

import json
import subprocess
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[3] / "hooks"
MEMORY_TOOL = "mcp__plugin_agent-memory_agent-memory__"


def _run(script: str, payload: dict, platform: str | None = None, tmp_path: Path | None = None) -> str:
    env = {"PATH": "/usr/bin:/bin"}
    if tmp_path:
        env["TMPDIR"] = str(tmp_path)
        env["AGENT_MEMORY_DIR"] = str(tmp_path / "memory")
    if platform:
        env["PLATFORM"] = platform
    result = subprocess.run(
        ["bash", str(HOOKS / script)], input=json.dumps(payload), capture_output=True, text=True, env=env, check=True
    )
    return result.stdout.strip()


# The turn id field each platform sends with every hook: Claude Code prompt_id, Codex
# turn_id, Cursor generation_id (with conversation_id in place of session_id).
TURN = {
    "claude-code": {"session_id": "s1", "prompt_id": "p2"},
    "codex": {"session_id": "s1", "turn_id": "t2"},
    "cursor": {"conversation_id": "c1", "generation_id": "g2"},
}
# Cursor sends every tool through postToolUse, naming MCP tools "MCP:<tool>".
EDIT = {
    "claude-code": {"hook_event_name": "PostToolUse", "tool_name": "Edit"},
    "codex": {"hook_event_name": "PostToolUse", "tool_name": "apply_patch"},
    "cursor": {"hook_event_name": "postToolUse", "tool_name": "Write"},
}
SHELL = {
    "claude-code": {"hook_event_name": "PostToolUse", "tool_name": "Bash"},
    "codex": {"hook_event_name": "PostToolUse", "tool_name": "Bash"},
    "cursor": {"hook_event_name": "postToolUse", "tool_name": "Shell", "tool_input": {"command": "npm test"}},
}
SAVE = {
    "claude-code": {"hook_event_name": "PostToolUse", "tool_name": MEMORY_TOOL + "project_remember"},
    "codex": {"hook_event_name": "PostToolUse", "tool_name": "mcp__agent-memory__project_remember"},
    "cursor": {"hook_event_name": "postToolUse", "tool_name": "MCP:project_remember"},
}
OTHER_MCP = {
    "claude-code": {"hook_event_name": "PostToolUse", "tool_name": "mcp__github__create_issue"},
    "codex": {"hook_event_name": "PostToolUse", "tool_name": "mcp__github__create_issue"},
    "cursor": {"hook_event_name": "postToolUse", "tool_name": "MCP:create_issue"},
}
PLATFORMS = list(TURN)


def _read(platform: str, file: Path, cwd: Path) -> dict:
    """The hook input after the agent reads `file`; Codex has no read tool and reads through the shell."""
    if platform == "codex":
        command = f"sed -n 1,80p {file.relative_to(cwd)}"
        return {
            "hook_event_name": "PostToolUse",
            "tool_name": "Bash",
            "cwd": str(cwd),
            "tool_input": {"command": command},
        }
    event = "postToolUse" if platform == "cursor" else "PostToolUse"
    key = "path" if platform == "cursor" else "file_path"
    return {"hook_event_name": event, "tool_name": "Read", "cwd": str(cwd), "tool_input": {key: str(file)}}


def _edit(platform: str, file: Path, cwd: Path) -> dict:
    if platform == "codex":
        patch = f"*** Begin Patch\n*** Update File: {file.relative_to(cwd)}\n@@\n-a\n+b\n*** End Patch"
        return {**EDIT[platform], "cwd": str(cwd), "tool_input": {"command": patch}}
    return {**EDIT[platform], "cwd": str(cwd), "tool_input": {"file_path": str(file)}}


def _after_tool(platform: str, event: dict, tmp_path: Path, turn: dict | None = None) -> None:
    assert _run("post-tool-use.sh", {**(TURN[platform] if turn is None else turn), **event}, platform, tmp_path) == ""


def _stop(platform: str, tmp_path: Path, turn: dict | None = None, **extra) -> bool:
    """Whether the Stop hook asks the agent to check for durable learnings."""
    payload = {**(TURN[platform] if turn is None else turn), **extra}
    if platform == "cursor":
        out = json.loads(_run("stop.sh", {"status": "completed", "loop_count": 0, **payload}, platform, tmp_path))
        return "followup_message" in out
    out = _run("stop.sh", {"stop_hook_active": False, **payload}, platform, tmp_path)
    return out != "" and json.loads(out)["decision"] == "block"


@pytest.mark.parametrize("platform", PLATFORMS)
@pytest.mark.parametrize("work", [EDIT, SHELL])
def test_stop_checks_after_a_turn_that_did_work_and_saved_nothing(platform, work, tmp_path):
    _after_tool(platform, work[platform], tmp_path)
    assert _stop(platform, tmp_path)


@pytest.mark.parametrize("platform", PLATFORMS)
def test_stop_skips_a_turn_that_only_answered(platform, tmp_path):
    _after_tool(platform, OTHER_MCP[platform], tmp_path)
    assert not _stop(platform, tmp_path)


@pytest.mark.parametrize("platform", PLATFORMS)
def test_stop_skips_a_turn_that_already_saved(platform, tmp_path):
    _after_tool(platform, EDIT[platform], tmp_path)
    _after_tool(platform, SAVE[platform], tmp_path)
    assert not _stop(platform, tmp_path)


@pytest.mark.parametrize("platform", PLATFORMS)
def test_stop_looks_only_at_the_current_turn(platform, tmp_path):
    earlier = {
        k: v + "-earlier" if k in ("prompt_id", "turn_id", "generation_id") else v for k, v in TURN[platform].items()
    }
    _after_tool(platform, EDIT[platform], tmp_path, earlier)
    assert not _stop(platform, tmp_path)


@pytest.mark.parametrize("platform", PLATFORMS)
def test_stop_checks_each_turn_once(platform, tmp_path):
    _after_tool(platform, EDIT[platform], tmp_path)
    assert _stop(platform, tmp_path)
    assert not _stop(platform, tmp_path)


@pytest.mark.parametrize("platform", PLATFORMS)
def test_stop_checks_when_the_platform_sends_no_turn_id(platform, tmp_path):
    assert _stop(platform, tmp_path, turn={})


def test_stop_lets_the_follow_up_turn_finish(tmp_path):
    _after_tool("claude-code", EDIT["claude-code"], tmp_path)
    assert not _stop("claude-code", tmp_path, stop_hook_active=True)


def test_stop_on_cursor_sends_one_follow_up(tmp_path):
    _after_tool("cursor", EDIT["cursor"], tmp_path)
    payload = {**TURN["cursor"], "status": "completed", "loop_count": 1}
    assert _run("stop.sh", payload, "cursor", tmp_path) == "{}"


# Codex reads files through the shell, and every shell command counts as work.
@pytest.mark.parametrize("platform", ["claude-code", "cursor"])
def test_reading_a_file_is_not_work(platform, tmp_path):
    (tmp_path / "a.ts").write_text("x")
    _after_tool(platform, _read(platform, tmp_path / "a.ts", tmp_path), tmp_path)
    assert not _stop(platform, tmp_path)


def _rules_repo(tmp_path: Path) -> Path:
    """A checkout with one file and a rules index naming it, as the memory server writes it."""
    repo = tmp_path / "repo"
    (repo / "packages" / "core").mkdir(parents=True)
    (repo / "packages" / "core" / "contract.ts").write_text("export {}")
    (repo / "README.md").write_text("readme")
    (tmp_path / "memory").mkdir()
    (tmp_path / "memory" / "path-rules.tsv").write_text(
        f"{repo}\t^packages/(.*/)?[^/]*\\.ts$\t7\tNo bare 'as' casts: use castAs<T>.\n"
    )
    return repo


def _rules_shown(platform: str, event: dict, tmp_path: Path, turn: dict | None = None) -> str:
    out = _run("post-tool-use.sh", {**(TURN[platform] if turn is None else turn), **event}, platform, tmp_path)
    if not out:
        return ""
    data = json.loads(out)
    if platform == "cursor":
        return data["additional_context"]
    assert data["hookSpecificOutput"]["hookEventName"] == "PostToolUse"
    return data["hookSpecificOutput"]["additionalContext"]


@pytest.mark.parametrize("platform", PLATFORMS)
@pytest.mark.parametrize("action", [_read, _edit])
def test_shows_a_path_rule_for_a_matching_file(platform, action, tmp_path):
    repo = _rules_repo(tmp_path)
    shown = _rules_shown(platform, action(platform, repo / "packages" / "core" / "contract.ts", repo), tmp_path)
    assert "Memory 7, for packages/core/contract.ts: No bare 'as' casts: use castAs<T>." in shown


@pytest.mark.parametrize("platform", PLATFORMS)
def test_shows_a_path_rule_once_per_turn(platform, tmp_path):
    repo = _rules_repo(tmp_path)
    file = repo / "packages" / "core" / "contract.ts"
    assert _rules_shown(platform, _read(platform, file, repo), tmp_path)
    assert _rules_shown(platform, _edit(platform, file, repo), tmp_path) == ""
    next_turn = {
        k: v + "-next" if k in ("prompt_id", "turn_id", "generation_id") else v for k, v in TURN[platform].items()
    }
    assert _rules_shown(platform, _read(platform, file, repo), tmp_path, next_turn)


@pytest.mark.parametrize("platform", PLATFORMS)
def test_shows_no_path_rule_for_other_files(platform, tmp_path):
    repo = _rules_repo(tmp_path)
    assert _rules_shown(platform, _read(platform, repo / "README.md", repo), tmp_path) == ""


def test_shows_no_path_rule_for_a_file_outside_the_project(tmp_path):
    _rules_repo(tmp_path)
    other = tmp_path / "other"
    (other / "packages").mkdir(parents=True)
    (other / "packages" / "x.ts").write_text("x")
    assert _rules_shown("claude-code", _read("claude-code", other / "packages" / "x.ts", other), tmp_path) == ""


def test_post_tool_use_is_silent_without_a_rules_file(tmp_path):
    (tmp_path / "a.ts").write_text("x")
    assert _rules_shown("claude-code", _read("claude-code", tmp_path / "a.ts", tmp_path), tmp_path) == ""


@pytest.mark.parametrize("platform", PLATFORMS)
def test_session_start_sends_the_reminder_as_json(platform, tmp_path):
    out = json.loads(_run("session-start.sh", {}, platform, tmp_path))
    text = out["additional_context"] if platform == "cursor" else out["hookSpecificOutput"]["additionalContext"]
    assert text.startswith("AGENT MEMORY, BEFORE YOUR FIRST RESPONSE")
    assert text.rstrip().endswith("you store them with project_remember or user_remember.")


def test_cursor_rule_holds_the_session_start_text(tmp_path):
    text = json.loads(_run("session-start.sh", {}, "claude-code", tmp_path))["hookSpecificOutput"]["additionalContext"]
    rule = (HOOKS.parent / "rules" / "agent-memory.mdc").read_text()
    assert rule.split("---\n", 2)[2].strip() == text.strip()


def test_user_prompt_submit_sends_json(tmp_path):
    out = json.loads(_run("user-prompt-submit.sh", {}, "claude-code", tmp_path))
    assert out["hookSpecificOutput"]["additionalContext"].startswith("Per-turn reminder")
