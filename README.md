# roadmap-kit

<!-- mcp-name: io.github.TangXuhe219/roadmap-kit -->

Roadmap-as-code for AI-agent development: Markdown items, write-scope parallel batching,
evidence-gated completion — with a local kanban board, session hooks that auto-track what
agents touch, and a zero-dependency stdio MCP server.

简体中文版：[README.zh-CN.md](README.zh-CN.md)

| | | | | |
|---|---|---|---|---|
| [![CI](https://github.com/TangXuhe219/roadmap-kit/actions/workflows/ci.yml/badge.svg)](https://github.com/TangXuhe219/roadmap-kit/actions/workflows/ci.yml) | [![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE) | [![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/) | [![MCP](https://img.shields.io/badge/context-MCP-7c3aed.svg)](https://modelcontextprotocol.io) | [![Dependencies](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](#quick-start) |

## The gap it fills

**Reads your tasks, not another database.** Existing task managers *manage tasks for
you*: their own schema becomes a second source of truth that drifts from the code.
roadmap-kit *reads your tasks*: an item is a Markdown file in your repo
(`docs/roadmap/items/RM-<TRACK>-<NNN>.md`), co-edited by humans and agents through git.

**Parallel batching, mechanically derived.** When several agent sessions run at once,
"who may touch which files simultaneously" is usually a judgment call. Here every item
declares `write_scope` globs, and the planner outputs *parallel batches* — ready items
with conservatively disjoint scopes — instead of a full ordering. Overlap means serial,
by construction, not by negotiation.

**Completion is gated by evidence, not by commits.** Touching an item's files means
"in flight"; touching its tests means "awaiting verification"; `done` is never flipped
automatically — it requires an explicit declaration, a machine-checkable evidence type
(unit tests / predicate), and a test conclusion in the same call.

**Register once, use everywhere.** The local kanban board (for humans), the CLI,
session hooks (automatic capture), and the MCP server (any agent) all read — and
gate-write — the same Markdown files.

## Works with

| Agent | Skill installer | Hooks (auto-tracking) | MCP server |
|---|---|---|---|
| Claude Code | `claude` | PostToolUse / Stop | `.mcp.json` or `claude mcp add` |
| Codex CLI | `codex` (section in `AGENTS.md`) | — | `~/.codex/config.toml` |
| ZCode | `zcode` | PostToolUse / Stop | `config.json` (`mcp.servers`) |
| Gemini CLI | `gemini` (section in `GEMINI.md`) | — | `~/.gemini/settings.json` |
| Cursor | `cursor` (`.cursor/rules/*.mdc`) | — | `.cursor/mcp.json` (see current Cursor docs) |
| OpenCode | `opencode` | — | manual (any MCP client config) |
| Windsurf | `windsurf` (section in rules) | — | manual (any MCP client config) |
| DeepSeek Harness | plugin (bundled skill) | native (touch + landing) | plugin (bundled server) |
| any MCP client | — | — | stdio JSON-RPC, zero dependencies |

The installer only writes paths cited by vendor documentation — an agent whose install
path cannot be cited gets no table row. Details: [docs/integration.md](docs/integration.md).

## Quick start

Clone and run — there is nothing to install (Python 3.10+ standard library only):

```bash
git clone https://github.com/TangXuhe219/roadmap-kit
cd roadmap-kit
python roadmap/check.py --strict --root example   # sanity-check the bundled example
```

From *your* project root, the CLI discovers `docs/roadmap/tracks.json` by walking up
from the current directory:

```bash
python /absolute/path/to/roadmap-kit/roadmap/check.py
```

Onboard your project in three steps:

1. Create `docs/roadmap/tracks.json` and `docs/roadmap/items/` in your project — or copy
   [`example/`](example/README.md) and edit it into shape.
2. *(Optional)* Managing several projects? Copy `projects.example.json` to `projects.json`
   (kit root) and register each project's `key` / `name` / `root`. It is gitignored so
   machine-local absolute paths never enter git.
3. Start the board:

```bash
python /absolute/path/to/roadmap-kit/roadmap/serve.py   # http://127.0.0.1:1422, one tab per project
```

## MCP setup

The server is a single stdio script — no ports, no packages. Point `--root` at *your*
project root. On Windows, use absolute paths with forward slashes
(`D:/tools/roadmap-kit/...`). Add `"--read-only"` to the args to expose only the four
read tools.

**Claude Code** — project `.mcp.json`:

```json
{
  "mcpServers": {
    "roadmap-kit": {
      "command": "python",
      "args": [
        "/absolute/path/to/roadmap-kit/roadmap/mcp_server.py",
        "--root", "/absolute/path/to/your-project"
      ]
    }
  }
}
```

or the one-liner:

```bash
claude mcp add roadmap-kit -- python /absolute/path/to/roadmap-kit/roadmap/mcp_server.py --root /absolute/path/to/your-project
```

**Claude Desktop** (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "roadmap-kit": {
      "command": "python",
      "args": [
        "/absolute/path/to/roadmap-kit/roadmap/mcp_server.py",
        "--root", "/absolute/path/to/your-project"
      ]
    }
  }
}
```

**Codex CLI** (`~/.codex/config.toml`):

```toml
[mcp_servers.roadmap-kit]
command = "python"
args = ["/absolute/path/to/roadmap-kit/roadmap/mcp_server.py", "--root", "/absolute/path/to/your-project"]
```

**Gemini CLI** (`~/.gemini/settings.json`) and **Cursor** (`.cursor/mcp.json`; check
Cursor's current docs for the exact location):

```json
{
  "mcpServers": {
    "roadmap-kit": {
      "command": "python",
      "args": [
        "/absolute/path/to/roadmap-kit/roadmap/mcp_server.py",
        "--root", "/absolute/path/to/your-project"
      ]
    }
  }
}
```

Without `--root`, the server serves every project in the `projects.json` registry
(pass `"project": "<key>"` per call); with neither, it discovers from the cwd.

### Tools

| Tool | What it does | Key parameters |
|---|---|---|
| `roadmap_board` | Board digest: tracks, milestones, every item, computed parallel batches. Read before starting work. | `project` |
| `roadmap_check` | Runs the validator; returns exit code + full output. | `project`, `strict` |
| `roadmap_next_id` | Issues the next free item id for a track — never hand-pick numbers. | `track` (required), `project` |
| `roadmap_touch` | Given repo-relative files, reports which items' write scopes they hit, with stale flags. | `files` (required), `project` |
| `roadmap_create_item` | Creates an item skeleton (frontmatter + body stubs); same gates as the CLI. | `track`, `title`, `scope` (required); optional `priority`, `deps`, `refs`, `evidence`, `status`, `defer_trigger` |
| `roadmap_set_status` | Advances one item's status; blocked needs a re-open condition, done needs evidence. | `id`, `status` (required), `defer_trigger` |
| `roadmap_landing` | Records a landing at session end: maps files to items, auto-advances statuses, optionally completes. | `files` (required), `session`, `tests`, `completed`, `apply` |

Write tools enforce the same gates as the board and are hidden entirely under
`--read-only`.

## DeepSeek Harness plugin

`dsh` installs this repository as one npm bundle: the plugin registers the same seven
tools as native `roadmap_*` tools and ships the workflow skill, so one install serves
every project on the machine. The project root follows the session's directory instead
of a fixed `--root`, every tool proxies the bundled MCP server, which stays the only
implementation of the gates, and a Roadmap button under the composer opens the
project's kanban in the Harness's own right-sidebar Browser tab.

```bash
dsh plugin --profile <profile> add dsh-roadmap-kit
```

For development, point the plugin manager's `install_bundle` at this repository instead
of a published version — a local install links the checkout, so edits apply without
republishing. Requirements, row configuration and the publishing checklist:
[docs/plugin.md](docs/plugin.md).

## Hooks (auto-tracking)

In DeepSeek Harness the plugin does both phases natively, from the Harness event
stream, with no hook configuration and no session-id plumbing — see
[docs/plugin.md](docs/plugin.md#session-tracking). The script below is for the
harnesses that only expose command hooks.

`roadmap/hooks/session_touch.py` works in two phases. `--mode touch` runs on
**PostToolUse** (matcher `Edit|Write`): it appends the touched files to each project's
`docs/roadmap/.touches.jsonl` — pure logging, no judgment. `--mode finalize` runs on
**Stop**: it takes the files touched since this session's last landing, records one
landing, and advances statuses. A broken hook loses one log line; it can never corrupt
the roadmap (always exits 0, writes nothing to stdout).

**Claude Code** (`.claude/settings.json`):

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

**ZCode** (`config.json`):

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

Any harness that can run a command, pipe hook JSON on stdin, and provide a session id
can be wired the same way — see [docs/integration.md](docs/integration.md).

## The CLI

All commands take `--root <dir>` (default: discover `docs/roadmap/tracks.json` from
the current directory upwards):

| Command | What it does |
|---|---|
| `python roadmap/check.py [--strict]` | Validates items; any error → exit 1; warnings only → 0 (1 under `--strict`). |
| `python roadmap/gen.py [--check]` | Regenerates `docs/roadmap/generated/`; `--check` only verifies freshness, writes nothing. |
| `python roadmap/next_id.py <TRACK> [--new ...]` | Issues the next free id; `--new` creates the item skeleton. |
| `python roadmap/touch.py [--files ...] [--json] [--check]` | Which items your current diff touches; `--check` exits 2 on stale in-flight items. |
| `python roadmap/landing.py --files ... [--tests ...] [--completed ...] [--apply]` | Records a landing, advances statuses; `--self-test`, `--check`, `--reconcile` for maintenance. |
| `python roadmap/link_sessions.py` | Resolves item `sessions:` ids to titles/dates (read-only) into `generated/sessions.json`. |
| `python roadmap/serve.py [--port 1422] [--project key]` | Local kanban board: multi-project tabs, drag reorder, gated status writes. |
| `python roadmap/install.py <agent> [--global]` | Installs the agent skill (`--list` shows supported agents; `--uninstall` removes). |

## Status model

`blocked` → `ready` → `in-progress` → `verifying` → `done`, with `blocked` an explicit
bypass. **blocked** parked with a written re-open condition (`defer_trigger`);
**ready** deps satisfied, safe to start; **in-progress** its write scope is being
touched (set automatically); **verifying** implementation and tests changed, evidence
not yet confirmed; **done** declared complete with machine-checkable evidence. Full
field spec and rules: [docs/spec.md](docs/spec.md).

## Example

[`example/`](example/README.md) is a minimal project exercising every status, a
dependency, and the gates:

```bash
python roadmap/check.py --strict --root example
python roadmap/gen.py --root example
python roadmap/serve.py --root example --no-open
```

## Docs

| Document | Contents |
|---|---|
| [docs/origin.md](docs/origin.md) | Origin story: why this tool exists. |
| [docs/design.md](docs/design.md) | Design principles, including deliberate non-goals. |
| [docs/spec.md](docs/spec.md) | Field spec, state machine, validator rules, ledger schemas. |
| [docs/integration.md](docs/integration.md) | Per-client integration: CLI, hooks, MCP, skill installer. |
| [docs/plugin.md](docs/plugin.md) | DeepSeek Harness plugin: install, tools, project discovery, publishing. |
| [SECURITY.md](SECURITY.md) | Security model and reporting. |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Setup, verification gates, commit style. |
| [CHANGELOG.md](CHANGELOG.md) | Release history. |

## Security

- The board binds to `127.0.0.1` only; every write must carry a per-process one-time token (`X-Board-Token`), which cross-site pages cannot read.
- The MCP server speaks stdio only — it never opens a port.
- `--read-only` removes the write tools from the MCP server entirely.
- `projects.json` is gitignored so machine-local absolute paths never enter git.

## Roadmap (dogfooding)

This repository manages its own evolution the same way: the tool's roadmap lives in
[`docs/roadmap/`](docs/roadmap/), one Markdown item per unit of work.

## Contributing

PRs welcome — see [CONTRIBUTING.md](CONTRIBUTING.md) for the verification gates
(`landing.py --self-test`, `check.py --strict`, `gen.py --check`, MCP roundtrip).

## License

[MIT](LICENSE).

## Acknowledgements

The design draws on architecture-decision-record practice (evidence, trade-offs, and
re-open conditions written down) and on community conventions around the Model
Context Protocol.
