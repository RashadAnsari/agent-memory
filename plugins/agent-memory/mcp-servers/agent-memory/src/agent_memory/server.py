import dataclasses
import logging
from typing import Annotated

from fastmcp import FastMCP
from pydantic import Field

from .memory_service import ProjectMemoryService, UserMemoryService

logger = logging.getLogger(__name__)

_PROJECT_ROOT_DESC = "Absolute path to the project root. Used to scope memory to the correct project."
_CONTENT_DESC = (
    "The durable memory content: one self-contained fact that names its subject, gives the rule and the reason,"
    " and includes the exact identifiers (file paths, function names, error messages, commands) and the plain words"
    " a future search would use. At least 40 characters or 7 words, non-vague, and secret-free."
)
_INCLUDE_ARCHIVED_DESC = "Include soft-deleted memories in results."
_HARD_DELETE_DESC = (
    "Set true to permanently delete the record. An audit event is always kept. Default is soft-delete (archive)."
)
_ID_DESC = "Numeric id of the memory record."
_PATHS_DESC = (
    "Glob patterns, relative to the project root, of the files this memory is a rule for, such as"
    " ['packages/**/*.ts'] or ['migrations/*.sql']. A pattern without a '/' matches the file name in any folder."
    " The memory is then shown to the agent whenever it reads or edits a matching file, even when nobody searches"
    " for it. Set this for a convention or gotcha that applies to certain files or file types; leave it out for"
    " project-wide facts."
)
_QUERY_DESC = (
    "A short question in plain words that a stored memory would answer, with the exact names from the task:"
    " 'How do I run the tests?', 'Why does sync_orders fail with database is locked?'. One topic per search."
)
_WEAK_MATCH_NOTE = (
    " A result with weak_match: true scored below the relevance cutoff; it is returned only because nothing scored"
    " higher and it is also the memory closest in meaning, so check that it applies before using it."
)
_STALE_NOTE = (
    " Memory can be out of date: when a result names a command, file, or setting that the repository contradicts,"
    " follow the repository and correct the memory with {scope}_update."
)

_PROJECT_SEARCH_DESC = (
    "Search project memory by meaning and by keyword, returning only memories relevant to the query, most relevant first. Call this at task start, one topic per search. Write each query as a short question in plain words that a stored memory would answer, with the exact names from the task (file names, function names, commands, error messages), not as a bare list of keywords or a generic question such as 'what are the conventions'. An empty list does not yet mean nothing is stored: before concluding that, always search once more with other words, such as the underlying concept, a synonym, or the error text."
    + _WEAK_MATCH_NOTE
    + _STALE_NOTE.format(scope="project")
    + " Set all_projects: true only when looking for knowledge from other repositories, such as a similar problem solved elsewhere or a convention shared across projects; memories from other projects may not apply to the current one, so check the project_name/project_root provenance on each result. Returns at most k results, starting at offset for pagination. Raises RuntimeError if embedding fails."
)

_USER_SEARCH_DESC = (
    "Search global user memory by meaning and by keyword, returning only memories relevant to the query, most relevant first. Use at session start, one topic per search, with a short question in plain words about the user's preferences for the task at hand. An empty list does not yet mean nothing is stored: before concluding that, always search once more with other words, such as the underlying concept, a synonym, or the error text."
    + _WEAK_MATCH_NOTE
    + _STALE_NOTE.format(scope="user")
    + " Returns at most k results, starting at offset for pagination. Raises RuntimeError if embedding fails."
)


def _record(memory: object) -> dict:
    """A memory as a tool returns it, without the fields that are empty or false."""
    result = dataclasses.asdict(memory)
    if not result.get("weak_match"):
        result.pop("weak_match", None)
    if "paths" in result and not result["paths"]:
        del result["paths"]
    return result


def _with_similar(memory: object, similar: list, scope: str) -> dict:
    """The saved memory, plus any existing memories that may state the same fact."""
    result = _record(memory)
    if similar:
        result["similar_memories"] = [{"id": m.id, "content": m.content, "similarity": round(s, 2)} for m, s in similar]
        result["note"] = (
            "Saved. The memories in similar_memories read much like this one. If one states the same fact, keep"
            f" one copy: put the best wording in one with {scope}_update and archive the other with {scope}_forget."
            " If they are different facts, leave both."
        )
    return result


def _log_tool(name: str, **context: object) -> None:
    parts = " ".join(f"{k}={v!r}" for k, v in context.items())
    logger.debug("tool %s %s", name, parts)


