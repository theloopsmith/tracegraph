# Sample repo fixture — "ledgerlite"

A fully synthetic, invented mini-project used as TraceGraph's demo
fixture. No real code, no real data, no connection to any employer.

`ledgerlite` is a tiny accounting library (money rounding, accounts,
fees, reports) with a pytest suite. Its git history is stored as
**snapshots** — each snapshot is an overlay of the files that changed
in that commit:

| Snapshot | Commit message | What changed |
|---|---|---|
| `01-initial` | Initial ledgerlite: money, accounts, fees, reports + tests | Everything (all tests pass) |
| `02-fee-tiers` | Add tiered fee schedule (ISSUE-3) | `fees.py`, `tests/test_fees.py` |
| `03-report-pending` | Report: optionally include pending entries | `reports.py`, `tests/test_reports.py` |
| `04-breaking-rounding` | Refactor rounding to built-in round() for consistency | `money.py` — **the breaking change** |

The last commit swaps commercial half-up rounding for Python's
banker's rounding, so `test_round_cents_half_up`,
`test_fee_half_cent_rounds_up`, and `test_post_entry_rounds_and_adds`
fail. That failure is the demo: TraceGraph should walk the graph from
a red test back to commit 04.

Build a real git repo from the snapshots with:

```bash
python scripts/materialize_sample.py   # creates ./sample_instance/
cd sample_instance && python -m pytest # 3 failures, as designed
```

`issues.json` holds two invented issues; the ingester turns them into
`Issue` nodes and links them to the functions they mention.
