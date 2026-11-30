#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Roadmap item id issuance / skeleton generation.

Usage (run from the repo root):
    python roadmap/next_id.py APP                 # print the next free number
    python roadmap/next_id.py --new --track APP --title "..." \\
        [--priority 2] [--status ready] [--evidence "..."] \\
        [--scope "android/**,core/**"] [--deps "RM-REL-001"] [--refs "ADR-306"]

Why not hand-picked ids: hand-picked ids collided three times in a week — parallel
sessions eyeballing numbers will always collide again; next_id exists so nobody
hand-picks. New items default to `evidence: TBD`; check.py reports that as an error,
guarding against the false completion of "skeleton created = registered".
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import common
from common import RE_ID, STATUSES

TEMPLATE = """---
id: {id}
title: {title}
track: {track}
priority: {priority}
status: {status}
evidence: {evidence}
deps: [{deps}]
write_scope: [{scope}]
refs: [{refs}]
milestone:
claimed_by:
{defer_line}updated: {today}
---

## Value

To fill in: one user-perceivable sentence (not a solution design).

## Ordering rationale

To fill in: why this rank / what it serializes behind.
"""


def next_seq(items, track: str) -> int:
    seq = 0
    for item in items:
        m = RE_ID.match(item.id)
        if m and m.group(1) == track:
            seq = max(seq, int(m.group(2)))
    return seq + 1


def _split(raw: str) -> list[str]:
    return [x.strip() for x in raw.split(",") if x.strip()]


def main() -> int:
    ap = argparse.ArgumentParser(description="Roadmap item id issuance / skeleton generation")
    common.root_arg(ap)
    ap.add_argument("track", nargs="?", help="track slug (e.g. APP); with --new you can also use --track")
    ap.add_argument("--track", dest="track_opt", help="track slug (for --new)")
    ap.add_argument("--new", action="store_true", help="create the item file from the skeleton")
    ap.add_argument("--title", default="", help="title (one sentence, not a solution design)")
    ap.add_argument("--priority", type=int, default=3)
    ap.add_argument("--status", default="ready", choices=STATUSES)
    ap.add_argument("--evidence", default=common.PLACEHOLDER)
    ap.add_argument("--scope", default="", help="write-scope globs, comma-separated")
    ap.add_argument("--deps", default="", help="dep item ids, comma-separated")
    ap.add_argument("--refs", default="", help="refs (ADR-xxx / Bxx / DBT-xxx), comma-separated")
    ap.add_argument("--defer-trigger", default="", help="unblock condition when status=blocked")
    args = ap.parse_args()
    ctx = common.set_root(common.resolve_root_arg(args.root))

    track = (args.track_opt or args.track or "").strip()
    if not track:
        ap.error("a track slug is required (positional arg or --track)")
    tracks = ctx.load_tracks()
    if track not in tracks:
        ap.error(f"unknown track {track!r}; options: {', '.join(sorted(tracks))}")

    items, errors = ctx.load_items()
    if errors:
        for line in errors:
            print(line, file=sys.stderr)
        print("[abort] existing items failed to parse; fix them before issuing ids", file=sys.stderr)
        return 1

    item_id = f"RM-{track}-{next_seq(items, track):03d}"
    if not args.new:
        print(item_id)
        return 0

    if not args.title.strip():
        ap.error("--new requires --title")
    if args.status == "blocked" and not args.defer_trigger.strip():
        ap.error("status=blocked requires --defer-trigger (the unblock condition)")

    path = ctx.items_dir / f"{item_id}.md"
    if path.exists():
        print(f"[abort] file already exists: {path}", file=sys.stderr)
        return 1

    defer_line = ""
    if args.status == "blocked":
        defer_line = f"defer_trigger: {args.defer_trigger.strip()}\n"

    content = TEMPLATE.format(
        id=item_id,
        title=args.title.strip(),
        track=track,
        priority=args.priority,
        status=args.status,
        evidence=args.evidence.strip(),
        deps=", ".join(_split(args.deps)),
        scope=", ".join(_split(args.scope)),
        refs=", ".join(_split(args.refs)),
        defer_line=defer_line,
        today=date.today().isoformat(),
    )
    path.write_text(content, encoding="utf-8", newline="\n")
    print(f"[ok] {item_id} -> {path}")
    print("next: fill in ## Value / ## Ordering rationale, and complete evidence / write_scope / refs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
