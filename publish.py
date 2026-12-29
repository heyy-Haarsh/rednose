#!/usr/bin/env python3
"""Puts Red Nose's own results on the demo project's "status" branch.

It holds only what the public page shows, plus the benchmark: runs, live checks
and scores. Everything goes through the GitHub connector.
"""
import base64
import json
import subprocess
import sys
import time

import rednose
import server


def gather():
    server.check_facts()
    bench = rednose.HOME / "bench.jsonl"
    rows = [json.loads(line) for line in bench.read_text().splitlines()] if bench.exists() else []
    version = subprocess.run(["git", "log", "-1", "--format=%h"], cwd=server.HERE,
                             capture_output=True, text=True).stdout.strip()
    return {"at": time.time(), "version": version, "bench": rows, **server.state()}


def push(files, message):
    """Replace the status branch with these files. It has no link to the code's history."""
    github = rednose.GitHub()
    entries = []
    for path, text in files.items():
        blob = github.post("/git/blobs", {
            "content": base64.b64encode(text.encode()).decode(), "encoding": "base64"})
        entries.append({"path": path, "mode": "100644", "type": "blob", "sha": blob["sha"]})
    tree = github.post("/git/trees", {"tree": entries})
    commit = github.post("/git/commits", {"message": message, "tree": tree["sha"], "parents": []})
    try:
        github.patch("/git/refs/heads/status", {"sha": commit["sha"], "force": True})
    except rednose.Problem:
        github.post("/git/refs", {"ref": "refs/heads/status", "sha": commit["sha"]})


if __name__ == "__main__":
    note = sys.argv[1] if len(sys.argv) > 1 else "Status"
    try:
        push({"status.json": json.dumps(gather(), indent=1)}, note)
        print(f"Results sent to GitHub: {note}")
    except rednose.Problem as err:
        sys.exit(f"Couldn't send the results: {err}")
