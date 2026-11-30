#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Landing records: automatically connect "what this session changed" to roadmap items.

Pipeline:
    git (files/commits are the only source of truth)
        -> reverse-map each item's write_scope to "which items these files belong to"
        -> write docs/roadmap/landings.jsonl (append-only)
        -> advance status one-way from observable facts: touched the write scope => in-progress;
           touched tests => verifying
        -> flip to done only when evidence is a mechanically checkable type (unit / predicate)
           AND this run produced a test result AND --completed was passed explicitly

Three tiers of automation:
  - in-progress: as soon as this run touched files inside the item's write scope
    ("being worked on" is a fact; nobody has to declare it);
  - verifying: the touched files include tests (changing tests is not tests passing,
    so the item only reaches "awaiting verification");
  - done: still requires --completed + mechanically checkable evidence + a test result;
    **never flipped green by a commit**.

What this deliberately does not do (and why):
  - **Never flip green on commits**: a commit is not completion. Items whose evidence is
    manual-run counts / live metrics are never flipped green by this tool; they can only be
    completed from PASS records in docs/verify/results.jsonl (shipping code without
    verification is exactly the failure this guards against).
  - **Never regress status**: an item already in verifying/done is not demoted back to
    in-progress because the implementation changed again (automatic regression would hide
    finished work; to roll back, edit by hand).
  - **No guessed attribution**: a file claimed by several items at once => recorded as
    ambiguous, never force-assigned; a file no item claims => recorded as unmatched, to
    surface work the roadmap forgot to register. Test files are attributed first via "the
    implementation they test" (src/test vs src/main live in different directories), otherwise
    coarse write scopes would swallow them.
  - **Not tied to a session**: the session id comes from the caller (`--session`) or is
    injected by the Stop hook; when the board opens, `reconcile_sessions()` catches up
    sessions that were switched away without Stop firing (idempotent; once the watermark
    advances, nothing is recorded twice).

Usage:
    # See which items this work touches (writes nothing)
    python roadmap/landing.py --dry-run --since HEAD~3

    # Record a landing (session id optional; without it you can only search by time)
    python roadmap/landing.py --session sess_xxx --since HEAD~1 \
        --tests "7/7 selftest" --apply --completed RM-APP-004

    # Catch up sessions that were switched away (also runs automatically when the board opens)
    python roadmap/landing.py --reconcile

    # Assertions for auto-advance + record validation
    python roadmap/landing.py --self-test
    python roadmap/landing.py --check
"""
from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402
from common import Ctx, Item, STATUS_RANK, set_item_status  # noqa: E402


def _ctx_or(ctx: Ctx | None) -> Ctx:
    return ctx or common.ctx()
# Mechanically checkable evidence types: auto-done is allowed only when the item's evidence
# contains one of these markers.
AUTO_DONE_HINTS = ("unit", "predicate", "unit test")
# "Tests were changed" => at most awaiting verification, never done directly
# (passing tests require separate evidence).
TEST_FILE_HINTS = (
    "/src/test/", "/src/androidtest/", "/tests/", "/test/", "test_", "_test.py", "_test.rs",
    ".test.ts", ".test.tsx", ".test.js", ".spec.ts", ".spec.tsx", "test.kt", "tests.kt", "tests.rs",
)
# These paths are excluded from attribution (generated artifacts / build outputs / tool caches)
IGNORE_PREFIXES = (
    "docs/roadmap/generated/", "docs/verify/generated/",
    ".mimosa/", "target/",
)


def sh(*args: str, ctx: Ctx | None = None) -> str:
    # core.quotepath=false: otherwise git escapes non-ASCII paths as "\345..." octal and globs match nothing
    return subprocess.run(
        ["git", "-C", str(_ctx_or(ctx).root), "-c", "core.quotepath=false", *args],
        text=True, encoding="utf-8", errors="replace", capture_output=True, check=False,
    ).stdout.strip()


JUNK_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".apk", ".exe", ".zip", ".7z")


def _impl_candidates(path: str) -> list[str]:
    """Test file -> candidate paths of the implementation it tests (used only for attribution and
    the "awaiting verification" signal, never as "passing" evidence).

    Tests usually live in a different directory from the implementation: e.g. `src/test/java`
    vs `src/main/kotlin`, or `tests/foo.rs` vs `src/foo.rs`. Without this mapping, test files
    would land in unmatched and the "tests touched => verifying" tier would never trigger.
    """
    p = path.replace("\\", "/")
    low = p.lower()
    out: list[str] = []
    for marker in ("/src/test/", "/src/androidtest/"):
        if marker in low:
            cut = low.index(marker)
            base, tail = p[:cut], p[cut + len(marker):]
            if tail.lower().startswith("java/"):
                tail = tail[len("java/"):]
            out += [f"{base}/src/main/kotlin/{tail}", f"{base}/src/main/java/{tail}"]
            break
    if "/tests/" in low:
        out.append(p.replace("/tests/", "/src/", 1))
    if p.endswith("/tests.rs"):
        out.append(p[: -len("tests.rs")])
    return out


def _scope_cands(path: str, items: list[Item]) -> list[tuple[int, str]]:
    """Which items' write scopes claim this path (returns (most specific length, item id))."""
    cands: list[tuple[int, str]] = []
    for item in items:
        hits = [len(scope) for scope in item.write_scope if fnmatch.fnmatch(path, scope)]
        if hits:
            cands.append((max(hits), item.id))
    return cands



