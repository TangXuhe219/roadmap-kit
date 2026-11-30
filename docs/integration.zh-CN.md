# 接入指南

如何把 roadmap-kit 接入项目与各类编码 agent。英文版：[integration.md](integration.md)。

## 总览：三层接入，自由组合

| 层 | 受众 | 做什么 | 接入成本 |
|---|---|---|---|
| 只读 CLI | 人 + agent | `check.py` / `gen.py` / `next_id.py` / `touch.py` / `landing.py` | 零：直接跑脚本 |
| 会话钩子 | 自动 | PostToolUse 采集触碰文件；Stop 落一条账并推进状态 | 两条 hook 配置 |
| MCP server | 任意 agent | 7 个工具，与 CLI 同一套代码路径；写工具带门禁 | 一份客户端配置 |

任意组合都成立；有 MCP 没钩子时，agent 应在收尾时显式调用 `roadmap_landing`。

## 项目接入

一切都位于**每个项目内部**的 `docs/roadmap/`：`tracks.json`（泳道）、
`milestones.json`（可选）、`items/*.md`（一件事一个文件）、`rank-log.jsonl` +
`landings.jsonl`（只追加账本）、`generated/`（生成视图——禁止手改）。字段语义见
[spec.zh-CN.md](spec.zh-CN.md)。

**单项目**：每个 CLI 入口都接受 `--root <目录>`；不传时，工具从当前目录向上找到
`docs/roadmap/tracks.json` 为止——完全不需要注册：

```bash
cd /你的项目路径
python /roadmap-kit路径/roadmap/check.py
```

**多项目**：把 `projects.example.json` 复制为**工具仓根目录**下的 `projects.json`：

```json
{
  "version": 1,
  "projects": [
    { "key": "web", "name": "Website Redesign", "root": "D:/code/my-site" },
    { "key": "app", "name": "Mobile App", "root": "D:/code/my-app" }
  ]
}
```

- `key` —— 稳定标识：看板 tab、钩子路由、MCP `project` 参数都用它。
- `name` —— 显示名。`root` —— 机器本地绝对路径。

注册表是看板 tab 与钩子路由的单一真相源：钩子按路径把触碰文件路由到所属项目，各项目写各自的
`docs/roadmap/`。`projects.json` **刻意被 gitignore**——root 是机器本地路径，本工具按单机
设计。看板、钩子、MCP server 重启后生效新注册表。

**泳道与条目示例。** `tracks.json`（slug 兼作条目 id 前缀；改 slug 等于改 id 空间，禁止）：

```json
{
  "version": 1,
  "tracks": [
    { "slug": "APP", "name": "Application", "order": 10, "desc": "Product behavior and code" },
    { "slug": "DOCS", "name": "Documentation", "order": 20, "desc": "Guides and reference" }
  ]
}
```

完整条目示例（`docs/roadmap/items/RM-APP-002.md`）：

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

一句用户可感知的价值——是什么变好了，不是怎么实现。

## Ordering rationale

