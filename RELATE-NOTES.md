# Relate research notes — TraceGraph (Evening 1 prep, 2026-12-01)

Researched from Relate's official documentation on 2026-12-01 for the
Relate by Neo4j hackathon (submissions due Fri Dec 11, 2026, 6:00 PM PT).

## What Relate is

Relate is an embedded, in-process property-graph database that speaks
Cypher (openCypher / Cypher 25 alignment). It is written in Rust, runs
inside your own process — no server to deploy, no signup, no connection
string — and stores a graph in a single `.rl` file (or a directory, or
`:memory:` for an ephemeral in-process store). The same engine ships as
a CLI and as client libraries, so a statement means the same thing in
each surface.

## Version pinned

- **Pinned version: Relate 1.5.0** — the docs index states
  "Current release: 1.5.0 (2026-12-01)", and the Python get-started
  page is verified against 1.5.0. All client artifacts (CLI, PyPI
  `relate-db`, npm `@relate/relate`, Maven `ai.relatedb:relate`,
  crates.io `relate`) release in lockstep at this version.
- Python requirement in this repo: `relate-db==1.5.0` (see
  `requirements.txt`). Do not float the version during the contest —
  Relate is experimental and capabilities may change between releases.

## Install methods (official docs)

- CLI (macOS/Linux): `curl -sSfL https://relatedb.ai/install.sh | bash`
  — the script verifies the release's signed `SHA256SUMS` (pinned
  signing key) and the binary's SHA-256 before installing to
  `~/.local/bin`; it installs nothing if a check fails. Windows uses a
  PowerShell equivalent.
- Python package: `pip install relate-db` — the package is `relate-db`,
  the import is `import relate`. The package carries the engine
  (native PyO3 extension); the CLI is **not** required to embed it.
  Needs Python 3.9+.
- Other clients: Node.js `npm install @relate/relate` (Node 18+),
  browser/WASM `npm install @relate/relate-wasm`, Rust `cargo add relate`,
  Java `ai.relatedb:relate` on Maven Central (Java 17+), Go module
  (cgo, links `librelate_ffi`), Swift via SwiftPM.

## Embedded / in-process usage (Python)

Verified API surface from the official Python get-started page:

- `conn = relate.connect(":memory:")` — ephemeral in-process store.
- `conn = relate.connect("./graph.rl")` — single-file store, created
  if absent.
- `cur = conn.execute(cypher, {"param": value})` — runs one statement;
  `$name` placeholders in the statement are bound from the dict, never
  string-interpolated.
- Rows iterate as dicts keyed by the `RETURN` aliases;
  `cur.single()["col"]` reads a one-row result; write statements
  report counters via `cur.stats` / `cur.consume().counters`
  (e.g. `nodes_created`, `properties_set`).
- Transactions: statements autocommit until `conn.autocommit = False`;
  then `conn.commit()` / `conn.rollback()`. Closing a connection with
  an open transaction rolls it back.
- A connection belongs to the thread that opened it (cross-thread use
  raises `relate.ProgrammingError`, kind `WrongThread`). All calls are
  synchronous.
- Errors derive from `relate.Error` with typed subclasses
  (`relate.ProgrammingError`, etc.).
- Optional pandas support: `pip install 'relate-db[pandas]'`,
  `cur.to_df()`.

## Exposure options (MCP / Bolt / HTTP)

- **MCP (built in, stdio):** `relate serve --mcp stdio --database ./graph.rl --read-only`
  serves a store to a local agent over MCP. The docs' MCP guide shows
  config blocks for Claude Code, Claude Desktop, Cursor, Codex,
  Windsurf, Gemini CLI, Cline and OpenCode, all opening the store
  read-only. This is the fastest path to "an agent can query the
  graph" and is what TraceGraph's fallback exposure uses.
- **MCP / Bolt / HTTP (server mode):** the project's Docker image runs
  `relate serve` exposing Bolt on 7687, HTTP on 7474 and MCP on 7475
  on localhost, and a standard Neo4j driver can talk Bolt to it
  (`bolt://localhost:7687`). TraceGraph does not need server mode for
  the demo; noted as an option.
- **TraceGraph's own MCP server** (`tracegraph/mcp_server.py`) wraps
  the triage logic itself (not raw Cypher) so an agent gets ranked
  culprit changes as structured JSON — the contest-facing tool.

## CLI facts worth knowing during the build

- Query: `relate --database ./graph.rl --read-only --mode envelope "MATCH (n) RETURN count(n) AS n"`
  — `--mode envelope` prints one compact JSON object per result set
  (columns, types, rows, truncation flag, timings); agents should use
  it and branch on the exit code.
- Exit codes: 0 success, 1 runtime failure, 2 usage error,
  5 conflict/locked store, 6 rejected statement, 7 timeout.
- Parameters from the CLI: `--param name=<value>`.
- `relate agent-context` prints the command reference for the
  installed version; `relate upgrade` self-updates (signature-checked).
- Stores written by an older release migrate on first writable open —
  another reason to pin 1.5.0 and not upgrade mid-contest.

## Install + smoke-test result (this machine, 2026-12-01)

- Environment: Linux x86_64, Python 3.12.3, venv at
  `~/workspace/projects/tracegraph/.venv`.
- `pip install relate-db==1.5.0` → **SUCCEEDED** (also installed
  pytest 9.2.0 into the same venv). `relate.__version__` reports
  `1.5.0`.
- CLI install per the docs (`curl -sSfL https://relatedb.ai/install.sh | bash`)
  → **SUCCEEDED**: signature/SHA-256 checks passed
  (`relate-linux-amd64: OK`), installed `relate v1.5.0` at
  `~/.local/bin/relate`; `relate --version` prints `Relate v1.5.0`.
  This gives us the built-in MCP fallback
  (`relate serve --mcp stdio --database ./graph.rl --read-only`).
- Smoke test (`scripts/smoke_test.py`, run 2026-12-01) → **PASSED**:
  created a 5-node Test/Function/Commit/File graph in a file-backed
  `.rl` store and the triage traversal ranked the newer "breaking"
  commit first (score 0.840).
- End-to-end check beyond the smoke test → **PASSED**: the synthetic
  sample repo materializes to a real 4-commit git repo whose suite
  fails exactly 3 tests; after ingest (10 files, 14 functions,
  8 tests, 4 commits, 2 issues, 75 edges), triage ranks the planted
  breaking commit #1 for all three failing tests — directly for
  `test_round_cents_half_up`, and via the CALLS hop
  (compute_fee → round_cents, post_entry → round_cents) for the
  other two.
- `mcp` Python package: installed pinned as `mcp>=1.0,<2` (an
  unpinned install resolved to mcp 2.x, which renamed FastMCP —
  the pin is recorded in requirements.txt). FastMCP server
  constructs with both TraceGraph tools registered.

## Sources

- Install page: https://relatedb.ai/docs/get-started/install
- Docs index (facts block, current release): https://relatedb.ai/docs/llms.txt
- Python get-started: https://relatedb.ai/docs/get-started/python.md
- MCP guide (listed in docs index): https://relatedb.ai/docs/guides/agents/connect-over-mcp.md
- Project repo (server-mode ports, Docker): https://github.com/relatedb/relate
- Launch post: https://neo4j.com/blog/news/meet-relate-by-neo4j-an-embedded-database-for-ai-agents/
