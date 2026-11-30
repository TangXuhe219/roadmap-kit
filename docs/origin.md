# Origin: why roadmap-kit exists

roadmap-kit is a roadmap-as-code tool. Every unit of work is a Markdown file with
YAML frontmatter; a validator and a generator turn a directory of those files into
a current-state view; hooks record what working sessions touch; and completion is
gated by evidence rather than optimism. It runs on the Python standard library
with zero dependencies, serves a local board on 127.0.0.1, and exposes an MCP
server so agents can drive the same files humans edit.

This document records where the tool came from — the failures as much as the
design. The decisions themselves are in [design.md](design.md); the failures are
written down because a clean design document inevitably erases them, and they
are where the credibility of those decisions comes from.

The setting: a solo-developed game battle project — one human, no team, and
several AI agent sessions working in parallel. There was no process to lean on
and, it turned out, no shared answer to a simpler question: "what is the plan?"

## 1. Why this tool exists

The project did not lack a roadmap. It had several documents describing the plan,
plus a backlog, a feature overview, a release ledger, and every TODO in the
repository. That was the problem. None of the symptoms below looked like "we
need a planning tool". They looked like ordinary mess. They were not.

### 1.1 Symptom one: the roadmap had no current state

Facts about what was actually going on lived in at least four places:

- a debt list that had grown to 44 items;
- a feature-overview document, kept current by hand and therefore not current;
- a release ledger, which recorded what had shipped rather than what was next;
- repo-wide TODO scans, which found text, not status.

None of them could answer the three questions that mattered at any given moment:
what is on the table right now, which sessions are flying, what is stuck and why.
The old roadmap document had stopped being updated months earlier; by the time
anyone looked at it again it was not merely stale but unusable — acting on it
asserted things about the world that were no longer true.

### 1.2 Symptom two: parallel work had no structure

One human plus multiple agent sessions means many writers and no coordinator.
The plan of record was a single globally ordered list, which was two bad things
at once:

- **A false total order.** Most items had no real dependency on each other. One
  sequence implied dependencies that did not exist, and forced priority
  arguments over items that could simply have run in parallel.
- **A single point of contention.** Every session wrote into the same list, and
  the list said nothing about which files each item would touch — so nothing
  could tell two sessions they were about to collide.

The incidents were concrete, not hypothetical:

- Hand-copied item numbers collided three times in one week, because ids were
  picked by hand instead of issued. (`roadmap/next_id.py` exists because of
  this: it issues the next id from the highest existing number and refuses to
  guess.)
- A routine commit from one session swept up files another session had staged.
  The workspace is shared; git records what changed, never who changed it.
- Two implementations of the same feature landed in parallel, because nothing
  compared the two sessions' write scopes before they started.

### 1.3 Symptom three: deferral left no record

At some point a decision of the form "align after X ships" was made. It was
never written down as a decision, so it behaved like a default. It was cited
again as precedent, and each citation quietly deferred more work. Months later
the backlog had swollen to 44 items before the policy was formally revoked — and
by then nobody could reconstruct who had deferred what, when, or under what
condition the deferral was supposed to end.

A deferral with no record is not a decision. It is drift with a good excuse.

### 1.4 The diagnosis

None of the three symptoms was "we lack a planning document". Each was "we lack
a tool":

1. a **current-state view**, generated from facts rather than maintained by
   hand;
2. **boundary criteria**, that make "these two sessions are about to collide"
   mechanically detectable instead of socially negotiated;
3. a **change record**, that turns deferral into an event with a date, a
   reason, and a re-open condition.

roadmap-kit is those three tools, plus the automation needed to keep them fed.

## 2. Why not an existing task manager

The obvious objection: mature task managers exist. The survey conclusion, after
actually looking: they are mature at *managing tasks for you*, not at *reading
your tasks*.

Off-the-shelf tools want tasks to live in their own schema, their own directory,
or their own database. That is a second source of truth by construction. The
item format here is not a generic task either: each item carries write-scope,
dependency, batch, and defer-trigger semantics that no importer knows about.
Moving the plan into any existing tool could therefore only ever produce a
mirror of the real thing — and mirrors drift. The drift would have reproduced
symptom one with extra steps.

So the choice went the other way:

- **The roadmap is files in the repository**, in the same tree as the code it
  plans (`docs/roadmap/items/*.md`). Humans and agents co-edit them through
  git; whichever party is better at a given edit simply makes it.
- **The board is a view, not a store** (`roadmap/serve.py`): a read-only
  rendering plus a small controlled write-back — same-lane priority changes and
  status transitions, nothing else — bound to 127.0.0.1. The view is
  regenerated from the files, never the reverse.

