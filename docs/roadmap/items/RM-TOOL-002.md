---
id: RM-TOOL-002
title: MCP server speaking both protocol eras (initialize handshake + server/discover), 7 tools reusing CLI logic
track: TOOL
priority: 1
status: done
evidence: unit tests (tests/test_mcp_server.py 28/28: both-era handshake, tools/list, gate refusals and write-backs, read-only mode, unknown tool/method errors)
deps: [RM-TOOL-001]
write_scope: [roadmap/mcp_server.py, roadmap/tests/test_mcp_server.py]
refs: []
sessions: []
verify_ref: []
milestone: M-2
claimed_by:
updated: 2026-12-01
---

## Value

Any MCP-capable coding agent can now read and advance the roadmap directly: board digest, validator, id issuing, touch reports, item creation, gated status changes, and session-end landing — without leaving the conversation.

## Ordering rationale

Depends on RM-TOOL-001's Ctx; zero-dependency was non-negotiable (the official SDK pulls compiled wheels), so the protocol slice was hand-rolled per the spec's tools-only surface.
