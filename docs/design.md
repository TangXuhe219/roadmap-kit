# Design

This document records roadmap-kit's design rules, each with the reason it
exists. The history behind the reasons is in [origin.md](origin.md). The
implementation lives in `roadmap/`; usage is covered by README.md and
`skills/roadmap-kit/SKILL.md`. What follows is the shape of the thing and why
it has that shape.

---

## 1. Principles

### 1.1 The item file is the only truth

One unit of work is one Markdown file under `docs/roadmap/items/`
(`RM-<TRACK>-<NNN>.md`). The YAML frontmatter *is* the structured fact: id,
track, priority, status, deps, write_scope, evidence, defer_trigger, claimed_by.
Everything under `docs/roadmap/generated/` is derived and must never be
hand-edited. Generated views embed no timestamps of their own, so regenerating
is deterministic and diffs show only real changes — no generation jitter.

Why: if the truth lives in two places, it lives in zero. Git is the database;
`roadmap/gen.py` is the only writer of derived views; the validator
(`roadmap/check.py`) is the only arbiter of what a well-formed fact is.

### 1.2 The roadmap is a DAG, not a total order

`deps` expresses technical prerequisites, nothing else. `priority` compares
only within a lane — cross-lane priority is meaningless by construction, and
dragging an item across lanes is rejected everywhere (the id prefix is the
item's identity; migrating means creating a new item). The validator rejects
dependency cycles outright.

Why: a global order implies dependencies that do not exist and forbids
parallelism that would cost nothing. Symptom two of origin.md was caused by
exactly that artifact.

### 1.3 Linearize only the ready set

`plan_batches` (in `roadmap/common.py`) outputs *parallelizable batches*, not
a sequence. In-flight items claim their write scopes first (batch 0), then
ready items whose deps are all done are greedily packed; scopes that may
overlap are never placed in the same batch. Everything else — blocked, not yet
ready, far future — stays unlinearized.

Why: linearizing the whole backlog recreates the false total order. Only the
set that could actually start now needs an answer to "what can run together".

### 1.4 write_scope is the single source of parallel-safety judgment

`write_scope` is a required frontmatter field; the validator fails items
without it. An empty scope would mean "conflicts with the entire repository",
which is why it is rejected rather than defaulted. The judgment is deliberately
conservative: globs whose literal prefixes intersect count as a conflict, and a
conflict always resolves to "serial", never to "trust me".

Why: the two error directions are not symmetric. A false positive costs one
batch of delay — visible, bounded, mildly annoying. A false negative costs two
tracks editing the same file — invisible until it is an incident. The bias is
chosen: one batch slower, not two tracks messier.

### 1.5 Deferral must leave a record

`docs/roadmap/rank-log.jsonl` is append-only. Every entry carries `date`,
`item`, `from`, `to`, `reason` (and who decided); the loader reports entries
missing these as errors. `status: blocked` additionally requires a
`defer_trigger` — a written re-open condition — and the validator enforces it
as an error, not a style suggestion.

Why: symptom three of origin.md. A deferral that leaves no record is not a
decision, and a "we decided to wait" that nobody can find is how a backlog
rots to 44 items.

### 1.6 Completion is judged by evidence type

`evidence` is required on every item; the validator rejects empty and
placeholder values. The *type* of evidence decides what may happen:

- **Unit tests / predicates** are machine-checkable: they may advance status
  automatically, given an explicit completion claim and a test conclusion in
  the same call.
- **Device runs / live metrics** are never automatic, no matter who asks.

"Edited tests" is not "tests pass": touching test-shaped files moves an item to
`verifying`, the third state between `in-progress` and `done`.

Why: act two of origin.md. A gate that can never pass is dead code; a gate
judged by the wrong evidence is worse than dead — it lies.

### 1.7 Hooks collect, landing judges

`roadmap/hooks/session_touch.py` only appends touched-file records; it never
decides anything. Attribution, deduplication, and status advancement happen
only in `roadmap/landing.py`. Hooks always exit 0 and keep stdout silent.

Why: separating ingestion from judgment caps the blast radius. A broken hook
loses at most one record and damages nothing; a hook that printed to stdout or
exited non-zero would pollute every tool output it wraps.

### 1.8 Don't guess attribution

A touched file that two items claim equally specifically is recorded as
`ambiguous`. A file that nothing claims is recorded as `unmatched` — "work the
roadmap does not know about". Test files are first mapped to the implementation
paths they test; otherwise a coarse write scope would swallow attribution and
the "tests touched → verifying" tier would never trigger. When claim
specificities differ, the more specific claim wins; only equal specificity
counts as ambiguous. In-flight and claimed statuses outrank ambiguity.

Why: a guessed attribution poisons the record while looking valid. An honest
unknown is data; a plausible guess is a lie.

### 1.9 Degrade, don't block

A session database that is read-only or badly locked becomes an empty session
index plus a warning. A missing verify queue (`docs/verify/generated/queue.json`)
renders as an empty table. With several projects on one board, a broken project
degrades its own tab, not the page.

Why: this tool observes work in progress, so its inputs are precisely the
files most likely to be broken mid-work. A board that dies because a target
broke is a bystander, not a tool.

### 1.10 Gates that are always red stop being read

`roadmap/check.py` grades its findings: **errors** (fail the run), **warnings**
(fail only under `--strict`), and **notes** (never count; pairs that would
flood the output collapse into one aggregated note). Exit codes are the
contract: any error → 1; warnings only → 0 (1 under `--strict`); notes never.

Why: every false alarm spends trust the real alarm will later need. A gate
that blocks on noise trains everyone to route around the gate.

### 1.11 Windows is a first-class target

Development ran on Windows, and the code treats that as the norm, not an edge
case: path routing is case-insensitive (`os.path.normcase`), 8.3 short names
are resolved before relative-path math (a real failure, first hit with temp
dirs), and every read/write names its encoding explicitly — one mojibake
incident taught that a default encoding is a per-machine lottery.

Why: "works on my machine" is the failure mode this whole tool exists to
remove; the tool must not exhibit it itself.

---

## 2. The state machine

```
        blocked ◀──────────────── defer / re-open ────────────────▶ ready
  (requires a written           (the defer_trigger condition is      │
   defer_trigger; the            met: observed by a hand or an       │ touched write_scope
   validator enforces it)        agent, never by a timer)            │ (landing: automatic,
                                                                     ▼  one-way, re-entrant)
                                                                in-progress
                                                                     │ touched test-shaped files
                                                                     ▼  (landing: automatic, one-way, re-entrant)
                                                                verifying
                                                                     │ explicit completion claim + machine-checkable
                                                                     │ evidence + test conclusion, in the same call
                                                                     ▼
                                                                   done
```

Rules:

- **Automatic advancement is one-way and re-entrant.** Landing may move an
  item forward (`in-progress → verifying`) as many times as the facts recur,
  but nothing ever regresses automatically. An automatic regression would hide
  finished work under a guess.
- **`done` and `blocked` are untouched by file activity.** Touching a done
  item's files records the touch, but moves nothing.
- **No change, no write.** Recomputation that reaches the same status writes
  nothing, so idempotent re-runs produce no diff noise.
- **A commit is not `done`.** Completion needs the explicit claim, the
  machine-checkable evidence, and the test conclusion — shipped code is
  `verifying` at best.

---

## 3. Batching

The planner is `plan_batches` in `roadmap/common.py`; `roadmap/gen.py` renders
its output (Mermaid subgraphs in the DAG view, plus a "Next parallel batch"
section; the in-flight batch is listed separately as already-occupied scopes).

Algorithm:

1. **In-flight items go first.** Every `in-progress` item forms batch 0: its
   write scopes are already occupied, so it participates in conflict coloring
   but accepts no companions.
2. **Ready items are sorted** by (lane order, priority, id) — lane order first,
   because priority never compares across lanes.
3. **First-fit packing.** Each ready item joins the earliest existing batch
   where it conflicts with no member; if it conflicts in every existing batch,
   it opens a new batch.
4. **Conflict** means the conservative write-scope test: literal glob prefix
   intersection → conflict → never the same batch.

Why greedy first-fit and not optimal packing: optimal packing is not the goal.
Determinism and a visible bias are. First-fit may occasionally produce one more
batch than strictly necessary, which is the chosen direction — one batch
slower, not two tracks editing the same file.

---

## 4. What this tool deliberately does not do

Each omission is a decision, with its own reason:

- **Multi-user, remote, or public deployment.** The board binds to 127.0.0.1;
  remote binding requires an explicit flag and remains a bad idea. The trust
  model is "one local user"; everything else would need auth, which is a
  different product.
- **A database or a service.** Files and git are the storage. A database would
  be a second source of truth and an operations burden on a tool whose selling
  point is that it weighs nothing.
- **Gantt charts, WBS, or a multi-level UI.** Dates live in milestones ("what
  counts as done", plus an optional target date); items stay flat. Hierarchy
  reintroduces the false total order through the back door.
- **Agent-to-agent negotiation, a shared memory store, or auto-merge.**
  Sessions coordinate through files and write scopes, which git already
  reviews. An automated negotiator is one more component that can be silently
  wrong, with no human in the loop.
- **Automatic green.** `done` requires an explicit claim plus machine-checkable
  evidence plus a test conclusion, every time. Act two recorded zero automatic
  greens back when the wiring allowed the question; the design now makes the
  answer permanent.
- **Automatic unblocking.** A `blocked` item lifts when its written
  `defer_trigger` condition is observed and a hand or an agent acts on it.
  The record decides, not a scheduler.
- **Status advancement from commits.** Git cannot attribute staged files to a
  session (incident two in origin.md), so a commit is evidence that a commit
  happened — nothing more.

---

## 5. Ecosystem fit

- **Complementary to memory and knowledge tools.** MCP memory servers (e.g.
  knowledge-graph memory) store *facts about the world*; roadmap-kit stores
  *plans and progress about the work*. An agent that remembers everything but
  holds no plan still collides with itself; the two tools answer different
  questions and can sit side by side in the same client.
- **Agent-native by construction.** The same operations exist three ways:
  MCP tools (`roadmap_board`, `roadmap_check`, `roadmap_next_id`,
  `roadmap_touch`, `roadmap_create_item`, `roadmap_set_status`,
  `roadmap_landing` in `roadmap/mcp_server.py`), hooks
  (`roadmap/hooks/session_touch.py`), and plain CLI scripts. A skill file
  (`skills/roadmap-kit/SKILL.md`) teaches the workflow to any agent that reads
  the repository.
- **Humans and agents edit the same files.** There is no agent side-channel:
  every plan change — typed by a person or generated by a session — is a git
  diff in the same tree, subject to the same validator and the same gates.
