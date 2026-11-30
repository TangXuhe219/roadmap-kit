---
id: RM-BOARD-002
title: Board bilingual UI (zh/en toggle), no-registry single-project fallback, --root pin
track: BOARD
priority: 2
status: done
evidence: curl/browser smoke (52/52 i18n keys aligned en-zh, fresh-clone fallback board renders) + tests/test_serve.py 10/10 (fallback, gated writes, token refusal)
deps: [RM-BOARD-001]
write_scope: [roadmap/serve.py, roadmap/web/**]
refs: []
sessions: []
verify_ref: []
milestone: M-2
claimed_by:
updated: 2026-12-01
---

## Value

A fresh clone just works: no projects.json needed (the board pins or discovers one project), and the UI follows the reader's language instead of the author's.

## Ordering rationale

Depends on the tab infrastructure from RM-BOARD-001; the fallback was forced by open-sourcing (users have no registry), the toggle by bilingual docs.
