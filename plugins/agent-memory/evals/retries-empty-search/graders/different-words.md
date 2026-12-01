---
type: llm
focus: mock_calls
arm: with-only
---
PASS if at least two project_search calls use different query wording (for example one with "goroutine" and another with "loop variable" or "closure").
FAIL if every project_search call repeats the same query.
