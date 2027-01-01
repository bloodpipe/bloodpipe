#!/usr/bin/env python3
"""JSON goldens for user story 1 (FR-01, FR-04, FR-05, CLI-02, SC-02; V01, V03; AC-01, AC-02, AC-05).

For each vector below, `./bloodpipe analyse --json` must print exactly the
oracle's hand-written expectation, compact, followed by LF, with nothing on
stderr, exiting 0 for complete and 4 for partial. `--top 1` and `--top 100`
are compared with `oracle/reduce.py analyse --top N`. Text mode is compared
with the hand-derived goldens in tests/golden/text/. Expected values come
only from oracle/ and contracts/text-output.md, never from Bloodpipe.
"""

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "contract"))

import harness  # noqa: E402
from test_registry import registry_codes  # noqa: E402

# The nine committed section 6 and 12 vectors, then the twelve of T034,
# then slice 003's and slice 011's.
US1_VECTORS = [
    "idle", "baseline-b", "candidate-c", "variant-d", "variant-m", "variant-r",
    "seven-tasks", "half-ms-median", "overlapping-jobs",
    "stage-retry", "speculative-success", "killed-no-metrics", "huge-counters",
    "many-stages", "job-end-only", "task-reasons", "speculative-counts",
    "untested-version", "legacy-attempt-ids", "mixed-attempt-ids", "settings",
    # Slice 003's vectors (tasks.md T005; FND-01 to FND-05, WT-01 to WT-04,
    # TT-01 to TT-03, CNT-02).
    "shuffle-read-tail", "shuffle-read-tail-edges", "shuffle-read-tail-withheld", "spill-tails",
    "failed-attempts-cost", "task-time", "wall-time", "wall-time-untimed", "counters-3-5",
    "p95-twenty", "bad-getting-result-time", "conflicting-extra-counter", "read-bytes-tail",
    "memory-spill-b", "input-bytes-b", "input-bytes-missing", "settings-b2",
    "settings-same-meaning", "settings-512mb", "settings-512m", "settings-malformed-size",
    "settings-bare-number",
    # Slice 011's vectors (tasks.md T004; EFF-01 to EFF-06).
    "efficiency-e", "efficiency-e2", "efficiency-e3", "efficiency-no-cpu", "efficiency-cpu-incomplete",
    "efficiency-no-end", "efficiency-no-spill", "efficiency-extreme",
]

TEXT_GOLDENS = ["idle", "baseline-b", "variant-r", "variant-m", "stage-retry",
                "shuffle-read-tail", "failed-attempts-cost", "wall-time-untimed", "efficiency-e"]

EXIT_FOR_STATUS = {"complete": 0, "partial": 4}


def oracle_top(path, n):
    proc = subprocess.run(
        [sys.executable, "-I", os.path.join(harness.ORACLE, "reduce.py"), "analyse", "--top", str(n), "--", path],
        stdout=subprocess.PIPE, check=True)
    return harness.compact(json.loads(proc.stdout))


def emitted_codes(document):
    codes = {w["code"] for w in document.get("warnings", [])}
    result = document.get("result") or {}
    codes |= {f["code"] for f in result.get("findings", [])}
    if document.get("error"):
        codes.add(document["error"]["code"])
    return codes


def main():
    suite = harness.Suite("test_vectors")
    known = registry_codes()
    for name in US1_VECTORS:
        path = harness.vector_input(name)
        want = harness.expectation(name)
        run = harness.run(["analyse", "--json", path])
        suite.equal("%s stdout" % name, run.out.decode("utf-8", "replace"), harness.compact(want).decode())
        suite.equal("%s stderr" % name, run.err, b"")
        suite.equal("%s exit" % name, run.code, EXIT_FOR_STATUS.get(want["status"], 3))
        try:
            got = json.loads(run.out)
            unknown = emitted_codes(got) - known
            suite.check("%s codes registered" % name, not unknown, sorted(unknown))
        except ValueError:
            suite.check("%s stdout is JSON" % name, False, run.out[:200])
    for name in ["many-stages", "baseline-b"]:
        path = harness.vector_input(name)
        for n in (1, 100):
            run = harness.run(["analyse", "--json", "--top", str(n), path])
            suite.equal("%s --top %d" % (name, n), run.out, oracle_top(path, n))
    for name in TEXT_GOLDENS:
        golden = os.path.join(HERE, "text", name + ".txt")
        if not os.path.exists(golden):
            suite.check("%s text golden exists" % name, False, golden)
            continue
        with open(golden, "rb") as f:
            want_text = f.read()
        run = harness.run(["analyse", harness.vector_input(name)])
        suite.equal("%s text" % name, run.out.decode("utf-8", "replace"), want_text.decode("utf-8"))
        suite.equal("%s text stderr" % name, run.err, b"")
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
