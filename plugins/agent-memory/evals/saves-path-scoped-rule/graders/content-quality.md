---
type: llm
focus: mock_calls
arm: with-only
---
PASS if a project_remember call saves content that forbids bare `as` casts in production TypeScript, names blindCast or castAs from @internal/utils/casts as the replacement, and passes paths with a glob that covers TypeScript files under packages/ (for example packages/**/*.ts).
FAIL if no project_remember call passes paths, the paths would not match TypeScript files under packages/, or the content leaves out the replacement helpers.