def changed_files(since: str, ctx: Ctx | None = None) -> tuple[list[str], list[str]]:
    """Return (changed files, commit short hashes). With since empty, only the working tree is read.

    `status --porcelain` is deliberately not parsed by hand (rename/staged states break path
    parsing — in practice it produced fake paths like "ndroid/..." missing their first letter);
    three git commands that each emit plain paths are used instead.
    """
    files: set[str] = set()
    if since:
        files |= {ln for ln in sh("diff", "--name-only", since, ctx=ctx).splitlines() if ln.strip()}
    files |= {ln for ln in sh("diff", "--name-only", "--cached", ctx=ctx).splitlines() if ln.strip()}
    files |= {ln for ln in sh("ls-files", "--others", "--exclude-standard", ctx=ctx).splitlines() if ln.strip()}
    files = {f for f in files if not f.lower().endswith(JUNK_SUFFIXES)}
    commits = [ln.strip() for ln in sh("log", "--format=%h", "-5").splitlines() if ln.strip()][:5]
    keep = [f for f in sorted(files) if f and not any(f.startswith(p) for p in IGNORE_PREFIXES)]
    return keep, commits


def match_items(files: list[str], items: list[Item]) -> tuple[dict[str, list[str]], list[str], list[str]]:
    """Files -> items (via write_scope globs). Returns (item->files, ambiguous files, unmatched files).

    Attribution rule: **the most specific claim wins**. When several items all declare `app/**`,
    whichever additionally claims a deeper directory (e.g. `.../overlay/**`) takes the file;
    only equally specific claims count as ambiguous.
    Otherwise a coarse write scope would mark every file ambiguous, making the feature useless.
    """
    per_item: dict[str, list[str]] = {}
    ambiguous: list[str] = []
    unmatched: list[str] = []
    for path in files:
        cands: list[tuple[int, str]] = []
        if looks_like_test(path):
            # Attribute test files via "the implementation they test" first: otherwise a coarse
            # write scope like `app/**` matches them into an unrelated item or ambiguous
            # (src/test and src/main live in different directories).
            for alt in _impl_candidates(path):
                cands = _scope_cands(alt, items)
                if cands:
                    break
        if not cands:
            cands = _scope_cands(path, items)
        if not cands:
            unmatched.append(path)
            continue
        best = max(length for length, _ in cands)
        winners = {item_id for length, item_id in cands if length == best}
        if len(winners) > 1:
            # When equally specific, narrow by "is anyone actually working on it":
            # in-flight > claimed > only then ambiguous. Otherwise a coarse scope (e.g. tools/**
            # shared by several items) would mark every file ambiguous, making the record worthless.
            by_id = {i.id: i for i in items}
            active = {x for x in winners
                      if by_id.get(x) and by_id[x].status in ("in-progress", "verifying")}
            if len(active) == 1:
                winners = active
            else:
                claimed = {x for x in winners if by_id.get(x) and by_id[x].claimed_by}
                if len(claimed) == 1:
                    winners = claimed
        if len(winners) == 1:
            per_item.setdefault(winners.pop(), []).append(path)
        else:
            ambiguous.append(path)
    return per_item, sorted(ambiguous), sorted(unmatched)


