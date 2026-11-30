---
id: RM-APP-003
title: Batch-validate imported files against the schema registry
track: APP
priority: 3
status: blocked
evidence: unit tests (validator suite green in CI)
deps: [RM-APP-002]
write_scope: [src/**]
refs: []
sessions: []
verify_ref: []
milestone: M-1
claimed_by:
defer_trigger: unblocks once RM-APP-002 lands the new parser interface
defer_review: 2027-01-15
updated: 2026-12-01
---

## Value

Bulk imports today fail halfway through on the first bad file; validating the
whole batch and reporting every offender at once turns a retry loop into a
single fix pass.

## Ordering rationale

Depends on RM-APP-002's parser interface and shares its write scope, so it
serializes behind it instead of touching the same files in parallel.
