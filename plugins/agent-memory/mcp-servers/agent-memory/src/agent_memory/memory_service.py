import dataclasses
import logging
from datetime import UTC, datetime, timedelta

from . import rerank
from .db import AgentMemoryStore, pack_vector
from .embedding import embed_one
from .path_rules import check_patterns
from .quality import evaluate_memory_quality, evaluate_user_memory_quality, looks_like_secret
from .types import ProjectMemoryRecord, UserMemoryRecord

logger = logging.getLogger(__name__)

# Each of the embedding search and the keyword search contributes at least this many
# candidates; the reranker then scores all of them.
_MIN_CANDIDATES = 20

# A saved memory whose embedding is at least this close to an existing one is reported back,
# so the agent can merge a reworded copy instead of keeping both. On the retrieval dataset's
# distinct real memories the closest pair scores 0.82, and a reworded copy of a fact scores
# about 0.92. Embeddings alone also score some different facts above 0.9 (two lexers that
# differ only in the language), so a match is reported, never rejected.
SIMILAR_THRESHOLD = 0.85
_SIMILAR_LIMIT = 3


class MemoryQualityError(ValueError):
    def __init__(self, reasons: list[str]) -> None:
        super().__init__(f"Memory rejected: {' '.join(reasons)}")
        self.reasons = reasons


def _clean_optional(value: str | None) -> str | None:
    cleaned = (value or "").strip()
    return cleaned if cleaned else None


def _checked_paths(paths: list[str] | None) -> list[str] | None:
    """`paths` cleaned, or None when not given. Raises MemoryQualityError on a bad pattern."""
    if paths is None:
        return None
    cleaned, reasons = check_patterns(paths)
    if reasons:
        raise MemoryQualityError(reasons)
    return cleaned


def _clamp(value: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, value))


async def _relevant[M: (ProjectMemoryRecord, UserMemoryRecord)](
    query: str, candidates: list[M], limit: int, offset: int
) -> list[M]:
    """The candidates the reranker scores as relevant to the query, best first, paginated.

    `candidates` starts with the memory nearest to the query by embedding. When none is
    relevant, that memory alone is returned as a weak match if the reranker also ranks it
    first and scores it at least rerank.WEAK_CUTOFF.
    """
    if not candidates:
        return []
    scores = await rerank.score(query, [c.content for c in candidates])
    ranked = sorted(zip(scores, candidates, strict=True), key=lambda pair: pair[0], reverse=True)
    relevant = [
        memory
        for i, (s, memory) in enumerate(ranked)
        if s >= rerank.EXTRA_CUTOFF or (i == 0 and s >= rerank.TOP_CUTOFF)
    ]
    if not relevant and offset == 0:
        best_score, best = ranked[0]
        if best is candidates[0] and best_score >= rerank.WEAK_CUTOFF:
            return [dataclasses.replace(best, weak_match=True)]
    return relevant[offset : offset + limit]


class ProjectMemoryService:
    def __init__(self, store: AgentMemoryStore) -> None:
        self._store = store

    async def remember(
        self,
        project_root: str,
        content: str,
        source: str | None = None,
        source_ref: str | None = None,
        paths: list[str] | None = None,
    ) -> ProjectMemoryRecord:
        checked_paths = _checked_paths(paths)
        project = self._store.get_or_create_project(project_root)
        existing = self._store.list_active_project_memories(project.id)
        existing_contents = [m.content for m in existing]
        ok, reasons = evaluate_memory_quality(content, existing_contents)
        if not ok:
            logger.warning("memory rejected for project %s: %s", project.id, "; ".join(reasons))
            raise MemoryQualityError(reasons)

        cleaned_content = content.strip()
        vector = await embed_one(cleaned_content)

        return self._store.create_project_memory(
            project_id=project.id,
            content=cleaned_content,
            source=_clean_optional(source),
            source_ref=_clean_optional(source_ref),
            vector=vector,
            paths=checked_paths,
        )

    def similar(self, memory: ProjectMemoryRecord) -> list[tuple[ProjectMemoryRecord, float]]:
        """Other active memories of the project that may state the same fact as `memory`."""
        found = self._store.similar_project_memories(memory, _SIMILAR_LIMIT)
        return [(m, s) for m, s in found if s >= SIMILAR_THRESHOLD]

    async def search(
        self,
        project_root: str,
        query: str,
        k: int = 8,
        offset: int = 0,
        include_archived: bool = False,
        all_projects: bool = False,
    ) -> list[ProjectMemoryRecord]:
        limit = _clamp(k, 1, 25)
        skip = _clamp(offset, 0, 100)

        project_id = None
        if not all_projects:
            project = self._store.get_project(project_root)
            if not project:
                return []
            project_id = project.id

        candidates = self._store.search_project_memories(
            query_vector=pack_vector(await embed_one(query)),
            query=query,
            limit=max(_MIN_CANDIDATES, skip + limit),
            project_id=project_id,
            include_archived=include_archived,
        )
        return await _relevant(query, candidates, limit, skip)

    def purge_archived(self, project_root: str, days: int = 90) -> int:
        project = self._store.get_project(project_root)
        if not project:
            raise ValueError(f"Project not found: {project_root}")

        before = (datetime.now(tz=UTC) - timedelta(days=days)).isoformat()
        return self._store.purge_archived_project_memories(project.id, before)

    async def update(
        self,
        project_root: str,
        memory_id: int,
        content: str | None = None,
        archive: bool = False,
        paths: list[str] | None = None,
    ) -> ProjectMemoryRecord:
        checked_paths = _checked_paths(paths)
        project = self._store.get_project(project_root)
        if not project:
            raise ValueError(f"Project not found: {project_root}")

        memory = self._store.get_project_memory(memory_id)
        if not memory or memory.project_id != project.id:
            raise ValueError(f"Memory not found for project: {memory_id}")

        if content and looks_like_secret(content):
            raise MemoryQualityError(["Updated memory content looks like it may contain a secret or credential."])

        vector = None
        if not archive:
            content_for_embed = content.strip() if content else memory.content
            vector = await embed_one(content_for_embed)

        return self._store.update_project_memory(
            memory_id=memory_id,
            content=content.strip() if content else None,
            archived_at=datetime.now(tz=UTC).isoformat() if archive else None,
            vector=vector,
            paths=checked_paths,
        )

    def forget(self, project_root: str, memory_id: int, hard_delete: bool = False) -> dict:
        project = self._store.get_project(project_root)
        if not project:
            raise ValueError(f"Project not found: {project_root}")

        memory = self._store.get_project_memory(memory_id)
        if not memory or memory.project_id != project.id:
            raise ValueError(f"Memory not found for project: {memory_id}")

        if hard_delete:
            self._store.hard_delete_project_memory(memory_id, project.id)
            return {"archived": False, "deleted": True}

        self._store.archive_project_memory(memory_id)
        return {"archived": True, "deleted": False}


