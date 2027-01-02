#!/usr/bin/env python3
"""Slice 011's known-answer set (brief accepted change of 31 December 2026,
"Evaluation": a small known-answer set for changed input volume, scripted).

Runs the built ./bloodpipe on each vector and pair of the set, compares the
efficiency section and the efficiency deltas (and, for a pair, the whole
envelope) with the hand-written oracle expectations, and prints one Markdown
row per input for eval/results/011-known-answers.md. Exits 0 only when every
row matches. Offline; reads nothing but the repository.

Usage:
    python3 -I eval/known_answers_011.py
"""

import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "oracle"))
sys.path.insert(0, os.path.join(ROOT, "oracle", "vectors"))

import check  # noqa: E402

KEYS = ["wall_ms_per_input_gb", "executor_run_ms_per_input_gb", "executor_cpu_ms_per_input_gb",
        "shuffle_read_bytes_per_input_byte", "shuffle_write_bytes_per_input_byte", "disk_spill_bytes_per_input_byte"]
VECTORS = ["efficiency-e", "efficiency-e2", "efficiency-e3", "efficiency-no-cpu", "efficiency-cpu-incomplete",
           "efficiency-no-end", "efficiency-no-spill", "efficiency-extreme", "baseline-b", "idle", "input-bytes-b",
           "input-bytes-missing"]
PAIRS = ["efficiency-input-doubled", "efficiency-more-shuffle", "efficiency-partial", "efficiency-zero-baseline",
         "efficiency-missing", "efficiency-input-vanishes", "fx1-3.5-vs-4.1"]


def entry(e):
    return e["value"] if e["value"] is not None else e["reason"]


def delta(d):
    if d["reason"] in ("PARTIAL_INPUT", "MISSING_METRIC"):
        return d["reason"]
    tail = "%s%%" % d["percent"] if d["percent"] is not None else d["reason"]
    return "%s to %s, %s (%s)" % (d["before"], d["after"], d["absolute"], tail)


def main():
    binary = os.path.join(ROOT, "bloodpipe")
    ok = True
    print("| Vector | Values or reasons, in key order | Exit | Matches |")
    print("| --- | --- | --- | --- |")
    for v in VECTORS:
        proc = subprocess.run([binary, "analyse", "--json", "--fields", "efficiency", "--",
                               os.path.join(ROOT, "oracle", "vectors", v, "events.jsonl")], stdout=subprocess.PIPE)
        got = json.loads(proc.stdout)["result"]["efficiency"]
        same = got == check.resolve(v)["result"]["efficiency"]
        ok = ok and same
        print("| `%s` | %s | %d | %s |" % (v, ", ".join(entry(got[k]) for k in KEYS), proc.returncode,
                                           "yes" if same else "NO"))
    print()
    print("| Pair | Efficiency deltas, in key order | Reasons | Status and exit | Matches |")
    print("| --- | --- | --- | --- | --- |")
    for name in PAIRS:
        run = check.diff_runs(name)[0]
        proc = subprocess.run([binary, "diff"] + run["args"], stdout=subprocess.PIPE, cwd=ROOT)
        doc = json.loads(proc.stdout)
        same = doc == run["expect"]
        ok = ok and same
        print("| `%s` | %s | %s | %s, exit %d | %s |" % (
            name, "; ".join(delta(doc["result"]["efficiency_deltas"][k]) for k in KEYS),
            ", ".join(doc["result"]["reasons"]), doc["status"], proc.returncode, "yes" if same else "NO"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
