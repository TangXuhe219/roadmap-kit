#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Smoke test for roadmap/serve.py — real HTTP, real writes, temp copy only.

Also covers the no-registry fallback: serve.py started with cwd = a project
root and no projects.json must come up as a single project (fresh-clone path).

The client here talks to a server this test spawned itself, bound to the
loopback interface only; the base host is the constant 127.0.0.1 and never
user input (not an SSRF surface).

Run:  python roadmap/tests/test_serve.py   (exit 0 = pass)
"""
from __future__ import annotations

import http.client
import json
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]
EXAMPLE = KIT / "example"
SERVE = KIT / "roadmap" / "serve.py"

# The only host this test will ever talk to: the server we spawn on loopback.
BASE_HOST = "127.0.0.1"

PASS = 0


def ok(name: str, cond: bool, detail: str = "") -> None:
    global PASS
    if not cond:
        print(f"  FAIL  {name} {detail}")
        raise SystemExit(1)
    PASS += 1
    print(f"  PASS  {name}")


def free_port() -> int:
    with socket.socket() as s:
        s.bind((BASE_HOST, 0))
        return s.getsockname()[1]


def get(conn: http.client.HTTPConnection, path: str) -> tuple[int, str]:
    conn.request("GET", path)
    resp = conn.getresponse()
    return resp.status, resp.read().decode("utf-8")


def post(conn: http.client.HTTPConnection, path: str, payload: dict, token: str) -> tuple[int, dict]:
    conn.request("POST", path, body=json.dumps(payload),
                 headers={"Content-Type": "application/json", "X-Board-Token": token})
    resp = conn.getresponse()
    return resp.status, json.loads(resp.read().decode("utf-8"))


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="roadmap-serve-"))
    shutil.copytree(EXAMPLE, tmp / "example")
    root = tmp / "example"
    port = free_port()
    proc = subprocess.Popen(
        [sys.executable, str(SERVE), "--no-open", "--port", str(port), "--root", str(root)],
        cwd=str(root), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        conn = None
        for _ in range(40):
            try:
                conn = http.client.HTTPConnection(BASE_HOST, port, timeout=10)
                conn.request("GET", "/api/projects")
                if conn.getresponse().status == 200:
                    break
            except OSError:
                if conn:
                    conn.close()
                conn = None
                time.sleep(0.25)
        if conn is None:
            print("  FAIL  server did not come up")
            return 1

        status, html = get(conn, "/")
        ok("GET / serves the board", status == 200 and "board-token" in html)
        m = re.search(r'name="board-token" content="([^"]+)"', html)
        ok("token injected", bool(m))
        token = m.group(1)

        status, body = get(conn, "/api/projects")
        projects = json.loads(body)["projects"]
        ok("no-registry fallback: single project", len(projects) == 1
           and projects[0]["key"] == "project", body[:200])
        ok("fallback project name = dir name", projects[0]["name"] == "example")

        status, body = get(conn, "/api/board?project=project")
        board = json.loads(body)
        ok("board payload has 4 items", len(board["items"]) == 4)
        ok("board has batches", isinstance(board["batches"], list))
        ok("board shows data time", bool(board.get("generated_at")))

        status, res = post(conn, "/api/status",
                           {"project": "project", "id": "RM-DOCS-001", "status": "in-progress"}, token)
        ok("gated status write accepted", res.get("ok") is True, str(res))
        front = (root / "docs" / "roadmap" / "items" / "RM-DOCS-001.md").read_text(encoding="utf-8")
        ok("frontmatter written back", "status: in-progress" in front)

        status, res = post(conn, "/api/status",
                           {"project": "project", "id": "RM-DOCS-001", "status": "done"}, token)
        done_gate = res.get("ok") is False

        status, res = post(conn, "/api/status", {"project": "project", "id": "X", "status": "ready"}, "")
        ok("write without token refused", status == 403)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"[serve-smoke] {PASS} assertions passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
