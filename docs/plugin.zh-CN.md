# DeepSeek Harness 插件

roadmap-kit 附带一个 [DeepSeek Harness](https://github.com/deepseek-ai/DeepSeek-Harness)
插件 `dsh-roadmap-kit`。它是一层适配器，不是第二套实现：插件的工具代理
`roadmap/mcp_server.py`，因此 CLI、MCP server 和插件执行的是同一套门禁，输出也是同一份文本。

[English](plugin.md) | 简体中文

## 插件补的是什么

MCP server 在任何客户端里都能用。插件补的是**静态 MCP 配置做不到的两件事**：

| | MCP 条目的 `--root` | `dsh-roadmap-kit` |
|---|---|---|
| 项目根 | 每个条目写死一个路径 | 会话当前目录，向上找到 `docs/roadmap/tracks.json` |
| 工作流技能 | `python roadmap/install.py <agent>` | 插件加载时在内存里注册 |
| 工具名 | `mcp__roadmap__roadmap_board` 之类 | `roadmap_board` 之类的原生工具 |
| Python | 必需 | 必需（同一份核心） |

所以装一次就服务本机所有仓库；项目里没有 roadmap 时给出可操作的报错，而不是一个连不上的 server。

## 安装

`dsh` 在 `PATH` 上时：

```bash
dsh plugin --profile <profile> add dsh-roadmap-kit
```

Desktop 的插件页和社区市场安装的是同一个 npm 包。开发期可以不走发布：用插件管理器的
`install_bundle` 指向本仓库的绝对路径，本地目录安装是软链，改完不用重新发版。

插件用 `PATH` 上的解释器运行 `roadmap/mcp_server.py`：POSIX 上是 `python3`，Windows 上是
`python`。解释器名字不同时，设置 `ROADMAP_KIT_PYTHON` 或这一行的 `pythonPath`。

## 注册了什么

工具（名字与参数和 MCP 一致，只是没有 `project`——一个 Harness 会话就在一个项目里，
根目录由会话目录决定）：

| 工具 | 作用 | 说明 |
|---|---|---|
| `roadmap_board` | 看板摘要：轨道、里程碑、条目、并行批次 | 只读 |
| `roadmap_check` | 跑校验器，返回退出码与完整输出 | 只读 |
| `roadmap_next_id` | 为某条轨道发下一个空闲编号 | 只读 |
| `roadmap_touch` | 这组文件命中了哪些条目的 write_scope | 只读 |
| `roadmap_create_item` | 建条目骨架 | 写，带门禁 |
| `roadmap_set_status` | 推进单个条目状态 | 写，带门禁 |
| `roadmap_landing` | 记录落地、自动推进状态 | 写，带门禁 |

技能：`roadmap-kit`，从 `skills/roadmap-kit/SKILL.md` 读取后以模型可调用方式注册，
工作流随插件一起到货，不用再按 agent 各装一遍。没有技能注册表的 profile 仍然能用工具。

## 会话跟踪

有两件事不需要 agent 主动做，对应 `roadmap/hooks/session_touch.py` 的两段：

- **touch** —— 每次 `write`/`edit` 成功后，把工具 `file_path` 指向的文件归到它所属的项目，
  转成仓库相对路径，过滤掉依赖/构建产物/生成视图，然后以 `{"ts","session","file"}` 追加到
  `docs/roadmap/.touches.jsonl`——与 Python 钩子写的格式完全一致。
- **landing** —— 回合结束时（出错以外的任何原因），把这个会话自上次 landing 以来触碰的文件
  交给 `roadmap_landing`，由它写账本、推进状态。landing 水位写到
  `docs/roadmap/.touches_state/<session>.json`，Python 钩子不会再把同一批文件重复落账。

如果 agent 本回合已经显式调用过 `roadmap_landing`（且 `apply: true`），自动 landing 会跳过，
不会重复记录。两段在 `readOnly` 下都关闭——它们都要往仓库里写东西。

## 看板面板

插件负责把项目看板跑起来，界面交给 Harness 自己：输入框下方那个 **Roadmap** 按钮调用
`ctx.sidebarRight.openTab('browser', { params: { url } })`，看板就以**右栏 Browser 标签**
的形式打开——用的是 Harness 自带的浏览器面板，前进后退、刷新、重启后保留页面都由平台提供。
看板本身没有用 React 重写，所以拖拽、写入 token、状态门禁和在浏览器里跑
`python roadmap/serve.py` 完全一致。

如果某个构建里这个按钮没出现（client 半边是各构建差异最大的一层），同一个面板两步可达：
右栏 **+** → **Browser** → `http://127.0.0.1:1422/`。聊天里的 HTTP 链接也一样，只要
*设置 → 常规 → 打开聊天链接方式* 保持默认的「应用内侧栏」。

面板依赖看板 server，server 需要知道服务哪些项目：

| 配置 | 效果 |
|---|---|
| `boardRoot` | 只服务这一个项目 |
| 包旁边有 `projects.json`（仅限本地软链安装） | 服务注册表里的所有项目 |
| 两者都没有 | 不启动 server；插件记一条日志，面板保持空白 |

npm 安装的包放不进注册表，所以从市场装的用户要靠 `boardRoot` 才能把面板用起来。
`board`（默认 `true`）整体关掉 server；`boardPort`（默认 `1422`）必须与面板内嵌的端口一致。

## 配置

`cordis.patch.yml` 插入一行；在 profile 自己的 patch 里覆盖这一行即可改配置：

| 字段 | 默认值 | 含义 |
|---|---|---|
| `pythonPath` | POSIX 为 `python3`，Windows 为 `python` | 运行 server 的解释器 |
| `serverPath` | `<包目录>/roadmap/mcp_server.py` | server 脚本，用于打过补丁或 fork 的核心 |
| `root` | 每次调用时发现 | 固定一个项目，不跟随会话 |
| `timeoutMs` | `60000` | 单次工具调用超时 |
| `readOnly` | `false` | 隐藏三个写工具，同时关闭会话跟踪 |
| `touches` | `true` | 把写过的文件记进 `docs/roadmap/.touches.jsonl` |
| `autoLand` | `true` | 回合结束时自动落账；`false` 只记录 touch |
| `writeTools` | `write`、`edit`、`multi_edit`、`str_replace_editor`、`notebook_edit` | 这些工具的 `file_path`/`path` 参数指向它写的文件 |
| `board` | `true` | 启动面板内嵌的看板 server |
| `boardPort` | `1422` | 看板端口，面板内嵌的就是这个端口 |
| `boardRoot` | 走注册表 | 传给 `serve.py --root` 的项目根 |

```yaml
# 写在 profile 自己的 cordis.patch.yml 里，不是 bundle 的
- id: roadmap-kit
  config:
    pythonPath: python3
    readOnly: true
```

bundle 自带的 patch 保持「纯 insert、无配置」：插件管理器在安装和每次启动时都会解析它，
overlay 解析失败的 bundle 会在启动时被拒。依赖机器的值放在上面这个 profile patch 里。

## 项目发现

每次工具调用都按 CLI 的规则解析项目：从工作目录服务取会话当前目录，逐级向上找
`docs/roadmap/tracks.json`。**不做缓存**——会话可能在两次调用之间切目录。没有 roadmap 的项目
会被明确报出来，不会被悄悄当成空看板：

```text
roadmap-kit: no docs/roadmap/tracks.json found from <dir> upward. Create
docs/roadmap/ ... or point the plugin at a fixed project with config.root.
```

## 为什么代理 MCP server

门禁（blocked 必须有重开条件、done 必须有机器可验证的证据、landing 自动推进状态）都在
Python 核心里。用 JavaScript 重写一遍，正好制造出这个项目本身要消灭的“第二真相源”，
而且规则一改两份就会漂。代理还带来一个副作用：MCP 那边新增工具不会自动出现在插件里，
必须在 `dsh/tools.js` 里显式加一条——工具清单是契约，不是镜像。

## 包结构

```text
package.json        npm 清单：dsh.bundle.patch、exports、files
cordis.patch.yml    本 bundle 插入的那一行
icon.svg            插件图标，导出为 ./icon
locale/{en,zh}.json 插件管理器读取的展示元数据
dsh/index.js        apply()：注册工具与技能
dsh/bridge.js       MCP stdio 客户端（每个项目根一个子进程）
dsh/project.js      会话目录 → 项目根
dsh/tools.js        七个工具定义
dsh/tests/          针对 example/ 的往返测试
roadmap/            Python 核心，随包发布，装一次就够
skills/             技能，随包发布，供插件注册
```

## 发布

打 tag 前跑这四条：前三条必须绿，第四条必须打印 "preflight passed"。它检查的正是社区目录
静态审查读的清单字段、插件管理器要的展示资源，以及 npm 实际会上传的产物内容。

```bash
npm test                                   # 适配层契约 + stdio 往返
python roadmap/tests/test_mcp_server.py    # MCP 协议与门禁
python roadmap/check.py --strict --root example
npm run preflight                          # 清单、展示资源、产物内容
```

1. 在仓库根执行 `npm publish`。包名 `dsh-roadmap-kit`；`files` 只放插件、Python 核心、
   技能和展示资源。
2. 给仓库加 GitHub topic `dsh-plugin`，目录服务会据此自动发现。
3. 向社区目录
   [awesome-deepseek-harness-plugins](https://github.com/imsai-sh/awesome-deepseek-harness-plugins)
   提一个条目：`catalog/plugins/tangxuhe219--roadmap-kit.json`，分类 `workflow`。
   只有已经发到 npm 的包才有安装按钮，之前是只读浏览条目。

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

## 暂未包含

- 由面板自身控件驱动的看板交互：那部分归内嵌页面所有，面板只是一层框。
- 落账结果的回合级回执；目前只有账本留痕。