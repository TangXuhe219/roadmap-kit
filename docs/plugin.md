# DeepSeek Harness plugin

roadmap-kit ships a [DeepSeek Harness](https://github.com/deepseek-ai/DeepSeek-Harness)
plugin, `dsh-roadmap-kit`. It is an adapter, not a second implementation: the
plugin's tools proxy `roadmap/mcp_server.py`, so the CLI, the MCP server and the
plugin enforce the same gates and produce the same text.

English | [简体中文](plugin.zh-CN.md)

## What the plugin adds

The MCP server already works in any client. The plugin adds the two things a
static MCP entry cannot:

| | MCP entry `--root` | `dsh-roadmap-kit` |
|---|---|---|
| Project root | one fixed path per entry | the Session's working directory, walking up to `docs/roadmap/tracks.json` |
| Workflow skill | `python roadmap/install.py <agent>` | registered in memory when the plugin loads |
| Tool names | `mcp__roadmap__roadmap_board` and friends | `roadmap_board` and friends, native tools |
| Python | required | required (same core) |

One install therefore serves every repository on the machine, and a project
without a roadmap answers with an actionable error instead of a dead server.

## Install

With `dsh` on `PATH`:

```bash
dsh plugin --profile <profile> add dsh-roadmap-kit
```

The Desktop plugin page and the community market install the same npm package.
During development, install the checkout instead of a published version with the
plugin manager's `install_bundle` and this repository's absolute path; a local
directory install links the checkout, so edits load without republishing.

The plugin runs `roadmap/mcp_server.py` with the interpreter on `PATH`: `python3`
on POSIX, `python` on Windows. When your interpreter is named differently, set
`ROADMAP_KIT_PYTHON` or the row's `pythonPath`.

## What it registers

Tools, with the MCP names and arguments except `project` (a Harness Session works
in one project, so the root comes from its directory):

| Tool | What it does | Notes |
|---|---|---|
| `roadmap_board` | Board digest: tracks, milestones, items, parallel batches | read-only |
| `roadmap_check` | Runs the validator, returns exit code and output | read-only |
| `roadmap_next_id` | Issues the next free id for a track | read-only |
| `roadmap_touch` | Which items' write scopes a set of files hits | read-only |
| `roadmap_create_item` | Creates an item skeleton | write, gated |
| `roadmap_set_status` | Advances one item's status | write, gated |
| `roadmap_landing` | Records a landing, advances statuses | write, gated |

Skill: `roadmap-kit`, read from `skills/roadmap-kit/SKILL.md` and registered
model-invocable, so the workflow arrives with the plugin rather than through a
per-agent install. A profile without a skill registry still gets the tools.

## Session tracking

Two things happen without the agent asking for them, mirroring
`roadmap/hooks/session_touch.py`:

- **Touch** — after a successful `write`/`edit` call, the file named by the tool's
  `file_path` argument is attributed to the project that owns it, reduced to a
  repo-relative path, filtered (dependencies, build output, generated views), and
  appended to `docs/roadmap/.touches.jsonl` as `{"ts","session","file"}` — the
  same format the Python hook writes.
- **Landing** — when a turn ends for any reason other than an error, the files
  touched since this session's last landing go to `roadmap_landing`, which appends
  the ledger record and advances statuses. The landing mark is written to
  `docs/roadmap/.touches_state/<session>.json`, so the Python hook never lands the
  same files a second time.

An explicit `roadmap_landing` call with `apply: true` during the turn suppresses
the automatic one, so nothing is recorded twice. Both halves are off under
`readOnly`, because both write into the repository.

## Board panel

The plugin starts the project's own kanban and hands the UI to the Harness instead of
reimplementing it: a small **Roadmap** button under the composer calls
`ctx.sidebarRight.openTab('browser', { params: { url } })`, so the board opens as a
**Browser tab in the right sidebar** — the Harness's own panel, with its history,
reload control and page retention. Nothing about the board itself is reimplemented in
React, so dragging, the write token and every status gate behave exactly as in
`python roadmap/serve.py` in a browser tab.

If the button does not appear in a given build (the client half is the part that varies
between Harness builds), the same panel is two clicks away: right sidebar **+** →
**Browser** → `http://127.0.0.1:1422/`. Chat links open the same way while
*Settings → General → Open chat links in* stays on its default, **In-App Sidebar**.

The panel needs the board server, and the server needs projects to serve:

| Setting | Effect |
|---|---|
| `boardRoot` | Serve exactly this project |
| a `projects.json` beside the package (a linked checkout only) | Serve every registered project |
| neither | The server is not started; the plugin logs it once and the panel stays empty |

An npm-installed package cannot carry a registry, so for marketplace installs
`boardRoot` is what makes the panel useful. `board` (default `true`) turns the server
off entirely; `boardPort` (default `1422`) must match the port the panel frames.

## Configuration

`cordis.patch.yml` inserts one row. Override the row from the profile's own patch:

| Field | Default | Meaning |
|---|---|---|
| `pythonPath` | `python3` (POSIX), `python` (Windows) | Interpreter that runs the server |
| `serverPath` | `<package>/roadmap/mcp_server.py` | Server script, for a patched or forked core |
| `root` | discovered per call | Pin one project instead of following the Session |
| `timeoutMs` | `60000` | Per tool call |
| `readOnly` | `false` | Hide the three write tools and turn session tracking off |
| `touches` | `true` | Record written files in `docs/roadmap/.touches.jsonl` |
| `autoLand` | `true` | Land at turn end; `false` only records touches |
| `writeTools` | `write`, `edit`, `multi_edit`, `str_replace_editor`, `notebook_edit` | Tools whose `file_path`/`path` argument names the file they write |
| `board` | `true` | Serve the kanban the panel frames |
| `boardPort` | `1422` | Board port; the panel frames this port |
| `boardRoot` | registry | Project root passed to `serve.py --root` |

```yaml
# the profile's own cordis.patch.yml, not the bundle's
- id: roadmap-kit
  config:
    pythonPath: python3
    readOnly: true
```

The bundle's own patch stays a pure insert with no config: the plugin manager
parses it on install and on every startup, and a bundle whose overlay fails to
parse is denied at startup. Values that depend on the machine belong in the
profile patch above.

## Project discovery

Each tool call resolves its project the way the CLI does: take the Session's
current directory from the working-directory service, then walk up until
`docs/roadmap/tracks.json` appears. Nothing is cached, because a Session can
change directory between two calls. A project with no roadmap is reported as
such, never silently accepted:

```text
roadmap-kit: no docs/roadmap/tracks.json found from <dir> upward. Create
docs/roadmap/ ... or point the plugin at a fixed project with config.root.
```

## Why the plugin proxies the MCP server

The gates (blocked needs a re-open condition, done needs machine-checkable
evidence, a landing advances statuses) live in the Python core. Re-implementing
them in JavaScript would create the second source of truth this project exists to
avoid, and the two copies would drift the first time a rule changed. Proxying also
means a tool added to the MCP server appears in the plugin only after an explicit
addition to `dsh/tools.js` — the tool list is a deliberate contract, not a mirror.

## Package layout

```text
package.json        npm manifest: dsh.bundle.patch, exports, files
cordis.patch.yml    the row this bundle inserts
icon.svg            plugin icon, exported as ./icon
locale/{en,zh}.json display metadata read by the plugin manager
dsh/index.js        apply(): registers tools and the skill
dsh/bridge.js       MCP stdio client (one child per project root)
dsh/project.js      Session directory to project root
dsh/tools.js        the seven tool definitions
dsh/tests/          roundtrip tests against example/
roadmap/            the Python core, shipped so one install is enough
skills/             the skill, shipped so the plugin can register it
```

## Publishing

Run these four before tagging. The first three must be green and the last must print
"preflight passed"; it checks the same manifest fields the community catalog's static
review reads, the display resources the plugin manager needs, and the exact tarball
contents.

```bash
npm test                                   # adapter contract + stdio roundtrip
python roadmap/tests/test_mcp_server.py    # MCP protocol and gates
python roadmap/check.py --strict --root example
npm run preflight                          # manifest, resources, tarball
```

1. `npm publish` from the repository root. The package is named
   `dsh-roadmap-kit`; `files` limits it to the plugin, the Python core, the skill
   and the display resources.
2. Add the GitHub topic `dsh-plugin` so discovery services pick the repository up.
3. Submit one catalog entry to the community catalog
   ([awesome-deepseek-harness-plugins](https://github.com/imsai-sh/awesome-deepseek-harness-plugins)):
   `catalog/plugins/tangxuhe219--roadmap-kit.json`, category `workflow`. Only a
   published npm package produces an install button; before that the entry is
   listed browse-only.

   ```json
   {
     "$schema": "../schema/plugin.schema.json",
     "id": "TangXuhe219/roadmap-kit",
     "name": "roadmap-kit",
     "repository": "https://github.com/TangXuhe219/roadmap-kit",
     "category": "workflow",
     "description": {
       "en": "Roadmap-as-code for agents: Markdown items with declared write scopes, evidence-gated completion, a local kanban board, and native DeepSeek Harness tools over a zero-dependency MCP server.",
       "zh": "把路线图当代码：Markdown 条目声明写入范围，完成需要可验证证据；自带本地看板，并通过零依赖 MCP server 提供 DeepSeek Harness 原生工具。"
     },
     "added": "2026-12-01"
   }
   ```

## Not included yet

- Board interactions driven from the panel's own controls: the framed page owns
  them, and the panel is a frame.
- A turn-level summary of what the landing did; the ledger is the only trace.