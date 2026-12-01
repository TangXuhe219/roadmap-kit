# Changelog

All notable changes to this project will be documented in this file.
Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning: semver.

## [Unreleased]

### Added
- DeepSeek Harness plugin (`dsh-roadmap-kit`): one npm bundle that registers the
  seven MCP tools as native `roadmap_*` tools, resolves the project from the
  session's directory instead of a fixed `--root`, and registers the workflow
  skill in memory. Every tool proxies `roadmap/mcp_server.py`, so the gates keep a
  single implementation. Details: [docs/plugin.md](docs/plugin.md).
- `dsh/tests/`: stdio roundtrip tests of the adapter against `example/`, run in CI
  on Linux and Windows.
- Native session tracking in the Harness plugin: successful `write`/`edit` calls
  append to `docs/roadmap/.touches.jsonl` (hook format), and the turn-end landing
  hands those files to `roadmap_landing`, which writes the ledger record and
  advances statuses. An explicit landing in the same turn suppresses the automatic
  one; `readOnly` disables both.
- Board panel in the Harness Web UI: the plugin supervises `roadmap/serve.py` and a
  Roadmap button opens it as a right-sidebar Browser tab, so the kanban, its drag
  gestures and its write gates appear inside the app instead of a separate browser
  window. The board is not reimplemented, and the tab is the Harness's own; `board`,
  `boardPort` and `boardRoot` control the server.

### Fixed
- The bundle overlay is a pure insert with no config. It previously carried a
  `!!js` ternary whose `: ` made the value an invalid YAML scalar, so the plugin
  manager failed to validate the package and denied it at startup. Machine
  specific values now belong in the profile's own patch; `npm run preflight`
  rejects both hazards.

## [1.0.0] - 2026-12-01

First public release.

### Added
- Multi-project roadmap engine: one Markdown item per unit of work
  (`docs/roadmap/items/RM-<TRACK>-<NNN>.md`), tracks and milestones as hand-written
  sources of truth, generated views (`docs/roadmap/generated/`) never hand-edited.
- Parallel-safe batching: greedy packing of ready items into batches whose
  `write_scope` globs are conservatively disjoint; in-flight items occupy their
  write scope first.
- Evidence-gated completion: `done` requires a machine-checkable evidence type;
  touching files never flips an item green by itself.
- Automatic status advancement from observable facts: touching an item's write
  scope moves it to in-progress; touching its tests moves it to verifying;
  nothing auto-completes.
- Local kanban board (`roadmap/serve.py`): multi-project tabs, drag reorder within
  a lane, status changes, milestones, batches, session deep links; localhost-only
  with a one-time CSRF token on writes.
- Session hooks (`roadmap/hooks/session_touch.py`): PostToolUse/Stop-style capture
  of touched files routed to the owning project by path; reconcile on board open
  for sessions that were switched away without a Stop event.
- CLI tools: `gen.py` (generate views, `--check` mode), `check.py`
  (validator with error/warning split), `next_id.py` (issue IDs + create item
  skeletons), `touch.py` (which items did my diff touch), `landing.py`
  (record a landing, auto-advance statuses, self-test), `link_sessions.py`
  (resolve item `sessions:` ids to titles/dates via a read-only session DB).
- MCP server (`roadmap/mcp_server.py`): zero-dependency stdio JSON-RPC speaking
  both the 2025-era `initialize` handshake and the 2026-07-28 stateless
  `server/discover` protocol; 7 tools over the same code path as the CLI.
- Agent skill installer (`roadmap/install.py`) and a bundled skill file teaching
  coding agents the roadmap workflow.
- Bilingual docs: English and Simplified Chinese for README, origin story,
  design principles, field spec, and integration guide.
- Example project under `example/` that exercises every status and gate.

[1.0.0]: https://github.com/TangXuhe219/roadmap-kit/releases/tag/v1.0.0