为什么排这个位 / 串行排在谁后面。
```

## 逐 harness 配置钩子

钩子只采集**原样事实**：`--mode touch` 把文件追加到 `docs/roadmap/.touches.jsonl`；
`--mode finalize`（Stop）把本会话的文件交给 `landing.py` 的逻辑，归属与状态推进等
一切判断都在那里。钩子永远退出码 0、不往 stdout 写东西——不可能阻塞或弄脏任何东西。

**Claude Code** —— `.claude/settings.json`（项目级）或 `~/.claude/settings.json`（用户级）：

```json
{
  "hooks": {
    "PostToolUse": [
      { "matcher": "Edit|Write",
        "hooks": [ { "type": "command",
                     "command": "python /roadmap-kit绝对路径/roadmap/hooks/session_touch.py --mode touch --session ${CLAUDE_SESSION_ID}" } ] }
    ],
    "Stop": [
      { "hooks": [ { "type": "command",
                     "command": "python /roadmap-kit绝对路径/roadmap/hooks/session_touch.py --mode finalize --session ${CLAUDE_SESSION_ID}" } ] }
    ]
  }
}
```

**ZCode** —— `config.json`，`hooks.events.PostToolUse` / `hooks.events.Stop`：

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

**通用契约（任意 harness）。** `session_touch.py` 刻意做成 harness 无关。任何 harness
只要能（1）在文件编辑工具之后（类 PostToolUse）和回合结束时（类 Stop）跑一条命令，
（2）把钩子负载以 JSON 从 stdin 管进来，（3）提供会话 id，就能获得完整的自动记录：

- **stdin**：在负载里递归查找 `file_path`、`notebook_path`、`path` 键——只收已知键，
  不猜语义。
- **会话 id**：`--session` 优先，其次环境变量 `CLAUDE_SESSION_ID`、`SESSION_ID`、
  `ZCODE_SESSION_ID`（取第一个非空的）。
- **路由**：采集到的绝对路径经 `projects.json` 注册表路由到所属项目；不在任何注册
  root 内的文件直接丢弃。

**Codex CLI / Gemini CLI**：两者（截至撰写时）都没有文档化的 PostToolUse/Stop 钩子
机制。改为让 agent 在收尾时显式落账：调用 MCP 工具 `roadmap_landing`（见下），或运行
`landing.py --files "src/a.py,tests/test_a.py" --tests "pytest 12/12"`。
若任一 harness 在官方文档中新增了 hooks，上面的通用契约原样适用。

## 逐客户端配置 MCP server

`roadmap/mcp_server.py` 是单文件、零依赖、换行分隔的 JSON-RPC 2.0 **stdio** server：
不开端口，日志走 stderr，stdout 只承载协议。`--root <目录>` 钉死单个项目；不带时服务
`projects.json` 注册表里的全部项目（每次调用传 `"project": "<key>"`）；两者都没有时从
当前目录发现。`--read-only` 只暴露四个只读工具——写工具从 `tools/list` 隐藏，调用时也
会被拒绝。Windows：正斜杠绝对路径处处可用（`D:/tools/...`）。

**Claude Code** —— 项目 `.mcp.json`：

```json
{
  "mcpServers": {
    "roadmap-kit": {
      "command": "python",
      "args": ["/roadmap-kit绝对路径/roadmap/mcp_server.py", "--root", "/你的项目绝对路径"]
    }
  }
}
```

或 `claude mcp add roadmap-kit -- python /roadmap-kit绝对路径/roadmap/mcp_server.py --root /你的项目绝对路径`

**Claude Desktop** —— `claude_desktop_config.json`：`mcpServers` 形状与上面 Claude
Code 的块完全相同。

**Codex CLI** —— `~/.codex/config.toml`：

```toml
[mcp_servers.roadmap-kit]
command = "python"
args = ["/roadmap-kit绝对路径/roadmap/mcp_server.py", "--root", "/你的项目绝对路径"]
```

**Gemini CLI** —— `~/.gemini/settings.json`：`mcpServers` JSON 形状与上面 Claude Code
的块完全相同。

**Cursor** —— `.cursor/mcp.json`（项目级）或 `~/.cursor/mcp.json`（全局），`mcpServers`
形状与上面相同；具体位置请以 Cursor 当前文档为准（此前挪过位置）。

**ZCode** —— `config.json`，`mcp.servers`：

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

**协议兼容性**：`initialize` 握手时代协商 `2024-11-05`、`2025-03-26`、`2025-06-18`
（客户端版本已知则原样回显，否则回最新支持的）；无状态 `2026-07-28` 时代经
`server/discover` 应答（身份、版本、instructions）。工具失败以 `isError: true` 的
正常结果返回；JSON-RPC error 只留给协议级问题。支持 `ping`、`tools/list`、
`resources/list`、`prompts/list`。

## 技能安装器

技能文件（`skills/roadmap-kit/SKILL.md`）教会 agent 工作流：开工先读看板、禁止手挑
id、收尾落账、尊重门禁。

```bash
python roadmap/install.py --list                # 支持的 agent + 引用路径
python roadmap/install.py claude                # 项目级（cwd）
python roadmap/install.py claude --global       # 用户级（~）
python roadmap/install.py claude --uninstall
```

| Agent | 项目级 | 用户级（`--global`） | 策略 |
|---|---|---|---|
| `claude` | `.claude/skills/roadmap-kit/SKILL.md` | 同路径，位于 `~` 下 | 独立文件 |
| `zcode` | `.zcode/skills/roadmap-kit/SKILL.md` | 同路径，位于 `~` 下 | 独立文件 |
| `opencode` | `.opencode/skills/roadmap-kit/SKILL.md` | `~/.config/opencode/skills/roadmap-kit/SKILL.md` | 独立文件 |
| `codex` | `AGENTS.md`（小节） | `~/.codex/AGENTS.md` | 共享文件内追加小节 |
| `gemini` | `GEMINI.md`（小节） | `~/.gemini/GEMINI.md` | 共享文件内追加小节 |
| `cursor` | `.cursor/rules/roadmap-kit.mdc` | 无（仅项目级） | 独立规则文件 |
| `windsurf` | `.windsurf/rules/roadmap-kit.md` | `~/.codeium/windsurf/memories/global_rules.md` | 共享文件内追加小节 |

表内每个路径都引自厂商文档（`--list` 会打印引用来源）。规则：引用不了安装路径的
agent 不进表——一条悄悄写文件而 agent 从不读的路径比不支持更糟。「小节」式安装向
共享文件追加 `## roadmap-kit` 小节，重装时原地替换（幂等）。

## agent 工作流

面向 agent 的完整流程在
[`skills/roadmap-kit/SKILL.md`](../skills/roadmap-kit/SKILL.md)。简版：

1. **开工前**：读 `roadmap_board`（或跑 `check.py --strict`）；触碰在飞条目附近的
   文件前先看 `claimed_by`。
2. **领任务**：`roadmap_next_id` / `next_id.py --new`——禁止手挑编号。
3. **工作中**：触碰 `write_scope` 即 `in-progress`，触碰测试即 `verifying`——没有
   任何东西会自动完成。
4. **收尾**：`roadmap_landing`（或 `landing.py --files ...`），带上你实际写的文件、
   测试结论，以及——仅在确定完成时——`completed`。
