import logging
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import sqlite_vec
import yoyo

from ..embedding import EMBEDDING_DIM
from ._project_memories import ProjectMemoriesMixin
from ._projects import ProjectsMixin
from ._user_memories import UserMemoriesMixin
from ._utils import keyword_query, pack_vector

# Python 3.12 deprecated the built-in sqlite3 datetime adapter. Yoyo triggers it
# when logging migration timestamps. Registering an explicit adapter fixes the root cause.
sqlite3.register_adapter(datetime, lambda d: d.isoformat())

logger = logging.getLogger(__name__)

_MIGRATIONS_DIR = Path(__file__).parent / "migrations"


class AgentMemoryStore(ProjectsMixin, ProjectMemoriesMixin, UserMemoriesMixin):
    def __init__(self, db_path: str) -> None:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        try:
            self._apply_migrations(db_path)
            self._conn = sqlite3.connect(db_path, check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self._conn.enable_load_extension(True)
            sqlite_vec.load(self._conn)
            self._conn.enable_load_extension(False)
            self._conn.execute("PRAGMA journal_mode = WAL;")
            self._conn.execute("PRAGMA journal_size_limit = 67108864;")
            self._conn.execute("PRAGMA wal_autocheckpoint = 1000;")
            self._conn.execute("PRAGMA foreign_keys = ON;")
            self._ensure_vec_tables()
            self._rules_path = Path(db_path).parent / "path-rules.tsv"
            self.write_path_rules()
        except Exception as exc:
            logger.error("database initialization failed for %s: %s", db_path, exc)
            raise

    def close(self) -> None:
        self._conn.close()

    @contextmanager
    def _transaction(self):
        try:
            yield
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise

    def _write_embedding(self, table: str, memory_id: int, vector: list[float], **columns: object) -> None:
        values = {"memory_id": memory_id, **columns, "embedding": pack_vector(vector)}
        self._conn.execute(f"DELETE FROM {table} WHERE memory_id = ?", (memory_id,))
        self._conn.execute(
            f"INSERT INTO {table} ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
            tuple(values.values()),
        )

    def _archive_embedding(self, table: str, memory_id: int) -> None:
        self._conn.execute(f"UPDATE {table} SET archived = 1 WHERE memory_id = ?", (memory_id,))

    def _candidate_ids(
        self,
        kind: str,
        query_vector: bytes,
        query: str,
        limit: int,
        include_archived: bool,
        project_id: int | None = None,
    ) -> list[int]:
        """Ids of the `limit` nearest memories by embedding, nearest first, then the other of the `limit` best keyword matches.

        `kind` is "project" or "user". Filters run inside both searches, so memories of
        other projects and archived memories never take a place in either list.
        """
        memories = f"{kind}_memories"
        vec_filters, fts_filters, filter_params = [], [], []
        if project_id is not None:
            vec_filters.append("project_id = ?")
            fts_filters.append(f"{memories}.project_id = ?")
            filter_params.append(project_id)
        if not include_archived:
            vec_filters.append("archived = 0")
            fts_filters.append(f"{memories}.archived_at IS NULL")

        rows = self._conn.execute(
            f"SELECT memory_id FROM {kind}_memory_vec WHERE embedding MATCH ? AND k = ?"
            + "".join(f" AND {f}" for f in vec_filters)
            + " ORDER BY distance",
            (query_vector, limit, *filter_params),
        ).fetchall()
        ids = [r[0] for r in rows]

        fts_query = keyword_query(query)
        if fts_query:
            rows = self._conn.execute(
                f"SELECT {memories}.id FROM {kind}_memory_fts"
                f" JOIN {memories} ON {memories}.id = {kind}_memory_fts.rowid"
                f" WHERE {kind}_memory_fts MATCH ?"
                + "".join(f" AND {f}" for f in fts_filters)
                + " ORDER BY rank LIMIT ?",
                (fts_query, *filter_params, limit),
            ).fetchall()
            ids += [r[0] for r in rows if r[0] not in ids]
        return ids

    def _nearest_to(self, kind: str, memory_id: int, k: int, project_id: int | None = None) -> list[tuple[int, float]]:
        """The `k` active memories nearest to a stored one by embedding, as (id, cosine similarity), nearest first.

        Embeddings are unit length, so the cosine similarity is 1 - d^2 / 2 for the L2 distance d.
        """
        table = f"{kind}_memory_vec"
        row = self._conn.execute(f"SELECT embedding FROM {table} WHERE memory_id = ?", (memory_id,)).fetchone()
        if not row:
            return []
        scope = " AND project_id = ?" if project_id is not None else ""
        rows = self._conn.execute(
            f"SELECT memory_id, distance FROM {table} WHERE embedding MATCH ? AND k = ? AND archived = 0{scope}"
            " ORDER BY distance",
            (row[0], k + 1, *([project_id] if project_id is not None else [])),
        ).fetchall()
        return [(r[0], 1 - r[1] ** 2 / 2) for r in rows if r[0] != memory_id][:k]

    def _apply_migrations(self, db_path: str) -> None:
        uri = f"sqlite:///{db_path}"
        backend = yoyo.get_backend(uri)
        migrations = yoyo.read_migrations(str(_MIGRATIONS_DIR))

        # Bootstrap: if this is a pre-yoyo database (has tables but no yoyo tracking),
        # mark the migrations that were already applied so yoyo doesn't re-run them.
        pending = backend.to_apply(migrations)
        if pending:
            already_applied = self._legacy_applied_ids(db_path)
            if already_applied:
                to_mark = [m for m in pending if m.id in already_applied]
                if to_mark:
                    backend.mark_migrations(to_mark)
                    pending = backend.to_apply(migrations)

        with backend.lock():
            backend.apply_migrations(pending)

    def _legacy_applied_ids(self, db_path: str) -> set[str]:
        """Return migration IDs already applied in a pre-yoyo database.

        Uses the schema_migrations table that the old hand-rolled system maintained,
        which is the authoritative record of what was applied before yoyo took over.
        """
        try:
            conn = sqlite3.connect(db_path)
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            conn.close()
        except Exception:
            return set()

        if "projects" not in tables:
            return set()

        applied = {"001_initial"}

        if "schema_migrations" in tables:
            try:
                conn = sqlite3.connect(db_path)
                row = conn.execute("SELECT 1 FROM schema_migrations WHERE version = 2").fetchone()
                conn.close()
                if row:
                    applied.add("002_fingerprint")
            except Exception:
                pass

        return applied

    def _ensure_vec_tables(self) -> None:
        self._ensure_vec_table("project_memory_vec", "project_memories", ["project_id"])
        self._ensure_vec_table("user_memory_vec", "user_memories", [])

    def _ensure_vec_table(self, table: str, memories: str, partition_keys: list[str]) -> None:
        """Create the vec0 table, or rebuild it when its stored definition differs.

        Search filters by project and archived state inside the KNN query, so both live
        in the vec0 table: the project as a partition key, archived as a metadata column.
        A rebuild copies every stored embedding and reads both values from `memories`.
        """
        columns = ["memory_id INTEGER PRIMARY KEY"]
        columns += [f"{key} INTEGER PARTITION KEY" for key in partition_keys]
        columns += ["archived BOOLEAN", f"embedding float[{EMBEDDING_DIM}]"]
        definition = f"CREATE VIRTUAL TABLE {table} USING vec0({', '.join(columns)})"

        with self._transaction():
            # Several servers can start at once; the write lock makes one of them do the rebuild.
            self._conn.execute("BEGIN IMMEDIATE")
            row = self._conn.execute("SELECT sql FROM sqlite_master WHERE name = ?", (table,)).fetchone()
            if row and row[0] == definition:
                return
            embeddings = []
            if row:
                embeddings = self._conn.execute(
                    f"SELECT {table}.memory_id, {table}.embedding,"
                    + "".join(f" {memories}.{key}," for key in partition_keys)
                    + f" {memories}.archived_at IS NOT NULL"
                    f" FROM {table} JOIN {memories} ON {memories}.id = {table}.memory_id"
                ).fetchall()
                self._conn.execute(f"DROP TABLE {table}")
                logger.info("rebuilding %s with %d embeddings", table, len(embeddings))
            self._conn.execute(definition)
            names = ["memory_id", "embedding", *partition_keys, "archived"]
            self._conn.executemany(
                f"INSERT INTO {table} ({', '.join(names)}) VALUES ({', '.join('?' * len(names))})",
                [tuple(r) for r in embeddings],
            )