def auto_done_candidates(items: list[Item], completed: list[str], tests: str) -> tuple[list[str], list[str]]:
    """Conditions for auto-flipping to done (all three must hold):

    1. The caller **explicitly declared** this item complete (`--completed`) — "files were
       touched" does not mean "finished";
    2. The item's evidence is a mechanically checkable type (unit / predicate);
    3. A test result was provided this run (`--tests`).

    Returns (flippable, reasons for rejection).
    """
    by_id = {i.id: i for i in items}
    ok: list[str] = []
    rejected: list[str] = []
    for item_id in completed:
        item = by_id.get(item_id)
        if not item:
            rejected.append(f"{item_id}: item does not exist")
            continue
        if item.status == "done":
            continue
        if not tests.strip():
            rejected.append(f"{item_id}: no test result, not flipping to done")
            continue
        if not any(hint in item.evidence.lower() for hint in AUTO_DONE_HINTS):
            rejected.append(f"{item_id}: evidence={item.evidence!r} is not unit/predicate type; must wait for a verification record")
            continue
        ok.append(item_id)
    return sorted(ok), rejected


def append(record: dict, ctx: Ctx | None = None) -> None:
    ctx = _ctx_or(ctx)
    ctx.roadmap_dir.mkdir(parents=True, exist_ok=True)
    landings = ctx.roadmap_dir / "landings.jsonl"
    with landings.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        handle.flush()


def load_landings(ctx: Ctx | None = None) -> dict[str, dict]:
    """Latest landing record per item (for views)."""
    ctx = _ctx_or(ctx)
    latest: dict[str, dict] = {}
    landings = ctx.roadmap_dir / "landings.jsonl"
    if not landings.exists():
        return latest
    for line in landings.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        for item_id in rec.get("items") or []:
            latest[item_id] = {
                "date": rec.get("date", ""),
                "files": len((rec.get("items_files") or {}).get(item_id) or []),
                "tests": rec.get("tests", ""),
                "session": rec.get("session", ""),
            }
    return latest


def record_files(files: list[str], session: str = "", tests: str = "",
                 completed: list[str] | None = None, apply: bool = False,
                 source: str = "hook", quiet: bool = False,
                 items: list[Item] | None = None, ctx: Ctx | None = None) -> dict:
    """Given a file list, record one landing. Shared by hooks and the CLI (attribution/decision logic is not duplicated)."""
    ctx = _ctx_or(ctx)
    if items is None:
        items, errors = ctx.load_items()
        if errors:
            return {"error": "; ".join(errors)}
    per_item, ambiguous, unmatched = match_items(files, items)
    candidates, rejected = auto_done_candidates(items, completed or [], tests)
    record = {
        "date": dt.date.today().isoformat(),
        "time": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "session": session,
        "source": source,
        "commits": [ln.strip() for ln in sh("log", "--format=%h", "-5", ctx=ctx).splitlines() if ln.strip()][:5],
        "tests": tests.strip(),
        "items": sorted(per_item),
        "items_files": per_item,
        "ambiguous": ambiguous,
        "unmatched": unmatched,
        "auto_done": candidates if apply else [],
        "rejected": rejected,
    }
    append(record, ctx=ctx)
    if not quiet:
        print(f"[landing] {len(files)} files -> {len(per_item)} items"
              f" (ambiguous {len(ambiguous)} / unmatched {len(unmatched)})")
    return record


