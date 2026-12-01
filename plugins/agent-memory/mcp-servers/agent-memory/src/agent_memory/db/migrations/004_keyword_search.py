"""
Add FTS5 keyword indexes over project and user memory content.

Each index is an external-content FTS5 table that stores only the index, not a
second copy of the text. Triggers keep it in sync with inserts, content updates,
and deletes, and the final rebuild indexes the memories that already exist.
"""

from yoyo import step

__depends__ = {"003_remove_fields"}


def _keyword_index(memories: str, index: str) -> list[str]:
    return [
        f"""CREATE VIRTUAL TABLE IF NOT EXISTS {index} USING fts5(
            content, content='{memories}', content_rowid='id', tokenize='porter unicode61'
        )""",
        f"""CREATE TRIGGER IF NOT EXISTS {index}_insert AFTER INSERT ON {memories} BEGIN
            INSERT INTO {index}(rowid, content) VALUES (new.id, new.content);
        END""",
        f"""CREATE TRIGGER IF NOT EXISTS {index}_delete AFTER DELETE ON {memories} BEGIN
            INSERT INTO {index}({index}, rowid, content) VALUES ('delete', old.id, old.content);
        END""",
        f"""CREATE TRIGGER IF NOT EXISTS {index}_update AFTER UPDATE OF content ON {memories} BEGIN
            INSERT INTO {index}({index}, rowid, content) VALUES ('delete', old.id, old.content);
            INSERT INTO {index}(rowid, content) VALUES (new.id, new.content);
        END""",
        f"INSERT INTO {index}({index}) VALUES ('rebuild')",
    ]


steps = [
    step(sql)
    for sql in _keyword_index("project_memories", "project_memory_fts")
    + _keyword_index("user_memories", "user_memory_fts")
]
