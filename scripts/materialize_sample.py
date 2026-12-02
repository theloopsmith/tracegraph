#!/usr/bin/env python3
"""Materialize the synthetic sample repo into a real git repository.

Reads sample_repo/snapshots/* (in order) and applies each as one git
commit with a fixed author and spread-out dates, producing
sample_instance/ — a real (tiny) git repo the ingester can walk.

Usage: python scripts/materialize_sample.py [--dest DIR]
"""
import argparse
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAPSHOTS = os.path.join(ROOT, "sample_repo", "snapshots")
ISSUES = os.path.join(ROOT, "sample_repo", "issues.json")

AUTHOR = "Demo Dev <demo@example.invalid>"
COMMITS = [
    ("01-initial", "Initial ledgerlite: money, accounts, fees, reports + tests",
     "2026-11-18T10:00:00"),
    ("02-fee-tiers", "Add tiered fee schedule (ISSUE-3)",
     "2026-11-24T11:30:00"),
    ("03-report-pending", "Report: optionally include pending entries",
     "2026-11-28T09:15:00"),
    ("04-breaking-rounding",
     "Refactor rounding to built-in round() for consistency",
     "2026-12-01T16:45:00"),
]


def run(cmd, cwd, env=None):
    subprocess.run(cmd, cwd=cwd, env=env, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def overlay(src, dest):
    for dirpath, _dirs, files in os.walk(src):
        for name in files:
            rel = os.path.relpath(os.path.join(dirpath, name), src)
            target = os.path.join(dest, rel)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copyfile(os.path.join(dirpath, name), target)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", default=os.path.join(ROOT, "sample_instance"))
    args = ap.parse_args()
    dest = args.dest
    if os.path.exists(dest):
        shutil.rmtree(dest)
    os.makedirs(dest)

    env = dict(os.environ, GIT_AUTHOR_NAME="Demo Dev",
               GIT_AUTHOR_EMAIL="demo@example.invalid",
               GIT_COMMITTER_NAME="Demo Dev",
               GIT_COMMITTER_EMAIL="demo@example.invalid")
    run(["git", "init", "-q", "-b", "main"], dest, env)

    for dirname, message, date in COMMITS:
        overlay(os.path.join(SNAPSHOTS, dirname), dest)
        if dirname == "01-initial" and os.path.exists(ISSUES):
            shutil.copyfile(ISSUES, os.path.join(dest, "issues.json"))
        cenv = dict(env, GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
        run(["git", "add", "-A"], dest, cenv)
        run(["git", "commit", "-q", "-m", message], dest, cenv)

    out = subprocess.run(["git", "log", "--oneline"], cwd=dest,
                         capture_output=True, text=True)
    print(f"Materialized sample repo at {dest}")
    print(out.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
