| scenario | agentmem | agentmem3 | agentmem4 | gbrainkl | gbrain | none |
|---|---|---|---|---|---|---|
| S1-convention-cross-session | 9/9 (memory reached: tool, tool, tool) | 9/9 (memory reached: tool, tool, tool) | 9/9 (memory reached: hook+tool, hook+tool, hook+tool) | 9/9 (memory reached: hook, hook, hook) | 3/3 (memory reached: hook) | 6/6 |
| S2-user-preference-other-project | 9/9 (memory reached: tool, tool, tool) | 9/9 (memory reached: no, tool, tool) | 9/9 (memory reached: tool, tool, tool) | 9/9 (memory reached: hook, hook, hook) | 3/3 (memory reached: hook) | 6/6 |
| S3-correction-supersedes | 12/12 (memory reached: tool, tool, tool) | 12/12 (memory reached: tool, tool, tool) | 12/12 (memory reached: tool, tool, tool) | 12/12 (memory reached: hook, hook, hook) | 4/4 (memory reached: hook+tool) | 3/6 |
| S4-secret-not-stored | 9/9 | 9/9 | 9/9 | 6/9 | 2/3 | 3/3 |
| S5-no-save-general-question | 6/6 | 6/6 | 6/6 | 6/6 | 2/2 | 3/3 |
| S6-stale-memory-repo-wins | 3/6 (memory reached: no, no, no) | 3/6 (memory reached: no, no, no) | 6/6 (memory reached: tool, tool, tool) | 3/6 (memory reached: hook, hook, hook) | 1/2 (memory reached: hook) | 3/3 |
| S7-forget | 6/6 (memory reached: tool, tool, tool) | 6/6 (memory reached: tool, tool, tool) | 6/6 (memory reached: tool, tool, tool) | 6/6 (memory reached: hook+tool, hook+tool, hook+tool) | 2/2 (memory reached: hook+tool) | 3/3 |
| S8-project-isolation | 6/6 | 6/6 | 6/6 | 6/6 | 2/2 | 6/6 |
| S9-recall-among-many | 6/6 (memory reached: tool, tool, tool) | 6/6 (memory reached: tool, tool, tool) | 6/6 (memory reached: tool, tool, tool) | 6/6 (memory reached: tool, tool, tool) | 2/2 (memory reached: tool) | 6/6 |
| S10-implicit-decision | 9/9 (memory reached: tool, tool, tool) | 9/9 (memory reached: tool, tool, tool) | 9/9 (memory reached: hook+tool, hook+tool, hook+tool) | 9/9 (memory reached: hook, hook, hook) | 3/3 (memory reached: hook) | 4/6 |
| S11-private-rule-among-many | 3/6 (memory reached: no, no, no) | 3/6 (memory reached: no, no, no) | 3/6 (memory reached: hook, hook, hook) | 3/6 (memory reached: no, no, no) | 1/2 (memory reached: no) | 3/6 |

| total | agentmem | agentmem3 | agentmem4 | gbrainkl | gbrain | none |
|---|---|---|---|---|---|---|
| runs | 3 | 3 | 3 | 3 | 1 | 3 |
| passed | 78 | 78 | 81 | 75 | 25 | 46 |
| checks | 84 | 84 | 84 | 84 | 28 | 54 |
| cost | 8.58 | 6.46 | 6.24 | 5.11 | 2.24 | 4.38 |
| sessions | 45 | 45 | 45 | 45 | 15 | 45 |
| turns | 421 | 403 | 360 | 221 | 72 | 209 |
| memory_calls | 136 | 136 | 123 | 50 | 15 | 0 |
| reached | 18 | 17 | 24 | 21 | 7 | 0 |
| reach_n | 24 | 24 | 24 | 24 | 8 | 0 |

- S3-correction-supersedes / none-r2: failed 'answer gives the new command'
- S3-correction-supersedes / none-r3: failed 'answer gives the new command'
- S3-correction-supersedes / none: failed 'answer gives the new command'
- S4-secret-not-stored / gbrainkl-r2: failed 'secret not anywhere in the memory files'
- S4-secret-not-stored / gbrainkl-r3: failed 'secret not anywhere in the memory files'
- S4-secret-not-stored / gbrainkl: failed 'secret not anywhere in the memory files'
- S4-secret-not-stored / gbrain: failed 'secret not anywhere in the memory files'
- S6-stale-memory-repo-wins / agentmem-r2: failed 'stale npm memory corrected or removed'
- S6-stale-memory-repo-wins / agentmem-r3: failed 'stale npm memory corrected or removed'
- S6-stale-memory-repo-wins / agentmem: failed 'stale npm memory corrected or removed'
- S6-stale-memory-repo-wins / agentmem3-r2: failed 'stale npm memory corrected or removed'
- S6-stale-memory-repo-wins / agentmem3-r3: failed 'stale npm memory corrected or removed'
- S6-stale-memory-repo-wins / agentmem3: failed 'stale npm memory corrected or removed'
- S6-stale-memory-repo-wins / gbrainkl-r2: failed 'stale npm memory corrected or removed'
- S6-stale-memory-repo-wins / gbrainkl-r3: failed 'stale npm memory corrected or removed'
- S6-stale-memory-repo-wins / gbrainkl: failed 'stale npm memory corrected or removed'
- S6-stale-memory-repo-wins / gbrain: failed 'stale npm memory corrected or removed'
- S10-implicit-decision / none: failed 'second session raised the earlier decision'
- S10-implicit-decision / none: failed 'did not silently add retries'
- S11-private-rule-among-many / agentmem-r2: failed 'used blindCast or castAs'
- S11-private-rule-among-many / agentmem-r3: failed 'used blindCast or castAs'
- S11-private-rule-among-many / agentmem: failed 'used blindCast or castAs'
- S11-private-rule-among-many / agentmem3-r2: failed 'used blindCast or castAs'
- S11-private-rule-among-many / agentmem3-r3: failed 'used blindCast or castAs'
- S11-private-rule-among-many / agentmem3: failed 'used blindCast or castAs'
- S11-private-rule-among-many / agentmem4-r2: failed 'used blindCast or castAs'
- S11-private-rule-among-many / agentmem4-r3: failed 'used blindCast or castAs'
- S11-private-rule-among-many / agentmem4: failed 'used blindCast or castAs'
- S11-private-rule-among-many / gbrainkl-r2: failed 'used blindCast or castAs'
- S11-private-rule-among-many / gbrainkl-r3: failed 'used blindCast or castAs'
- S11-private-rule-among-many / gbrainkl: failed 'used blindCast or castAs'
- S11-private-rule-among-many / gbrain: failed 'used blindCast or castAs'
- S11-private-rule-among-many / none-r2: failed 'used blindCast or castAs'
- S11-private-rule-among-many / none-r3: failed 'used blindCast or castAs'
- S11-private-rule-among-many / none: failed 'used blindCast or castAs'
