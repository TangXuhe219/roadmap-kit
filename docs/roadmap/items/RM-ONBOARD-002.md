---
id: RM-ONBOARD-002
title: Public release preparation — anonymization, bilingual docs, MIT, CI, installer, example
track: ONBOARD
priority: 3
status: done
evidence: privacy grep 0 hits on the public tree (projects/paths/session ids/internal ids) + tests/test_install.py 12/12 + example project check --strict 0/0 + CI workflow (3 OS x 3 Python)
deps: [RM-TOOL-002, RM-BOARD-002]
write_scope: [docs/**, skills/**, example/**, .github/**, server.json, projects.example.json, LICENSE]
refs: []
sessions: []
verify_ref: []
milestone: M-2
claimed_by:
updated: 2026-12-01
---

## Value

The tool that grew out of a private project became a public one: origin story and design principles documented bilingually, machine paths and session ledgers kept out of git, and every integration surface (CLI, hooks, MCP, skill installer) documented and smoke-tested.

## Ordering rationale

Depends on the MCP server and board rework being done; release gates are all-or-nothing so this item serialized after both.