One consequence worth stating: because the truth lives in git-tracked files,
every change to the plan is itself reviewable, revertible, and attributable. No
tool export provides that.

## 3. Act two: the automation that wasn't

The first version of the mechanism was designed as three layers of automation,
and on paper all three worked. In practice, exactly one of them was running.

### 3.1 Three layers, one working

- **The collection layer worked.** Hooks recorded every file each session
  touched, silently and unconditionally, into a per-project stream
  (`docs/roadmap/.touches.jsonl`). This layer did its job from day one.
- **The landing layer mostly did not.** Landing — attributing touched files to
  items, deduplicating, advancing statuses — only fired when a session ended
  normally. Sessions that were simply switched away, which in day-to-day use is
  most of them, never landed. Their records sat in the stream, unprocessed.
- **The advancement layer was structurally dead code.** Its one automatic
  caller never passed the explicit-completion parameter, so the completion gate
  was not strict — it was unsatisfiable. The gate had been designed to never
  green-light anything without evidence, and the wiring guaranteed exactly
  that: history recorded zero automatic transitions to `done`. Ever.

The failure looked like nothing. No exceptions, no warnings — just a board that
quietly showed week-old data.

### 3.2 The question that forced the redesign

The user, looking at a stale board after opening a fresh session:

> "Why doesn't the board update when I open a new conversation? If nothing is
> automated, what is the point of any of this?"

That question is the honest summary of act two. A gate that can never pass, a
landing that almost never fires, a board that never moves: the automation
existed as code but not as behavior.

### 3.3 The fix: advance from observable facts

The redesign replaced "remember and report" with "derive from what can be
observed":

- **Status advances one way, from facts, and is re-entrant.** Touching an
  item's write scope moves it to `in-progress`; touching files that look like
  tests moves it to `verifying`. Nothing regresses automatically.
- **`done` is never automatic.** It requires an explicit completion claim, a
  machine-checkable `evidence` entry (unit tests or a predicate), and a test
  conclusion — in the same call. A commit is not completion; shipped code is
  `verifying` at best.
- **Opening the board catches up on the backlog.** Landing runs for sessions
  that were switched away and never landed, so the first paint of the board is
  not stale state.
- **The session index regenerates on demand**, instead of waiting for a
  checkpoint that may never come.
- **The board shows the data's age** (`generated_at`), so a stale view
  announces itself instead of masquerading as current.

## 4. What it became

The mechanism worked well enough inside one project to outgrow it.

- **It moved out of the game project into a shared tool repository.** Files
  route by a registry (`projects.json`): each registered project keeps its own
  `docs/roadmap/` inside its own root, and the hook
  (`roadmap/hooks/session_touch.py`) routes touched files to the owning project
  by path. No `--project` flag exists anywhere.
- **One board, several projects.** `roadmap/serve.py` renders one tab per
  registered project; adding a project is one line in the registry.
- **Dogfooding.** This repository plans its own evolution the same way, in
  `docs/roadmap/items/`. The tool that manages the roadmap is itself managed by
  the tool.
- **It was open-sourced as roadmap-kit**: Python standard library only, no
  database, nothing to deploy — a directory of Markdown files and the scripts
  that read them, running where the code lives.

## 5. Ideas worth keeping

Distilled from both acts, roughly in the order they were learned:

- **Separate fact from view.** Items are facts; the board and generated views
  are projections. A hand-edited projection is a lie with a timestamp.
- **One fact, one writer.** Status changes only in landing, ids are issued and
  never hand-picked, the batch planner is the only thing that decides what may
  run in parallel.
- **Conservative approximations must err toward "slower", not "messier".**
  Write-scope overlap detection would rather serialize two items that could
  have shared a batch (cost: one batch of delay) than let two tracks edit the
  same file (cost: an incident).
- **Never drop data silently.** A touched file that two items claim equally
  specifically is recorded as `ambiguous`; one that nothing claims is recorded
  as `unmatched` — "work the roadmap does not know about". Both stay visible;
  neither is guessed.
- **A gate that is always red stops being read.** Findings are graded
  error / warning / note, and notes never count as failures. Blocking on noise
  trains everyone to ignore the gate.
- **Degrade, don't block.** An unreadable session database becomes an empty
  index plus a warning; a missing verify queue renders as an empty table. One
  broken input costs a section of the view, never the whole board.
- **Grade evidence by who can judge it.** Unit tests and predicates are
  machine-checkable and may advance status automatically. Everything else —
  device runs, live metrics — waits for a human, permanently.
- **One-way states, idempotent writes, append-only records.** Status never
  regresses automatically (that would hide finished work under a guess);
  recomputation that changes nothing writes nothing; the deferral log only ever
  grows.
