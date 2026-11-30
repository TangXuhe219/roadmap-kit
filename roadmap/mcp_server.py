#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""roadmap-kit MCP server — zero-dependency stdio JSON-RPC.

Why hand-rolled
---------------
The official MCP Python SDK pulls in pydantic/anyio/httpx (compiled wheels
included). This tool's identity is "clone and run, stdlib only", so it speaks
the small protocol slice a tools-only server actually needs, using nothing
but the standard library. Newline-delimited JSON-RPC 2.0 over stdio; logs go
to stderr; stdout carries protocol messages only.

Protocol coverage (two eras, per the MCP spec):
  - 2024-11-05 / 2025-03-26 / 2025-06-18 : the `initialize` handshake era
    (negotiate a protocol version, then `tools/list` / `tools/call`).
  - 2026-07-28 : the stateless era (`server/discover` announces identity and
    supported versions; per-request `_meta` carries the version). This server
    answers `server/discover` so new clients can probe it, and keeps the
    legacy handshake for the installed base.

Failure semantics: tool failures are normal results with `isError: true`
(agents read them); JSON-RPC errors are reserved for protocol-level problems
(-32700 parse / -32600 invalid request / -32601 method / -32602 params /
-32603 internal).

Gates: the write tools enforce the same rules as the board — `blocked`
requires a written re-open condition, `done` requires non-placeholder
evidence. `--read-only` hides the write tools from `tools/list` and refuses
them at call time.

Usage:
    python roadmap/mcp_server.py --root <project-root>          # single project
    python roadmap/mcp_server.py                                # registry (projects.json)
    python roadmap/mcp_server.py --read-only                    # read tools only
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402
import landing  # noqa: E402
import next_id  # noqa: E402
import touch  # noqa: E402
from common import Ctx  # noqa: E402

SERVER_NAME = "roadmap-kit"
SERVER_VERSION = "1.0.0"
# Eras this server speaks; negotiation echoes the client's version when known,
# otherwise the newest one we support (the client decides, per the lifecycle spec).
KNOWN_PROTOCOL_VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18", "2026-07-28")
LATEST_PROTOCOL_VERSION = KNOWN_PROTOCOL_VERSIONS[-1]

INSTRUCTIONS = (
    "roadmap-kit: roadmap-as-code. One Markdown item per unit of work under "
    "docs/roadmap/items/. Read roadmap_board before starting work; issue IDs via "
    "roadmap_next_id / roadmap_create_item (never hand-pick numbers); check which "
    "items a change touches with roadmap_touch; at session end call roadmap_landing "
    "with the files you changed. done requires acceptance evidence; blocked requires "
    "a written re-open condition (defer_trigger). Never hand-edit docs/roadmap/generated/."
)

# ── project resolution ──────────────────────────────────────────────────

PROJECTS: dict[str, dict] = {}  # key -> {"name": str, "ctx": Ctx}
READ_ONLY = False


def load_server_projects(root_arg: str) -> None:
    """--root pins a single project; otherwise the registry, else cwd discovery."""
    if root_arg.strip():
        root = Path(root_arg.strip()).expanduser().resolve()
        PROJECTS["project"] = {"name": root.name, "ctx": Ctx(root)}
        return
    for p in common.load_projects():
        PROJECTS[p["key"]] = {"name": p["name"], "ctx": Ctx(p["root"])}
    if not PROJECTS:
        root = common.find_root() or Path.cwd()
        PROJECTS["project"] = {"name": root.name, "ctx": Ctx(root)}


def ctx_for(project: str) -> Ctx:
    if not (project or "").strip() and len(PROJECTS) == 1:
        # single-project mode (--root or a one-entry registry): omitting the
        # project argument is unambiguous, so default to it
        return next(iter(PROJECTS.values()))["ctx"]
    entry = PROJECTS.get(project or "")
    if not entry:
        raise KeyError(f"unknown project key {project!r} (available: {', '.join(sorted(PROJECTS))})")
    return entry["ctx"]


def require_write() -> None:
    if READ_ONLY:
        raise PermissionError("server started with --read-only; write tools are disabled")


# ── tool implementations (reuse CLI logic; no duplicated judgment) ──────


