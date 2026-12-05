"""
Add file patterns to project memories.

paths_json holds a JSON array of glob patterns, relative to the project root, of the
files a memory is a rule for. The hooks show the memory when the agent reads or edits a
matching file. Existing memories get an empty array and keep working as before.
"""

from yoyo import step

__depends__ = {"004_keyword_search"}

steps = [step("ALTER TABLE project_memories ADD COLUMN paths_json TEXT NOT NULL DEFAULT '[]'")]
