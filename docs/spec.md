# Field and behavior spec

The contract behind `docs/roadmap/`: item frontmatter, the status machine, validator
rules, generated artifacts, and ledger schemas. English version:
[spec.zh-CN.md](spec.zh-CN.md).

## Item frontmatter

One Markdown file per unit of work: `docs/roadmap/items/RM-<TRACK>-<NNN>.md`.

| Field | Required | Semantics |
|---|---|---|
| `id` | yes | `RM-<TRACK>-<NNN>`; issued by `next_id` / `roadmap_next_id`, never hand-picked; ids are never renumbered, and the prefix must equal the track slug. |
| `title` | yes | One user-perceivable sentence; no solution design. |
| `track` | yes | Lane slug from `tracks.json`. |
| `priority` | yes | Integer; **1 is highest**, ranked within its lane only — there is no global ordering. |
| `status` | yes | One of `blocked` / `ready` / `in-progress` / `verifying` / `done`. |
| `evidence` | yes | The acceptance evidence type for this item; the `TBD` placeholder counts as missing (a scaffolded item is not registered work). |
| `deps` | — | Item ids that must reach `done` first. |
| `write_scope` | yes | File globs this item may touch; **empty means conflict with the whole repo**. |
| `refs` | — | Cross-references (e.g. `ADR-7`); `ADR-N` refs are checked against files under `docs/adr/`. |
| `sessions` | — | Session ids this item came from; `link_sessions.py` resolves them to titles/dates (read-only). |
| `verify_ref` | — | References into the optional verification queue (`docs/verify`); the board renders their state on the card. |
| `claimed_by` | — | Who is working on it right now (the in-flight claim). |
| `defer_trigger` | when `blocked` | The written re-open condition: what would unblock this item. `blocked` without it is an error. |
| `defer_review` | — | Date to re-review an item still blocked; overdue and not done → warning. |
| `milestone` | — | Milestone id; empty falls back to the lane's `default_tracks` milestone, marked `*` in generated views. |
| `updated` | yes | `YYYY-MM-DD`, bumped on every material change; items idle for more than 14 days are flagged stale. |

Lists (`deps`, `write_scope`, `refs`, `sessions`, `verify_ref`) accept inline
`[a, b]` or block form (`  - a` lines). The parser is a restricted YAML subset:
scalars, inline lists, block lists — no third-party dependency.

### Body conventions

After the frontmatter, exactly two hand-written sections:

- `## Value` — one user-perceivable sentence: what improves, not how it is built.
- `## Ordering rationale` — why this rank / what it serializes behind.

## Status machine

```
                  touched write_scope             touched test files            declared complete +
  (ready) ─────────────────────────> (in-progress) ──────────────> (verifying)   machine-checkable evidence
     ^                                                                 │        and a test conclusion
     │                                                                 v
     │                                                              (done)
     │
     └──────────────────── statuses never regress automatically ──────────────────────────────

  (blocked) is an explicit bypass, set/parked by hand or via CLI/MCP;
  entering it requires a written defer_trigger, leaving it is a human/agent decision.
```

| Status | One line |
|---|---|
| `blocked` | Parked, with a written re-open condition (`defer_trigger`) and optionally a review date. |
| `ready` | Deps satisfied; safe to start; batchable in parallel with disjoint scopes. |
| `in-progress` | Its write scope is being touched — set automatically, claimed by nobody's word alone. |
| `verifying` | Implementation *and* tests changed; "tests pass" is not yet confirmed by any evidence. |
| `done` | Declared complete with machine-checkable evidence — never flipped green by a commit. |

### Automatic advancement (trigger → action)

