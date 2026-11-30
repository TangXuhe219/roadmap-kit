#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared layer for the roadmap mechanism (multi-project aware).

Single source of truth (per project):
  docs/roadmap/tracks.json     lane definitions (slug / display name / order)
  docs/roadmap/items/*.md      one file per item (frontmatter + hand-written body)
  docs/roadmap/rank-log.jsonl  append-only audit trail of ranking / deferral changes
Generated artifacts (never hand-edited):
  docs/roadmap/generated/      produced by gen.py

Multi-project (projects.json at the kit root):
  The project registry = projects.json at this repo root (key/name/root).
  The tools never know "which project they belong to" — every IO boundary goes
  through Ctx(root): CLI entry points take --root or discover it from cwd upwards;
  serve / hooks build a Ctx per project from the registry.
  Pure functions (parsing / attribution / batching) stay at module level;
  paths live only in Ctx and the entry points.
"""
from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

# The tool repo itself (roadmap-kit); home of projects.json.
KIT_DIR = Path(__file__).resolve().parents[1]

# State machine (see docs/design.md "three tiers of automation"): ready → in-progress → verifying → done;
# blocked is an explicit bypass. verifying = implementation changed and tests touched,
# but "tests pass" not yet confirmed by any evidence.
STATUSES = ("blocked", "ready", "in-progress", "verifying", "done")
STATUS_RANK = {"ready": 1, "in-progress": 2, "verifying": 3, "done": 4}
REQUIRED_FIELDS = ("id", "title", "track", "priority", "status", "evidence", "updated")
# Placeholder evidence value: written when scaffolding an item; check treats it as missing
# (a scaffolded item is not registered work).
# Single point of definition: check and the board gate both import from here, so they cannot drift.
PLACEHOLDER = "TBD"
RE_STATUS_LINE = re.compile(r"^status:\s*.*$", re.M)
RE_UPDATED_LINE = re.compile(r"^updated:\s*.*$", re.M)
# sessions / verify_ref are lists too; they must be in LIST_FIELDS so empty values and block lists both parse correctly
LIST_FIELDS = ("deps", "write_scope", "refs", "sessions", "verify_ref")

RE_FRONTMATTER = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*\r?\n?", re.S)
RE_ID = re.compile(r"^RM-([A-Z]+)-(\d{3})$")
RE_KEY = re.compile(r"^([A-Za-z][\w-]*):\s*(.*)$")
RE_BULLET = re.compile(r"^[ \t]+-[ \t]*(.*)$")
RE_ADR_REF = re.compile(r"^ADR-(\d+)$")
RE_BATCH_REF = re.compile(r"^B(\d+)$")


def load_projects() -> list[dict]:
    """Project registry (projects.json at this repo root): single source of truth for board tabs and hook routing.

    Returns [{"key", "name", "root": Path}]; returns [] when the file is missing or corrupt
    (callers decide for themselves how to degrade).
    """
    path = KIT_DIR / "projects.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return []
    out: list[dict] = []
    for raw in data.get("projects") or []:
        key = str(raw.get("key", "")).strip()
        root = str(raw.get("root", "")).strip()
        if not key or not root:
            continue
        out.append({"key": key, "name": str(raw.get("name", key)).strip(), "root": Path(root)})
    return out


def project_by_key(key: str) -> dict | None:
    for project in load_projects():
        if project["key"] == key:
            return project
    return None


def route_files(abs_files: list[str], projects: list[dict] | None = None) -> dict[Path, set[str]]:
    """Absolute paths -> {project root: {repo-relative posix paths}}. Files belonging to no
    registered project are dropped.

    Core of multi-project hook routing: files are routed by the project they live in, and each
    project writes to its own docs/roadmap/.
    When project roots are nested, the longest match wins (the more specific root) — so a
    registry declaring a nested repo also routes correctly.
    """
    if projects is None:
        projects = load_projects()
    # Roots must be resolved too: Windows short names (8.3) don't relative_to against long names (hit in practice with temp dirs)
    roots = sorted(
        (p["root"].resolve() for p in projects if p["root"].exists()),
        key=lambda r: len(r.parts), reverse=True,
    )
    # Case-insensitive matching: Path.relative_to is case-sensitive, so Windows case variants
    # would be silently dropped (when the hook upstream yields a lowercase drive letter and
    # similar, entries get missed with no error). normcase (lowercase + / -> \) preserves
    # length: after aligning prefixes we slice at the same length, and rel keeps the original
    # case of the incoming path.
    sep = os.sep
    # The filesystem semantics this models: Windows NTFS and macOS APFS (default) are
    # case-insensitive, so a case variant of a registered root IS the same directory
    # there; on case-sensitive filesystems (Linux ext4) a case variant is a different
    # path and must keep being dropped. Hence a platform switch instead of
    # os.path.normcase, which is a no-op on POSIX.
    if sys.platform == "darwin":
        def normcase(s: str) -> str:
            return s.lower()
    else:
        normcase = os.path.normcase
    root_ncs = [(root, normcase(str(root))) for root in roots]
    out: dict[Path, set[str]] = {}
    for raw in abs_files:
        try:
            resolved = Path(raw.replace("\\", "/")).resolve()
        except OSError:
            continue
        resolved_str = str(resolved)
        resolved_nc = os.path.normcase(resolved_str)
        for root, root_nc in root_ncs:
            if not resolved_nc.startswith(root_nc + sep):
                continue
            rel = resolved_str[len(root_nc) + 1:]
            out.setdefault(root, set()).add(Path(rel).as_posix())
            break
    return out


def find_root(start: Path | None = None) -> Path | None:
    """Walk up from start (default cwd) to the directory containing docs/roadmap/tracks.json = project root.

    Stops at the filesystem root; returns the first hit (with nested projects, the nearest wins).
    """
    cur = (start or Path.cwd()).resolve()
    for cand in [cur, *cur.parents]:
        if (cand / "docs" / "roadmap" / "tracks.json").is_file():
            return cand
    return None


def root_arg(parser) -> object:
    """Add the shared --root argument to a CLI entry point (for argparse.ArgumentParser)."""
    return parser.add_argument(
        "--root", default="",
        help="Project root directory (default: discover docs/roadmap/tracks.json from cwd upwards)")


def resolve_root_arg(value: str) -> Path:
    """Resolve the --root value: explicit path first, else discover from cwd, else fall back to the tool repo itself."""
    if value.strip():
        return Path(value.strip()).resolve()
    found = find_root()
    if found:
        return found
    return KIT_DIR


@dataclass
class Ctx:
    """Roadmap context for one project: all paths derive from it, no global state.

    serve.py is a multi-threaded HTTP server, so a module-level "current root" is forbidden —
    each request builds its own Ctx.
    """

    root: Path

    def __post_init__(self) -> None:
        self.root = Path(self.root).resolve()

    @classmethod
    def discover(cls, start: Path | None = None) -> "Ctx":
        """Discover from cwd; fall back to the tool repo itself when tracks.json is not found (the kit is a registered project too)."""
        return cls(find_root(start) or KIT_DIR)

    # ── Path derivation ─────────────────────────────────────────────
    @property
    def roadmap_dir(self) -> Path:
        return self.root / "docs" / "roadmap"

    @property
    def items_dir(self) -> Path:
        return self.roadmap_dir / "items"

    @property
    def tracks_path(self) -> Path:
        return self.roadmap_dir / "tracks.json"

    @property
    def milestones_path(self) -> Path:
        return self.roadmap_dir / "milestones.json"

    @property
    def rank_log_path(self) -> Path:
        return self.roadmap_dir / "rank-log.jsonl"

    @property
    def generated_dir(self) -> Path:
        return self.roadmap_dir / "generated"

    @property
    def adr_dir(self) -> Path:
        return self.root / "docs" / "adr"

    # ── Data loading (formerly module-level functions; paths come with Ctx) ────────
    def load_tracks(self) -> dict[str, dict]:
        data = json.loads(self.tracks_path.read_text(encoding="utf-8-sig"))
        tracks: dict[str, dict] = {}
        for raw in data.get("tracks", []):
            slug = str(raw.get("slug", "")).strip()
            if not slug:
                continue
            tracks[slug] = {
                "slug": slug,
                "name": str(raw.get("name", slug)),
                "order": int(raw.get("order", 999)),
                "desc": str(raw.get("desc", "")),
            }
        return tracks

    MILESTONE_STATUSES = ("proposed", "active", "done", "dropped")

    def load_milestones(self) -> tuple[list[dict], list[str]]:
        """Milestones are a hand-written source of truth: record only "what counts as done", never item lists."""
        if not self.milestones_path.exists():
            return [], []
        try:
            data = json.loads(self.milestones_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            return [], [f"E failed to read milestones file: {exc}"]
        out: list[dict] = []
        errors: list[str] = []
        seen: set[str] = set()
        for raw in data.get("milestones") or []:
            mid = str(raw.get("id", "")).strip()
            if not mid:
                errors.append("E milestones.json has an entry missing id")
                continue
            if mid in seen:
                errors.append(f"E milestones.json duplicate id: {mid}")
                continue
            seen.add(mid)
            status = str(raw.get("status", "")).strip()
            if status not in self.MILESTONE_STATUSES:
                errors.append(f"E milestones.json {mid}: invalid status ({status!r})")
            out.append({
                "id": mid,
                "title": str(raw.get("title", "")).strip(),
                "target": str(raw.get("target", "")).strip(),
                "status": status,
                "criteria": [str(c) for c in raw.get("criteria") or []],
                "default_tracks": [str(t) for t in raw.get("default_tracks") or []],
            })
        return out, errors

    def load_items(self) -> tuple[list["Item"], list[str]]:
        """Return errors on parse failure instead of silently dropping items — a dropped item makes the roadmap lie."""
        items: list[Item] = []
        errors: list[str] = []
        if not self.items_dir.is_dir():
            return items, [f"E items directory does not exist: {self.items_dir} (create tracks.json / items/ first)"]
        for path in sorted(self.items_dir.glob("*.md")):
            if path.name.startswith("_"):
                continue
            try:
                raw = path.read_text(encoding="utf-8-sig")
            except UnicodeDecodeError:
                errors.append(f"E encoding {path.name}: not UTF-8 (mojibake suspected; fix the encoding before committing)")
                continue
            fm, body = parse_frontmatter(raw)
            try:
                items.append(Item.from_frontmatter(fm, body, path))
            except ValueError as exc:
                errors.append(f"E parse {path.name}: {exc}")
        return items, errors

    def load_rank_log(self) -> tuple[list[dict], list[str]]:
        if not self.rank_log_path.exists():
            return [], []
        entries: list[dict] = []
        errors: list[str] = []
        for no, line in enumerate(self.rank_log_path.read_text(encoding="utf-8-sig").splitlines(), 1):
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError as exc:
                errors.append(f"E rank-log line {no} is not valid JSON: {exc}")
                continue
            missing = [k for k in ("date", "item", "from", "to", "reason") if not str(entry.get(k, "")).strip()]
            if missing:
                errors.append(f"E rank-log line {no} missing fields: {', '.join(missing)}")
                continue
            entries.append(entry)
        return entries, errors


# ── Module-level default context: for one-shot CLIs (gen/check/next_id/...);
# serve / hooks must build their own Ctx and never touch this (thread safety + multi-project).
_CTX = Ctx.discover()


def ctx() -> Ctx:
    return _CTX


def set_root(root: Path | str) -> Ctx:
    global _CTX
    _CTX = Ctx(root)
    return _CTX


# ── Pure functions (no path dependencies, kept at module level) ──────────────────────────


def _unquote(raw: str) -> str:
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in ("'", '"'):
        return raw[1:-1]
    return raw


def _split_inline_list(raw: str) -> list[str]:
    """Split `[a, "b, c"]`: commas inside quotes do not split (titles often contain full-width commas; supported for safety)."""
    out: list[str] = []
    buf: list[str] = []
    quote = ""
    for ch in raw:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = ""
        elif ch in ("'", '"'):
            quote = ch
            buf.append(ch)
        elif ch == ",":
            out.append(_unquote("".join(buf)))
            buf = []
        else:
            buf.append(ch)
    tail = _unquote("".join(buf))
    if tail:
        out.append(tail)
    return [x for x in out if x]


def _parse_scalar(raw: str):
    if raw.startswith("[") and raw.endswith("]"):
        return _split_inline_list(raw[1:-1])
    if raw in ("", "~", "null", "None"):
        return ""
    return _unquote(raw)


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """Parse restricted YAML frontmatter: scalars, inline lists, block lists (`  - x`)."""
    m = RE_FRONTMATTER.match(text)
    if not m:
        return {}, text
    data: dict = {}
    current = ""
    for line in m.group(1).splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        km = RE_KEY.match(line)
        if km:
            current = km.group(1)
            raw_value = km.group(2).strip()
            if not raw_value:
                data[current] = [] if current in LIST_FIELDS else ""
            else:
                data[current] = _parse_scalar(raw_value)
            continue
        bm = RE_BULLET.match(line)
        if bm and current and isinstance(data.get(current), list):
            data[current].append(_unquote(bm.group(1)))
    return data, text[m.end():]


@dataclass
class Item:
    id: str
    title: str
    track: str
    priority: int
    status: str
    evidence: str
    deps: list[str] = field(default_factory=list)
    write_scope: list[str] = field(default_factory=list)
    refs: list[str] = field(default_factory=list)
    sessions: list[str] = field(default_factory=list)
    verify_ref: list[str] = field(default_factory=list)
    claimed_by: str = ""
    defer_trigger: str = ""
    defer_review: str = ""
    milestone: str = ""
    updated: str = ""
    path: Path | None = None
    body: str = ""

    @classmethod
    def from_frontmatter(cls, fm: dict, body: str, path: Path) -> "Item":
        priority_raw = str(fm.get("priority", "")).strip()
        if not priority_raw.isdigit():
            raise ValueError(f"priority must be an integer (got {priority_raw!r})")
        return cls(
            id=str(fm.get("id") or path.stem).strip(),
            title=str(fm.get("title", "")).strip(),
            track=str(fm.get("track", "")).strip(),
            priority=int(priority_raw),
            status=str(fm.get("status", "")).strip(),
            evidence=str(fm.get("evidence", "")).strip(),
            deps=list(fm.get("deps") or []),
            write_scope=list(fm.get("write_scope") or []),
            refs=list(fm.get("refs") or []),
            sessions=list(fm.get("sessions") or []),
            verify_ref=list(fm.get("verify_ref") or []),
            claimed_by=str(fm.get("claimed_by", "")).strip(),
            defer_trigger=str(fm.get("defer_trigger", "")).strip(),
            defer_review=str(fm.get("defer_review", "")).strip(),
            milestone=str(fm.get("milestone", "")).strip(),
            updated=str(fm.get("updated", "")).strip(),
            path=path,
            body=body,
        )

    @property
    def is_done(self) -> bool:
        return self.status == "done"

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "track": self.track,
            "priority": self.priority,
            "status": self.status,
            "evidence": self.evidence,
            "deps": self.deps,
            "write_scope": self.write_scope,
            "refs": self.refs,
            "sessions": self.sessions,
            "verify_ref": self.verify_ref,
            "claimed_by": self.claimed_by,
            "defer_trigger": self.defer_trigger,
            "defer_review": self.defer_review,
            "milestone": self.milestone,
            "updated": self.updated,
        }


def write_field(path: Path, pattern: re.Pattern, line: str) -> bool:
    """Write a single frontmatter line (insert right after the opening `---` when the field is missing).
    Returns whether the file actually changed.

    Reads and writes are explicitly UTF-8: batch scripts rewriting files with the system default
    encoding have caused mojibake before.
    """
    text = path.read_text(encoding="utf-8-sig")
    if pattern.search(text):
        new = pattern.sub(line, text, count=1)
    elif text.startswith("---"):
        new = text.replace("---\n", f"---\n{line}\n", 1)
    else:
        return False
    if new == text:
        return False
    path.write_text(new, encoding="utf-8", newline="\n")
    return True


def set_item_status(item: Item, status: str) -> bool:
    """Write status, syncing updated when it actually changes. Validity is the caller's job; this only writes the field."""
    if not item.path or status not in STATUSES:
        return False
    if not write_field(item.path, RE_STATUS_LINE, f"status: {status}"):
        return False
    write_field(item.path, RE_UPDATED_LINE, f"updated: {date.today().isoformat()}")
    return True


def milestone_for(item: Item, milestones: list[dict]) -> tuple[str, bool]:
    """Return (milestone id, whether it came from a lane default).

    An explicit `milestone:` wins; otherwise fall back to `default_tracks` in milestones.json —
    this is an **approximate default attribution**: generated views flag it with `*`.
    To change it, write `milestone:` explicitly in the item; no need to touch this code.
    """
    if item.milestone:
        return item.milestone, False
    for milestone in milestones:
        if item.track in milestone["default_tracks"]:
            return milestone["id"], True
    return "", False


def scope_root(pattern: str) -> str:
    """Take the literal prefix before the first wildcard (at path-segment granularity); with no wildcard, the whole path."""
    pattern = pattern.strip().replace("\\", "/").rstrip("/")
    if not pattern:
        return ""
    cut = len(pattern)
    for i, ch in enumerate(pattern):
        if ch in "*?[":
            cut = i
            break
    prefix = pattern[:cut]
    if cut < len(pattern) and prefix and not prefix.endswith("/"):
        prefix = prefix.rsplit("/", 1)[0] + "/" if "/" in prefix else ""
    return prefix.rstrip("/")


def _within(child: str, parent: str) -> bool:
    return child == parent or child.startswith(parent + "/")


def scopes_may_overlap(a: str, b: str) -> bool:
    """Conservative check: literal prefixes that are ancestors of each other count as potentially overlapping (better to serialize than let two lanes touch the same file)."""
    ra, rb = scope_root(a), scope_root(b)
    if not ra or not rb:
        return True
    return _within(ra, rb) or _within(rb, ra)


def items_conflict(a: Item, b: Item) -> bool:
    if not a.write_scope or not b.write_scope:
        return True
    return any(scopes_may_overlap(x, y) for x in a.write_scope for y in b.write_scope)


def unmet_deps(item: Item, by_id: dict[str, Item]) -> list[str]:
    return [d for d in item.deps if not (by_id.get(d) and by_id[d].is_done)]


def category(item: Item, by_id: dict[str, Item]) -> str:
    if item.status == "done":
        return "done"
    if item.status == "in-progress":
        return "busy"
    if item.status == "verifying":
        return "verify"
    if item.status == "blocked":
        return "blocked"
    return "blocked" if unmet_deps(item, by_id) else "ready"


def plan_batches(items: list[Item], tracks: dict[str, dict]) -> list[list[Item]]:
    """In-flight items claim their write scopes first, then ready items are greedily packed into batches (scopes conservatively disjoint)."""
    by_id = {i.id: i for i in items}
    track_order = {slug: t["order"] for slug, t in tracks.items()}
    busy = [i for i in items if i.status == "in-progress"]
    ready = [i for i in items if i.status == "ready" and not unmet_deps(i, by_id)]
    ready.sort(key=lambda i: (track_order.get(i.track, 999), i.priority, i.id))

    batches: list[list[Item]] = [busy] if busy else []
    for item in ready:
        for batch in batches:
            if all(not items_conflict(item, other) for other in batch):
                batch.append(item)
                break
        else:
            batches.append([item])
    return batches
