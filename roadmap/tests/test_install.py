#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Smoke test for roadmap/install.py — real writes, but only inside a temp dir.

Asserts: --list exits 0; overwrite installs (claude) land the skill file;
section installs (codex) append one idempotent section; reinstall replaces
instead of duplicating; --uninstall removes both forms.

Run:  python roadmap/tests/test_install.py   (exit 0 = pass)
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]
INSTALL = KIT / "roadmap" / "install.py"

PASS = 0


def ok(name: str, cond: bool, detail: str = "") -> None:
    global PASS
    if not cond:
        print(f"  FAIL  {name} {detail}")
        raise SystemExit(1)
    PASS += 1
    print(f"  PASS  {name}")


def run(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(INSTALL), *args],
                          cwd=str(cwd), capture_output=True, text=True, encoding="utf-8")


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="roadmap-install-"))

    proc = run(["--list"], cwd=tmp)
    ok("--list exits 0", proc.returncode == 0, proc.stderr)
    ok("--list cites agents", "claude" in proc.stdout and "zcode" in proc.stdout)

    # overwrite install (claude)
    proc = run(["claude"], cwd=tmp)
    ok("claude install exits 0", proc.returncode == 0, proc.stderr)
    skill = tmp / ".claude" / "skills" / "roadmap-kit" / "SKILL.md"
    ok("claude skill file exists", skill.is_file(), str(skill))
    ok("skill file has frontmatter", skill.read_text(encoding="utf-8").startswith("---"))

    # section install (codex) + idempotence
    agents_md = tmp / "AGENTS.md"
    (agents_md).write_text("# My project\n\nExisting instructions.\n", encoding="utf-8")
    proc = run(["codex"], cwd=tmp)
    ok("codex install exits 0", proc.returncode == 0, proc.stderr)
    ok("AGENTS.md keeps original content", "Existing instructions." in agents_md.read_text(encoding="utf-8"))
    ok("AGENTS.md gains one section", agents_md.read_text(encoding="utf-8").count("## roadmap-kit") == 1)
    proc = run(["codex"], cwd=tmp)
    ok("codex reinstall idempotent", agents_md.read_text(encoding="utf-8").count("## roadmap-kit") == 1)

    # uninstall both
    proc = run(["claude", "--uninstall"], cwd=tmp)
    ok("claude uninstall removes file", proc.returncode == 0 and not skill.exists())
    proc = run(["codex", "--uninstall"], cwd=tmp)
    ok("codex uninstall removes section",
       "## roadmap-kit" not in agents_md.read_text(encoding="utf-8"))

    # unknown agent refused
    proc = run(["nope"], cwd=tmp)
    ok("unknown agent exits 1", proc.returncode == 1)

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"[install-smoke] {PASS} assertions passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
