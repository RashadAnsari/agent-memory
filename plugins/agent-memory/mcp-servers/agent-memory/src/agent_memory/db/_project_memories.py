import json
import logging
import os
import sqlite3
import tempfile
from pathlib import Path

from ..path_rules import glob_to_regex, one_line
from ..types import ProjectMemoryRecord
from ._utils import map_project_memory, now_iso, parse_json_array

logger = logging.getLogger(__name__)


class ProjectMemoriesMixin:
    _conn: sqlite3.Connection
    _rules_path: Path | None

    def write_path_rules(self) -> None:
        """Write the index of path-scoped memories that the hooks read.

        One line per project root, pattern, and memory: the root, the pattern as a regular
        expression, the memory id, and the content, separated by tabs. A project has one
        root for each place it is checked out. The file is replaced in one step, so a hook
        never reads half of it.
        """
        if self._rules_path is None:
            return
        rows = self._conn.execute(
            "SELECT project_memories.id, project_memories.content, project_memories.paths_json,"
            " projects.root_path, projects.known_paths_json FROM project_memories"
            " JOIN projects ON projects.id = project_memories.project_id"
            " WHERE project_memories.archived_at IS NULL AND project_memories.paths_json != '[]'"
            " ORDER BY project_memories.id"
        ).fetchall()
        lines = []
        for row in rows:
            roots = sorted({row["root_path"], *parse_json_array(row["known_paths_json"])})
            content = one_line(row["content"])
            for root in roots:
                for pattern in parse_json_array(row["paths_json"]):
                    lines.append(f"{root}\t{glob_to_regex(pattern)}\t{row['id']}\t{content}\n")
        if not lines and not self._rules_path.exists():
            return
        fd, tmp = tempfile.mkstemp(dir=self._rules_path.parent, prefix=".path-rules-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.writelines(lines)
            os.replace(tmp, self._rules_path)
        except OSError as exc:
            logger.warning("could not write %s: %s", self._rules_path, exc)
            Path(tmp).unlink(missing_ok=True)

    def list_active_project_memories(self, project_id: int) -> list[ProjectMemoryRecord]:
        rows = self._conn.execute(
            "SELECT * FROM project_memories WHERE project_id = ? AND archived_at IS NULL ORDER BY updated_at DESC",
            (project_id,),
        ).fetchall()
        return [map_project_memory(r) for r in rows]

    def get_project_memory(self, memory_id: int) -> ProjectMemoryRecord | None:
        row = self._conn.execute("SELECT * FROM project_memories WHERE id = ?", (memory_id,)).fetchone()
        return map_project_memory(row) if row else None

    def create_project_memory(
        self,
        project_id: int,
        content: str,
        source: str | None,
        source_ref: str | None,
        vector: list[float],
        paths: list[str] | None = None,
    ) -> ProjectMemoryRecord:
        now = now_iso()
        with self._transaction():
            result = self._conn.execute(
                "INSERT INTO project_memories"
                " (project_id, content, source, source_ref, paths_json, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (project_id, content, source, source_ref, json.dumps(paths or []), now, now),
            )
            memory = self.get_project_memory(result.lastrowid)
            if not memory:
                raise RuntimeError("Failed to create project memory.")
            logger.info("project memory created id=%s project_id=%s", memory.id, project_id)
            self._write_embedding("project_memory_vec", memory.id, vector, project_id=project_id, archived=False)
        if paths:
            self.write_path_rules()
        return memory

    def update_project_memory(
        self,
        memory_id: int,
        content: str | None,
        archived_at: str | None,
        vector: list[float] | None = None,
        paths: list[str] | None = None,
    ) -> ProjectMemoryRecord:
        """Change a memory. `content`, `archived_at`, and `paths` are kept when None; `paths=[]` clears them."""
        existing = self.get_project_memory(memory_id)
        if not existing:
            raise ValueError(f"Project memory not found: {memory_id}")
        now = now_iso()
        with self._transaction():
            self._conn.execute(
                "UPDATE project_memories SET content = ?, archived_at = ?, paths_json = ?, updated_at = ? WHERE id = ?",
                (
                    content if content is not None else existing.content,
                    archived_at if archived_at is not None else existing.archived_at,
                    json.dumps(paths if paths is not None else existing.paths),
                    now,
                    memory_id,
                ),
            )
            memory = self.get_project_memory(memory_id)
            if not memory:
                raise RuntimeError(f"Project memory not found after update: {memory_id}")
            logger.debug("project memory updated id=%s", memory_id)
            if vector is not None:
                self._write_embedding(
                    "project_memory_vec",
                    memory_id,
                    vector,
                    project_id=memory.project_id,
                    archived=memory.archived_at is not None,
                )
            elif archived_at is not None:
                self._archive_embedding("project_memory_vec", memory_id)
        if existing.paths or memory.paths:
            self.write_path_rules()
        return memory

    def archive_project_memory(self, memory_id: int) -> ProjectMemoryRecord:
        archived_at = now_iso()
        with self._transaction():
            self._conn.execute(
                "UPDATE project_memories SET archived_at = ?, updated_at = ? WHERE id = ?",
                (archived_at, archived_at, memory_id),
            )
            memory = self.get_project_memory(memory_id)
            if not memory:
                raise RuntimeError(f"Project memory not found after archive: {memory_id}")
            self._archive_embedding("project_memory_vec", memory_id)
            logger.info("project memory archived id=%s", memory_id)
        if memory.paths:
            self.write_path_rules()
        return memory

    def hard_delete_project_memory(self, memory_id: int, project_id: int) -> None:
        logger.info("project memory hard-deleted id=%s", memory_id)
        with self._transaction():
            self._conn.execute("DELETE FROM project_memory_vec WHERE memory_id = ?", (memory_id,))
            self._conn.execute("DELETE FROM project_memories WHERE id = ?", (memory_id,))
        self.write_path_rules()

    def search_project_memories(
        self,
        query_vector: bytes,
        query: str,
        limit: int,
        project_id: int | None = None,
        include_archived: bool = False,
    ) -> list[ProjectMemoryRecord]:
        """Search candidates: the nearest memories by embedding, nearest first, then the best keyword matches.

        With `project_id` set, only that project is searched. Without it, every project is
        searched and each record carries its project's name and root.
        """
        ids = self._candidate_ids("project", query_vector, query, limit, include_archived, project_id)
        if not ids:
            return []
        provenance = ", projects.name AS project_name, projects.root_path AS project_root" if project_id is None else ""
        rows = self._conn.execute(
            f"SELECT project_memories.*{provenance} FROM project_memories"
            " JOIN projects ON projects.id = project_memories.project_id"
            f" WHERE project_memories.id IN ({', '.join('?' * len(ids))})",
            tuple(ids),
        ).fetchall()
        order = {memory_id: i for i, memory_id in enumerate(ids)}
        return sorted((map_project_memory(r) for r in rows), key=lambda m: order[m.id])

    def similar_project_memories(self, memory: ProjectMemoryRecord, k: int) -> list[tuple[ProjectMemoryRecord, float]]:
        """The active memories of the same project nearest to `memory`, with their cosine similarity."""
        found = []
        for memory_id, similarity in self._nearest_to("project", memory.id, k, memory.project_id):
            if other := self.get_project_memory(memory_id):
                found.append((other, similarity))
        return found

    def purge_archived_project_memories(self, project_id: int, before_iso: str) -> int:
        rows = self._conn.execute(
            "SELECT id FROM project_memories WHERE project_id = ? AND archived_at IS NOT NULL AND archived_at < ?",
            (project_id, before_iso),
        ).fetchall()
        ids = [r["id"] for r in rows]
        with self._transaction():
            for memory_id in ids:
                self._conn.execute("DELETE FROM project_memory_vec WHERE memory_id = ?", (memory_id,))
                self._conn.execute("DELETE FROM project_memories WHERE id = ?", (memory_id,))
        if ids:
            logger.info("purged %d archived project memories for project %s", len(ids), project_id)
        return len(ids)
