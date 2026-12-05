"""Failure triage: walk the graph from a failing test to the change
most likely to have broken it, and return the path as evidence.

Two graph algorithms do the work (see "Graph algorithms" in the
README for why they are implemented over Relate rather than taken
from Neo4j's Graph Data Science library, which does not run here):

1. Shortest path. Candidate changes are the commits within four
   typed hops of the test, and for each one Relate's native Cypher
   `shortestPath` finds the shortest connection from the test across
   EXERCISES / CALLS / CHANGED_IN edges. The returned path is the
   evidence chain, and its length is a ranking signal: a change to
   the exercised function itself (distance 2) is more suspicious
   than one to a callee's callee (distance 4).

2. Community detection. Label propagation over the CALLS graph
   (tracegraph/clusters.py, computed at ingest and stored on the
   Function nodes) groups functions into communities. A change whose
   functions share a community with the test's affected functions
   has a tight blast radius and scores higher.

Ranking is a transparent baseline score:

    score = 0.40 * recency + 0.30 * proximity
          + 0.15 * directness + 0.15 * community

  recency    commit timestamp scaled so the newest candidate = 1.0
  proximity  2 / shortest-path distance from the test (distance 2
             scores 1.0, 3 scores 0.67, 4 scores 0.5)
  directness fraction of the test's affected functions (exercised
             plus their direct callees) defined in files this
             commit touched
  community  fraction of the affected functions that share a
             community with a function this commit changed

TODOs for the build evenings:
  - TODO(ranking): weight CHANGED_IN by line-level blame (git log -L)
    so a commit that touched the file but not the function scores less.
  - TODO(ranking): use Issue nodes: a commit whose message references
    an open issue that MENTIONS an exercised function gets a boost.
"""
import datetime

EXERCISED = """
MATCH (t:Test {name: $test})-[:EXERCISES]->(f:Function)
RETURN f.name AS name, f.module AS module, f.file AS file
"""

CALLEES = """
MATCH (t:Test {name: $test})-[:EXERCISES]->(f:Function)-[:CALLS]->(g:Function)
RETURN g.name AS name, g.module AS module, g.file AS file, f.name AS via
"""

CANDIDATE_COMMITS = """
MATCH (t:Test {name: $test})-[:EXERCISES|CALLS|CHANGED_IN*1..4]-(c:Commit)
RETURN DISTINCT c.hash AS hash, c.message AS message,
       c.author AS author, c.timestamp AS timestamp
"""

CHANGED_FUNCTIONS = """
MATCH (f:Function)-[:CHANGED_IN]->(c:Commit {hash: $hash})
RETURN collect(DISTINCT f.name) AS changed
"""

SHORTEST = """
MATCH p = shortestPath(
  (t:Test {name: $test})-[*..6]-(c:Commit {hash: $hash}))
RETURN length(p) AS dist,
       [n IN nodes(p) | coalesce(n.name, n.path, n.hash)] AS node_names,
       [r IN relationships(p) | type(r)] AS rel_types
"""

TOUCHED_FILES = """
MATCH (c:Commit {hash: $hash})-[:TOUCHED]->(file:File)
RETURN file.path AS path
"""


def _iso(ts):
    return datetime.datetime.fromtimestamp(
        ts, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _render_path(row, fallback, commit):
    """Render a shortestPath row as the evidence chain string.

    Functions and files are bracketed, matching the README examples:
    test -EXERCISES-> [round_cents] -CHANGED_IN-> b90c015 "msg".
    """
    if row is None:
        return fallback
    names, rels = row["node_names"], row["rel_types"]
    parts = []
    for i, name in enumerate(names):
        if i == len(names) - 1:
            parts.append(f"{name[:7]} \"{commit['message']}\"")
        elif i == 0:
            parts.append(name)
        else:
            parts.append(f"[{name}]")
        if i < len(rels):
            parts.append(f"-{rels[i]}->")
    return " ".join(parts)


def triage(conn, test_name):
    """Return ranked culprit changes for a failing test.

    Result: {"test": ..., "exercised": [...], "culprits": [ {hash,
    message, author, when, score, reasons, path, distance,
    community_overlap} ... ]} — culprits sorted by score, best
    first. `path` is the human-readable evidence chain: the actual
    shortest path from the test to the commit.
    """
    from .clusters import community_map

    exercised = [dict(r) for r in conn.execute(EXERCISED, {"test": test_name})]
    callees = [dict(r) for r in conn.execute(CALLEES, {"test": test_name})]
    via = {c["name"]: c["via"] for c in callees}
    affected = exercised + [c for c in callees
                            if c["name"] not in {e["name"] for e in exercised}]
    rows = [dict(r) for r in
            conn.execute(CANDIDATE_COMMITS, {"test": test_name})]
    if not rows:
        return {"test": test_name, "exercised": exercised,
                "affected": affected, "culprits": []}

    communities = community_map(conn)
    affected_comms = {communities[f["name"]] for f in affected
                      if f["name"] in communities}

    newest = max(r["timestamp"] for r in rows)
    oldest = min(r["timestamp"] for r in rows)
    span = max(newest - oldest, 1)
    total_affected = max(len(affected), 1)

    culprits = []
    for r in rows:
        touched = {row["path"] for row in
                   conn.execute(TOUCHED_FILES, {"hash": r["hash"]})}
        changed = list(conn.execute(
            CHANGED_FUNCTIONS, {"hash": r["hash"]}).single()["changed"])
        hit = [f for f in affected if f["file"] in touched]

        sp_rows = list(conn.execute(
            SHORTEST, {"test": test_name, "hash": r["hash"]}))
        sp = dict(sp_rows[0]) if sp_rows else None
        dist = sp["dist"] if sp else None
        proximity = 2 / dist if dist else 0.0

        changed_comms = {communities[f] for f in changed
                         if f in communities}
        shared = changed_comms & affected_comms
        overlap = (len([f for f in affected
                        if communities.get(f["name"]) in shared])
                   / total_affected) if shared else 0.0

        recency = 1.0 - (newest - r["timestamp"]) / span * 0.9
        directness = len(hit) / total_affected
        score = round(0.40 * recency + 0.30 * proximity
                      + 0.15 * directness + 0.15 * overlap, 3)

        reasons = []
        if hit:
            names_hit = ", ".join(sorted({f["name"] for f in hit}))
            reasons.append(
                f"touched {', '.join(sorted(touched))}, home of affected "
                f"function(s): {names_hit}")
        if r["timestamp"] == newest:
            reasons.append("most recent change to any affected function")
        if dist:
            reasons.append(
                f"shortest path from the failing test: {dist} hops")
        if overlap:
            reasons.append(
                f"blast radius: {overlap:.0%} of affected functions share "
                f"a community with this change")

        head = changed[0] if changed else ""
        if head in via:
            fallback = (f"{test_name} -EXERCISES-> {via[head]} -CALLS-> "
                        f"{head} -CHANGED_IN-> {r['hash'][:7]} "
                        f"\"{r['message']}\"")
        else:
            fallback = (f"{test_name} -EXERCISES-> "
                        f"[{', '.join(changed[:3])}] -CHANGED_IN-> "
                        f"{r['hash'][:7]} \"{r['message']}\"")
        culprits.append({
            "hash": r["hash"],
            "message": r["message"],
            "author": r["author"],
            "when": _iso(r["timestamp"]),
            "score": score,
            "reasons": reasons,
            "path": _render_path(sp, fallback, r),
            "distance": dist,
            "community_overlap": round(overlap, 3),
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
