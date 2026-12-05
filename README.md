# TraceGraph

**Follow a failing test to the change that broke it — through a graph.**

*Not runtime tracing: TraceGraph traces a failing test through the
codebase's own history. Trace logs follow a live request through
production — a failing test in CI has no request and no spans, and no
trace ever named the commit that broke the build. The usual tool,
`git bisect`, needs a perfect pass/fail oracle at every step, re-runs
the suite repeatedly, dies on flaky tests, and returns a bare hash
with no reason why. TraceGraph returns ranked suspects, each with its
evidence path.*

When a test goes red, the question is never "what does the code say?"
It's "what *changed*?" TraceGraph answers it the way a senior engineer
does: it connects the test to the functions it exercises, those
functions to the files they live in, and those files to the recent
commits that touched them — then ranks the changes and shows the
traversal path as evidence, not just an answer.

TraceGraph stores that web of connections in
[Relate](https://relatedb.ai), Neo4j's embedded Cypher graph database:
one `.rl` file, in-process, no server. A coding agent asks the
question over MCP — *"what changed that could have broken this test?"*
— and gets ranked culprit changes as structured JSON.

Built for the **Relate by Neo4j Hackathon** (Devpost, December 2026),
theme *"Context, connected."*

## Demo

**[Watch the 2-minute demo](https://youtu.be/xOj7YSs-hV8)** — the
sample repo materializes, the suite runs (3 red tests), and TraceGraph
walks the graph to the breaking commit, ranked #1 with its evidence
path.

## How it works

1. **Ingest** a Python repo: AST analysis finds functions and the
   calls between them; test functions become `Test` nodes linked to
   the functions they exercise; `git log` becomes `Commit` nodes
   linked to the files they touched; `issues.json` becomes `Issue`
   nodes linked to what they mention.
2. **Ask** about a failing test. Candidate changes are the commits
   within four typed hops of the test; for each one, Relate's native
   `shortestPath` finds the shortest connection from the test across
   EXERCISES / CALLS / CHANGED_IN edges — that path is the evidence.
3. **Rank** the candidates (recency, shortest-path proximity,
   directness, community blast radius — see *Graph algorithms*)
   and return each with its evidence path, e.g.
   `test_round_cents_half_up -EXERCISES-> [round_cents] -CHANGED_IN-> a1b2c3d "Refactor rounding…"`.

## Graph algorithms

Neo4j's Graph Data Science library does not run on Relate, so
TraceGraph implements the two algorithms it needs over the Relate
graph:

- **Shortest path** — native Cypher. Relate's engine answers
  `shortestPath((test)-[*]-(commit))` directly, so the evidence
  chain is a real graph path of whatever depth the connection
  takes (a direct change is 2 hops; a callee's change is 3), and
  its length feeds the ranking as a proximity signal.
- **Community detection** — label propagation over the Function
  CALLS graph, implemented in `tracegraph/clusters.py` (no extra
  dependencies). At ingest, each function gets a `community`
  property written back into Relate. Triage uses it as blast
  radius: a change inside the failing test's own community is
  more suspicious than one in a distant cluster. List them with
  `python -m tracegraph.cli clusters`.

## Graph schema

```mermaid
graph LR
    T[Test<br/>name, file] -->|EXERCISES| F[Function<br/>name, module, file]
    F -->|CALLS| F
    F -->|DEFINED_IN| FILE[File<br/>path]
    C[Commit<br/>hash, message, author, timestamp] -->|TOUCHED| FILE
    F -->|CHANGED_IN| C
    I[Issue<br/>id, title, status] -->|MENTIONS| F
    I -->|ABOUT| FILE
```

| Node | Key properties | Comes from |
|---|---|---|
| `Test` | `name`, `file` | pytest-style `test_*` functions |
| `Function` | `name`, `module`, `file`, `community` | AST parse of the repo; `community` from label propagation at ingest |
| `File` | `path` | repo tree / git history |
| `Commit` | `hash`, `message`, `author`, `timestamp` | `git log` |
| `Issue` | `id`, `title`, `body`, `status` | `issues.json` at repo root |

## Setup

<!-- TODO(build evenings): finalize after the first end-to-end run. -->

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

# 1. Build the synthetic demo repo (a tiny invented accounting lib
#    whose last commit breaks 3 tests on purpose):
.venv/bin/python scripts/materialize_sample.py
cd sample_instance && ../.venv/bin/python -m pytest   # 3 failures, as designed
cd ..

# 2. Ingest it into a Relate graph:
.venv/bin/python -m tracegraph.cli ingest sample_instance --db graph.rl

# 3. Triage a failing test:
.venv/bin/python -m tracegraph.cli triage test_round_cents_half_up --db graph.rl

# 4. Or serve the triage tool to a coding agent over MCP:
.venv/bin/python -m tracegraph.mcp_server graph.rl

# Agent config (Claude Code / Cursor / Codex — stdio, repo root as cwd):
#   { "mcpServers": { "tracegraph": {
#       "command": "<repo>/.venv/bin/python",
#       "args": ["-m", "tracegraph.mcp_server", "graph.rl"],
#       "cwd": "<repo>" } } }
# Then ask the agent: "what changed that could have broken
# test_round_cents_half_up?" — it calls triage_failing_test and gets
# the ranked culprits with evidence paths as JSON.
#
# Verify the round-trip without an agent (raw MCP over stdio):
.venv/bin/python scripts/verify_mcp.py   # PASSED: top culprit is the
#   planted breaking commit "Refactor rounding to built-in round()…"
#   (score 1.0; the commit hash differs per materialized instance)
```

Relate is **pinned to 1.5.0** (`relate-db==1.5.0`) — it is an
experimental product and capabilities may change between releases.
See [RELATE-NOTES.md](RELATE-NOTES.md) for the research notes.

Fallback: Relate can serve the raw graph over MCP with no extra code —
`relate serve --mcp stdio --database ./graph.rl --read-only`.

## Project layout

```
tracegraph/
  schema.py      node/edge definitions + MERGE statements
  ingest.py      repo -> Relate graph (AST + git log + issues)
  clusters.py    label propagation over CALLS; writes Function.community
  triage.py      shortest-path evidence + culprit ranking
  mcp_server.py  MCP tools: triage_failing_test, ingest_repo
  cli.py         ingest / triage / clusters commands
sample_repo/     the synthetic "ledgerlite" fixture (snapshots + issues)
scripts/
  materialize_sample.py   snapshots -> a real git repo (sample_instance/)
  smoke_test.py           create/traverse smoke test for the Relate client
  verify_mcp.py           end-to-end MCP stdio check: initialize,
                          tools/list, tools/call triage_failing_test
                          against the demo store (breaking commit #1)
```

## AI-use disclosure

<!-- Required by the contest. TODO(build evenings): keep this honest
     and current as the build proceeds. -->

This project was designed and built by Harshal Vaidya with substantial
assistance from AI coding tools (Muse / Muse), used for:
scaffolding, the AST ingester, the ranking baseline, documentation,
and this README. All design decisions — the graph schema, the triage
question, the ranking weights, and the demo scenario — are the
author's. The sample repository (`sample_repo/`, "ledgerlite") is
entirely synthetic: invented code, invented issues, and a deliberately
planted breaking change, written for this demo.

## Reuse disclosure

<!-- Required by the contest: only work in the contest period is
     judged; reused material must be disclosed. -->

TraceGraph was started on December 1, 2026, inside the contest
window; no earlier project code is reused. It builds on published
open-source components, used as documented: Relate (`relate-db`
1.5.0, Neo4j), the Python standard library (`ast`, `subprocess` for
`git log`), the `mcp` Python package for the MCP server, and `pytest`
for the fixture's test suite. The author's professional experience
with large-scale test platforms informed the design; no employer
code, data, or internal material is used anywhere in this project.

## License

<!-- TODO: add LICENSE before submission (Apache-2.0 planned). -->
