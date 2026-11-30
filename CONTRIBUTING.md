# Contributing

Thanks for looking at roadmap-kit. This is a young single-maintainer project —
PRs welcome, but please read the design principles first (`docs/design.md`);
most disagreements about "missing features" are answered there by a deliberate
"we don't do this" decision.

## Setup

Clone and run — there is nothing to install:

```bash
git clone https://github.com/TangXuhe219/roadmap-kit
cd roadmap-kit
python roadmap/serve.py --project kit --no-open   # or any command below
```

Requires Python ≥ 3.10. Zero third-party dependencies.

## Verification before you propose a change

The repo dogfoods: its own roadmap lives in `docs/roadmap/`. Run:

```bash
python roadmap/landing.py --self-test     # 9 assertions, no real data touched
python roadmap/check.py --strict          # 0 errors, 0 warnings
python roadmap/gen.py --check             # generated views are fresh
python roadmap/tests/test_mcp_server.py   # MCP roundtrip + gates (no server needed)
```

All four must pass. If you changed the validator, add a negative case:
the validator's value is what it refuses, so a behavior change without a
negative example is not done.

## Commit style

Short, factual, imperative subject; body explains **why** and what was
verified. The repo's own history (pre-public, kept in a private branch)
follows a "what changed + why + how it was verified" format — keep the
spirit: a commit message that cannot say how it was verified is not done.

## Adding an agent to the installer

`roadmap/install.py` carries a table of supported agents. Every row cites the
vendor documentation URL for its install path. The rule: **an agent whose
install path cannot be cited does not get a table row** — a path that quietly
writes a file the agent never reads is worse than no support, because it
reports success. To add one, bring the citation.

## Scope of the project

Deliberately out of scope (see `docs/design.md`): multi-user, remote
deployment, databases, Gantt/WBS, agent negotiation, auto-completing items
without evidence, PyPI packaging (on the public roadmap as an evolution item).
If your PR adds any of these, expect a design discussion first.