def _register_project_tools(mcp: FastMCP, project_service: ProjectMemoryService) -> None:
    @mcp.tool(name="project_remember")
    async def project_remember(
        project_root: Annotated[str, Field(description=_PROJECT_ROOT_DESC)],
        content: Annotated[str, Field(description=_CONTENT_DESC)],
        source: Annotated[
            str | None, Field(description="Where this knowledge came from, e.g. 'agent' or 'user'.")
        ] = None,
        source_ref: Annotated[
            str | None, Field(description="Optional reference such as a file path, PR number, or test command.")
        ] = None,
        paths: Annotated[list[str] | None, Field(description=_PATHS_DESC)] = None,
    ) -> dict:
        """Store a durable, reusable fact scoped to this project. Call this after completing work when you learned something non-obvious: a decision with rationale, a convention, an architecture fact, a gotcha, or a recurring bug cause. When the fact is a rule for certain files, set paths so it reaches the agent that edits them. Search for the fact first and use project_update if a memory already covers it: the duplicate check only rejects identical text, and a save that reads much like an existing memory is stored and returned with similar_memories, to merge if they state the same fact. Rejected if content is too short, vague, or contains secrets. Idempotent by content: a second call with identical content raises MemoryQualityError (reason: 'duplicates'), confirming the memory already exists without creating a duplicate."""
        _log_tool("project_remember", project=project_root)
        mem = await project_service.remember(
            project_root=project_root,
            content=content,
            source=source,
            source_ref=source_ref,
            paths=paths,
        )
        return _with_similar(mem, project_service.similar(mem), "project")

    @mcp.tool(name="project_search", description=_PROJECT_SEARCH_DESC)
    async def project_search(
        project_root: Annotated[str, Field(description=_PROJECT_ROOT_DESC)],
        query: Annotated[str, Field(description=_QUERY_DESC)],
        k: Annotated[int, Field(description="Maximum relevant results to return. Default 8, max 25.", ge=1, le=25)] = 8,
        offset: Annotated[
            int, Field(description="Number of results to skip for pagination. Default 0.", ge=0, le=100)
        ] = 0,
        include_archived: Annotated[bool, Field(description=_INCLUDE_ARCHIVED_DESC)] = False,
        all_projects: Annotated[
            bool,
            Field(
                description="Set true to search the memories of all known projects instead of only this one."
                " Results then include project_name and project_root showing which project each memory belongs to."
            ),
        ] = False,
    ) -> list:
        _log_tool("project_search", project=project_root, query=query, k=k, offset=offset, all_projects=all_projects)
        results = await project_service.search(
            project_root=project_root,
            query=query,
            k=k,
            offset=offset,
            include_archived=include_archived,
            all_projects=all_projects,
        )
        return [_record(m) for m in results]

    @mcp.tool(name="project_update")
    async def project_update(
        project_root: Annotated[str, Field(description=_PROJECT_ROOT_DESC)],
        id: Annotated[int, Field(description=_ID_DESC)],
        content: Annotated[str | None, Field(description=_CONTENT_DESC)] = None,
        archive: Annotated[bool, Field(description="Set true to soft-delete this memory.")] = False,
        paths: Annotated[
            list[str] | None,
            Field(
                description=_PATHS_DESC + " Replaces the memory's patterns; [] removes them; leave out to keep them."
            ),
        ] = None,
    ) -> dict:
        """Correct, refine, or soft-delete a project memory record, or change the files it is a rule for. Use when a stored memory is inaccurate, incomplete, or outdated: the repo always wins over memory. Prefer updating over forgetting when the core fact is still valid but needs correction. Raises MemoryQualityError if updated content contains secrets or a path pattern is invalid. Raises ValueError if memory not found."""
        _log_tool("project_update", project=project_root, id=id)
        updated = await project_service.update(
            project_root=project_root,
            memory_id=id,
            content=content,
            archive=archive,
            paths=paths,
        )
        return _record(updated)

    @mcp.tool(name="project_forget")
    def project_forget(
        project_root: Annotated[str, Field(description=_PROJECT_ROOT_DESC)],
        id: Annotated[int, Field(description=_ID_DESC)],
        hard_delete: Annotated[bool, Field(description=_HARD_DELETE_DESC)] = False,
    ) -> dict:
        """Soft-delete a project memory so it no longer appears in search results. Default is archive (reversible); set hard_delete: true only when the user explicitly requests permanent removal. A project-scoped audit event is always kept. Raises ValueError if memory not found."""
        _log_tool("project_forget", project=project_root, id=id, hard_delete=hard_delete)
        return project_service.forget(project_root, id, hard_delete=hard_delete)

    @mcp.tool(name="project_purge")
    def project_purge(
        project_root: Annotated[str, Field(description=_PROJECT_ROOT_DESC)],
        days: Annotated[
            int, Field(description="Permanently delete archived memories older than this many days.", ge=1)
        ] = 90,
    ) -> dict:
        """Hard-delete archived project memories older than 'days' to prevent unbounded table growth. Safe to call during memory cleanup sessions. Audit events are always preserved. Returns count of records permanently removed."""
        _log_tool("project_purge", project=project_root, days=days)
        count = project_service.purge_archived(project_root, days)
        return {"purged": count}


