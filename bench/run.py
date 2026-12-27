#!/usr/bin/env python3
"""Runs Red Nose on known cases and grades it with tests it never sees.

  python3 bench/run.py          run every case once, then print the table
  python3 bench/run.py 3        run every case 3 times
  python3 bench/run.py --table  print the table from the runs so far

Nothing is posted to GitHub or Box. Every run counts, including the bad ones.
"""
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import rednose  # noqa: E402

SPEC = json.loads((HERE / "cases.json").read_text())


def version():
    """The version of Red Nose itself, so results from different ones never mix."""
    return subprocess.run(["git", "log", "-1", "--format=%h", "--", "rednose.py", "bench"],
                          cwd=HERE.parent, capture_output=True, text=True).stdout.strip()


def run_case(spec, folder):
    """Returns one graded row."""
    issue = {"number": spec["id"], "title": spec["title"], "body": spec["body"]}
    case = rednose.Case(issue, dry_run=True, folder=rednose.HOME / "bench")
    project = rednose.Project(folder)
    began, right, error = time.time(), False, None
    try:
        red, files, _ = rednose.investigate(case, issue, project)
        if spec["kind"] == "bug":
            if files:
                hidden = (HERE / "hidden" / spec["hidden"]).read_text()
                status, _ = project.run(rednose.sandbox(), {**files, "test_hidden.py": hidden},
                                        "test_hidden.py")
                right = status == 0
        else:
            right = red is None and bool(case.data["proof"].get("reason"))
    except rednose.Problem as err:
        error = str(err)[:200]
    proof = case.data["proof"]
    breaks = proof.get("sabotage", [])
    return {"id": spec["id"], "version": version(), "right": right, "error": error,
            "seconds": round(time.time() - began), "files": len(proof.get("fix_files", [])),
            "reproduced": "test_code" in proof, "breaks": len(breaks),
            "first": sum(b["caught"] and not b.get("rescued", False) for b in breaks),
            "caught": sum(b["caught"] for b in breaks),
            "stronger": bool(proof.get("strengthened")), "rejected": len(proof.get("thrown_away", [])),
            "offline": bool(proof.get("offline")), "hidden_logins": bool(proof.get("logins_hidden"))}


def table(rows):
    if not rows:
        return "No runs yet."
    graded = [r for r in rows if not r["error"]]
    kinds = {c["id"]: c["kind"] for c in SPEC["cases"]}
    lines = ["| Case | Type | Right | Files changed | Breaks caught at first | Breaks caught in the end "
             "| Test strengthened | Attempts thrown away | Average time |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for spec in SPEC["cases"]:
        runs = [r for r in graded if r["id"] == spec["id"]]
        if not runs:
            continue
        total = lambda key: sum(r[key] for r in runs)
        of = lambda key: f"{total(key)} of {total('breaks')}" if total("breaks") else "none tried"
        bug = spec["kind"] == "bug"
        lines.append(f"| {spec['title']} | {spec['kind']} | {total('right')} of {len(runs)} | "
                     + (f"{', '.join(map(str, sorted({r['files'] for r in runs})))} | {of('first')} | "
                        f"{of('caught')} | {total('stronger')} of {len(runs)} | " if bug else "| | | | ")
                     + f"{total('rejected')} | {total('seconds') / len(runs):.0f} s |")
    bugs = [r for r in graded if kinds[r["id"]] == "bug"]
    alarms = [r for r in graded if kinds[r["id"]] != "bug"]
    stopped = len(rows) - len(graded)
    return "\n".join([
        f"Fixed **{sum(r['right'] for r in bugs)} of {len(bugs)}** bugs, graded by hidden tests. "
        f"Refused **{sum(r['right'] for r in alarms)} of {len(alarms)}** false alarms.", "", *lines, "",
        f"Red Nose version `{rows[0]['version']}`, on demo project commit `{SPEC['commit'][:7]}`. "
        f"{len(graded)} runs finished and {stopped} stopped early. "
        f"Tests had no network in {sum(r['offline'] for r in graded)} of {len(graded)} runs, and "
        f"couldn't see the AI login in {sum(r['hidden_logins'] for r in graded)} of {len(graded)}."])


def main():
    log = rednose.HOME / "bench.jsonl"
    if "--table" not in sys.argv:
        rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 1
        with rednose.only_one_run(), tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "repo"
            rednose.clone(folder, SPEC["commit"])
            for number in range(1, rounds + 1):
                for spec in SPEC["cases"]:
                    print(f"\n=== Round {number} of {rounds}: {spec['title']}", flush=True)
                    with rednose.awake():
                        row = run_case(spec, folder)
                    with open(log, "a") as out:
                        out.write(json.dumps(row) + "\n")
                    print("=== " + (f"Stopped: {row['error']}" if row["error"]
                                    else "Right" if row["right"] else "WRONG"), flush=True)
                    if row["error"]:
                        break
                else:
                    continue
                break
    rows = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    print("\n" + table([r for r in rows if r["version"] == version()]))


if __name__ == "__main__":
    try:
        main()
    except rednose.Problem as err:
        sys.exit(f"The benchmark stopped: {err}")
