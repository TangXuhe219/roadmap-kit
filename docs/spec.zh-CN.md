# 字段与行为规范

`docs/roadmap/` 背后的契约：条目 frontmatter、状态机、校验规则、生成产物与账本
schema。英文版：[spec.md](spec.md)。

## 条目 frontmatter

一件事一个 Markdown 文件：`docs/roadmap/items/RM-<TRACK>-<NNN>.md`。

| 字段 | 必填 | 语义 |
|---|---|---|
| `id` | 是 | `RM-<TRACK>-<NNN>`；由 `next_id` / `roadmap_next_id` 发号，禁止手挑；永不重编号，前缀必须等于泳道 slug。 |
| `title` | 是 | 一句用户可感知的话；不写方案设计。 |
| `track` | 是 | `tracks.json` 里的泳道 slug。 |
| `priority` | 是 | 整数；**1 最高**，只在泳道内排序——没有全局排序。 |
| `status` | 是 | `blocked` / `ready` / `in-progress` / `verifying` / `done` 五选一。 |
| `evidence` | 是 | 本条目的验收证据类型；`TBD` 占位视为缺失（建了骨架不等于登记了工作）。 |
| `deps` | — | 必须先到 `done` 的条目 id。 |
| `write_scope` | 是 | 本条目可触碰的文件 glob；**空 = 与全仓冲突**。 |
| `refs` | — | 交叉引用（如 `ADR-7`）；`ADR-N` 会对照 `docs/adr/` 下的文件检查。 |
| `sessions` | — | 条目来源的会话 id；`link_sessions.py` 解析为标题/日期（只读）。 |
| `verify_ref` | — | 指向可选验证队列（`docs/verify`）的引用；看板把其状态渲染在卡片上。 |
| `claimed_by` | — | 现在谁在做（在飞认领）。 |
| `defer_trigger` | `blocked` 时必填 | 书面的重开条件：什么情况解除搁置。`blocked` 缺它即报错。 |
| `defer_review` | — | 仍处 blocked 条目的复审日期；过期且未 done → 警告。 |
| `milestone` | — | 里程碑 id；空则回退到泳道的 `default_tracks` 里程碑，生成视图标 `*`。 |
| `updated` | 是 | `YYYY-MM-DD`，实质改动时更新；超过 14 天未动的条目标记过期。 |

列表字段（`deps`、`write_scope`、`refs`、`sessions`、`verify_ref`）接受行内
`[a, b]` 或块式（`  - a`）。解析器是受限 YAML 子集：标量、行内列表、块式列表——
不依赖任何第三方库。

### 正文约定

frontmatter 之后，恰好两个手写小节：

- `## Value` —— 一句用户可感知的价值：是什么变好了，不是怎么实现。
- `## Ordering rationale` —— 为什么排这个位 / 串行排在谁后面。

## 状态机

```
                  触碰 write_scope                触碰测试文件                显式声明完成 +
  (ready) ─────────────────────────> (in-progress) ──────────────> (verifying)   机器可判证据
     ^                                                                 │        + 测试结论
     │                                                                 v
     │                                                              (done)
     │
     └──────────────────── 状态永不自动回退 ────────────────────────────────────

  (blocked) 是显式旁路，由人或 agent 通过 CLI/MCP 手动置入/解除；
  置入必须写 defer_trigger，解除是人的决定。
```

| 状态 | 一句话 |
|---|---|
| `blocked` | 搁置，但写明重开条件（`defer_trigger`），可带复审日期。 |
| `ready` | 依赖已满足；可以开工；可与写域不相交的条目并批。 |
| `in-progress` | 写域正被触碰——自动置位，不靠任何人的口头认领。 |
| `verifying` | 实现*和*测试都改了；「测试通过」还没有任何证据确认。 |
| `done` | 显式声明完成且有机器可判的证据——永不被提交自动翻绿。 |

### 自动推进（触发 → 动作）

| 触发 | 动作 |
|---|---|
| 一次落账触碰了条目 `write_scope` 内的文件 | `ready` → `in-progress` |
| 触碰的文件里有测试样子的文件（`tests/`、`test_*`、`.test.ts`、`/src/test/` 等） | 进一步推进到 `verifying` |
| 条目已 `done` 或 `blocked` | 落账不碰它 |
| 后续落账意味着更低的状态 | 忽略——状态永不回退；状态不变时不写文件 |
| 显式 `--completed` **且** evidence 含 `unit`/`predicate` **且** 提供了测试结果 **且** `--apply` | → `done` |
| `--completed` 但没有测试结果，或 evidence 是人工/指标类型 | 拒绝；原因记入落账 |