| Trigger | Action |
|---|---|
| A landing touched files inside an item's `write_scope` | `ready` → `in-progress` |
| The touched files include test-looking files (`tests/`, `test_*`, `.test.ts`, `/src/test/`, …) | advance further to `verifying` |
| Item is `done` or `blocked` | untouched by landings |
| A later landing would imply a lower status | ignored — statuses never regress; no file write when unchanged |
| `--completed` declared **and** evidence contains `unit`/`predicate` **and** a test result was provided **and** `--apply` | → `done` |
| `--completed` without a test result, or evidence is a manual/metric type | rejected; the reason is recorded in the landing |

## Validator rules (`check.py`)

Exit codes: **any error → 1**; warnings only → 0 (→ 1 under `--strict`); notes are
**never** counted — a permanently red gate stops being read.

| Level | Rule | Triggers when | Counts? |
|---|---|---|---|
| E | required | any of `id` / `title` / `track` / `priority` / `status` / `evidence` / `updated` missing or empty | yes |
| E | parse / encoding | frontmatter unparsable or file not UTF-8 | yes |
| E | duplicate id | the same id appears in two files | yes |
| E | id format | id not `RM-<TRACK>-<NNN>`, or prefix ≠ `track` | yes |
| E | unknown lane | `track` not in `tracks.json` | yes |
| E | unknown status | status not one of the five | yes |
| E | write-scope | `write_scope` empty | yes |
| E | dangling dep | a dep id does not exist | yes |
| E | dependency cycle | deps form a cycle (those items can never start) | yes |
| E | re-open condition | `status: blocked` without `defer_trigger` | yes |
| E | evidence | evidence empty or still the `TBD` placeholder | yes |
| E | date | `updated` not `YYYY-MM-DD` | yes |
| E | milestone | `milestone` not in `milestones.json` | yes |
| W | deps not done | `status: ready` but deps are not done (should be `blocked`) | `--strict` only |
| W | write-scope missing | a scope's literal prefix does not exist in the repo (the conflict test would silently stop working) | `--strict` only |
| W | review overdue | `defer_review` has passed and the item is not done | `--strict` only |
| W | stale item | not `done` and not updated for more than 14 days | `--strict` only |
| W | dangling ref | an `ADR-N` in `refs` has no file under `docs/adr/` | `--strict` only |
| W | rank-log | a `rank-log.jsonl` line is invalid JSON or missing fields | `--strict` only |
| W | date | `defer_review` not `YYYY-MM-DD` | `--strict` only |
| N | write-scope cluster | several ready/in-flight items share one scope root (they serialize by batch) | never |

## Generated artifacts

`docs/roadmap/generated/` is **derived** — never hand-edit; if the view is wrong, fix
the items (or the generator) and rerun `gen.py`.

| File | Written by | Contents |
|---|---|---|
| `roadmap.md` | `gen.py` | Human view: lane/milestone summaries, next parallel batches, Mermaid graph, in-flight / verifying / blocked sections, recent ranking changes. |
| `roadmap.json` | `gen.py` | Machine view: schema version, tracks, milestones, items (incl. resolved milestone), batches. |
| `sessions.json` | `link_sessions.py` | Session ids referenced by items → title / date / deep link. |

- Every file carries a `GENERATED … do not hand-edit` banner.
- `gen.py --check` verifies freshness without writing (exit 1 + the fix command when
  stale) — for CI and checkpoints.
- **No embedded timestamps**: identical inputs produce byte-identical output, so
  regenerated views don't churn diffs.

## Ledgers

Append-only JSON Lines; the tools read them, humans may audit them.

**`docs/roadmap/rank-log.jsonl`** — ranking/deferral audit trail; the board appends one
entry per drag reorder (`decided_by: "board"`):

```json
{"date": "2026-12-01", "item": "RM-APP-002", "from": "P3", "to": "P2",
 "reason": "看板拖拽调序（APP 泳道内）", "decided_by": "board"}
```

**`docs/roadmap/landings.jsonl`** — one record per landing (hook, MCP, or CLI):