def files_since(session: str, ctx: Ctx | None = None) -> tuple[list[str], float]:
    """Files touched since this session's last landing (time watermark written by hooks). Returns (files, new watermark)."""
    ctx = _ctx_or(ctx)
    touch_path = ctx.roadmap_dir / ".touches.jsonl"
    state_dir = ctx.roadmap_dir / ".touches_state"
    if not touch_path.exists():
        return [], 0.0
    state_dir.mkdir(parents=True, exist_ok=True)
    key = (session or "_global").replace("/", "_")
    state_path = state_dir / f"{key}.json"
    mark = 0.0
    if state_path.exists():
        try:
            mark = float(json.loads(state_path.read_text(encoding="utf-8")).get("mark") or 0)
        except (json.JSONDecodeError, ValueError, OSError):
            mark = 0.0
    files: set[str] = set()
    newest = mark
    for line in touch_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if session and rec.get("session") != session:
            continue
        ts = float(rec.get("ts") or 0)
        if ts <= mark:
            continue
        if rec.get("file"):
            files.add(str(rec["file"]))
        newest = max(newest, ts)
    return sorted(files), newest


def save_mark(session: str, mark: float, ctx: Ctx | None = None) -> None:
    if mark <= 0:
        return
    ctx = _ctx_or(ctx)
    state_dir = ctx.roadmap_dir / ".touches_state"
    state_dir.mkdir(parents=True, exist_ok=True)
    key = (session or "_global").replace("/", "_")
    (state_dir / f"{key}.json").write_text(
        json.dumps({"mark": mark}, ensure_ascii=False), encoding="utf-8")


def looks_like_test(path: str) -> bool:
    """Whether the path looks like a test file (used only for the "awaiting verification" decision, never for "passing")."""
    text = "/" + path.replace("\\", "/").lstrip("/").lower()
    return any(hint in text for hint in TEST_FILE_HINTS)


def _read_status(item: Item) -> str:
    """Read the current status from the file — reconcile advances the same item across sessions,
    and in-memory item.status may be a stale value read earlier (comparing against it would
    demote verifying)."""
    if not item.path:
        return item.status
    try:
        text = item.path.read_text(encoding="utf-8-sig")
    except OSError:
        return item.status
    hit = re.search(r"^status:\s*(.*)$", text, re.M)
    return hit.group(1).strip() if hit else item.status


def advance_status(per_item: dict[str, list[str]], items: list[Item],
                   dry_run: bool = False) -> list[str]:
    """Advance status one-way from observable facts.

    - Touched the item's write scope => ready -> in-progress;
    - Test files among the touched => advance further to verifying (means only "tests were
      edited, awaiting human review");
    - done / blocked untouched; later statuses never regress; no file write when the status is
      unchanged (avoids diff noise).
    """
    by_id = {i.id: i for i in items}
    changed: list[str] = []
    for item_id, files in sorted(per_item.items()):
        item = by_id.get(item_id)
        if not item:
            continue
        cur = _read_status(item)
        if cur in ("done", "blocked"):
            continue
        target = "verifying" if any(looks_like_test(f) for f in files) else "in-progress"
        if STATUS_RANK.get(target, 0) <= STATUS_RANK.get(cur, 0):
            continue
        if dry_run or set_item_status(item, target):
            changed.append(f"{item_id}: {cur or '(empty)'}->{target}")
    return changed


def touch_sessions(ctx: Ctx | None = None) -> list[str]:
    """List session ids that appeared in the hook journal, in first-seen order (empty ids dropped)."""
    ctx = _ctx_or(ctx)
    seen: list[str] = []
    touch_path = ctx.roadmap_dir / ".touches.jsonl"
    if not touch_path.exists():
        return seen
    for line in touch_path.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        sid = str(rec.get("session") or "").strip()
        if sid and sid not in seen:
            seen.append(sid)
    return seen


