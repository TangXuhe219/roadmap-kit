# Security Policy

## Reporting a vulnerability

Open a GitHub issue or contact the maintainer directly. This is a small
single-maintainer project; response time is best-effort.

## Security model

roadmap-kit is a **local, single-machine tool**. There is no server, no
accounts, no telemetry.

- **Board (`roadmap/serve.py`)** binds to `127.0.0.1` only. A remote bind
  requires an explicit `--allow-remote` flag and is discouraged. Writes are
  protected by a per-process one-time token injected into the page
  (`X-Board-Token` header); cross-site pages cannot read same-origin tokens,
  which blocks CSRF-constructed write requests.
- **MCP server (`roadmap/mcp_server.py`)** runs over stdio only. It never
  listens on a socket. Its write tools are gated by the same rules as the
  board: `blocked` requires a written re-open condition (`defer_trigger`),
  `done` requires a non-placeholder evidence value. `--read-only` excludes
  write tools from `tools/list` entirely.
- **Session hooks (`roadmap/hooks/session_touch.py`)** only append to
  `.touches.jsonl` inside registered project roots. Files outside the
  registry are dropped at collection time. The hook never blocks your agent
  (always exits 0) and writes nothing to stdout.
- **Session DB access (`roadmap/link_sessions.py`)** opens the session
  database read-only (`mode=ro` + `PRAGMA query_only`), reads only
  `id/title/time_created`, and degrades to an empty index when the DB is
  absent or locked.

## Hardening recommendations

- Run the board only when you are looking at it; stop it when done.
- Treat `projects.json` as machine-local: it is gitignored precisely so
  absolute paths never enter git history.
- On shared machines, enforce read-only at the OS level for anything you
  would not want a misbehaving agent to modify — the in-tool gates are
  defense-in-depth, not a sandbox.
