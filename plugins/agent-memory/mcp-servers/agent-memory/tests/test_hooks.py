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
EDIT = {
    "claude-code": {"hook_event_name": "PostToolUse", "tool_name": "Edit"},
    "codex": {"hook_event_name": "PostToolUse", "tool_name": "apply_patch"},
    "cursor": {"hook_event_name": "afterFileEdit", "file_path": "/repo/src/app.ts"},
}
SHELL = {
    "claude-code": {"hook_event_name": "PostToolUse", "tool_name": "Bash"},
    "codex": {"hook_event_name": "PostToolUse", "tool_name": "Bash"},
    "cursor": {"hook_event_name": "afterShellExecution", "command": "npm test"},
}
SAVE = {
    "claude-code": {"hook_event_name": "PostToolUse", "tool_name": MEMORY_TOOL + "project_remember"},
    "codex": {"hook_event_name": "PostToolUse", "tool_name": "mcp__agent-memory__project_remember"},
    "cursor": {"hook_event_name": "afterMCPExecution", "tool_name": "project_remember"},
}
OTHER_MCP = {
    "claude-code": {"hook_event_name": "PostToolUse", "tool_name": "mcp__github__create_issue"},
    "codex": {"hook_event_name": "PostToolUse", "tool_name": "mcp__github__create_issue"},
    "cursor": {"hook_event_name": "afterMCPExecution", "tool_name": "create_issue"},
}
PLATFORMS = list(TURN)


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
