"""Project memories scoped to files: pattern checks, storage, and the index file the hooks read."""

import json
import re
import subprocess
from pathlib import Path

import pytest
from fastmcp import Client

from agent_memory.memory_service import MemoryQualityError, ProjectMemoryService
from agent_memory.path_rules import check_patterns, glob_to_regex

RULE = "No bare 'as' casts in production code: use blindCast<T, \"Reason\"> or castAs<T> from @internal/utils/casts."


@pytest.mark.parametrize(
    ("pattern", "path", "matches"),
    [
        ("packages/**/*.ts", "packages/2-sql/src/contract.ts", True),
        ("src/**/*.ts", "src/a.ts", True),
        ("src/*.ts", "src/x/a.ts", False),
        ("*.sql", "db/migrations/001.sql", True),
        ("*.ts", "a.tsx", False),
        ("src/*.{ts,tsx}", "src/view.tsx", True),
        ("docs/**", "docs/a/b.md", True),
        ("a+b/(x).ts", "a+b/(x).ts", True),
        ("a+b/(x).ts", "aab/x.ts", False),
        ("file?.py", "file1.py", True),
    ],
)
def test_pattern_matches_the_same_in_python_and_bash(pattern, path, matches):
    regex = glob_to_regex(pattern)
    in_bash = subprocess.run(["bash", "-c", "re=$1; [[ $2 =~ $re ]]", "_", regex, path]).returncode == 0
    assert bool(re.match(regex, path)) is matches
    assert in_bash is matches


def test_check_patterns_cleans_and_rejects():
    cleaned, reasons = check_patterns(["./src/**", " ok/*.py ", "ok/*.py", "", "/abs/x", "../up", "a[b]", "{a,{b}}"])
    assert cleaned == ["src/**", "ok/*.py"]
    assert len(reasons) == 4


def _rules_file(tmp_dir: Path) -> list[list[str]]:
    path = tmp_dir / "path-rules.tsv"
    return [line.split("\t") for line in path.read_text().splitlines()] if path.exists() else []


async def test_remember_with_paths_writes_the_rules_index(service: ProjectMemoryService, tmp_dir):
    memory = await service.remember(project_root=str(tmp_dir), content=RULE, paths=["packages/**/*.ts"])
    await service.remember(
        project_root=str(tmp_dir),
        content="Run the web-app test suite with pnpm test from the repository root, never npm test.",
    )

    assert memory.paths == ["packages/**/*.ts"]
    assert _rules_file(tmp_dir) == [
        [str(tmp_dir.resolve()), glob_to_regex("packages/**/*.ts"), str(memory.id), RULE],
    ]


async def test_rules_index_has_a_line_for_every_checkout_of_the_project(service: ProjectMemoryService, tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    for repo in (first, second):
        repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        subprocess.run(["git", "remote", "add", "origin", "https://example.com/acme/app.git"], cwd=repo, check=True)

    memory = await service.remember(project_root=str(first), content=RULE, paths=["*.ts"])
    service._store.get_or_create_project(str(second))

    roots = {line[0] for line in _rules_file(tmp_path) if line[2] == str(memory.id)}
    assert roots == {str(first.resolve()), str(second.resolve())}


async def test_update_changes_or_clears_paths(service: ProjectMemoryService, tmp_dir):
    memory = await service.remember(project_root=str(tmp_dir), content=RULE, paths=["*.ts"])

    kept = await service.update(project_root=str(tmp_dir), memory_id=memory.id, content=RULE + " Tests are exempt.")
    assert kept.paths == ["*.ts"]
    assert _rules_file(tmp_dir)[0][3] == RULE + " Tests are exempt."

    changed = await service.update(project_root=str(tmp_dir), memory_id=memory.id, paths=["src/**/*.ts"])
    assert changed.paths == ["src/**/*.ts"]
    assert _rules_file(tmp_dir)[0][1] == glob_to_regex("src/**/*.ts")

    cleared = await service.update(project_root=str(tmp_dir), memory_id=memory.id, paths=[])
    assert cleared.paths == []
    assert _rules_file(tmp_dir) == []


@pytest.mark.parametrize("remove", ["archive", "forget", "hard_delete"])
async def test_removed_memory_leaves_the_rules_index(service: ProjectMemoryService, tmp_dir, remove):
    memory = await service.remember(project_root=str(tmp_dir), content=RULE, paths=["*.ts"])
    if remove == "archive":
        await service.update(project_root=str(tmp_dir), memory_id=memory.id, archive=True)
    else:
        service.forget(str(tmp_dir), memory.id, hard_delete=remove == "hard_delete")
    assert _rules_file(tmp_dir) == []


async def test_remember_rejects_a_bad_pattern(service: ProjectMemoryService, tmp_dir):
    with pytest.raises(MemoryQualityError, match="relative to the project root"):
        await service.remember(project_root=str(tmp_dir), content=RULE, paths=["/etc/*.conf"])
    assert not (tmp_dir / "path-rules.tsv").exists()


async def test_rule_content_stays_on_one_line_of_the_index(service: ProjectMemoryService, tmp_dir):
    await service.remember(project_root=str(tmp_dir), content=RULE + "\n\tTest files are exempt.", paths=["*.ts"])
    assert _rules_file(tmp_dir)[0][3] == RULE + " Test files are exempt."


async def test_paths_through_mcp(mcp_server, tmp_dir):
    async with Client(mcp_server) as client:
        scoped = json.loads(
            (
                await client.call_tool(
                    "project_remember", {"project_root": str(tmp_dir), "content": RULE, "paths": ["packages/**/*.ts"]}
                )
            )
            .content[0]
            .text
        )
        plain = json.loads(
            (
                await client.call_tool(
                    "project_remember",
                    {
                        "project_root": str(tmp_dir),
                        "content": "Run the web-app test suite with pnpm test from the repository root, never npm test.",
                    },
                )
            )
            .content[0]
            .text
        )
        updated = json.loads(
            (
                await client.call_tool(
                    "project_update", {"project_root": str(tmp_dir), "id": scoped["id"], "paths": ["src/*.ts"]}
                )
            )
            .content[0]
            .text
        )

    assert scoped["paths"] == ["packages/**/*.ts"]
    assert "paths" not in plain and "weak_match" not in plain
    assert updated["paths"] == ["src/*.ts"]