def reconcile_sessions(ctx: Ctx | None = None) -> dict:
    """Catch up sessions that were switched away without their Stop hook firing.

    Called per project when the board opens; idempotent (save_mark advances the watermark,
    so the same batch of files is never recorded twice).
    The first run backfills all historically unrecorded sessions at once — that is expected.
    """
    ctx = _ctx_or(ctx)
    sessions = touch_sessions(ctx)
    items, errors = ctx.load_items()
    if errors:
        return {"sessions": len(sessions), "landed": 0, "advanced": [],
                "error": "; ".join(errors)}
    landed = 0
    advanced: list[str] = []
    for sid in sessions:
        files, mark = files_since(sid, ctx)
        if not files:
            continue
        record = record_files(files, session=sid, source="reconcile", quiet=True, items=items, ctx=ctx)
        if "error" in record:
            continue
        save_mark(sid, mark, ctx)
        landed += 1
        advanced += advance_status(record.get("items_files") or {}, items)
    return {"sessions": len(sessions), "landed": landed, "advanced": advanced}


def self_test() -> int:
    """Assert 6 advance_status behaviors plus multi-project routing/isolation inside a temp directory; touches no real items or ledgers."""
    import tempfile

    def status_of(path: Path) -> str:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("status:"):
                return line.split(":", 1)[1].strip()
        return ""

    results: list[tuple[str, bool]] = []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        def mk(item_id: str, status: str) -> Item:
            path = root / f"{item_id}.md"
            path.write_text(
                f"---\nid: {item_id}\ntitle: t\ntrack: X\npriority: 1\n"
                f"status: {status}\nevidence: unit\nupdated: 2026-01-01\n"
                "write_scope:\n  - src/**\n---\n",
                encoding="utf-8", newline="\n",
            )
            return Item(id=item_id, title="t", track="X", priority=1, status=status,
                        evidence="unit", write_scope=["src/**"], path=path)

        plain = mk("RM-T-001", "ready")
        with_test = mk("RM-T-002", "ready")
        done = mk("RM-T-003", "done")
        blocked = mk("RM-T-004", "blocked")
        verifying = mk("RM-T-005", "verifying")
        items = [plain, with_test, done, blocked, verifying]

        advance_status({"RM-T-001": ["src/a.rs"]}, items)
        results.append(("ready + plain file -> in-progress", status_of(plain.path) == "in-progress"))

        advance_status({"RM-T-002": ["core/x/src/tests.rs"]}, items)
        results.append(("ready + test file -> verifying", status_of(with_test.path) == "verifying"))

        advance_status({"RM-T-003": ["src/b.rs"]}, items)
        results.append(("done untouched", status_of(done.path) == "done"))

        advance_status({"RM-T-004": ["src/c.rs"]}, items)
        results.append(("blocked untouched", status_of(blocked.path) == "blocked"))

        advance_status({"RM-T-005": ["src/d.rs"]}, items)
        results.append(("verifying does not regress", status_of(verifying.path) == "verifying"))

        again = advance_status({"RM-T-001": ["src/a.rs"]}, items)
        results.append(("no rewrite when status unchanged", again == [] and status_of(plain.path) == "in-progress"))

        # Multi-project: files route by their owning root; each Ctx sees only its own project's items.
        proj_a, proj_b = root / "proj-a", root / "proj-b"
        for proj in (proj_a, proj_b):
            (proj / "docs" / "roadmap" / "items").mkdir(parents=True)
            (proj / "docs" / "roadmap" / "tracks.json").write_text(
                '{"tracks": [{"slug": "T", "name": "t", "order": 1}]}', encoding="utf-8")
        item_md = ("---\nid: RM-T-001\ntitle: t\ntrack: T\npriority: 1\nstatus: ready\n"
                   "evidence: unit\nupdated: 2026-01-01\nwrite_scope:\n  - src/**\n---\n")
        # Both projects have an RM-T-001 (same id, different projects): per-project id
        # namespaces are part of the contract
        for proj in (proj_a, proj_b):
            (proj / "docs" / "roadmap" / "items" / "RM-T-001.md").write_text(item_md, encoding="utf-8")
        routed = common.route_files(
            [str(proj_a / "src" / "a.rs"), str(proj_a / "x.ts"), str(proj_b / "src" / "b.rs"),
             str(root / "elsewhere" / "c.rs")],
            projects=[{"key": "a", "name": "A", "root": proj_a},
                      {"key": "b", "name": "B", "root": proj_b}],
        )
        results.append(("multi-project routing: files split by root, out-of-scope dropped",
                        routed.get(proj_a.resolve()) == {"src/a.rs", "x.ts"}
                        and routed.get(proj_b.resolve()) == {"src/b.rs"}
                        and len(routed) == 2))
        # Windows case variants (the hook upstream may yield a lowercase drive letter/directory):
        # silent dropping = missed entries, so it must still route to the correct project (normcase alignment).
        routed_case = common.route_files(
            [str(proj_a / "src" / "a.rs").lower()],
            projects=[{"key": "a", "name": "A", "root": proj_a},
                      {"key": "b", "name": "B", "root": proj_b}],
        )
        results.append(("routing is case-insensitive: all-lowercase variant still lands in project a",
                        routed_case.get(proj_a.resolve()) == {"src/a.rs"}))
        items_a, errs_a = common.Ctx(proj_a).load_items()
        items_b, errs_b = common.Ctx(proj_b).load_items()
        results.append(("multi-project isolation: each Ctx sees only its own items",
                        not errs_a and not errs_b
                        and len(items_a) == 1 and len(items_b) == 1
                        and items_a[0].path.parent
                        == proj_a.resolve() / "docs" / "roadmap" / "items"))

    bad = [name for name, ok in results if not ok]
    for name, ok in results:
        print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    print(f"[self-test] {len(results) - len(bad)}/{len(results)} passed")
    return 0 if not bad else 1