def tool_board(args: dict) -> dict:
    ctx = ctx_for(str(args.get("project", "")))
    items, errors = ctx.load_items()
    by_id = {i.id: i for i in items}
    tracks = ctx.load_tracks()
    milestones, ms_errors = ctx.load_milestones()
    batches = common.plan_batches(items, tracks)
    return {
        "project": _project_key_for(ctx),
        "tracks": [tracks[k] for k in sorted(tracks, key=lambda s: tracks[s]["order"])],
        "milestones": milestones,
        "items": [
            {
                "id": i.id, "title": i.title, "track": i.track, "priority": i.priority,
                "status": i.status, "category": common.category(i, by_id),
                "evidence": i.evidence, "claimed_by": i.claimed_by,
                "deps": i.deps, "unmet_deps": common.unmet_deps(i, by_id),
                "write_scope": i.write_scope, "updated": i.updated,
                "milestone": common.milestone_for(i, milestones)[0],
            }
            for i in items
        ],
        "batches": [[i.id for i in batch] for batch in batches],
        "errors": errors + ms_errors,
    }


def _project_key_for(ctx: Ctx) -> str:
    for key, entry in PROJECTS.items():
        if entry["ctx"].root == ctx.root:
            return key
    return ""


def tool_check(args: dict) -> dict:
    ctx = ctx_for(str(args.get("project", "")))
    proc_args = [sys.executable, str(Path(__file__).resolve().parent / "check.py"),
                 "--root", str(ctx.root)]
    if args.get("strict"):
        proc_args.append("--strict")
    import subprocess
    proc = subprocess.run(proc_args, capture_output=True, text=True, encoding="utf-8")
    return {"exit_code": proc.returncode, "output": (proc.stdout + proc.stderr).strip()}


def tool_next_id(args: dict) -> dict:
    ctx = ctx_for(str(args.get("project", "")))
    track = str(args.get("track", "")).strip()
    items, errors = ctx.load_items()
    if errors:
        raise ValueError("items failed to parse; fix them before issuing ids")
    tracks = ctx.load_tracks()
    if track not in tracks:
        raise ValueError(f"unknown track {track!r} (available: {', '.join(sorted(tracks))})")
    return {"id": f"RM-{track}-{next_id.next_seq(items, track):03d}"}


def tool_create_item(args: dict) -> dict:
    require_write()
    ctx = ctx_for(str(args.get("project", "")))
    track = str(args.get("track", "")).strip()
    title = str(args.get("title", "")).strip()
    scope = str(args.get("scope", "")).strip()
    status = str(args.get("status", "ready")).strip()
    if not title:
        raise ValueError("title is required")
    items, errors = ctx.load_items()
    if errors:
        raise ValueError("items failed to parse; fix them before creating new ones")
    tracks = ctx.load_tracks()
    if track not in tracks:
        raise ValueError(f"unknown track {track!r} (available: {', '.join(sorted(tracks))})")
    item_id = f"RM-{track}-{next_id.next_seq(items, track):03d}"
    path = ctx.items_dir / f"{item_id}.md"
    if path.exists():
        raise ValueError(f"item file already exists: {path}")
    defer_trigger = str(args.get("defer_trigger", "")).strip()
    if status == "blocked" and not defer_trigger:
        raise ValueError("status=blocked requires a re-open condition (defer_trigger)")
    deps = [x.strip() for x in str(args.get("deps", "")).split(",") if x.strip()]
    refs = [x.strip() for x in str(args.get("refs", "")).split(",") if x.strip()]
    scopes = [x.strip() for x in scope.split(",") if x.strip()]
    defer_line = f"defer_trigger: {defer_trigger}\n" if status == "blocked" else ""
    content = next_id.TEMPLATE.format(
        id=item_id,
        title=title,
        track=track,
        priority=int(args.get("priority", 3)),
        status=status,
        evidence=str(args.get("evidence", "")).strip() or common.PLACEHOLDER,
        deps=", ".join(deps),
        scope=", ".join(scopes),
        refs=", ".join(refs),
        defer_line=defer_line,
        today=datetime.date.today().isoformat(),
    )
    ctx.items_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")
    return {"id": item_id, "path": str(path)}


