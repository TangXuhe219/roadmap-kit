# Integration guide

How to wire roadmap-kit into a project and into coding agents. English version:
[integration.zh-CN.md](integration.zh-CN.md).

## Overview: three layers, mix freely

| Layer | Audience | What it does | Setup cost |
|---|---|---|---|
| Read-only CLI | humans + agents | `check.py` / `gen.py` / `next_id.py` / `touch.py` / `landing.py` | zero: run the script |
| Session hooks | automatic | PostToolUse captures touched files; Stop lands one record and advances statuses | two hook entries |
| MCP server | any agent | 7 tools over the same code path as the CLI; write tools gated | one client config |

Any combination works; MCP without hooks means the agent should call `roadmap_landing`
explicitly at session end.

## Project setup

Everything lives under `docs/roadmap/` **inside each project**: `tracks.json` (lanes),
`milestones.json` (optional), `items/*.md` (one file per unit of work),
`rank-log.jsonl` + `landings.jsonl` (append-only ledgers), and `generated/`
(GENERATED views — never hand-edit). Field semantics: [spec.md](spec.md).

**Single project**: every CLI entry takes `--root <dir>`; without it, the tools walk up
from the current directory until they find `docs/roadmap/tracks.json` — no registration
needed:

```bash
cd /path/to/your-project
python /path/to/roadmap-kit/roadmap/check.py
```

**Multiple projects**: copy `projects.example.json` to `projects.json` at the **kit
root**:

```json
{
  "version": 1,
  "projects": [
    { "key": "web", "name": "Website Redesign", "root": "D:/code/my-site" },
    { "key": "app", "name": "Mobile App", "root": "D:/code/my-app" }
  ]
}
```

- `key` — stable id used by board tabs, hook routing, and the MCP `project` parameter.
- `name` — display name. `root` — machine-local absolute path.

The registry is the single source of truth for board tabs and hook routing: hooks route
touched files to the owning project by path, each project writes its own
`docs/roadmap/`. `projects.json` is **gitignored** on purpose — roots are machine-local
paths and this tool is single-machine by design. The board, hooks, and the MCP server
pick up registry changes on restart.

