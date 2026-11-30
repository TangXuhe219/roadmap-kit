#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Skill/config installer for roadmap-kit — teaches coding agents the workflow.

Usage:
    python roadmap/install.py <agent> [--global] [--uninstall] [--list]

Every install location below is cited. The rule (borrowed from hard-won
experience in other agent-integration projects): an agent whose install path
cannot be cited does not get a table row — a path that quietly writes a file
the agent never reads is worse than no support, because it reports success.

Skill source of truth: skills/roadmap-kit/SKILL.md (relative to the kit root).
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
SKILL_SRC = KIT / "skills" / "roadmap-kit" / "SKILL.md"
SECTION_HEADER = "## roadmap-kit"


@dataclass(frozen=True)
class AgentConfig:
    """Install location and strategy for one agent.

    project_path is relative to the project root; global_path relative to ~.
    method is "overwrite" (dedicated file) or "section" (one section inside a
    shared file — appended once, replaced on reinstall, so idempotent).
    doc_url cites where the vendor documents project_path; uncitable = no row.
    """

    project_path: str
    global_path: str | None
    method: str
    doc_url: str


AGENTS: dict[str, AgentConfig] = {
    "claude": AgentConfig(
        project_path=".claude/skills/roadmap-kit/SKILL.md",
        global_path=".claude/skills/roadmap-kit/SKILL.md",
        method="overwrite",
        doc_url="https://code.claude.com/docs/en/skills",
    ),
    "zcode": AgentConfig(
        project_path=".zcode/skills/roadmap-kit/SKILL.md",
        global_path=".zcode/skills/roadmap-kit/SKILL.md",
        method="overwrite",
        doc_url="ZCode configuration guide (bundled zcode-guide skill): workspace skills at "
                "<repo>/.zcode/skills/, user skills at ~/.zcode/skills/",
    ),
    "opencode": AgentConfig(
        project_path=".opencode/skills/roadmap-kit/SKILL.md",
        global_path=".config/opencode/skills/roadmap-kit/SKILL.md",
        method="overwrite",
        doc_url="https://opencode.ai/docs/skills/",
    ),
    "codex": AgentConfig(
        project_path="AGENTS.md",
        global_path=".codex/AGENTS.md",
        method="section",
        doc_url="https://learn.chatgpt.com/codex/agent-configuration/agents-md",
    ),
    "gemini": AgentConfig(
        project_path="GEMINI.md",
        global_path=".gemini/GEMINI.md",
        method="section",
        doc_url="https://geminicli.com/docs/cli/gemini-md/",
    ),
    "cursor": AgentConfig(
        # rules must be .mdc — a .md file in .cursor/rules is silently ignored
        project_path=".cursor/rules/roadmap-kit.mdc",
        global_path=None,
        method="overwrite",
        doc_url="https://cursor.com/docs/rules",
    ),
    "windsurf": AgentConfig(
        project_path=".windsurf/rules/roadmap-kit.md",
        global_path=".codeium/windsurf/memories/global_rules.md",
        method="section",
        doc_url="https://docs.windsurf.com/windsurf/cascade/memories",
    ),
}


def skill_content() -> str:
    if not SKILL_SRC.is_file():
        print(f"[error] skill file missing: {SKILL_SRC}", file=sys.stderr)
        raise SystemExit(1)
    return SKILL_SRC.read_text(encoding="utf-8")


def write_overwrite(target: Path, content: str) -> str:
    target.parent.mkdir(parents=True, exist_ok=True)
    existed = target.exists()
    target.write_text(content, encoding="utf-8", newline="\n")
    return f"{'updated' if existed else 'created'} {target}"


def read_section(target: Path) -> int:
    """Count existing roadmap-kit sections (for idempotence checks)."""
    if not target.is_file():
        return 0
    text = target.read_text(encoding="utf-8")
    return text.count(SECTION_HEADER)


def write_section(target: Path, content: str) -> str:
    """Append or replace the roadmap-kit section inside a shared instruction file."""
    block = f"{SECTION_HEADER}\n\n{content.strip()}\n"
    if target.is_file():
        text = target.read_text(encoding="utf-8")
        if SECTION_HEADER in text:
            start = text.index(SECTION_HEADER)
            # section ends at the next same-or-higher level heading, or EOF
            tail = text[start + len(SECTION_HEADER):]
            nxt = tail.find("\n## ")
            end = (start + len(SECTION_HEADER) + nxt) if nxt != -1 else len(text)
            new_text = text[:start] + block.rstrip() + "\n" + text[end:].lstrip("\n")
            action = "updated section in"
        else:
            new_text = text.rstrip() + "\n\n" + block
            action = "appended section to"
        target.write_text(new_text, encoding="utf-8", newline="\n")
        return f"{action} {target}"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(block, encoding="utf-8", newline="\n")
    return f"created {target}"


def uninstall(target: Path, method: str) -> str:
    if not target.exists():
        return f"nothing to remove at {target}"
    if method == "section":
        text = target.read_text(encoding="utf-8")
        if SECTION_HEADER not in text:
            return f"no {SECTION_HEADER} section in {target}"
        start = text.index(SECTION_HEADER)
        tail = text[start + len(SECTION_HEADER):]
        nxt = tail.find("\n## ")
        end = (start + len(SECTION_HEADER) + nxt) if nxt != -1 else len(text)
        new_text = (text[:start] + text[end:].lstrip("\n")).rstrip() + "\n"
        target.write_text(new_text, encoding="utf-8", newline="\n")
        return f"removed section from {target}"
    target.unlink()
    return f"removed {target}"


def main() -> int:
    ap = argparse.ArgumentParser(description="install the roadmap-kit skill for a coding agent")
    ap.add_argument("agent", nargs="?", default="", help=f"one of: {', '.join(sorted(AGENTS))}")
    ap.add_argument("--global", dest="global_scope", action="store_true",
                    help="install to the user scope (~) instead of the project (cwd)")
    ap.add_argument("--uninstall", action="store_true")
    ap.add_argument("--list", action="store_true", help="list supported agents and cited paths")
    args = ap.parse_args()

    if args.list or not args.agent.strip():
        print("Supported agents (install path -> citation):")
        for name, cfg in sorted(AGENTS.items()):
            print(f"  {name:10s} {cfg.project_path}  [{cfg.doc_url}]")
        if not args.agent.strip():
            print("\nusage: python roadmap/install.py <agent> [--global] [--uninstall]")
            return 0 if args.list else 1

    key = args.agent.strip().lower()
    cfg = AGENTS.get(key)
    if not cfg:
        print(f"[error] unknown agent {key!r}; supported: {', '.join(sorted(AGENTS))}", file=sys.stderr)
        return 1
    scope_path = cfg.global_path if (args.global_scope and cfg.global_path) else cfg.project_path
    target = (Path.home() if (args.global_scope and cfg.global_path) else Path.cwd()) / scope_path
    if args.global_scope and not cfg.global_path:
        print(f"[warn] {key} has no user scope; installing to the project path instead", file=sys.stderr)

    if args.uninstall:
        print(uninstall(target, cfg.method))
        return 0
    if cfg.method == "section":
        print(write_section(target, skill_content()))
        if read_section(target) > 1:
            print(f"[warn] {target} now has multiple {SECTION_HEADER} sections", file=sys.stderr)
        print(f"next: commit {target} so teammates get the same instructions")
    else:
        print(write_overwrite(target, skill_content()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
