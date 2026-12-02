#!/usr/bin/env python3
"""Minimal Relate smoke test: create nodes, link them, traverse.

Builds a three-node graph (Test -EXERCISES-> Function -CHANGED_IN->
Commit) in a temp .rl store with the pinned relate-db 1.5.0 client,
then runs the same traversal shape triage.py uses and checks the
breaking change comes back. Exits non-zero on any failure.

Usage: .venv/bin/python scripts/smoke_test.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import relate  # noqa: E402

from tracegraph.triage import triage  # noqa: E402


def main():
    print(f"relate version: {relate.__version__}")
    tmp = tempfile.mkdtemp(prefix="tracegraph-smoke-")
    db = os.path.join(tmp, "smoke.rl")
    conn = relate.connect(db)
    conn.execute(
        "CREATE (t:Test {name: 'test_round_cents_half_up', "
        "file: 'tests/test_money.py'}),"
        " (f:Function {name: 'round_cents', module: 'ledgerlite.money',"
        " file: 'ledgerlite/money.py'}),"
        " (old:Commit {hash: 'aaaa11112222', message: 'Initial ledgerlite',"
        " author: 'Demo Dev', timestamp: 1763503200}),"
        " (new:Commit {hash: 'bbbb33334444', "
        " message: 'Refactor rounding to built-in round()',"
        " author: 'Demo Dev', timestamp: 1764625500}),"
        " (file:File {path: 'ledgerlite/money.py'}),"
        " (t)-[:EXERCISES]->(f),"
        " (f)-[:DEFINED_IN]->(file),"
        " (f)-[:CHANGED_IN]->(old),"
        " (f)-[:CHANGED_IN]->(new),"
        " (old)-[:TOUCHED]->(file),"
        " (new)-[:TOUCHED]->(file)")

    n = conn.execute("MATCH (x) RETURN count(x) AS n").single()["n"]
    print(f"nodes in store: {n}")
    assert n == 5, f"expected 5 nodes, got {n}"

    result = triage(conn, "test_round_cents_half_up")
    conn.close()
    assert result["culprits"], "traversal returned no culprits"
    top = result["culprits"][0]
    print(f"top culprit: {top['hash'][:7]} {top['message']} "
          f"(score {top['score']})")
    assert top["hash"] == "bbbb33334444", "newest change should rank first"
    print("SMOKE TEST PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