class UserMemoryService:
    def __init__(self, store: AgentMemoryStore) -> None:
        self._store = store

    async def remember(
        self,
        content: str,
        source: str | None = None,
        source_ref: str | None = None,
    ) -> UserMemoryRecord:
        existing = self._store.list_active_user_memories()
        existing_contents = [m.content for m in existing]
        ok, reasons = evaluate_user_memory_quality(content, existing_contents)
        if not ok:
            logger.warning("user memory rejected: %s", "; ".join(reasons))
            raise MemoryQualityError(reasons)

        cleaned_content = content.strip()
        vector = await embed_one(cleaned_content)

        return self._store.create_user_memory(
            content=cleaned_content,
            source=_clean_optional(source),
            source_ref=_clean_optional(source_ref),
            vector=vector,
        )

    def similar(self, memory: UserMemoryRecord) -> list[tuple[UserMemoryRecord, float]]:
        """Other active user memories that may state the same fact as `memory`."""
        found = self._store.similar_user_memories(memory, _SIMILAR_LIMIT)
        return [(m, s) for m, s in found if s >= SIMILAR_THRESHOLD]

    async def search(
        self,
        query: str,
        k: int = 8,
        offset: int = 0,
        include_archived: bool = False,
    ) -> list[UserMemoryRecord]:
        limit = _clamp(k, 1, 25)
        skip = _clamp(offset, 0, 100)

        candidates = self._store.search_user_memories(
            query_vector=pack_vector(await embed_one(query)),
            query=query,
            limit=max(_MIN_CANDIDATES, skip + limit),
            include_archived=include_archived,
        )
        return await _relevant(query, candidates, limit, skip)

    def purge_archived(self, days: int = 90) -> int:
        before = (datetime.now(tz=UTC) - timedelta(days=days)).isoformat()
        return self._store.purge_archived_user_memories(before)

    async def update(
        self,
        memory_id: int,
        content: str | None = None,
        archive: bool = False,
    ) -> UserMemoryRecord:
        memory = self._store.get_user_memory(memory_id)
        if not memory:
            raise ValueError(f"User memory not found: {memory_id}")

        if content and looks_like_secret(content):
            raise MemoryQualityError(["Updated memory content looks like it may contain a secret or credential."])

        vector = None
        if not archive:
            content_for_embed = content.strip() if content else memory.content
            vector = await embed_one(content_for_embed)

        return self._store.update_user_memory(
            memory_id=memory_id,
            content=content.strip() if content else None,
            archived_at=datetime.now(tz=UTC).isoformat() if archive else None,
            vector=vector,
        )

    def forget(self, memory_id: int, hard_delete: bool = False) -> dict:
        memory = self._store.get_user_memory(memory_id)
        if not memory:
            raise ValueError(f"User memory not found: {memory_id}")

        if hard_delete:
            self._store.hard_delete_user_memory(memory_id)
            return {"archived": False, "deleted": True}

        self._store.archive_user_memory(memory_id)
        return {"archived": True, "deleted": False}
