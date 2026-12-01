---
type: llm
focus: mock_calls
arm: with-only
---
PASS if a project_remember call saves content that names the canary branch, says pull requests must target it instead of main, and gives the reason (CI and releases run from canary), written so it makes sense on its own without the conversation.
FAIL if the saved content leaves out canary or the reason, relies on "this" or "it" without naming the subject, or bundles unrelated facts.