| Field | Meaning |
|---|---|
| `date`, `time` | When the landing happened. |
| `session` | Session id, if the harness provided one. |
| `source` | `hook` / `mcp` / `explicit` / `git (since=…)` / `reconcile`. |
| `commits` | Up to 5 recent commit short hashes (context only, never evidence). |
| `tests` | The test conclusion for this run, e.g. `7/7 selftest`. |
| `items` | Item ids the files mapped to. |
| `items_files` | Per item: the file paths attributed to it. |
| `ambiguous` | Files claimed equally by several items — counted for none, never guessed. |
| `unmatched` | Files no item claims — work the roadmap may have forgotten to register. |
| `auto_done` | Items flipped to done (only with explicit completion + checkable evidence + tests). |
| `rejected` | Completion declarations that failed a gate, with reasons. |

Validate with `python roadmap/landing.py --check`.

**`docs/roadmap/.touches.jsonl`** — the hook journal (gitignored, together with
`.touches_state/` which stores per-session watermarks):

```json
{"ts": 1764547200.15, "session": "session-demo-42", "file": "src/app.py"}
```

## Registries

**`projects.json`** (kit root, gitignored — machine-local paths):

| Field | Meaning |
|---|---|
| `version` | Registry schema version (`1`). |
| `projects[].key` | Stable id: board tabs, hook routing, MCP `project` parameter. |
| `projects[].name` | Display name (defaults to `key`). |
| `projects[].root` | Absolute path to the project root. |

**`docs/roadmap/tracks.json`** (per project):

| Field | Meaning |
|---|---|
| `version` | Schema version (`1`). |
| `tracks[].slug` | Lane slug; doubles as the item-id prefix — renaming it renames the id space, so don't. |
| `tracks[].name` | Display name. |
| `tracks[].order` | Lane sort order in views and batch planning. |
| `tracks[].desc` | One line: what belongs in this lane. |

```json
{
  "version": 1,
  "tracks": [
    { "slug": "APP", "name": "Application", "order": 10, "desc": "Product behavior and code" }
  ]
}
```

**`docs/roadmap/milestones.json`** (per project, optional; hand-written source of truth
— it records *what counts as done*, never item lists):

| Field | Meaning |
|---|---|
| `version` | Schema version (`1`). |
| `updated` | Last manual update date. |
| `milestones[].id` | e.g. `M-1`; referenced by items' `milestone` field. |
| `milestones[].title` | One line. |
| `milestones[].target` | Target date or empty (= unscheduled, pending a call). |
| `milestones[].status` | `proposed` / `active` / `done` / `dropped`. |
| `milestones[].criteria` | Concrete "what counts as done" statements. |
| `milestones[].default_tracks` | Lane fallback for items without an explicit `milestone` (marked `*`). |

## Write-scope semantics

`write_scope` is the mechanical basis for parallel batching and file→item attribution.

**Matching** (`touch.py`, `landing.py`): `dir/**` matches everything under `dir`;
patterns containing `*`, `?`, `[` use glob matching; a literal path matches itself or
anything under it.

**`scope_root` extraction**: take the literal prefix before the first wildcard, cut back
to a whole path segment; no wildcard → the whole path is the root.

| Pattern | Root |
|---|---|
| `src/app/**` | `src/app` |
| `docs/*.md` | `docs` |
| `src/**/generated/**` | `src` |
| `roadmap/common.py` | `roadmap/common.py` |

**Conservative intersection**: two items *may overlap* if either has an empty scope
(whole repo), or if any pair of their scope roots is ancestor-related (one is a prefix
of the other). Overlapping items never share a parallel batch — better one batch slower
than two tracks editing the same file. The planner packs in-flight items first (their
scopes are already occupied), then greedily packs ready items with satisfied deps,
ordered by lane order, priority, then id.

**Empty is not neutral**: an empty `write_scope` is an error (it conflicts with the
whole repo), and a scope whose literal prefix doesn't exist on disk is a warning —
a mistyped glob silently voids the conflict test, which is the most dangerous kind of
failure: it never crashes, it just stops working.