**Example lane and item.** `tracks.json` (slug doubles as the item-id prefix; renaming
a slug renames the id space, so don't):

```json
{
  "version": 1,
  "tracks": [
    { "slug": "APP", "name": "Application", "order": 10, "desc": "Product behavior and code" },
    { "slug": "DOCS", "name": "Documentation", "order": 20, "desc": "Guides and reference" }
  ]
}
```

A complete item (`docs/roadmap/items/RM-APP-002.md`):

```markdown
---
id: RM-APP-002
title: Expose parser errors through the CLI
track: APP
priority: 2
status: ready
evidence: unit tests (parser suite green in CI)
deps: [RM-APP-001]
write_scope: [src/app.py, tests/test_app.py]
refs: []
sessions: []
verify_ref: []
milestone: M-1
claimed_by:
updated: 2026-12-01
---

## Value

One user-perceivable sentence — what improves, not how it is built.

## Ordering rationale

Why this rank / what it serializes behind.
```

## Hooks per harness

Hooks capture *verbatim facts*: `--mode touch` appends files to
`docs/roadmap/.touches.jsonl`; `--mode finalize` (Stop) hands the session's files to the
`landing.py` logic, which owns all judgment (attribution, status advance). The hook
always exits 0 and writes nothing to stdout — it can never block or corrupt anything.

**Claude Code** — `.claude/settings.json` (project) or `~/.claude/settings.json` (user):

```json
{
  "hooks": {
    "PostToolUse": [
      { "matcher": "Edit|Write",
        "hooks": [ { "type": "command",
                     "command": "python /absolute/path/to/roadmap-kit/roadmap/hooks/session_touch.py --mode touch --session ${CLAUDE_SESSION_ID}" } ] }
    ],
    "Stop": [
      { "hooks": [ { "type": "command",
                     "command": "python /absolute/path/to/roadmap-kit/roadmap/hooks/session_touch.py --mode finalize --session ${CLAUDE_SESSION_ID}" } ] }
    ]
  }
}
```

**ZCode** — `config.json`, `hooks.events.PostToolUse` / `hooks.events.Stop`:

```json
{
  "hooks": {
    "events": {
      "PostToolUse": [
        { "matcher": "Edit|Write",
          "hooks": [ { "type": "process", "command": "python",
                       "args": ["D:/tools/roadmap-kit/roadmap/hooks/session_touch.py", "--mode", "touch", "--session", "${CLAUDE_SESSION_ID}"],
                       "timeoutMs": 10000 } ] }
      ],
      "Stop": [
        { "hooks": [ { "type": "process", "command": "python",
                       "args": ["D:/tools/roadmap-kit/roadmap/hooks/session_touch.py", "--mode", "finalize", "--session", "${CLAUDE_SESSION_ID}"],
                       "timeoutMs": 10000 } ] }
      ]
    }
  }
}
```

**Generic contract (any harness).** `session_touch.py` is deliberately harness-agnostic.
Any harness that can (1) run a command after file-editing tools (PostToolUse-like) and
at turn end (Stop-like), (2) pipe the hook payload as JSON on stdin, and (3) provide a
session id, gets full auto-tracking:

- **stdin**: the payload is searched recursively for `file_path`, `notebook_path`, and
  `path` keys — known keys are collected, nothing else is guessed.
- **session id**: `--session` wins, then env vars `CLAUDE_SESSION_ID`, `SESSION_ID`,
  `ZCODE_SESSION_ID` (first set one wins).
- **routing**: collected absolute paths are routed to the owning project via the
  `projects.json` registry; files outside every registered root are dropped.

**Codex CLI / Gemini CLI**: neither documents a PostToolUse/Stop hook mechanism (as of
this writing). Have the agent land explicitly at session end instead: call the MCP tool
`roadmap_landing` (below) or run `landing.py --files "src/a.py,tests/test_a.py" --tests "pytest 12/12"`.
If either harness grows hooks in its official documentation, the generic contract above
applies unchanged.

## MCP server per client

`roadmap/mcp_server.py` is a single-file, zero-dependency, newline-delimited JSON-RPC
2.0 **stdio** server: no socket, logs to stderr, stdout carries protocol only.
`--root <dir>` pins one project; without it the server serves every project in
`projects.json` (pass `"project": "<key>"` per call); with neither it discovers from
the current directory. `--read-only` exposes only the four read tools — write tools are
hidden from `tools/list` and refused at call time. Windows: forward-slash absolute
paths work everywhere (`D:/tools/...`).

**Claude Code** — project `.mcp.json`:

```json
{
  "mcpServers": {
    "roadmap-kit": {
      "command": "python",
      "args": ["/absolute/path/to/roadmap-kit/roadmap/mcp_server.py", "--root", "/absolute/path/to/your-project"]
    }
  }
}
```

or `claude mcp add roadmap-kit -- python /absolute/path/to/roadmap-kit/roadmap/mcp_server.py --root /absolute/path/to/your-project`

**Claude Desktop** — `claude_desktop_config.json`: same `mcpServers` shape as the
Claude Code block above.

**Codex CLI** — `~/.codex/config.toml`:

```toml
[mcp_servers.roadmap-kit]
command = "python"
args = ["/absolute/path/to/roadmap-kit/roadmap/mcp_server.py", "--root", "/absolute/path/to/your-project"]
```

**Gemini CLI** — `~/.gemini/settings.json`: same `mcpServers` JSON shape as the Claude
Code block above.

**Cursor** — `.cursor/mcp.json` (project) or `~/.cursor/mcp.json` (global), same
`mcpServers` shape as above; confirm the exact location against Cursor's current
documentation, as it has moved before.

**ZCode** — `config.json`, `mcp.servers`:

```json
{
  "mcp": {
    "servers": {
      "roadmap-kit": {
        "command": "python",
        "args": ["D:/tools/roadmap-kit/roadmap/mcp_server.py", "--root", "D:/code/your-project"]
      }
    }
  }
}
```

**Protocol compatibility**: the `initialize` handshake era negotiates `2024-11-05`,
`2025-03-26`, `2025-06-18` (echoes the client's version when known, otherwise the
newest supported); the stateless `2026-07-28` era is answered via `server/discover`
(identity, versions, instructions). Tool failures are normal results with
`isError: true`; JSON-RPC errors are reserved for protocol-level problems. `ping`,
`tools/list`, `resources/list`, `prompts/list` are supported.

## Skill installer

The skill file (`skills/roadmap-kit/SKILL.md`) teaches an agent the workflow: read the
board before work, never hand-pick ids, record a landing at session end, respect the
gates.

```bash
python roadmap/install.py --list                # supported agents + cited paths
python roadmap/install.py claude                # project scope (cwd)
python roadmap/install.py claude --global       # user scope (~)
python roadmap/install.py claude --uninstall
```

| Agent | Project scope | User scope (`--global`) | Strategy |
|---|---|---|---|
| `claude` | `.claude/skills/roadmap-kit/SKILL.md` | same path under `~` | dedicated file |
| `zcode` | `.zcode/skills/roadmap-kit/SKILL.md` | same path under `~` | dedicated file |
| `opencode` | `.opencode/skills/roadmap-kit/SKILL.md` | `~/.config/opencode/skills/roadmap-kit/SKILL.md` | dedicated file |
| `codex` | `AGENTS.md` (section) | `~/.codex/AGENTS.md` | section in shared file |
| `gemini` | `GEMINI.md` (section) | `~/.gemini/GEMINI.md` | section in shared file |
| `cursor` | `.cursor/rules/roadmap-kit.mdc` | none (project scope only) | dedicated rules file |
| `windsurf` | `.windsurf/rules/roadmap-kit.md` | `~/.codeium/windsurf/memories/global_rules.md` | section in shared file |

Every path is cited from vendor documentation (`--list` prints the citations). The
rule: an agent whose install path cannot be cited does not get a row — a path that
quietly writes a file the agent never reads is worse than no support. "Section" installs
append a `## roadmap-kit` section to a shared file and replace it on reinstall (idempotent).

## Workflow for agents

The full agent-facing procedure lives in
[`skills/roadmap-kit/SKILL.md`](../skills/roadmap-kit/SKILL.md). Short version:

1. **Before work**: read `roadmap_board` (or run `check.py --strict`); check
   `claimed_by` before touching files near an in-flight item.
2. **Claim work**: `roadmap_next_id` / `next_id.py --new` — never hand-pick numbers.
3. **During work**: touching `write_scope` moves the item to `in-progress`, touching
   tests to `verifying` — nothing auto-completes.
4. **Session end**: `roadmap_landing` (or `landing.py --files ...`) with the files you
   actually wrote, a test conclusion, and — only if certain — `completed`.