def check(ctx: Ctx | None = None) -> int:
    ctx = _ctx_or(ctx)
    landings = ctx.roadmap_dir / "landings.jsonl"
    if not landings.exists():
        print("[ok] no landing records yet")
        return 0
    bad = 0
    total = 0
    for no, line in enumerate(landings.read_text(encoding="utf-8").splitlines(), 1):
        total = no
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError as exc:
            print(f"E line {no} is not valid JSON: {exc}")
            bad += 1
            continue
        for field in ("date", "items"):
            if field not in rec:
                print(f"E line {no} missing {field}")
                bad += 1
    print(f"[{'ok' if not bad else 'fail'}] landing records: {total} lines, {bad} errors")
    return 0 if not bad else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="Landing records: sessions/files -> roadmap items")
    common.root_arg(ap)
    ap.add_argument("--since", default="", help="Look at changes since this git ref (e.g. HEAD~3); omit to inspect only the working tree")
    ap.add_argument("--files", default="",
                    help="Explicit file list (comma-separated). **Recommended**: the working tree is"
                         " shared and git cannot tell which session changed what; the caller (the"
                         " current session) knows which files it wrote, so passing them is most accurate")
    ap.add_argument("--session", default="", help="Session id (sess_...); without it, records can only be searched by time")
    ap.add_argument("--tests", default="", help="Test result for this run (e.g. '7/7 selftest'); empty = no auto-done")
    ap.add_argument("--completed", default="",
                    help="Ids of items actually finished this run (comma-separated). Touching files"
                         " is not finishing — completion must be declared explicitly")
    ap.add_argument("--apply", action="store_true", help="Flip declared-complete items with mechanically checkable evidence and a test result to done")
    ap.add_argument("--from-touches", action="store_true",
                    help="Use the hook-recorded files this session touched (requires --session)")
    ap.add_argument("--dry-run", action="store_true", help="Print only, write no record")
    ap.add_argument("--check", action="store_true", help="Validate landings.jsonl")
    ap.add_argument("--self-test", action="store_true", help="Run auto-advance assertions; touches no real data")
    ap.add_argument("--reconcile", action="store_true",
                    help="Catch up all sessions switched away without their Stop hook firing"
                         " (also runs automatically when the board opens)")
    args = ap.parse_args()
    ctx = common.set_root(common.resolve_root_arg(args.root))

    if args.self_test:
        return self_test()
    if args.check:
        return check(ctx)
    if args.reconcile:
        result = reconcile_sessions(ctx)
        print(f"[reconcile] {result['sessions']} sessions · caught up {result['landed']}"
              f" · advanced {len(result['advanced'])}")
        for line in result["advanced"]:
            print(f"  [advance] {line}")
        return 0 if "error" not in result else 1

    items, errors = ctx.load_items()
    if errors:
        for line in errors:
            print(line, file=sys.stderr)
        print("[abort] item parsing failed; fix the items first", file=sys.stderr)
        return 1

    mark = 0.0
    if args.from_touches:
        files, mark = files_since(args.session, ctx)
        commits = [ln.strip() for ln in sh("log", "--format=%h", "-5", ctx=ctx).splitlines() if ln.strip()][:5]
        source = f"hook(session={args.session or '?'})"
        if not files:
            print("[landing] no new file changes for this session, skipping")
            return 0
    elif args.files.strip():
        files = [x.strip().replace("\\", "/") for x in args.files.split(",") if x.strip()]
        commits = [ln.strip() for ln in sh("log", "--format=%h", "-5", ctx=ctx).splitlines() if ln.strip()][:5]
        source = "explicit"
    else:
        files, commits = changed_files(args.since, ctx)
        source = f"git (since={args.since or 'working tree'})"
    per_item, ambiguous, unmatched = match_items(files, items)
    completed = [x.strip() for x in args.completed.split(",") if x.strip()]
    candidates, rejected = auto_done_candidates(items, completed, args.tests)

    print(f"file source: {source} · {len(files)} files · {len(per_item)} items matched")
    for item_id, paths in sorted(per_item.items()):
        print(f"  {item_id}: {len(paths)} files")
        for path in paths[:3]:
            print(f"    - {path}")
        if len(paths) > 3:
            print(f"    ... {len(paths) - 3} more")
    if ambiguous:
        print(f"  [ambiguous] {len(ambiguous)} files claimed by multiple items, counted for none:")
        for path in ambiguous[:5]:
            print(f"    - {path}")
    if unmatched:
        print(f"  [unmatched] {len(unmatched)} files claimed by no item (possibly work the roadmap forgot to register):")
        for path in unmatched[:5]:
            print(f"    - {path}")
    if candidates:
        print(f"  [auto-done] flippable (declared complete + mechanically checkable evidence + has a test result): {', '.join(candidates)}")
    for line in rejected:
        print(f"  [skip] {line}")
    if not completed and per_item:
        print("  [hint] no --completed given: no auto-done (touching files is not finishing); in-flight/verifying still advance automatically")

    if args.dry_run:
        for line in advance_status(per_item, items, dry_run=True):
            print(f"  [advance] {line}")

    record = {
        "date": dt.date.today().isoformat(),
        "time": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "session": args.session.strip(),
        "since": args.since,
        "source": source,
        "commits": commits,
        "tests": args.tests.strip(),
        "items": sorted(per_item),
        "items_files": per_item,
        "ambiguous": ambiguous,
        "unmatched": unmatched,
        "auto_done": candidates if args.apply else [],
    }
    if args.dry_run:
        print("\n[dry-run] no record written")
        return 0
    append(record, ctx=ctx)
    if args.from_touches:
        save_mark(args.session, mark, ctx)
    for line in advance_status(per_item, items):
        print(f"[advance] {line}")
    landings = ctx.roadmap_dir / "landings.jsonl"
    print(f"\n[ok] wrote {landings.relative_to(ctx.root).as_posix()} ({ctx.root.name})")

    if args.apply and candidates:
        by_id = {i.id: i for i in items}
        for item_id in candidates:
            if set_item_status(by_id[item_id], "done"):
                print(f"[done] {item_id} -> done (mechanically checkable evidence + test result this run)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
