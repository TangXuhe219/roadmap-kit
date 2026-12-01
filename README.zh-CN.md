# roadmap-kit

<!-- mcp-name: io.github.TangXuhe219/roadmap-kit -->

面向 AI-agent 开发的「路线图即代码」工具：条目是 Markdown 文件、按写域做并行批次、
以证据门禁完成状态——附带本地看板、自动记录 agent 触碰文件的会话钩子，以及零依赖的
stdio MCP server。

English version: [README.md](README.md)

| | | | | |
|---|---|---|---|---|
| [![CI](https://github.com/TangXuhe219/roadmap-kit/actions/workflows/ci.yml/badge.svg)](https://github.com/TangXuhe219/roadmap-kit/actions/workflows/ci.yml) | [![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE) | [![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/) | [![MCP](https://img.shields.io/badge/context-MCP-7c3aed.svg)](https://modelcontextprotocol.io) | [![Dependencies](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](#%E5%BF%AB%E9%80%9F%E5%BC%80%E5%A7%8B) |

## 它补充什么

**读你的任务，而不是再造一个数据库。** 现有任务管理器「替你管任务」：它们自带的
schema 会变成第二真相源，和代码渐行渐远。roadmap-kit「读你的任务」：条目就是你仓库
里的 Markdown 文件（`docs/roadmap/items/RM-<TRACK>-<NNN>.md`），人和 agent 通过 git
共同编辑。没有数据库，没有导入导出，没有同步步骤。

**并行批次，机械推导。** 多个 agent 会话同时跑时，「谁能同时动哪些文件」通常靠判断。
这里每个条目声明 `write_scope` glob，规划器输出的是*可并行批次*——写域保守不相交的
就绪条目集合——而不是全序。重叠即串行，由构造保证，不靠协商。

**完成由证据门禁，不由提交判定。** 触碰条目文件 = 「在飞」；触碰它的测试 =
「待验」；`done` 永不自动翻转。它要求显式声明完成 + 机器可判的证据类型
（单测 / 谓词）+ 同一次调用里的测试结论。

**一次登记，处处可用。** 本地看板（给人看）、CLI、会话钩子（自动采集）、MCP server
（任何 agent）读的是同一批 Markdown 文件，写入走同一套门禁。

## 适用对象

| Agent | 技能安装器 | 钩子（自动记录） | MCP server |
|---|---|---|---|
| Claude Code | `claude` | PostToolUse / Stop | `.mcp.json` 或 `claude mcp add` |
| Codex CLI | `codex`（`AGENTS.md` 内追加小节） | — | `~/.codex/config.toml` |
| ZCode | `zcode` | PostToolUse / Stop | `config.json`（`mcp.servers`） |
| Gemini CLI | `gemini`（`GEMINI.md` 内追加小节） | — | `~/.gemini/settings.json` |
| Cursor | `cursor`（`.cursor/rules/*.mdc`） | — | `.cursor/mcp.json`（以 Cursor 当前文档为准） |
| OpenCode | `opencode` | — | 手动（任意 MCP client 配置） |
| Windsurf | `windsurf`（规则文件内追加小节） | — | 手动（任意 MCP client 配置） |
| DeepSeek Harness | 插件（技能随包） | 原生（touch + landing） | 插件（server 随包） |
| 任意 MCP client | — | — | stdio JSON-RPC，零依赖 |

安装器只写厂商文档引用过的路径——引用不了的 agent 不进表。细节见
[docs/integration.md](docs/integration.md)。

## 快速开始

Clone 即用——没有任何要安装的东西（仅 Python 3.10+ 标准库）：

```bash
git clone https://github.com/TangXuhe219/roadmap-kit
cd roadmap-kit
python roadmap/check.py --strict --root example   # 自检自带示例
```

在*你的*项目根目录下，CLI 会从当前目录向上发现 `docs/roadmap/tracks.json`：

```bash
python /绝对路径/roadmap-kit/roadmap/check.py
```

接入你的项目只需三步：

1. 在项目里建 `docs/roadmap/tracks.json` 和 `docs/roadmap/items/`——或者抄
   [`example/`](example/README.md) 改一改。
2. *（可选）*要管多个项目？把 `projects.example.json` 复制为 `projects.json`
   （工具仓根目录），登记每个项目的 `key` / `name` / `root`。该文件被 gitignore，
   机器本地绝对路径不会进 git。
3. 起看板：

```bash
python /绝对路径/roadmap-kit/roadmap/serve.py   # http://127.0.0.1:1422，每个项目一个 tab
```

## MCP 配置

server 是单文件 stdio 脚本——不开端口，不装包。`--root` 指向*你的*项目根。
Windows 用户请用正斜杠的绝对路径（`D:/tools/roadmap-kit/...`）。在 args 里加上
`"--read-only"` 可只暴露四个只读工具。

**Claude Code** — 项目 `.mcp.json`：

```json
{
  "mcpServers": {
    "roadmap-kit": {
      "command": "python",
      "args": [
        "/绝对路径/roadmap-kit/roadmap/mcp_server.py",
        "--root", "/绝对路径/your-project"
      ]
    }
  }
}
```

或一行版：

```bash
claude mcp add roadmap-kit -- python /绝对路径/roadmap-kit/roadmap/mcp_server.py --root /绝对路径/your-project
```

**Claude Desktop**（`claude_desktop_config.json`）：

```json
{
  "mcpServers": {
    "roadmap-kit": {
      "command": "python",
      "args": [
        "/绝对路径/roadmap-kit/roadmap/mcp_server.py",
        "--root", "/绝对路径/your-project"
      ]
    }
  }
}
```

**Codex CLI**（`~/.codex/config.toml`）：

```toml
[mcp_servers.roadmap-kit]
command = "python"
args = ["/绝对路径/roadmap-kit/roadmap/mcp_server.py", "--root", "/绝对路径/your-project"]
```

**Gemini CLI**（`~/.gemini/settings.json`）与 **Cursor**（`.cursor/mcp.json`；具体
位置以 Cursor 当前文档为准）：

```json
{
  "mcpServers": {
    "roadmap-kit": {
      "command": "python",
      "args": [
        "/绝对路径/roadmap-kit/roadmap/mcp_server.py",
        "--root", "/绝对路径/your-project"
      ]
    }
  }
}
```

不带 `--root` 时，server 服务于 `projects.json` 注册表里的所有项目（每次调用可传
`"project": "<key>"`）；两者都没有时，从当前目录自动发现。

### 工具清单

| 工具 | 作用 | 关键参数 |
|---|---|---|
| `roadmap_board` | 看板摘要：泳道、里程碑、全部条目、算好的并行批次。开工前先读。 | `project` |
| `roadmap_check` | 跑校验器；返回退出码 + 完整输出。 | `project`、`strict` |
| `roadmap_next_id` | 给泳道发下一个空闲条目 id——禁止手挑编号。 | `track`（必填）、`project` |
| `roadmap_touch` | 给定仓库相对路径，报告命中了哪些条目的写域，带过期标记。 | `files`（必填）、`project` |
| `roadmap_create_item` | 创建条目骨架（frontmatter + 正文桩）；门禁与 CLI 相同。 | `track`、`title`、`scope`（必填）；可选 `priority`、`deps`、`refs`、`evidence`、`status`、`defer_trigger` |
| `roadmap_set_status` | 推进单个条目状态；blocked 需重开条件，done 需证据。 | `id`、`status`（必填）、`defer_trigger` |
| `roadmap_landing` | 收尾落账：文件映射到条目、自动推进状态、可选标记完成。 | `files`（必填）、`session`、`tests`、`completed`、`apply` |

写工具与看板共用同一套门禁；`--read-only` 下完全不出现。

## DeepSeek Harness 插件

`dsh` 可以把本仓库装成一个 npm bundle：插件把同样七个工具注册成原生 `roadmap_*` 工具，并随包
带上工作流技能——装一次就服务本机所有项目。项目根跟随会话目录，而不是写死的 `--root`；每个工具
都代理随包的 MCP server，门禁仍然只有那一份实现；输入框下方的 Roadmap 按钮会把项目看板
开在右栏的浏览器标签里（用 Harness 自带的 Browser 面板）。

```bash
dsh plugin --profile <profile> add dsh-roadmap-kit
```

开发期不用发版：把插件管理器的 `install_bundle` 指向本仓库即可（本地目录安装是软链，改完立刻
生效）。依赖、行配置与发布清单见 [docs/plugin.zh-CN.md](docs/plugin.zh-CN.md)。

## 钩子（自动落账）

在 DeepSeek Harness 里，插件直接从事件流完成这两段，不需要配钩子，也不需要传会话 id，
详见 [docs/plugin.zh-CN.md](docs/plugin.zh-CN.md#会话跟踪)。下面的脚本是给只有命令行钩子的 harness 用的。

`roadmap/hooks/session_touch.py` 分两段工作。`--mode touch` 挂在 **PostToolUse**
（matcher `Edit|Write`）：把触碰的文件逐条追加到所属项目的
`docs/roadmap/.touches.jsonl`——纯采流水，不做判断。`--mode finalize` 挂在 **Stop**：
取出本会话自上次落账以来触碰的文件，落一条账并推进状态。钩子坏了最多丢一行流水，
绝不可能弄脏路线图（永远退出码 0，不往 stdout 写任何东西）。

**Claude Code**（`.claude/settings.json`）：

```json
{
  "hooks": {
    "PostToolUse": [
      { "matcher": "Edit|Write",
        "hooks": [ { "type": "command",
                     "command": "python /绝对路径/roadmap-kit/roadmap/hooks/session_touch.py --mode touch --session ${CLAUDE_SESSION_ID}" } ] }
    ],
    "Stop": [
      { "hooks": [ { "type": "command",
                     "command": "python /绝对路径/roadmap-kit/roadmap/hooks/session_touch.py --mode finalize --session ${CLAUDE_SESSION_ID}" } ] }
    ]
  }
}
```

**ZCode**（`config.json`）：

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

任何「能跑命令 + 往 stdin 管钩子 JSON + 能给会话 id」的 harness 都能照此接入——见
[docs/integration.md](docs/integration.md)。

## CLI 一览

所有命令都接受 `--root <目录>`（默认：从当前目录向上发现 `docs/roadmap/tracks.json`）：

| 命令 | 作用 |
|---|---|
| `python roadmap/check.py [--strict]` | 校验条目；有任何 error → 退出码 1；仅 warning → 0（`--strict` 时 1）。 |
| `python roadmap/gen.py [--check]` | 重新生成 `docs/roadmap/generated/`；`--check` 只判过期，不写文件。 |
| `python roadmap/next_id.py <TRACK> [--new ...]` | 发下一个空闲 id；`--new` 直接建条目骨架。 |
| `python roadmap/touch.py [--files ...] [--json] [--check]` | 当前改动触碰了哪些条目；`--check` 对在飞条目过期时退出码 2。 |
| `python roadmap/landing.py --files ... [--tests ...] [--completed ...] [--apply]` | 落一条账、推进状态；`--self-test`、`--check`、`--reconcile` 用于维护。 |
| `python roadmap/link_sessions.py` | 把条目 `sessions:` 的 id 解析为标题/日期（只读），写入 `generated/sessions.json`。 |
| `python roadmap/serve.py [--port 1422] [--project key]` | 本地看板：多项目 tab、拖拽调序、带门禁的状态写入。 |
| `python roadmap/install.py <agent> [--global]` | 安装 agent 技能（`--list` 列出支持的 agent；`--uninstall` 移除）。 |

## 状态模型

`blocked` → `ready` → `in-progress` → `verifying` → `done`，`blocked` 是显式旁路。
**blocked** 搁置但写明重开条件（`defer_trigger`）；**ready** 依赖已满足，可以开工；
**in-progress** 写域正被触碰（自动置位）；**verifying** 实现和测试都改了，证据尚未
确认；**done** 显式声明完成且有机器可判的证据。字段规范与完整规则：
[docs/spec.md](docs/spec.md)。

## 示例

[`example/`](example/README.md) 是一个最小示例项目，覆盖所有状态、一条依赖和各道门禁：

```bash
python roadmap/check.py --strict --root example
python roadmap/gen.py --root example
python roadmap/serve.py --root example --no-open
```

## 文档

| 文档 | 内容 |
|---|---|
| [docs/origin.md](docs/origin.md) | 起源：这个工具为什么存在。 |
| [docs/design.md](docs/design.md) | 设计原则，包括刻意不做的事。 |
| [docs/spec.md](docs/spec.md) | 字段规范、状态机、校验规则、账本 schema。 |
| [docs/integration.md](docs/integration.md) | 逐客户端接入：CLI、钩子、MCP、技能安装器。 |
| [docs/plugin.zh-CN.md](docs/plugin.zh-CN.md) | DeepSeek Harness 插件：安装、工具、项目发现、发布。 |
| [SECURITY.md](SECURITY.md) | 安全模型与漏洞上报。 |
| [CONTRIBUTING.md](CONTRIBUTING.md) | 环境准备、验证门禁、提交风格。 |
| [CHANGELOG.md](CHANGELOG.md) | 发布历史。 |

## 安全

- 看板只绑 `127.0.0.1`；每次写入都必须携带进程级一次性 token（`X-Board-Token`），跨站页面读不到同源 token。
- MCP server 只走 stdio——从不监听端口。
- `--read-only` 让 MCP server 的写工具彻底消失。
- `projects.json` 被 gitignore，机器本地绝对路径不会进 git。

## 路线图（dogfooding）

本仓库自己的演进也走同一套机制：工具的路线图就在
[`docs/roadmap/`](docs/roadmap/)，一件事一个条目文件。

## 参与贡献

欢迎 PR——验证门禁（`landing.py --self-test`、`check.py --strict`、`gen.py --check`、
MCP 回环测试）见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 许可证

[MIT](LICENSE)。

## 致谢

设计受 ADR（架构决策记录）实践（把证据、权衡与重开条件写下来）与 Model Context
Protocol 社区惯例的影响。
