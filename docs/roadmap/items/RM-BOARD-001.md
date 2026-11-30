---
id: RM-BOARD-001
title: Board multi-project tabs + hooks route touched files by path
track: BOARD
priority: 2
status: done
evidence: browser-tested (three-project tab switching + token POST write-back + visual check) + stdin-simulated hook payload landing verification
deps: [RM-TOOL-001]
write_scope: [roadmap/serve.py, roadmap/web/**, roadmap/hooks/**]
refs: []
sessions: []
verify_ref: []
milestone: M-1
claimed_by:
updated: 2026-12-01
---

## Value

One port shows every project's roadmap (tab switching, writes carry project context); hooks no longer need a --project early-exit — editing a file lands the ledger in the file's own project, eliminating no-op runs on other projects.

## Ordering rationale

Depends on RM-TOOL-001's Ctx and registry, so it serialized after it.
