#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Touch discovery: files changed now ∩ roadmap item write_scope => affected items.

Why this exists
---------------
The roadmap itself is structured fact; which items a change touches should be computed
from the diff, not remembered. Items already carry the facts (frontmatter
status/updated/verify_ref plus write_scope globs), the diff is fact, and intersecting
the two is enough. That way any session (even one that never read the rules) passively
sees the touch list as soon as it commits.

Usage
-----
    python roadmap/touch.py                 # staged + uncommitted changes vs HEAD
    python roadmap/touch.py --base origin/master
    python roadmap/touch.py --files a.ts b.kt
    python roadmap/touch.py --json          # machine-readable (gates/hooks)

Exit codes: 0 = normal (with or without touches); 2 = in `--check` mode, an
in-progress item whose touched files have newer commits.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402  (only for root discovery; parsing stays this file's lightweight standalone version)


def _git(*args: str, ctx: "common.Ctx") -> str:
    p = subprocess.run(
        ["git", *args], cwd=str(ctx.root), capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    return p.stdout


def changed_files(base: str | None, ctx: "common.Ctx") -> list[str]:
    """Changed files relative to a base (staged + uncommitted + untracked)."""
    out: set[str] = set()
    if base:
        out |= set(_git("diff", "--name-only", base, ctx=ctx).splitlines())
    else:
        out |= set(_git("diff", "--name-only", "HEAD", ctx=ctx).splitlines())
    out |= set(_git("diff", "--name-only", "--cached", ctx=ctx).splitlines())
    out |= set(_git("ls-files", "--others", "--exclude-standard", ctx=ctx).splitlines())
    return sorted(x.strip().replace("\\", "/") for x in out if x.strip())


def parse_item(path: Path, ctx: "common.Ctx") -> dict:
    """Minimal frontmatter parsing (no yaml dependency; only the fields this tool needs)."""
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    fm = m.group(1) if m else ""
    out: dict = {"id": path.stem, "path": str(path.relative_to(ctx.root)).replace("\\", "/")}
    for key in ("status", "updated", "title"):
        mm = re.search(rf"(?m)^{key}\s*:\s*(.+?)\s*$", fm)
        if mm:
            out[key] = mm.group(1).strip().strip('"')
    # write_scope: a list (- "glob" or inline [a, b])
    scope: list[str] = []
    block = re.search(r"(?ms)^write_scope\s*:\s*\n((?:\s*-\s*.+\n)+)", fm)
    if block:
        scope = [ln.split("-", 1)[1].strip().strip('"\'') for ln in block.group(1).splitlines() if "-" in ln]
    else:
        inline = re.search(r"(?m)^write_scope\s*:\s*\[(.*?)\]", fm)
        if inline:
            scope = [s.strip().strip('"\'') for s in inline.group(1).split(",") if s.strip()]
    out["write_scope"] = [s.replace("\\", "/") for s in scope if s]
    vr = re.search(r"(?m)^verify_ref\s*:\s*\[(.*?)\]", fm)
    out["verify_ref"] = [s.strip() for s in vr.group(1).split(",") if s.strip()] if vr else []
    return out


def items(ctx: "common.Ctx") -> list[dict]:
    return [parse_item(p, ctx) for p in sorted(ctx.items_dir.glob("*.md"))]


def matches(scope: str, f: str) -> bool:
    """Glob matching; `dir/**` matches any file under that directory."""
    s = scope.rstrip("/")
    if s.endswith("/**"):
        return f.startswith(s[:-3] + "/") or f.startswith(s[:-3])
    if s.endswith("/"):
        return f.startswith(s)
    if any(ch in s for ch in "*?["):
        return fnmatch.fnmatch(f, s)
    return f == s or f.startswith(s + "/")


def touched(items_list: list[dict], files: list[str]) -> list[dict]:
    out = []
    for it in items_list:
        hit = sorted({f for f in files for sc in it["write_scope"] if matches(sc, f)})
        if hit:
            out.append({**it, "files": hit[:12], "file_count": len(hit)})
    return out


def newest_commit_date(files: list[str], ctx: "common.Ctx") -> str:
    """Date (YYYY-MM-DD) of the newest commit among the hit files; no commit => empty string."""
    if not files:
        return ""
    p = subprocess.run(
        ["git", "log", "-1", "--format=%cs", "--", *files[:20]],
        cwd=str(ctx.root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return (p.stdout or "").strip()


def annotate_stale(hits: list[dict], ctx: "common.Ctx") -> None:
    """Attach `newest_commit` and `stale` to each touch (newer commit but older updated = needs write-back)."""
    for h in hits:
        newest = newest_commit_date(h["files"], ctx)
        h["newest_commit"] = newest
        h["stale"] = bool(newest and h.get("updated") and newest > h["updated"])



def main() -> int:
    ap = argparse.ArgumentParser(description="Which roadmap items the current changes touch")
    common.root_arg(ap)
    ap.add_argument("--base", help="diff base (default HEAD)")
    ap.add_argument("--files", nargs="*", help="use the given file list directly")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--check", action="store_true", help="exit 2 if a doing/in-progress item is touched and its files have newer commits")
    args = ap.parse_args()
    ctx = common.set_root(common.resolve_root_arg(args.root))

    files = [f.replace("\\", "/") for f in (args.files or changed_files(args.base, ctx))]
    hits = touched(items(ctx), files)
    annotate_stale(hits, ctx)
    # Sort: in-progress first -> more files first (wider surface = needs attention more)
    rank = {"in-progress": 0, "blocked": 1, "ready": 2, "done": 3}
    hits.sort(key=lambda h: (rank.get(h.get("status", ""), 9), -h["file_count"]))

    if args.json:
        print(json.dumps({"files": len(files), "touched": hits}, ensure_ascii=False, indent=2))
    else:
        if not files:
            print("[roadmap] no changed files")
        elif not hits:
            print(f"[roadmap] changed {len(files)} file(s), no item write_scope matched")
        else:
            stale = [h for h in hits if h["stale"]]
            print(
                f"[roadmap] changed {len(files)} file(s) -> touched {len(hits)} item(s)"
                f" ({len(stale)} have newer commits than their updated date)"
            )
            for h in hits[:10]:
                flag = "❗" if h["stale"] else "·"
                vr = ",".join(h["verify_ref"]) or "-"
                print(
                    f"  {flag} {h['id']} [{h.get('status','?')}] updated={h.get('updated','?')}"
                    f" newest_commit={h.get('newest_commit') or '-'} verify={vr} <- {h['file_count']} file(s)"
                )
            if len(hits) > 10:
                print(f"  ... and {len(hits)-10} more (use --json for the full list)")
            print("[roadmap] before delivery: set item done/in-progress + bump updated + backfill verify results")

    if args.check:
        stale = [h for h in hits if h.get("status") in ("doing", "in-progress")]
        if stale:
            print(
                "[roadmap] FAIL: doing/in-progress item(s) touched by this change; "
                "write back status or updated before delivery: "
                + ", ".join(h["id"] for h in stale),
                file=sys.stderr,
            )
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
