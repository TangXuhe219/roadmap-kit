#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Roadmap board (local) — a drag-to-reorder lane board; multi-project build (roadmap-kit).

Usage:
    python roadmap/serve.py                        # reads projects.json, serves every project, switch via tabs
    python roadmap/serve.py --project <key>        # serve only some projects (comma-separated keys)
    python roadmap/serve.py --port 1430 --no-open
    python roadmap/serve.py --no-gen               # do not regenerate generated/ after saves (debugging)
    python roadmap/serve.py --project <key> --items-dir <dir> --rank-log <file>   # overrides for integration testing

Read-only views plus exactly these write operations (per project):
  - drag within a lane => reprioritize (write priority back to frontmatter) + append one rank-log entry;
  - drag across lanes => refused (the id prefix is the item's identity: items are never renumbered);
  - status change => writes frontmatter status + updated (subject to check.py rules: blocked requires a re-open condition).
After each save, gen.py --root <project root> runs automatically so every project's generated/ stays in sync with its items.

Multi-project note: ThreadingHTTPServer spawns one thread per request => **never use
common's module-level default root**; all data access goes through a per-request
common.Ctx, and the in-memory caches for the session index / reconciliation are keyed
by project.

Security: binds to 127.0.0.1 only; a one-time token is injected into the page and every
POST must carry `X-Board-Token` (a cross-site page cannot read a same-origin token =>
CSRF-forged local write requests are blocked).

Items are the single source of truth; the board is only a view plus controlled write-back.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import date
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402
from common import Ctx  # noqa: E402
from landing import load_landings, reconcile_sessions  # noqa: E402

WEB_DIR = Path(__file__).resolve().parent / "web"
TOKEN = ""
ALLOW_STATUS = common.STATUSES
RE_PRIORITY = re.compile(r"^priority:\s*.*$", re.M)
RE_STATUS = re.compile(r"^status:\s*.*$", re.M)
RE_UPDATED = re.compile(r"^updated:\s*.*$", re.M)

# Fixed at startup: {key: {name, ctx}}; requests only carry the key and never mutate the
# registry at runtime (adding a project means restarting the board).
PROJECTS: dict[str, dict] = {}


class OverrideCtx(Ctx):
    """For integration testing: --items-dir / --rank-log overrides (common stays untouched; this only takes effect in this file)."""

    def __init__(self, root: Path, items_dir: Path | None = None, rank_log: Path | None = None) -> None:
        super().__init__(root)
        self._items_dir = items_dir.resolve() if items_dir else None
        self._rank_log = rank_log.resolve() if rank_log else None

    @property
    def items_dir(self) -> Path:
        return self._items_dir or super().items_dir

    @property
    def rank_log_path(self) -> Path:
        return self._rank_log or super().rank_log_path


def _ctx_for(key: str) -> Ctx:
    entry = PROJECTS.get(key)
    if not entry:
        raise KeyError(key)
    return entry["ctx"]


# ── Data ────────────────────────────────────────────────────────────────


def _load_json(path: Path) -> dict:
    """Derived data (sessions/verify/milestones): any read failure degrades to empty — the board must not fail to open because one index is missing."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _verify_states(ctx: Ctx) -> dict[str, str]:
    """Flatten docs/verify's queue.json into {verify item id: state} for card display.

    The verify queue is optional; projects without docs/verify get an empty map.
    """
    data = _load_json(ctx.root / "docs/verify/generated/queue.json")
    out: dict[str, str] = {}
    for build in data.get("builds") or []:
        for run in build.get("runs") or []:
            for item in run.get("items") or []:
                if item.get("id"):
                    out[item["id"]] = str(item.get("state", ""))
    for item in data.get("unassigned") or []:
        out.setdefault(str(item), "unassigned")
    return out


SESSION_RETRY_SECONDS = 300
_SESSION_LOCK = threading.Lock()
# Per-project retry state for missing session ids: {project_key: {...}}
_SESSION_STATE: dict[str, dict] = {}


def _session_index(project_key: str, ctx: Ctx, items: list) -> dict:
    """Sessions referenced by items -> title/deep link. Missing ids are regenerated on demand instead of waiting for a checkpoint."""
    path = ctx.generated_dir / "sessions.json"
    data = _load_json(path).get("sessions") or {}
    want = frozenset(sid for i in items for sid in i.sessions if sid)
    if not want or not path.exists():
        return data
    missing = want - set(data)
    if not missing:
        return data
    now = time.time()
    state = _SESSION_STATE.setdefault(project_key, {"checked": 0.0, "last_missing": frozenset(),
                                                    "failed_until": 0.0})
    with _SESSION_LOCK:
        if now < state["failed_until"]:
            return data
        if (missing == state["last_missing"] and now - state["checked"] < SESSION_RETRY_SECONDS):
            return data
        state.update({"last_missing": missing, "checked": now})
    proc = subprocess.run(
        [sys.executable, str(Path(__file__).resolve().parent / "link_sessions.py"),
         "--root", str(ctx.root)],
        capture_output=True, text=True, encoding="utf-8",
    )
    if proc.returncode != 0:
        with _SESSION_LOCK:
            state["failed_until"] = time.time() + 60
        return data
    return _load_json(path).get("sessions") or data


RECONCILE_MIN_SECONDS = 5
_RECONCILE_LOCK = threading.Lock()
_RECONCILE_STATE: dict[str, dict] = {}


def _reconcile_once(project_key: str, ctx: Ctx) -> dict:
    """When the board opens, reconcile the backlog of sessions that were switched away
    from without their Stop event firing.

    Skipped while the touches file is unchanged so the full ledger is not rescanned on
    every refresh; the cache is kept per project.
    """
    try:
        st = (ctx.roadmap_dir / ".touches.jsonl").stat()
    except OSError:
        return {}
    stamp = (st.st_mtime, st.st_size)
    now = time.time()
    state = _RECONCILE_STATE.setdefault(project_key, {"stamp": None, "at": 0.0})
    with _RECONCILE_LOCK:
        if stamp == state["stamp"] or now - state["at"] < RECONCILE_MIN_SECONDS:
            return {}
        state.update({"stamp": stamp, "at": now})
    try:
        return reconcile_sessions(ctx)
    except Exception:  # noqa: BLE001 — a failed reconciliation must not keep the board from opening
        with _RECONCILE_LOCK:
            state["stamp"] = None
        return {}


def projects_payload() -> dict:
    """Tab list plus a per-project summary (items counted by category). A project that fails to read still appears as a tab (with an error marker)."""
    out = []
    for key, entry in PROJECTS.items():
        ctx: Ctx = entry["ctx"]
        summary: dict = {}
        errors: list[str] = []
        try:
            items, errs = ctx.load_items()
            errors = errs
            by_id = {i.id: i for i in items}
            summary = {k: 0 for k in ("total", "ready", "busy", "verify", "blocked", "done")}
            summary["total"] = len(items)
            for item in items:
                summary[common.category(item, by_id)] += 1
        except Exception as exc:  # noqa: BLE001 — one broken project must not take down the whole board
            errors = [f"E {type(exc).__name__}: {exc}"]
        out.append({
            "key": key, "name": entry["name"],
            "root": ctx.root.as_posix(),
            "summary": summary, "errors": errors,
        })
    return {"projects": out}


def board_payload(project_key: str) -> dict:
    ctx = _ctx_for(project_key)
    _reconcile_once(project_key, ctx)  # reconcile + advance statuses first, then read items (otherwise the first paint shows stale state)
    items, errors = ctx.load_items()
    tracks = ctx.load_tracks()
    milestones, milestone_errors = ctx.load_milestones()
    batches = common.plan_batches(items, tracks)
    by_id = {i.id: i for i in items}
    rank_entries, _ = ctx.load_rank_log()
    sessions = _session_index(project_key, ctx, items)
    verify_states = _verify_states(ctx)
    return {
        "project": project_key,
        "project_name": PROJECTS[project_key]["name"],
        "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "tracks": [tracks[k] for k in sorted(tracks, key=lambda s: tracks[s]["order"])],
        "milestones": milestones,
        "session_index": sessions,
        "landings": load_landings(ctx),
        "items": [
            {
                **i.as_dict(),
                "category": common.category(i, by_id),
                "unmet_deps": common.unmet_deps(i, by_id),
                "blocked_by": [d for d in i.deps if not (by_id.get(d) and by_id[d].is_done)],
                "milestone_resolved": common.milestone_for(i, milestones)[0],
                "milestone_is_default": common.milestone_for(i, milestones)[1],
                "verify_states": [verify_states.get(ref, "unknown") for ref in i.verify_ref],
            }
            for i in items
        ],
        "batches": [[i.id for i in batch] for batch in batches],
        "rank_log": rank_entries[-8:],
        "errors": errors + milestone_errors,
        "items_dir": (str(ctx.items_dir.relative_to(ctx.root).as_posix())
                      if ctx.items_dir.is_relative_to(ctx.root) else str(ctx.items_dir)),
    }


def _write_field(path: Path, pattern: re.Pattern, line: str) -> bool:
    """Write a single frontmatter line back. The implementation lives in common, shared with the hooks."""
    return common.write_field(path, pattern, line)


def reorder(project_key: str, track: str, ids: list[str]) -> dict:
    ctx = _ctx_for(project_key)
    items, errors = ctx.load_items()
    if errors:
        return {"ok": False, "message": "items failed to parse; refusing to write", "errors": errors}
    same_track = [i for i in items if i.track == track]
    by_id = {i.id: i for i in items}
    if not same_track:
        return {"ok": False, "message": f"unknown lane or no items in lane: {track}"}
    if sorted(x.id for x in same_track) != sorted(ids):
        return {"ok": False, "message": "stale client state (item set mismatch) — refresh and retry"}

    logs = []
    changed = []
    for index, item_id in enumerate(ids, start=1):
        item = by_id[item_id]
        if item.priority == index:
            continue
        _write_field(item.path, RE_PRIORITY, f"priority: {index}")
        _write_field(item.path, RE_UPDATED, f"updated: {date.today().isoformat()}")
        logs.append({
            "date": date.today().isoformat(), "item": item_id,
            "from": f"P{item.priority}", "to": f"P{index}",
            "reason": f"board drag reorder (within lane {track})", "decided_by": "board",
        })
        changed.append(f"{item_id}: P{item.priority}→P{index}")

    if logs:
        with ctx.rank_log_path.open("a", encoding="utf-8", newline="\n") as handle:
            for entry in logs:
                handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return {"ok": True, "changed": changed, "message": f"saved {len(changed)} reorder(s)"}


def set_status(project_key: str, item_id: str, status: str) -> dict:
    ctx = _ctx_for(project_key)
    if status not in ALLOW_STATUS:
        return {"ok": False, "message": f"unknown status: {status}"}
    items, errors = ctx.load_items()
    if errors:
        return {"ok": False, "message": "items failed to parse; refusing to write", "errors": errors}
    by_id = {i.id: i for i in items}
    item = by_id.get(item_id)
    if not item:
        return {"ok": False, "message": f"unknown item: {item_id}"}
    if status == "blocked" and not item.defer_trigger:
        return {"ok": False, "message": "blocked requires a written re-open condition (defer_trigger) — edit the item first"}
    if status == "done" and (not item.evidence or item.evidence.startswith(common.PLACEHOLDER)):
        return {"ok": False, "message": f'done requires acceptance evidence (evidence must not be empty or "{common.PLACEHOLDER}")'}
    _write_field(item.path, RE_STATUS, f"status: {status}")
    _write_field(item.path, RE_UPDATED, f"updated: {date.today().isoformat()}")
    return {"ok": True, "message": f"{item_id} → {status}"}


REGEN_DISABLED = False


def regenerate(project_key: str) -> str:
    if REGEN_DISABLED:
        return "(--no-gen: generated/ not regenerated)"
    ctx = _ctx_for(project_key)
    proc = subprocess.run(
        [sys.executable, str(Path(__file__).resolve().parent / "gen.py"), "--root", str(ctx.root)],
        capture_output=True, text=True, encoding="utf-8",
    )
    if proc.returncode != 0:
        return f"generation failed: {(proc.stderr or proc.stdout).strip()[:300]}"
    return (proc.stdout or "").strip().splitlines()[-1] if proc.stdout.strip() else "regenerated"


# ── HTTP ────────────────────────────────────────────────────────────────

STATIC = {
    "/board.css": ("board.css", "text/css; charset=utf-8"),
    "/board.js": ("board.js", "application/javascript; charset=utf-8"),
}


class Handler(BaseHTTPRequestHandler):
    server_version = "RoadmapKitBoard/1.0"

    def log_message(self, fmt: str, *args):  # stay quiet; only surface errors
        if str(args[1] if len(args) > 1 else "").startswith(("4", "5")):
            sys.stderr.write("[board] " + fmt % args + "\n")

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, payload: dict, code: int = 200) -> None:
        self._send(code, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _authorized(self) -> bool:
        return self.headers.get("X-Board-Token") == TOKEN

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        query = parse_qs(urlparse(self.path).query)
        if path == "/":
            html = (WEB_DIR / "index.html").read_text(encoding="utf-8").replace("__BOARD_TOKEN__", TOKEN)
            self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
            return
        if path in STATIC:
            name, ctype = STATIC[path]
            self._send(200, (WEB_DIR / name).read_bytes(), ctype)
            return
        if path == "/api/projects":
            self._json(projects_payload())
            return
        if path == "/api/board":
            key = (query.get("project") or [""])[0]
            if key not in PROJECTS:
                self._json({"ok": False, "message": f"unknown project key: {key!r} (available: {', '.join(PROJECTS)})"}, 400)
                return
            try:
                self._json(board_payload(key))
            except Exception as exc:  # noqa: BLE001 — one project's failure must not take down the service
                self._json({"errors": [f"E {type(exc).__name__}: {exc}"], "items": [], "tracks": [],
                            "milestones": [], "batches": [], "rank_log": [], "session_index": {},
                            "landings": {}, "project": key}, 200)
            return
        self._json({"ok": False, "message": "not found"}, 404)

    def do_POST(self) -> None:  # noqa: N802
        if not self._authorized():
            self._json({"ok": False, "message": "token invalid — refresh the page and retry"}, HTTPStatus.FORBIDDEN)
            return
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            self._json({"ok": False, "message": "request body is not JSON"}, 400)
            return

        project = str(body.get("project", ""))
        if project not in PROJECTS:
            self._json({"ok": False, "message": f"unknown project key: {project!r}"}, 400)
            return

        path = urlparse(self.path).path
        if path == "/api/reorder":
            result = reorder(project, str(body.get("track", "")), list(body.get("ids") or []))
        elif path == "/api/status":
            result = set_status(project, str(body.get("id", "")), str(body.get("status", "")))
        else:
            self._json({"ok": False, "message": "not found"}, 404)
            return

        if result.get("ok"):
            result["regen"] = regenerate(project)
        self._json(result)


def main() -> int:
    global TOKEN, REGEN_DISABLED
    ap = argparse.ArgumentParser(description="Local roadmap board (multi-project tabs)")
    ap.add_argument("--port", type=int, default=1422)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--root", default="",
                    help="pin one project root (skips the registry entirely; useful for the "
                         "example project or a single repo)")
    ap.add_argument("--project", default="", help="serve only some projects from projects.json (comma-separated keys)")
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument("--no-gen", action="store_true", help="do not regenerate generated/ after saves")
    ap.add_argument("--items-dir", default="", help="items dir override (integration testing; requires --project to name a single project)")
    ap.add_argument("--rank-log", default="", help="rank-log override (integration testing; keeps the real ledger clean)")
    ap.add_argument("--allow-remote", action="store_true", help="allow binding other than 127.0.0.1 (not recommended)")
    args = ap.parse_args()

    if args.host not in ("127.0.0.1", "localhost", "::1") and not args.allow_remote:
        print("[error] only 127.0.0.1 binding is allowed; pass --allow-remote explicitly if you really need remote access", file=sys.stderr)
        return 1

    if (args.items_dir or args.rank_log) and not (args.project.strip() and "," not in args.project):
        print("[error] --items-dir/--rank-log only take effect when --project names exactly one project", file=sys.stderr)
        return 1

    all_projects = common.load_projects()
    if args.root.strip():
        # --root wins over everything: pin one project, skip the registry.
        root = Path(args.root.strip()).expanduser().resolve()
        if not (root / "docs" / "roadmap" / "tracks.json").is_file():
            print(f"[error] --root {root} has no docs/roadmap/tracks.json", file=sys.stderr)
            return 1
        selected = [{"key": "project", "name": root.name, "root": root}]
    elif args.project.strip():
        wanted = [x.strip() for x in args.project.split(",") if x.strip()]
        known = {p["key"]: p for p in all_projects}
        missing = [k for k in wanted if k not in known]
        if missing:
            print(f"[error] unknown project key(s): {', '.join(missing)}", file=sys.stderr)
            return 1
        selected = [known[k] for k in wanted]
    elif all_projects:
        selected = all_projects
    else:
        # No registry (projects.json absent/corrupt): fall back to a single
        # project discovered from cwd so a fresh clone just works.
        root = common.find_root() or Path.cwd()
        selected = [{"key": "project", "name": root.name, "root": root}]

    for p in selected:
        if not p["root"].exists():
            print(f"[warn] project {p['key']}: root does not exist: {p['root']} (the tab shows but data is empty)", file=sys.stderr)
        if args.items_dir or args.rank_log:
            ctx = OverrideCtx(p["root"], Path(args.items_dir) if args.items_dir else None,
                              Path(args.rank_log) if args.rank_log else None)
        else:
            ctx = Ctx(p["root"])
        PROJECTS[p["key"]] = {"name": p["name"], "ctx": ctx}

    REGEN_DISABLED = args.no_gen

    import secrets
    TOKEN = secrets.token_urlsafe(18)

    url = f"http://{args.host}:{args.port}/"
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    names = ", ".join(f"{k}={entry['name']}" for k, entry in PROJECTS.items())
    print(f"[board] {url}  (Ctrl+C to stop; projects: {names})")
    if not args.no_open:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[board] stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
