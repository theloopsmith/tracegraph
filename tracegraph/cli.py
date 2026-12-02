"""TraceGraph command-line entry point.

  python -m tracegraph.cli ingest <repo> [--db graph.rl]
  python -m tracegraph.cli triage <test_name> [--db graph.rl]
"""
import argparse
import json
import sys


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tracegraph")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ingest = sub.add_parser("ingest", help="build the graph for a repo")
    p_ingest.add_argument("repo")
    p_ingest.add_argument("--db", default="graph.rl")

    p_triage = sub.add_parser("triage", help="rank culprits for a test")
    p_triage.add_argument("test")
    p_triage.add_argument("--db", default="graph.rl")
    p_triage.add_argument("--json", action="store_true")

    args = ap.parse_args(argv)

    if args.cmd == "ingest":
        from .ingest import ingest
        counts = ingest(args.repo, args.db)
        print(f"Ingested {args.repo} -> {args.db}: {counts}")
        return 0

    if args.cmd == "triage":
        from .triage import format_report, triage_by_name
        result = triage_by_name(args.db, args.test)
        print(json.dumps(result, indent=2) if args.json
              else format_report(result))
        return 0

    return 2


if __name__ == "__main__":
    sys.exit(main())
