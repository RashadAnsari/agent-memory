from dataclasses import dataclass, field


@dataclass
class ProjectRecord:
    id: int
    root_path: str
    name: str
    git_remote: str | None
    remote_fingerprint: str | None
    known_paths: list[str]
    created_at: str
    updated_at: str


@dataclass
class ProjectMemoryRecord:
    id: int
    project_id: int
    content: str
    source: str | None
    source_ref: str | None
    created_at: str
    updated_at: str
    archived_at: str | None
    # Glob patterns, relative to the project root, of the files this memory is a rule for.
    paths: list[str] = field(default_factory=list)
    # Provenance, populated only by cross-project search (all_projects=true).
    project_name: str | None = None
    project_root: str | None = None
    # Set by search on a result returned below the relevance cutoff.
    weak_match: bool = False


@dataclass
class UserMemoryRecord:
    id: int
    content: str
    source: str | None
    source_ref: str | None
    created_at: str
    updated_at: str
    archived_at: str | None
    # Set by search on a result returned below the relevance cutoff.
    weak_match: bool = False
