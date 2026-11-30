---
name: roadmap-kit
description: Drive a roadmap-as-code workflow — read the roadmap before work, issue ids before creating items, record what you touched at session end, and respect the completion gates. Use when the project has docs/roadmap/items/ or the roadmap-kit MCP tools are available.
---

# roadmap-kit: the roadmap is code

This repo manages its plan in `docs/roadmap/`: **one Markdown file per unit of
work** (`RM-<TRACK>-<NNN>.md` with YAML frontmatter). The files are the single
source of truth; `docs/roadmap/generated/` is derived and must never be
hand-edited. You (the agent) are a first-class user of this system — several
operations are designed to be called by you, not by a human.

## Before starting any task

```bash
python <kit>/roadmap/serve.py --no-open        # optional: the human's board
python <kit>/roadmap/check.py --strict         # roadmap health (0 errors required)
```

Or with the MCP tools: call `roadmap_board`, then `roadmap_check`.

Read the items in your lane before writing code. If your task touches files
already claimed by an `in-progress` item (`claimed_by`), coordinate instead of
competing: write-scope overlap means serial work.

## Claim work: never hand-pick ids

```bash
python <kit>/roadmap/next_id.py --new --track <TRACK> --title "One sentence" --scope "src/**"
```

MCP equivalent: `roadmap_next_id` then `roadmap_create_item`. The ID is issued
from the highest existing number — hand-picked ids collide (that failure mode
is why this tool exists). Fill in the two body sections after creating:

- `## Value` — one user-perceivable sentence, no solution design
- `## Ordering rationale` — why this rank / what it serializes behind

## During work: status is computed, not remembered

Statuses advance from observable facts (hook/MCP `roadmap_landing`):

- touched an item's `write_scope` → `in-progress`
- touched files that look like tests → `verifying`
- **nothing auto-completes** — `done` requires the caller to explicitly claim
  completion AND a machine-checkable `evidence` (unit tests / predicate), AND
  a test conclusion in the same call.

## Session end: record what you changed

```bash
python <kit>/roadmap/landing.py --files "src/a.py,tests/test_a.py" \
    --session "$CLAUDE_SESSION_ID" --tests "pytest 12/12" \
    --completed RM-APP-004 --apply
```

MCP equivalent: `roadmap_landing` with `files`, optional `tests`,
`completed`, `apply`. Pass the files you actually wrote — the workspace is
shared and git cannot attribute files to you. Omit `completed` unless you are
certain the item is finished.

## Gates you cannot argue with

- `blocked` requires `defer_trigger` (a written re-open condition).
- `done` requires non-placeholder `evidence`.
- The validator (`roadmap_check`) must be error-free before delivery.
- Dragging an item across lanes is rejected anywhere: the ID prefix is the
  item identity; migrate by creating a new item instead.
- Update the item's `updated:` date when you materially change it; items idle
  >14 days get flagged as stale.

## Never do this

- Hand-edit anything in `docs/roadmap/generated/` (rerun `gen.py` instead).
- Invent item ids (`RM-APP-999` when only 004 exists), rename ids, or change
  a `track` without knowing the id prefix must match the track slug.
- Mark an item `done` because the code shipped — shipped code is `verifying`
  at best; completion needs evidence.
- Put solution designs into `title`; the title is one perceivable sentence.