def tool_set_status(args: dict) -> dict:
    require_write()
    ctx = ctx_for(str(args.get("project", "")))
    item_id = str(args.get("id", "")).strip()
    status = str(args.get("status", "")).strip()
    if status not in common.STATUSES:
        raise ValueError(f"unknown status {status!r} (available: {', '.join(common.STATUSES)})")
    items, errors = ctx.load_items()
    if errors:
        raise ValueError("items failed to parse; refusing to write")
    by_id = {i.id: i for i in items}
    item = by_id.get(item_id)
    if not item or not item.path:
        raise ValueError(f"item not found: {item_id}")
    defer_trigger = str(args.get("defer_trigger", "")).strip()
    if status == "blocked":
        if not item.defer_trigger and not defer_trigger:
            raise ValueError("blocked requires a written re-open condition (defer_trigger) "
                             "— pass defer_trigger or edit the item first")
        if defer_trigger and not item.defer_trigger:
            common.write_field(item.path, re.compile(r"^defer_trigger:\s*.*$", re.M),
                               f"defer_trigger: {defer_trigger}")
    if status == "done" and (not item.evidence or item.evidence.startswith(common.PLACEHOLDER)):
        raise ValueError("done requires acceptance evidence (evidence must not be empty "
                         f"or {common.PLACEHOLDER!r})")
    common.set_item_status(item, status)
    return {"id": item_id, "status": status}


def tool_touch(args: dict) -> dict:
    ctx = ctx_for(str(args.get("project", "")))
    files = [str(f).strip().replace("\\", "/") for f in (args.get("files") or []) if str(f).strip()]
    if not files:
        raise ValueError("files is required (repo-relative paths)")
    items_raw = touch.items(ctx)
    hits = touch.touched(items_raw, files)
    touch.annotate_stale(hits, ctx)
    return {"files": len(files), "touched": hits}


def tool_landing(args: dict) -> dict:
    require_write()
    ctx = ctx_for(str(args.get("project", "")))
    files = [str(f).strip().replace("\\", "/") for f in (args.get("files") or []) if str(f).strip()]
    if not files:
        raise ValueError("files is required (repo-relative paths)")
    completed = [x.strip() for x in str(args.get("completed", "")).split(",") if x.strip()]
    record = landing.record_files(
        files,
        session=str(args.get("session", "")),
        tests=str(args.get("tests", "")),
        completed=completed,
        apply=bool(args.get("apply")),
        source="mcp",
        quiet=True,
        ctx=ctx,
    )
    if "error" in record:
        raise ValueError(str(record["error"]))
    items, _ = ctx.load_items()
    advanced = landing.advance_status(record.get("items_files") or {}, items)
    return {"recorded": {"items": record.get("items", []),
                         "ambiguous": record.get("ambiguous", []),
                         "unmatched": record.get("unmatched", []),
                         "auto_done": record.get("auto_done", []),
                         "rejected": record.get("rejected", [])},
            "advanced": advanced,
            "apply": bool(args.get("apply"))}


# ── tool registry ───────────────────────────────────────────────────────

