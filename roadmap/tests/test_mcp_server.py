#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end smoke test for roadmap/mcp_server.py over real stdio.

Drives the server as a subprocess with newline-delimited JSON-RPC on a temp
copy of example/ (no real data touched). Asserts the handshake (both protocol
eras), tools/list with and without read/write modes, every read tool
roundtrip, both write gates (blocked / done), create_item, landing, and
protocol errors.

Run:  python roadmap/tests/test_mcp_server.py   (exit 0 = pass)
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]
EXAMPLE = KIT / "example"
SERVER = KIT / "roadmap" / "mcp_server.py"


class Client:
    """Minimal newline-delimited JSON-RPC client over the server's stdio."""

    def __init__(self, root: Path, read_only: bool = False) -> None:
        args = [sys.executable, str(SERVER), "--root", str(root)]
        if read_only:
            args.append("--read-only")
        self.proc = subprocess.Popen(
            args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", bufsize=1,
        )
        self._n = 0

    def call(self, method: str, params: dict | None = None) -> dict:
        self._n += 1
        msg = {"jsonrpc": "2.0", "id": self._n, "method": method}
        if params is not None:
            msg["params"] = params
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError(f"server closed stdout while waiting for id={self._n}")
            line = line.strip()
            if not line:
                continue
            reply = json.loads(line)
            # skip stray notifications (none expected; be defensive anyway)
            if reply.get("id") == self._n:
                return reply

    def notify(self, method: str, params: dict | None = None) -> None:
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()

    def close(self) -> None:
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()


def content_json(reply: dict) -> dict:
    """tools/call replies wrap the payload as a JSON string in content[0].text."""
    assert not reply.get("error"), f"protocol error: {reply}"
    result = reply.get("result") or {}
    assert result.get("isError") is False, f"tool error: {result}"
    return json.loads(result["content"][0]["text"])


def content_error(reply: dict) -> str:
    result = reply.get("result") or {}
    assert result.get("isError") is True, f"expected a tool error, got: {result}"
    return json.loads(result["content"][0]["text"]).get("error", "")


PASS = 0