## 校验规则（`check.py`）

退出码：**有任何 error → 1**；仅 warning → 0（`--strict` 时 → 1）；note **永不**
计数——常年红的门禁会没人再读。

| 级别 | 规则 | 触发条件 | 计入退出码？ |
|---|---|---|---|
| E | 必填字段 | `id` / `title` / `track` / `priority` / `status` / `evidence` / `updated` 缺失或为空 | 是 |
| E | 解析 / 编码 | frontmatter 无法解析或文件不是 UTF-8 | 是 |
| E | id 重复 | 同一 id 出现在两个文件 | 是 |
| E | id 格式 | id 不是 `RM-<TRACK>-<NNN>`，或前缀 ≠ `track` | 是 |
| E | 未知泳道 | `track` 不在 `tracks.json` | 是 |
| E | 未知状态 | 状态不是五个之一 | 是 |
| E | 写域 | `write_scope` 为空 | 是 |
| E | 悬空依赖 | 某 dep id 不存在 | 是 |
| E | 依赖环 | deps 成环（这些条目永远无法开工） | 是 |
| E | 重开条件 | `status: blocked` 缺 `defer_trigger` | 是 |
| E | 证据 | evidence 为空或仍是 `TBD` 占位 | 是 |
| E | 日期 | `updated` 不是 `YYYY-MM-DD` | 是 |
| E | 里程碑 | `milestone` 不在 `milestones.json` | 是 |
| W | 依赖未完成 | `status: ready` 但 deps 未 done（应为 `blocked`） | 仅 `--strict` |
| W | 写域不存在 | 某 scope 的字面前缀在仓库里不存在（冲突测试会悄悄失效） | 仅 `--strict` |
| W | 复审过期 | `defer_review` 已过且条目未 done | 仅 `--strict` |
| W | 条目停滞 | 非 `done` 且超过 14 天未更新 | 仅 `--strict` |
| W | 悬空引用 | `refs` 里的 `ADR-N` 在 `docs/adr/` 下没有对应文件 | 仅 `--strict` |
| W | 排序账 | `rank-log.jsonl` 某行非法 JSON 或缺字段 | 仅 `--strict` |
| W | 日期 | `defer_review` 不是 `YYYY-MM-DD` | 仅 `--strict` |
| N | 写域聚簇 | 多个 ready/在飞条目共用一个 scope 根（按批次串行） | 永不 |

## 生成产物

`docs/roadmap/generated/` 是**派生物**——禁止手改；视图不对就改条目（或生成器），
然后重跑 `gen.py`。

| 文件 | 写入者 | 内容 |
|---|---|---|
| `roadmap.md` | `gen.py` | 人的视图：泳道/里程碑摘要、下一批并行批次、Mermaid 图、在飞/待验/搁置分节、近期排序变更。 |
| `roadmap.json` | `gen.py` | 机器视图：schema 版本、泳道、里程碑、条目（含解析后里程碑）、批次。 |
| `sessions.json` | `link_sessions.py` | 条目引用的会话 id → 标题 / 日期 / 深链。 |

- 每个文件都带 `GENERATED … do not hand-edit` 横幅。
- `gen.py --check` 只判新鲜度不写文件（过期时退出码 1 + 给出修复命令）——用于 CI
  与检查点。
- **不嵌时间戳**：相同输入产出逐字节相同的输出，重新生成的视图不会搅动 diff。

## 账本

只追加的 JSON Lines；工具读它们，人可审计。

**`docs/roadmap/rank-log.jsonl`** —— 排序/搁置的审计账；看板每次拖拽调序追加一条
（`decided_by: "board"`）：

```json
{"date": "2026-12-01", "item": "RM-APP-002", "from": "P3", "to": "P2",
 "reason": "看板拖拽调序（APP 泳道内）", "decided_by": "board"}
```

**`docs/roadmap/landings.jsonl`** —— 每次落账一条（钩子、MCP 或 CLI）：