def _register_user_tools(mcp: FastMCP, user_service: UserMemoryService) -> None:
    @mcp.tool(name="user_remember")
    async def user_remember(
        content: Annotated[str, Field(description=_CONTENT_DESC)],
        source: Annotated[str | None, Field(description="Where this was observed, e.g. 'agent' or 'user'.")] = None,
        source_ref: Annotated[str | None, Field(description="Optional contextual reference.")] = None,
    ) -> dict:
        """Store a durable, cross-project fact about the user: their preferences, recurring behaviors, background context, global conventions, tool choices, or communication style. Applied across all projects and sessions. Search for the fact first and use user_update if a memory already covers it: the duplicate check only rejects identical text, and a save that reads much like an existing memory is stored and returned with similar_memories, to merge if they state the same fact. Rejected if content is too short, vague, a duplicate, or contains secrets."""
        _log_tool("user_remember")
        mem = await user_service.remember(
            content=content,
            source=source,
            source_ref=source_ref,
        )
        return _with_similar(mem, user_service.similar(mem), "user")

    @mcp.tool(name="user_search", description=_USER_SEARCH_DESC)
    async def user_search(
        query: Annotated[
            str,
            Field(
                description="A short question in plain words that a stored memory about the user would answer, e.g."
                " 'How does the user want answers formatted?', 'Which package manager does the user prefer?'."
            ),
        ],
        k: Annotated[int, Field(description="Maximum relevant results to return. Default 8, max 25.", ge=1, le=25)] = 8,
        offset: Annotated[
            int, Field(description="Number of results to skip for pagination. Default 0.", ge=0, le=100)
        ] = 0,
        include_archived: Annotated[bool, Field(description=_INCLUDE_ARCHIVED_DESC)] = False,
    ) -> list:
        _log_tool("user_search", query=query, k=k, offset=offset)
        results = await user_service.search(
            query=query,
            k=k,
            offset=offset,
            include_archived=include_archived,
        )
        return [_record(m) for m in results]

    @mcp.tool(name="user_update")
    async def user_update(
        id: Annotated[int, Field(description=_ID_DESC)],
        content: Annotated[str | None, Field(description=_CONTENT_DESC)] = None,
        archive: Annotated[bool, Field(description="Set true to soft-delete this memory.")] = False,
    ) -> dict:
        """Correct, refine, or soft-delete a user memory record. Use when observed behavior contradicts a stored memory: update rather than ignore stale entries. Secret-containing updates are rejected."""
        _log_tool("user_update", id=id)
        updated = await user_service.update(
            memory_id=id,
            content=content,
            archive=archive,
        )
        return _record(updated)

    @mcp.tool(name="user_forget")
    def user_forget(
        id: Annotated[int, Field(description=_ID_DESC)],
        hard_delete: Annotated[bool, Field(description=_HARD_DELETE_DESC)] = False,
    ) -> dict:
        """Soft-delete a user memory so it no longer appears in search results. Default is archive (reversible); set hard_delete: true only when the user explicitly requests permanent removal."""
        _log_tool("user_forget", id=id, hard_delete=hard_delete)
        return user_service.forget(id, hard_delete=hard_delete)

    @mcp.tool(name="user_purge")
    def user_purge(
        days: Annotated[
            int, Field(description="Permanently delete archived user memories older than this many days.", ge=1)
        ] = 90,
    ) -> dict:
        """Hard-delete archived user memories older than 'days' to prevent unbounded growth. Audit events are always preserved. Returns count of records permanently removed."""
        _log_tool("user_purge", days=days)
        count = user_service.purge_archived(days)
        return {"purged": count}


def create_server(
    project_service: ProjectMemoryService,
    user_service: UserMemoryService,
    *,
    disable_project_memory: bool = False,
) -> FastMCP:
    mcp = FastMCP("agent-memory")

    if disable_project_memory:
        logger.info("project memory disabled via DISABLE_PROJECT_MEMORY; project_* tools not registered")
    else:
        _register_project_tools(mcp, project_service)

    _register_user_tools(mcp, user_service)

    return mcp