def ok(name: str, cond: bool, detail: str = "") -> None:
    global PASS
    if not cond:
        print(f"  FAIL  {name} {detail}")
        raise SystemExit(1)
    PASS += 1
    print(f"  PASS  {name}")


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="roadmap-mcp-"))
    shutil.copytree(EXAMPLE, tmp / "example")
    root = tmp / "example"

    c = Client(root)
    # ── 2025-era handshake ──────────────────────────────────────────
    reply = c.call("initialize", {"protocolVersion": "2025-06-18",
                                  "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}})
    res = reply["result"]
    ok("initialize negotiates 2025-06-18", res["protocolVersion"] == "2025-06-18", str(res))
    ok("initialize serverInfo", res["serverInfo"]["name"] == "roadmap-kit")
    ok("initialize instructions", bool(res.get("instructions")))

    c.notify("notifications/initialized")
    ok("notifications/accepted", True)

    # ── 2026-07-28 era probe ────────────────────────────────────────
    reply = c.call("server/discover", {})
    res = reply["result"]
    ok("server/discover versions", "2025-06-18" in res["protocolVersions"]
       and "2026-07-28" in res["protocolVersions"])
    ok("server/discover identity", res["serverInfo"]["name"] == "roadmap-kit")

    # ── ping + unknown method ───────────────────────────────────────
    ok("ping", "result" in c.call("ping", {}))
    reply = c.call("no/such/method", {})
    ok("unknown method -32601", reply.get("error", {}).get("code") == -32601)

    # ── tools/list (read-write mode) ────────────────────────────────
    reply = c.call("tools/list", {})
    tools = {t["name"] for t in reply["result"]["tools"]}
    expected = {"roadmap_board", "roadmap_check", "roadmap_next_id", "roadmap_touch",
                "roadmap_create_item", "roadmap_set_status", "roadmap_landing"}
    ok("tools/list has all 7", tools == expected, str(tools ^ expected))

    # ── read tools ──────────────────────────────────────────────────
    board = content_json(c.call("tools/call", {"name": "roadmap_board", "arguments": {}}))
    ok("roadmap_board items", len(board["items"]) == 4, str(len(board["items"])))
    ok("roadmap_board batches", isinstance(board["batches"], list))

    check = content_json(c.call("tools/call", {"name": "roadmap_check",
                                               "arguments": {"strict": True}}))
    ok("roadmap_check clean", check["exit_code"] == 0, check["output"][-200:])

    nxt = content_json(c.call("tools/call", {"name": "roadmap_next_id",
                                             "arguments": {"track": "DOCS"}}))
    ok("roadmap_next_id", nxt["id"] == "RM-DOCS-002", str(nxt))

    touched = content_json(c.call("tools/call", {"name": "roadmap_touch",
                                                 "arguments": {"files": ["src/app.py"]}}))
    ids = {t["id"] for t in touched["touched"]}
    ok("roadmap_touch hits src/** items", "RM-APP-002" in ids and "RM-APP-003" in ids, str(ids))

    # ── write gates ─────────────────────────────────────────────────
    # done without evidence → refused (evidence left at the TBD placeholder)
    item_path = root / "docs" / "roadmap" / "items" / "RM-DOCS-001.md"
    text = item_path.read_text(encoding="utf-8")
    item_path.write_text(
        text.replace("evidence: page renders from CI build artifact and link check passes",
                     "evidence: TBD"), encoding="utf-8")
    err = content_error(c.call("tools/call", {"name": "roadmap_set_status",
                                              "arguments": {"id": "RM-DOCS-001", "status": "done"}}))
    ok("gate: done needs evidence", "evidence" in err, err)

    # blocked without defer_trigger → refused; with defer_trigger → written
    err = content_error(c.call("tools/call", {"name": "roadmap_set_status",
                                              "arguments": {"id": "RM-DOCS-001", "status": "blocked"}}))
    ok("gate: blocked needs defer_trigger", "re-open" in err, err)
    res = content_json(c.call("tools/call", {"name": "roadmap_set_status",
                                             "arguments": {"id": "RM-DOCS-001", "status": "blocked",
                                                           "defer_trigger": "when the docs review lands"}}))
    ok("set_status blocked + trigger writes", res["status"] == "blocked")
    front = item_path.read_text(encoding="utf-8")
    ok("defer_trigger written to frontmatter", "when the docs review lands" in front)
    ok("updated bumped", "updated: 20" in front)

    # in-progress write-back roundtrip
    res = content_json(c.call("tools/call", {"name": "roadmap_set_status",
                                             "arguments": {"id": "RM-DOCS-001", "status": "ready"}}))
    ok("set_status back to ready", res["status"] == "ready")

    # ── create_item + landing ───────────────────────────────────────
    created = content_json(c.call("tools/call", {"name": "roadmap_create_item",
                                                 "arguments": {"track": "DOCS", "title": "Glossary page",
                                                               "scope": "docs/glossary/**"}}))
    ok("create_item issues RM-DOCS-002", created["id"] == "RM-DOCS-002", str(created))
    ok("create_item file exists", (root / "docs" / "roadmap" / "items" / "RM-DOCS-002.md").is_file())

    landed = content_json(c.call("tools/call", {"name": "roadmap_landing",
                                                "arguments": {"files": ["docs/quickstart.md"],
                                                              "tests": "selftest 3/3",
                                                              "apply": True}}))
    ok("landing records items", "RM-DOCS-001" in landed["recorded"]["items"], str(landed))
    ok("landing advances ready item", any("RM-DOCS-001" in a for a in landed["advanced"]), str(landed))

    landed2 = content_json(c.call("tools/call", {"name": "roadmap_landing",
                                                 "arguments": {"files": ["src/app.py"],
                                                               "apply": True}}))
    ok("landing records in-flight item without rewriting",
       "RM-APP-002" in landed2["recorded"]["items"] and landed2["advanced"] == [], str(landed2))
    c.close()

    # ── --read-only mode ────────────────────────────────────────────
    ro = Client(root, read_only=True)
    reply = ro.call("tools/list", {})
    ro_tools = {t["name"] for t in reply["result"]["tools"]}
    ok("read-only hides write tools", ro_tools == {"roadmap_board", "roadmap_check",
                                                   "roadmap_next_id", "roadmap_touch"}, str(ro_tools))
    err = content_error(ro.call("tools/call", {"name": "roadmap_set_status",
                                               "arguments": {"id": "RM-DOCS-001", "status": "ready"}}))
    ok("read-only refuses writes", "read-only" in err, err)
    ro.close()

    # ── unknown tool ────────────────────────────────────────────────
    c2 = Client(root)
    reply = c2.call("tools/call", {"name": "nope", "arguments": {}})
    ok("unknown tool -32602", reply.get("error", {}).get("code") == -32602)
    c2.close()

    shutil.rmtree(tmp, ignore_errors=True)
    print(f"[mcp-smoke] {PASS} assertions passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())