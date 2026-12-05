#!/usr/bin/env python3
"""Verify the TraceGraph MCP server end-to-end over stdio, the way a
real coding agent would use it.

1. Ingest the synthetic ledgerlite repo into a temp graph.rl store.
2. Spawn `python -m tracegraph.mcp_server <store>` as an MCP stdio
   server and speak raw JSON-RPC to it: initialize, tools/list,
   tools/call triage_failing_test.
3. Check the tool answers with the breaking commit ranked #1 for a
   failing test — the exact call the demo video makes.

Exits non-zero on any failure. No MCP client library needed; the
server speaks newline-delimited JSON-RPC 2.0 over stdio.

Usage: .venv/bin/python scripts/verify_mcp.py
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

BREAKING_MESSAGE_PREFIX = "Refactor rounding to built-in round()"
FAILING_TEST = "test_round_cents_half_up"


def breaking_commit_hash(repo):
    """Hash of the planted breaking commit, found by its message.

    The materialized sample repo gets fresh commit hashes on every
    build (timestamps differ), so the expected hash must be read from
    the repo itself rather than hardcoded.
    """
    out = subprocess.run(
        ["git", "-C", repo, "log", "--format=%H %s"],
        capture_output=True, text=True, check=True).stdout
    for line in out.splitlines():
        full_hash, _, subject = line.partition(" ")
        if subject.startswith(BREAKING_MESSAGE_PREFIX):
            return full_hash
    raise RuntimeError("breaking commit not found in sample repo log")


class MCPClient:
    """Minimal stdio JSON-RPC client for one MCP server process."""

    def __init__(self, argv):
        self.proc = subprocess.Popen(
            argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, bufsize=1)
        self._next_id = 0

    def _send(self, method, params=None, notify=False):
        self._next_id += 1
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        if not notify:
            msg["id"] = self._next_id
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()
        return self._next_id

    def _read(self):
        line = self.proc.stdout.readline()
        if not line:
            err = self.proc.stderr.read()
            raise RuntimeError(f"server closed stdio; stderr:\n{err}")
        return json.loads(line)

    def request(self, method, params=None):
        rid = self._send(method, params)
        while True:
            msg = self._read()
            if msg.get("id") == rid:
                if "error" in msg:
                    raise RuntimeError(f"{method} failed: {msg['error']}")
                return msg["result"]

    def notify(self, method, params=None):
        self._send(method, params, notify=True)

    def close(self):
        try:
            self.proc.stdin.close()
        except BrokenPipeError:
            pass
        self.proc.wait(timeout=10)


def main():
    from tracegraph.ingest import ingest

    tmp = tempfile.mkdtemp(prefix="tracegraph-mcp-")
    db = os.path.join(tmp, "graph.rl")
    counts = ingest(os.path.join(ROOT, "sample_instance"), db)
    print(f"ingested sample repo: {counts}")

    server = MCPClient([sys.executable, "-m", "tracegraph.mcp_server", db])
    try:
        result = server.request("initialize", {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "tracegraph-verify-mcp", "version": "1.0"},
        })
        print(f"server: {result['serverInfo']['name']} "
              f"{result['serverInfo']['version']}")
        server.notify("notifications/initialized")

        tools = server.request("tools/list")["tools"]
        names = [t["name"] for t in tools]
        print(f"tools: {names}")
        assert "triage_failing_test" in names, "triage tool missing"
        assert "ingest_repo" in names, "ingest tool missing"

        call = server.request("tools/call", {
            "name": "triage_failing_test",
            "arguments": {"test_name": FAILING_TEST},
        })
        text = "".join(c.get("text", "") for c in call["content"])
        payload = json.loads(text)
        culprits = payload["culprits"]
        assert culprits, "triage returned no culprits over MCP"
        top = culprits[0]
        print(f"top culprit over MCP: {top['hash'][:7]} {top['message']} "
              f"(score {top['score']})")
        print(f"path: {top['path']}")
        expected = breaking_commit_hash(os.path.join(ROOT, "sample_instance"))
        assert expected.startswith(top["hash"]), (
            f"expected breaking commit {expected[:7]} first, "
            f"got {top['hash'][:7]}")
        print("MCP VERIFICATION PASSED — agent round-trip ranks the "
              "breaking commit #1")
        return 0
    finally:
        server.close()


if __name__ == "__main__":
    sys.exit(main())
