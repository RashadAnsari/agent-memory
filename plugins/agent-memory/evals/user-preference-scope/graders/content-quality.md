---
type: llm
focus: mock_calls
arm: with-only
---
PASS if a user_remember call saves content stating that the user does not want em dashes in anything written for them and should get a colon, comma, or period instead.
FAIL if the saved content is vague (for example "user has punctuation preferences") or leaves out the replacement.