| 字段 | 含义 |
|---|---|
| `date`、`time` | 落账时间。 |
| `session` | 会话 id（harness 提供时）。 |
| `source` | `hook` / `mcp` / `explicit` / `git (since=…)` / `reconcile`。 |
| `commits` | 最多 5 个近期提交短哈希（仅上下文，永不算证据）。 |
| `tests` | 本次运行的测试结论，如 `7/7 selftest`。 |
| `items` | 文件映射到的条目 id。 |
| `items_files` | 每个条目：归属到它的文件路径。 |
| `ambiguous` | 被多个条目同等声明的文件——谁都不算，绝不硬猜。 |
| `unmatched` | 没有条目声明的文件——可能是路线图忘了登记的工作。 |
| `auto_done` | 被翻成 done 的条目（仅限显式声明 + 可判证据 + 有测试结果）。 |
| `rejected` | 未过门禁的完成声明，附原因。 |

校验：`python roadmap/landing.py --check`。

**`docs/roadmap/.touches.jsonl`** —— 钩子流水（gitignored；`.touches_state/` 存每会话
水位，同样 gitignored）：

```json
{"ts": 1764547200.15, "session": "session-demo-42", "file": "src/app.py"}
```

## 注册表

**`projects.json`**（工具仓根目录，gitignored——机器本地路径）：

| 字段 | 含义 |
|---|---|
| `version` | 注册表 schema 版本（`1`）。 |
| `projects[].key` | 稳定 id：看板 tab、钩子路由、MCP `project` 参数。 |
| `projects[].name` | 显示名（缺省用 `key`）。 |
| `projects[].root` | 项目根的绝对路径。 |

**`docs/roadmap/tracks.json`**（每项目一份）：

| 字段 | 含义 |
|---|---|
| `version` | schema 版本（`1`）。 |
| `tracks[].slug` | 泳道 slug；兼作条目 id 前缀——改它等于改 id 空间，禁止。 |
| `tracks[].name` | 显示名。 |
| `tracks[].order` | 视图与批次规划中的泳道排序。 |
| `tracks[].desc` | 一句话：这个泳道装什么。 |

```json
{
  "version": 1,
  "tracks": [
    { "slug": "APP", "name": "Application", "order": 10, "desc": "Product behavior and code" }
  ]
}
```

**`docs/roadmap/milestones.json`**（每项目一份，可选；手写真相源——只写*什么算完成*，
不列条目）：

| 字段 | 含义 |
|---|---|
| `version` | schema 版本（`1`）。 |
| `updated` | 最近一次手工更新日期。 |
| `milestones[].id` | 如 `M-1`；被条目的 `milestone` 字段引用。 |
| `milestones[].title` | 一句话。 |
| `milestones[].target` | 目标日期；空 = 未排期，待拍板。 |
| `milestones[].status` | `proposed` / `active` / `done` / `dropped`。 |
| `milestones[].criteria` | 具体的「什么算完成」陈述。 |
| `milestones[].default_tracks` | 未写 `milestone` 的条目按泳道回退（视图标 `*`）。 |

## 写域判定语义

`write_scope` 是并行分批与文件→条目归属的机械基础。

**匹配**（`touch.py`、`landing.py`）：`dir/**` 匹配 `dir` 下所有内容；含 `*`、`?`、
`[` 的模式走 glob 匹配；字面路径匹配自身或其下的任何文件。

**`scope_root` 提取**：取第一个通配符之前的字面前缀，按路径段粒度截断；无通配符 →
整个路径就是根。

| 模式 | 根 |
|---|---|
| `src/app/**` | `src/app` |
| `docs/*.md` | `docs` |
| `src/**/generated/**` | `src` |
| `roadmap/common.py` | `roadmap/common.py` |

**保守相交**：两个条目*可能重叠*的情形——任一方 scope 为空（全仓），或任意一对
scope 根互为祖先（一方是另一方的前缀）。重叠的条目绝不进同一并行批次——宁可一批慢
一点，也不要两条泳道改同一个文件。规划器先放入在飞条目（它们的写域已被占用），再按
泳道序、优先级、id 把依赖已满足的 ready 条目贪心装批。

**空不等于中立**：空的 `write_scope` 是 error（与全仓冲突）；字面前缀在磁盘上不存在
的 scope 是 warning——打错的 glob 会让冲突测试悄悄失效，这是最危险的一类失败：
它从不报错，只是不再起作用。
