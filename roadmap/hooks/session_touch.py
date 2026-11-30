#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Coding-agent harness hook (works with Claude Code / ZCode / any harness that pipes
hook JSON on stdin and runs a command): records which files this session changed and
lands one record when the turn ends.

Multi-project build (roadmap-kit): no longer exits early on a single --project value —
collected files are auto-routed to their owning project via the projects.json registry,
each writing its own docs/roadmap/.touches.jsonl.

Two modes, selected by args in the hook config:
  - `--mode touch`    (PostToolUse, matcher=Edit|Write): appends the files touched by
                      this tool call, grouped per project, to each project's
                      `docs/roadmap/.touches.jsonl`; pure logging, no judgment
                      (fast, no side effects)
  - `--mode finalize` (Stop): for each registered project, takes the files touched
                      since this session's last landed record -> calls landing to
                      land one record and advance status

Why two steps:
  Attribution / dedup / auto-greening are "judgment", and that logic lives only in
  landing; the hook just collects verbatim. A broken hook loses at most one log line;
  it cannot corrupt the roadmap.

Discipline:
  - **always exit 0**: a blocking hook stalls the whole conversation — not worth it
    (a failed capture just drops one log entry; it never blocks the work);
  - write nothing to stdout: hook stdout is parsed as JSON, and one extra log line
    counts as a failure;
  - record only files inside registered projects, excluding generated/dependency
    directories; writes outside projects or the registry are dropped outright.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import common  # noqa: E402
import landing  # noqa: E402

FILE_KEYS = ("file_path", "notebook_path", "path")
# drop repo-relative paths containing these segments (deps / build output / generated files / the touch log itself)
IGNORE_PARTS = ("/node_modules/", "/target/", "/.git/", "/dist/", "/build/",
                "/.touches", "/docs/roadmap/generated/", "/__pycache__/")


def arg(name: str, default: str = "") -> str:
    argv = sys.argv[1:]
    for idx, item in enumerate(argv):
        if item == name and idx + 1 < len(argv):
            return argv[idx + 1]
        if item.startswith(f"{name}="):
            return item.split("=", 1)[1]
    return default


def session_id() -> str:
    sid = arg("--session").strip()
    if sid:
        return sid
    # common cross-harness session id env vars (Claude Code / ZCode / generic); extend as needed
    for key in ("CLAUDE_SESSION_ID", "SESSION_ID", "ZCODE_SESSION_ID"):
        if os.environ.get(key):
            return os.environ[key].strip()
    return ""


def collect_paths(node, out: set[str]) -> None:
    """Recursively find file paths in the hook input (field names differ across tools; collect known keys only, never guess semantics)."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key in FILE_KEYS and isinstance(value, str) and value.strip():
                out.add(value.strip())
            else:
                collect_paths(value, out)
    elif isinstance(node, list):
        for value in node:
            collect_paths(value, out)


def mode_touch(sid: str) -> None:
    payload = {}
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
    except (json.JSONDecodeError, OSError):
        payload = {}
    found: set[str] = set()
    collect_paths(payload, found)
    if not found:
        return
    # absolute paths -> {project root: {repo-relative paths}}; files outside the registry are dropped here
    grouped = common.route_files(sorted(found))
    now = time.time()
    for root, rel_files in grouped.items():
        keep = sorted(
            f for f in rel_files
            if f and not any(part in f"/{f}" for part in IGNORE_PARTS))
        if not keep:
            continue
        roadmap_dir = root / "docs" / "roadmap"
        roadmap_dir.mkdir(parents=True, exist_ok=True)
        with (roadmap_dir / ".touches.jsonl").open("a", encoding="utf-8", newline="\n") as handle:
            for path in keep:
                handle.write(json.dumps(
                    {"ts": now, "session": sid, "file": path}, ensure_ascii=False) + "\n")
            handle.flush()


def mode_finalize(sid: str) -> None:
    # only process projects that have a touch log: a project never touched should not get directories created just because of Stop
    for project in common.load_projects():
        ctx = common.Ctx(project["root"])
        if not (ctx.roadmap_dir / ".touches.jsonl").exists():
            continue
        files, mark = landing.files_since(sid, ctx)
        if not files:
            continue
        record = landing.record_files(files, session=sid, source="hook", quiet=True, ctx=ctx)
        landing.save_mark(sid, mark, ctx)
        if "error" not in record:  # status advance happens only after the record lands successfully
            items, errors = ctx.load_items()
            if not errors:
                landing.advance_status(record.get("items_files") or {}, items)


def main() -> int:
    # compatibility: old configs may still pass --project <dir>; the flag no longer participates in any decision (routing belongs to the registry), so just ignore it
    sid = session_id()
    mode = arg("--mode", "touch")
    try:
        if mode == "finalize":
            mode_finalize(sid)
        else:
            mode_touch(sid)
    except Exception as exc:  # noqa: BLE001 -- the hook never blocks the conversation
        print(f"[session_touch] {type(exc).__name__}: {exc}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
