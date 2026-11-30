---
id: RM-ONBOARD-001
title: Two projects switched to the shared tool (origin repo migration + second project's planning pool)
track: ONBOARD
priority: 3
status: done
evidence: origin repo switched with data untouched (zero regression, old dir keeps a pointer file) + second project's 16 planning-pool entries migrated (check --strict 0 errors 0 warnings)
deps: [RM-TOOL-001, RM-BOARD-001]
write_scope: [projects.example.json, README.md]
refs: []
sessions: []
verify_ref: []
milestone: M-1
claimed_by:
updated: 2026-12-01
---

## Value

The origin repo switched to the shared tool without touching its data; the second project moved its whole "not-yet-shipped planning pool" from document sections into items plus three milestones — planning became draggable, dependency-aware, auto-accounted structured fact.

## Ordering rationale

Depends on the tool and the board being in place; the write scope spans two repos so each executor committed in its own repo, with the kit only recording the fact.
