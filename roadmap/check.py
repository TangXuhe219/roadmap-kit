#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Roadmap checker.

Usage (run from the repository root):
    python roadmap/check.py            # any error -> exit 1; warnings only -> exit 0
    python roadmap/check.py --strict   # warnings also count as failures (for releases / CI)

Checks:
  E required           id/title/track/priority/status/evidence/updated missing or empty
  E duplicate id       the same id appears twice (id collisions are a lesson already paid for)
  E id format          id must be RM-<TRACK>-<NNN> and its prefix must match track
  E unknown lane       track is not in tracks.json
  E unknown status     status is not one of blocked/ready/in-progress/done
  E write-scope        write_scope is empty (parallel batching breaks; an empty scope counts as conflicting with the whole repo)
  E dangling dep       deps points at an item that does not exist
  E dependency cycle   deps form a cycle (those items can never start)
  E re-open condition  status=blocked without a defer_trigger (a lesson learned the hard way)
  E evidence           evidence empty or still the placeholder
  W deps not done      status=ready but deps are not done (should be blocked)
  W write-scope missing  the literal prefix of write_scope does not exist in the repo (the conflict test silently stops working)
  W review overdue     defer_review has passed and the item is not done
  N write-scope cluster  the same scope root is shared by several ready/in-flight items (a structural norm; reported but never counted)
  W dangling ref       an ADR-N in refs has no matching file under docs/adr/
  W rank-log           rank-log.jsonl lines missing fields / invalid JSON

Exit codes: any error -> 1; warnings only -> 0 (1 under --strict). Notes never count —
write-scope clusters are a structural norm of parallel work; making them a failure
condition would keep a gate permanently red (a prior generator's lesson: permanent-red
gates stop being read).

The write-scope test is a conservative approximation: it errs on the slow side.
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import common
from common import (
    PLACEHOLDER,
    REQUIRED_FIELDS,
    RE_ADR_REF,
    RE_ID,
    STATUSES,
    Item,
    scope_root,
    unmet_deps,
)

# Staleness threshold: warn once an item has been quiet longer than this. An earlier
# convention said to treat >7 days of roadmap silence as fix-it-first; this checker
# allows 14 days before flagging.
STALE_DAYS = 14

RE_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _field_missing(item: Item, name: str) -> bool:
    value = getattr(item, name)
    return value == "" or value is None


def find_cycles(by_id: dict[str, Item]) -> list[list[str]]:
    white, gray, black = 0, 1, 2
    color = {item_id: white for item_id in by_id}
    stack: list[str] = []
    cycles: list[list[str]] = []

    def dfs(node: str) -> None:
        color[node] = gray
        stack.append(node)
        for dep in by_id[node].deps:
            if dep not in by_id:
                continue
            if color[dep] == gray:
                start = stack.index(dep)
                cycles.append(stack[start:] + [dep])
            elif color[dep] == white:
                dfs(dep)
        stack.pop()
        color[node] = black

    for item_id in by_id:
        if color[item_id] == white:
            dfs(item_id)
    return cycles


def _ref_warnings(items: list[Item], ctx: "common.Ctx") -> list[str]:
    """refs are only validated against ADR files (docs/adr/ADR-*.md is the generic convention); other prefixes are not guessed at and pass silently."""
    warnings: list[str] = []
    adr_nums: set[str] = set()
    if ctx.adr_dir.exists():
        for path in ctx.adr_dir.glob("ADR-*.md"):
            m = re.match(r"ADR-(\d+)", path.name)
            if m:
                adr_nums.add(m.group(1))
    for item in items:
        for ref in item.refs:
            am = RE_ADR_REF.match(ref)
            if am and am.group(1) not in adr_nums:
                warnings.append(f"W dangling ref {item.id}: {ref} has no file under docs/adr/")
    return warnings


