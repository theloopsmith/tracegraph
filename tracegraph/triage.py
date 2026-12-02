"""Failure triage: walk the graph from a failing test to the change
most likely to have broken it, and return the path as evidence.

Traversal (Cypher, in triage()):

    (Test)-[:EXERCISES]->(Function)-[:CHANGED_IN]->(Commit)

plus one CALLS hop: a test usually fails because a *callee* of an
exercised function changed (test -> compute_fee -> round_cents), so
the candidate set is the exercised functions and their direct
callees. Ranking is a transparent baseline score:

    score = 0.45 * recency + 0.35 * directness + 0.20 * blast

  recency    commit timestamp scaled so the newest candidate = 1.0
  directness fraction of the test's exercised functions defined in
             files this commit touched
  blast      number of distinct exercised functions in the touched
             files (capped at 5) / 5

TODOs for the build evenings:
  - TODO(ranking): weight CHANGED_IN by line-level blame (git log -L)
    so a commit that touched the file but not the function scores less.
  - TODO(ranking): co-change history — functions that historically
    change together should raise each other's suspicion.
  - TODO(ranking): use Issue nodes: a commit whose message references
    an open issue that MENTIONS an exercised function gets a boost.
"""
import datetime

CANDIDATES = """
MATCH (f:Function)-[:CHANGED_IN]->(c:Commit)
WHERE f.name IN $names
RETURN c.hash AS hash, c.message AS message, c.author AS author,
       c.timestamp AS timestamp,
       collect(DISTINCT f.name) AS changed_functions
ORDER BY timestamp DESC
"""

EXERCISED = """
MATCH (t:Test {name: $test})-[:EXERCISES]->(f:Function)
RETURN f.name AS name, f.module AS module, f.file AS file
"""

CALLEES = """
MATCH (t:Test {name: $test})-[:EXERCISES]->(f:Function)-[:CALLS]->(g:Function)
RETURN g.name AS name, g.module AS module, g.file AS file, f.name AS via
"""

TOUCHED_FILES = """
MATCH (c:Commit {hash: $hash})-[:TOUCHED]->(file:File)
RETURN file.path AS path
"""


def _iso(ts):
    return datetime.datetime.fromtimestamp(
        ts, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def triage(conn, test_name):
    """Return ranked culprit changes for a failing test.

    Result: {"test": ..., "exercised": [...], "culprits": [ {hash,
    message, author, when, score, reasons, path} ... ]} — culprits
    sorted by score, best first. `path` is the human-readable evidence
    chain: Test -EXERCISES-> Function -CHANGED_IN-> Commit.
    """
    exercised = [dict(r) for r in conn.execute(EXERCISED, {"test": test_name})]
    callees = [dict(r) for r in conn.execute(CALLEES, {"test": test_name})]
    via = {c["name"]: c["via"] for c in callees}
    affected = exercised + [c for c in callees
                            if c["name"] not in {e["name"] for e in exercised}]
    names = [f["name"] for f in affected]
    rows = [dict(r) for r in conn.execute(CANDIDATES, {"names": names})]
    if not rows:
        return {"test": test_name, "exercised": exercised,
                "affected": affected, "culprits": []}

    newest = max(r["timestamp"] for r in rows)
    oldest = min(r["timestamp"] for r in rows)
    span = max(newest - oldest, 1)
    total_affected = max(len(affected), 1)

    culprits = []
    for r in rows:
        touched = {row["path"] for row in
                   conn.execute(TOUCHED_FILES, {"hash": r["hash"]})}
        hit = [f for f in affected if f["file"] in touched]
        recency = 1.0 - (newest - r["timestamp"]) / span * 0.9
        directness = len(hit) / total_affected
        blast = min(len({f["name"] for f in hit}), 5) / 5
        score = round(0.45 * recency + 0.35 * directness + 0.20 * blast, 3)
        reasons = []
        if hit:
            names_hit = ", ".join(sorted({f["name"] for f in hit}))
            reasons.append(
                f"touched {', '.join(sorted(touched))}, home of affected "
                f"function(s): {names_hit}")
        if r["timestamp"] == newest:
            reasons.append("most recent change to any affected function")
        changed = r["changed_functions"]
        head = changed[0]
        if head in via:
            path = (f"{test_name} -EXERCISES-> {via[head]} -CALLS-> {head} "
                    f"-CHANGED_IN-> {r['hash'][:7]} \"{r['message']}\"")
        else:
            path = (f"{test_name} -EXERCISES-> [{', '.join(changed[:3])}] "
                    f"-CHANGED_IN-> {r['hash'][:7]} \"{r['message']}\"")
        culprits.append({
            "hash": r["hash"],
            "message": r["message"],
            "author": r["author"],
            "when": _iso(r["timestamp"]),
            "score": score,
            "reasons": reasons,
            "path": path,
        })
    culprits.sort(key=lambda c: c["score"], reverse=True)
    return {"test": test_name, "exercised": exercised,
            "affected": affected, "culprits": culprits}


def triage_by_name(db_path, test_name):
    """Open the store read-write (Relate opens lazily), triage, close."""
    import relate

    conn = relate.connect(db_path)
    try:
        return triage(conn, test_name)
    finally:
        conn.close()


def format_report(result):
    """Render a triage result as plain text for the CLI / demo."""
    lines = [f"Failing test: {result['test']}"]
    ex = result["exercised"]
    if ex:
        lines.append("Exercises: " + ", ".join(
            f"{f['module']}.{f['name']}" for f in ex))
    extra = [f for f in result.get("affected", [])
             if f not in ex]
    if extra:
        lines.append("Reaches via CALLS: " + ", ".join(
            f"{f['module']}.{f['name']}" for f in extra))
    if not result["culprits"]:
        lines.append("No candidate changes found in the graph.")
        return "\n".join(lines)
    lines.append("Ranked culprit changes:")
    for i, c in enumerate(result["culprits"], 1):
        lines.append(f"  {i}. [{c['score']:.3f}] {c['hash'][:7]} "
                     f"{c['message']} ({c['author']}, {c['when']})")
        for reason in c["reasons"]:
            lines.append(f"       - {reason}")
        lines.append(f"       path: {c['path']}")
    return "\n".join(lines)