def _schema(properties: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": properties, "required": required}


PROJECT_PROP = {"type": "string",
                "description": "Project key from projects.json. Omit in --root single-project mode."}

TOOLS_READ = [
    {
        "name": "roadmap_board",
        "description": "Board digest: tracks, milestones, every item (status/category/deps/"
                       "write_scope), and the computed parallel batches. Read this before starting work.",
        "inputSchema": _schema({"project": PROJECT_PROP}, []),
    },
    {
        "name": "roadmap_check",
        "description": "Run the roadmap validator (errors must be zero; warnings with --strict). "
                       "Returns exit code and full output.",
        "inputSchema": _schema({"project": PROJECT_PROP,
                                "strict": {"type": "boolean",
                                           "description": "Treat warnings as failures (release gate)"}}, []),
    },
    {
        "name": "roadmap_next_id",
        "description": "Issue the next free item id for a track. Never hand-pick numbers.",
        "inputSchema": _schema({"project": PROJECT_PROP,
                                "track": {"type": "string", "description": "Lane slug, e.g. APP"}}, ["track"]),
    },
    {
        "name": "roadmap_touch",
        "description": "Given repo-relative file paths, report which roadmap items' write scopes "
                       "they hit, with stale flags (newer commits than the item's updated date). "
                       "Read-only; call this before claiming work is unrelated to the roadmap.",
        "inputSchema": _schema({"project": PROJECT_PROP,
                                "files": {"type": "array", "items": {"type": "string"},
                                          "description": "Repo-relative paths"}}, ["files"]),
    },
]

TOOLS_WRITE = [
    {
        "name": "roadmap_create_item",
        "description": "Create a new item skeleton (frontmatter + Value/Ordering rationale stubs). "
                       "Same gates as the CLI: blocked requires defer_trigger.",
        "inputSchema": _schema(
            {"project": PROJECT_PROP,
             "track": {"type": "string"},
             "title": {"type": "string", "description": "One sentence, no solution design"},
             "priority": {"type": "integer", "description": "1 highest; default 3"},
             "scope": {"type": "string", "description": "write_scope globs, comma-separated"},
             "deps": {"type": "string", "description": "Item ids, comma-separated"},
             "refs": {"type": "string", "description": "Reference ids (ADR-N etc.), comma-separated"},
             "evidence": {"type": "string", "description": "Acceptance evidence type; default TBD"},
             "status": {"type": "string", "enum": list(common.STATUSES)},
             "defer_trigger": {"type": "string", "description": "Re-open condition (required for blocked)"}},
            ["track", "title", "scope"]),
    },
    {
        "name": "roadmap_set_status",
        "description": "Advance one item's status (writes frontmatter + updated). Gates: blocked "
                       "requires a re-open condition; done requires acceptance evidence.",
        "inputSchema": _schema(
            {"project": PROJECT_PROP,
             "id": {"type": "string"},
             "status": {"type": "string", "enum": list(common.STATUSES)},
             "defer_trigger": {"type": "string",
                               "description": "Re-open condition; written when blocking an item that has none"}},
            ["id", "status"]),
    },
    {
        "name": "roadmap_landing",
        "description": "Record a landing: map changed files to items, auto-advance statuses "
                       "(touch = in-progress, tests touched = verifying), optionally mark "
                       "completion (--completed analog) when evidence is machine-checkable and "
                       "tests are reported. Call at session end with the files you changed.",
        "inputSchema": _schema(
            {"project": PROJECT_PROP,
             "files": {"type": "array", "items": {"type": "string"}},
             "session": {"type": "string", "description": "Session id, if the harness provides one"},
             "tests": {"type": "string", "description": "Test conclusion, e.g. '7/7 selftest'"},
             "completed": {"type": "string", "description": "Comma-separated item ids actually finished"},
             "apply": {"type": "boolean", "description": "Write the record (false = dry run)"}},
            ["files"]),
    },
]


def all_tools() -> list[dict]:
    return TOOLS_READ + ([] if READ_ONLY else TOOLS_WRITE)


TOOL_FUNCS = {
    "roadmap_board": tool_board,
    "roadmap_check": tool_check,
    "roadmap_next_id": tool_next_id,
    "roadmap_touch": tool_touch,
    "roadmap_create_item": tool_create_item,
    "roadmap_set_status": tool_set_status,
    "roadmap_landing": tool_landing,
}


# ── JSON-RPC plumbing ───────────────────────────────────────────────────

def _log(msg: str) -> None:
    print(f"[roadmap-mcp] {msg}", file=sys.stderr, flush=True)


def _result(msg_id, result: dict) -> str:
    return json.dumps({"jsonrpc": "2.0", "id": msg_id, "result": result}, ensure_ascii=False)


def _error(msg_id, code: int, message: str) -> str:
    return json.dumps({"jsonrpc": "2.0", "id": msg_id,
                       "error": {"code": code, "message": message}}, ensure_ascii=False)


def negotiate_version(client_version: str) -> str:
    return client_version if client_version in KNOWN_PROTOCOL_VERSIONS else LATEST_PROTOCOL_VERSION


def discover_result() -> dict:
    """2026-07-28 stateless era: announce identity, versions and capabilities."""
    return {
        "protocolVersions": list(KNOWN_PROTOCOL_VERSIONS),
        "capabilities": {"tools": {"listChanged": False}},
        "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        "instructions": INSTRUCTIONS,
    }


def initialize_result(client_version: str) -> dict:
    return {
        "protocolVersion": negotiate_version(client_version),
        "capabilities": {"tools": {"listChanged": False}},
        "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        "instructions": INSTRUCTIONS,
    }


def handle_request(method: str, params: dict, msg_id) -> str:
    if method == "initialize":
        version = ""
        if isinstance(params, dict):
            version = str(params.get("protocolVersion", ""))
        return _result(msg_id, initialize_result(version))
    if method == "server/discover":
        return _result(msg_id, discover_result())
    if method == "ping":
        return _result(msg_id, {})
    if method == "tools/list":
        return _result(msg_id, {"tools": all_tools()})
    if method == "resources/list":
        return _result(msg_id, {"resources": []})
    if method == "prompts/list":
        return _result(msg_id, {"prompts": []})
    if method == "tools/call":
        name = str(params.get("name", ""))
        args = params.get("arguments") or {}
        if name not in TOOL_FUNCS:
            return _error(msg_id, -32602, f"unknown tool: {name!r}")
        if READ_ONLY and name in {t["name"] for t in TOOLS_WRITE}:
            return _result(msg_id, {"content": [{"type": "text", "text": json.dumps(
                {"error": "server is in --read-only mode; write tools are disabled"})}],
                "isError": True})
        try:
            outcome = TOOL_FUNCS[name](args if isinstance(args, dict) else {})
        except KeyError as exc:
            return _result(msg_id, {"content": [{"type": "text", "text": json.dumps(
                {"error": str(exc.args[0])})}], "isError": True})
        except (ValueError, PermissionError, OSError) as exc:
            return _result(msg_id, {"content": [{"type": "text", "text": json.dumps(
                {"error": str(exc)})}], "isError": True})
        return _result(msg_id, {"content": [{"type": "text",
                                             "text": json.dumps(outcome, ensure_ascii=False)}],
                                "isError": False})
    return _error(msg_id, -32601, f"method not found: {method}")


def serve_loop() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            sys.stdout.write(_error(None, -32700, f"parse error: {exc}") + "\n")
            sys.stdout.flush()
            continue
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
            if isinstance(msg, dict) and "id" in msg:
                sys.stdout.write(_error(msg.get("id"), -32600, "not a JSON-RPC 2.0 message") + "\n")
                sys.stdout.flush()
            continue
        method = str(msg.get("method", ""))
        msg_id = msg.get("id")
        if msg_id is None:
            # notification: process silently (only "initialized" matters, and it's a no-op)
            continue
        try:
            params = msg.get("params") or {}
            if not isinstance(params, dict):
                sys.stdout.write(_error(msg_id, -32602, "params must be an object") + "\n")
            else:
                sys.stdout.write(handle_request(method, params, msg_id) + "\n")
        except Exception as exc:  # noqa: BLE001 — a broken request must not kill the server
            sys.stdout.write(_error(msg_id, -32603, f"internal error: {type(exc).__name__}: {exc}") + "\n")
        sys.stdout.flush()
    return 0


def main() -> int:
    global READ_ONLY
    ap = argparse.ArgumentParser(description="roadmap-kit MCP server (stdio, zero-dependency)")
    ap.add_argument("--root", default="", help="pin one project root (default: projects.json registry, "
                                                "else cwd discovery)")
    ap.add_argument("--read-only", action="store_true",
                    help="expose read tools only; write tools are hidden and refused")
    args = ap.parse_args()
    READ_ONLY = args.read_only

    load_server_projects(args.root)
    roots = ", ".join(f"{k}={e['ctx'].root}" for k, e in PROJECTS.items())
    mode = "read-only" if READ_ONLY else "read-write"
    _log(f"{SERVER_NAME} {SERVER_VERSION} | protocols: {', '.join(KNOWN_PROTOCOL_VERSIONS)} | "
         f"mode: {mode} | projects: {roots or '(none)'} | tools: {len(all_tools())}")

    try:
        return serve_loop()
    except (KeyboardInterrupt, BrokenPipeError):
        return 0


if __name__ == "__main__":
    sys.exit(main())