def main() -> int:
    ap = argparse.ArgumentParser(description="Roadmap checker")
    common.root_arg(ap)
    ap.add_argument("--strict", action="store_true", help="warnings also count as failures")
    args = ap.parse_args()
    ctx = common.set_root(common.resolve_root_arg(args.root))

    errors: list[str] = []
    warnings: list[str] = []
    notes: list[str] = []

    tracks = ctx.load_tracks()
    items, load_errors = ctx.load_items()
    errors.extend(load_errors)

    milestones, ms_errors = ctx.load_milestones()
    errors.extend(ms_errors)
    milestone_ids = {m["id"] for m in milestones}

    rank_entries, rank_errors = ctx.load_rank_log()
    warnings.extend(rank_errors)  # a broken rank-log only warns: a missing audit trail does not mean the roadmap is wrong

    by_id: dict[str, Item] = {}
    for item in items:
        if item.id in by_id:
            errors.append(
                f"E duplicate id      '{item.id}': {by_id[item.id].path.name} and {item.path.name}"
            )
            continue
        by_id[item.id] = item

    today = date.today().isoformat()

    for item in items:
        name = item.path.name if item.path else item.id

        for field_name in REQUIRED_FIELDS:
            if _field_missing(item, field_name):
                errors.append(f"E required           {name}: missing {field_name}")
        if item.status and item.status not in STATUSES:
            errors.append(f"E unknown status     {name}: unknown status={item.status!r} (must be one of {', '.join(STATUSES)})")
        if item.track and tracks and item.track not in tracks:
            errors.append(f"E unknown lane       {name}: track={item.track!r} not in tracks.json")
        m = RE_ID.match(item.id)
        if not m:
            errors.append(f"E id format          {name}: id={item.id!r} must be RM-<TRACK>-<NNN>")
        elif item.track and m.group(1) != item.track:
            errors.append(f"E id format          {name}: id prefix {m.group(1)} does not match track {item.track}")
        if not item.write_scope:
            errors.append(f"E write-scope        {name}: write_scope is empty (parallel batching depends on it)")
        if item.status == "blocked" and not item.defer_trigger:
            errors.append(f"E re-open condition  {name}: status=blocked requires a written defer_trigger")
        if not item.evidence or item.evidence.startswith(PLACEHOLDER):
            errors.append(f"E evidence           {name}: evidence missing (acceptance evidence type is required)")
        if item.updated and not RE_DATE.match(item.updated):
            errors.append(f"E date               {name}: updated={item.updated!r} must be YYYY-MM-DD")
        if item.defer_review and not RE_DATE.match(item.defer_review):
            warnings.append(f"W date               {name}: defer_review={item.defer_review!r} must be YYYY-MM-DD")
        if item.defer_review and item.status != "done" and item.defer_review < today:
            warnings.append(f"W review overdue     {name}: defer_review={item.defer_review} already past ({today})")
        if item.status == "ready":
            missing = unmet_deps(item, by_id)
            if missing:
                warnings.append(f"W deps not done      {name}: deps not done ({', '.join(missing)}) — should be blocked")
        if item.milestone and milestone_ids and item.milestone not in milestone_ids:
            errors.append(f"E milestone          {name}: milestone={item.milestone!r} not in milestones.json")
        # Staleness: an item stuck in place costs more than a wrong one — once the
        # roadmap goes quiet, people stop reading it.
        if item.status != "done" and RE_DATE.match(item.updated or ""):
            age = (date.fromisoformat(today) - date.fromisoformat(item.updated)).days
            if age > STALE_DAYS:
                warnings.append(f"W stale item         {name}: not updated for {age} days (status={item.status})")

    for cycle in find_cycles(by_id):
        errors.append(f"E dependency cycle   {' -> '.join(cycle)}")

    # Write-scope clusters: several ready/in-flight items sharing one scope root
    # collapse into a single aggregated note. Restating every pair would flood the
    # output into a noise wall (this project once ran a gate with hundreds of
    # permanent findings); which items serialize against which is settled one by one
    # in gen's batch view, so here we only report the cluster: split the write
    # scopes, or accept serialization.
    active = [i for i in items if i.status in ("ready", "in-progress", "verifying")]
    root_items: dict[str, list[str]] = {}
    for item in active:
        for scope in item.write_scope:
            root = scope_root(scope) or "(whole repo)"
            if item.id not in root_items.setdefault(root, []):
                root_items[root].append(item.id)
    for root, ids in sorted(root_items.items()):
        if len(ids) > 1:
            notes.append(f"N write-scope cluster {root} ({len(ids)} items serialized by batch): {', '.join(ids)}")

    # Write-scope paths must really exist: a mistyped path silently voids the conflict
    # test (the most dangerous kind of error — it never crashes, it just stops working).
    for item in items:
        for scope in item.write_scope:
            root = scope_root(scope)
            if root and not (ctx.root / root).exists():
                warnings.append(f"W write-scope missing {item.id}: {scope} (root={root!r} does not exist; the conflict test would silently stop working)")

    warnings.extend(_ref_warnings(items, ctx))

    print(
        f"Scanning {ctx.root.name}: {len(items)} items / {len(tracks)} lanes | rank-log {len(rank_entries)} entries | "
        f"errors {len(errors)} / warnings {len(warnings)} / notes {len(notes)}"
    )
    for line in errors:
        print(line)
    for line in warnings:
        print(line)
    for line in notes:
        print(line)

    if errors:
        return 1
    if args.strict and warnings:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
