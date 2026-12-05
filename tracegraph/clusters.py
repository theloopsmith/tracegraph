"""Community detection over the Function CALLS graph.

Neo4j's Graph Data Science library does not run on Relate, so
TraceGraph implements the classic label-propagation algorithm itself,
over the edges stored in Relate:

1. Read every Function node and every CALLS edge from the graph.
2. Label propagation: each function starts with its own label, then
   repeatedly adopts the most common label among its call neighbours
   until the labelling is stable. Functions that call each other (in
   either direction) tend to land in the same community.
3. The community id is written back onto each Function node as the
   `community` property, so the analytics live in the graph and stay
   queryable in Cypher.

Communities give triage a principled "blast radius": a change inside
the failing test's own community is more suspicious than one in a
distant cluster. The algorithm is deterministic (nodes are processed
in sorted order and label ties break to the smallest label), so the
same graph always yields the same communities.

Functions are keyed by name, matching the rest of TraceGraph.
"""
import collections

ALL_FUNCTIONS = """
MATCH (f:Function)
RETURN f.name AS name, f.module AS module, f.file AS file,
       f.community AS community
"""

CALLS_EDGES = """
MATCH (a:Function)-[:CALLS]->(b:Function)
RETURN a.name AS src, b.name AS dst
"""

SET_COMMUNITY = """
MATCH (f:Function {name: $name})
SET f.community = $community
"""


def _is_test_file(path):
    """Mirror ingest's test detection: test functions are clients of
    every module they exercise, so leaving them in the CALLS graph
    would glue all communities into one. They are excluded."""
    base = (path or "").replace("\\", "/").rsplit("/", 1)[-1]
    return base.startswith("test_") or "/tests/" in f"/{path or ''}"


def _production_functions(conn):
    return [r for r in conn.execute(ALL_FUNCTIONS)
            if not _is_test_file(r["file"])]


def compute_communities(conn):
    """Run label propagation; return {function_name: community_id}.

    Community ids are renumbered 0..k-1, largest community first
    (ties broken by smallest member name), so ids are stable and
    comparable across runs on the same graph.
    """
    names = [r["name"] for r in _production_functions(conn)]
    neighbours = {n: set() for n in names}
    for r in conn.execute(CALLS_EDGES):
        src, dst = r["src"], r["dst"]
        if src in neighbours and dst in neighbours:
            neighbours[src].add(dst)
            neighbours[dst].add(src)

    labels = {n: n for n in names}
    for _ in range(100):
        changed = False
        for n in sorted(names):
            if not neighbours[n]:
                continue
            counts = collections.Counter(labels[m] for m in neighbours[n])
            best = min(counts, key=lambda lab: (-counts[lab], lab))
            if best != labels[n]:
                labels[n] = best
                changed = True
        if not changed:
            break

    groups = collections.defaultdict(list)
    for n, lab in labels.items():
        groups[lab].append(n)
    ordered = sorted(groups.values(), key=lambda ms: (-len(ms), min(ms)))
    return {name: cid for cid, members in enumerate(ordered)
            for name in members}


def write_back(conn, communities):
    """Store each function's community id on its Function node."""
    for name, cid in communities.items():
        conn.execute(SET_COMMUNITY, {"name": name, "community": cid})


def community_map(conn):
    """Return {function_name: community_id} for the graph.

    Uses the stored `community` property when ingest wrote it;
    computes fresh (without writing back) when it is absent, e.g. a
    graph built before communities existed.
    """
    stored = {}
    missing = False
    for r in _production_functions(conn):
        if r["community"] is None:
            missing = True
        else:
            stored[r["name"]] = r["community"]
    if missing or not stored:
        return compute_communities(conn)
    return stored


def describe(conn):
    """Group functions by community for the CLI listing.

    Returns [{id, members: [{name, module}...]}...] sorted by id.
    """
    communities = community_map(conn)
    modules = {r["name"]: r["module"] for r in _production_functions(conn)}
    groups = collections.defaultdict(list)
    for name, cid in communities.items():
        groups[cid].append({"name": name, "module": modules.get(name, "")})
    return [{"id": cid, "members": sorted(ms, key=lambda m: m["name"])}
            for cid, ms in sorted(groups.items())]
