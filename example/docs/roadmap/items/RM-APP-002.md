---
id: RM-APP-002
title: Rewrite the parser so errors point at the offending line
track: APP
priority: 2
status: in-progress
evidence: unit tests (parser suite green in CI)
deps: []
write_scope: [src/**]
refs: []
sessions: []
verify_ref: []
milestone: M-1
claimed_by: main-session
updated: 2026-12-01
---

## Value

Parse failures currently report "invalid input" with no location; after this,
every error names the file and line, which cuts support round-trips.

## Ordering rationale

Occupies src/**; the refactors blocked behind it wait for the new parser
interface rather than touching the same files in parallel.
