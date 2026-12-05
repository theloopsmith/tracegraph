"""TraceGraph MCP server — the agent-facing surface.

Exposes two tools to any MCP client (Claude Code, Cursor, Codex, ...):

  triage_failing_test(test_name, db_path="graph.rl")
      -> ranked culprit changes for a failing test, as JSON, with the
         traversal path as evidence.

  ingest_repo(repo_path, db_path="graph.rl")
      -> (re)build the graph for a repo; returns node/edge counts.

Run:  python -m tracegraph.mcp_server [path-to-graph.rl]

Requires the `mcp` Python package (see requirements.txt). If it is not
installed, this module prints the fallback instead of crashing:

  Relate itself can serve the raw graph over MCP with no extra code:
      relate serve --mcp stdio --database ./graph.rl --read-only
  That gives an agent Cypher access; this server gives it the triage
  tool. The demo uses this server; the built-in is the backup.
"""
import json
import os
import sys

DEFAULT_DB = os.environ.get("TRACEGRAPH_DB", "graph.rl")


def _tools():
    from .ingest import ingest
    from .triage import triage_by_name

    def _db(db_path):
        # Resolve at call time: main() sets TRACEGRAPH_DB from argv
        # after these closures are defined, so a definition-time
        # default would silently ignore a non-default store path.
        return db_path or os.environ.get("TRACEGRAPH_DB", DEFAULT_DB)

    def triage_failing_test(test_name: str, db_path: str | None = None) -> str:
        """Rank the changes most likely to have broken a failing test."""
        return json.dumps(triage_by_name(_db(db_path), test_name), indent=2)

    def ingest_repo(repo_path: str, db_path: str | None = None) -> str:
        """(Re)build the TraceGraph graph for a repository."""
        return json.dumps(ingest(repo_path, _db(db_path)), indent=2)

    return triage_failing_test, ingest_repo


def main():
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError:
        print("The `mcp` package is not installed, so the TraceGraph "
              "MCP server cannot start.\n"
              "Install it with:  pip install 'mcp>=1.0,<2'\n"
              "Fallback (raw graph over MCP, built into Relate):\n"
              "  relate serve --mcp stdio --database ./graph.rl "
              "--read-only", file=sys.stderr)
        return 1

    db_path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_DB
    server = FastMCP("tracegraph")
    triage_tool, ingest_tool = _tools()
    server.tool()(triage_tool)
    server.tool()(ingest_tool)
    # Tools default to the db_path given on the command line via env.
    os.environ["TRACEGRAPH_DB"] = db_path
    server.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
