---
id: RM-APP-001
title: Ship the config loader with test coverage
track: APP
priority: 1
status: done
evidence: unit tests (tests/test_app.py 6/6)
deps: []
write_scope: [tests/**]
refs: []
sessions: []
verify_ref: []
milestone: M-1
claimed_by:
updated: 2026-12-01
---

## Value

Users can load their configuration file without hand-parsing; the loader is the
first unit with full test coverage, so regressions here are caught by CI.

## Ordering rationale

First item in the lane: everything else reads the config it produces.
