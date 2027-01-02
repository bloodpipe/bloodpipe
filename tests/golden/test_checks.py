#!/usr/bin/env python3
"""JSON and text goldens for `check` (slice 005 spec CHK-01 to CHK-11, POL-01 to POL-15; AC-07; SC-04; SO-50, SO-53; V06, V13).

For every pair in oracle/checks/, every run oracle/check.py's `check_runs`
lists (tolerant, `--strict`, and each view or usage error) is made with
`./bloodpipe check`: stdout must equal the hand-written envelope, compact and
followed by LF (or be empty where the expectation is none), stderr must be
empty in JSON mode, and the exit code must be the expected one. Text mode is
compared with the hand-derived goldens in tests/golden/text/. Every
`--summary` size is printed and must be at most 8,192 bytes (CHK-05); the
worst case, which no input reaches through the command line, is bounded here
as slice 003's proven `diff --summary` ceiling (6,144 bytes, SO-21) plus the
largest `policy` object the schema allows. Expected values come only from
oracle/ and the slice 005 contracts, never from Bloodpipe.
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "contract"))

import harness  # noqa: E402
from test_registry import registry_codes  # noqa: E402

TEXT = os.path.join(HERE, "text")
SUMMARY_CEILING = 8192
DIFF_SUMMARY_CEILING = 6144

# (golden, baseline vector, candidate vector, args).
TEXT_GOLDENS = [
    ("check-b-vs-c.txt", "baseline-b", "candidate-c", ["--comparable", "--max-runtime-increase-pct", "10"]),
    ("check-summary-not-asserted.txt", "baseline-b", "candidate-c",
     ["--summary", "--max-runtime-increase-pct", "10", "--max-stage-covered-increase-pct", "0"]),
]


def codes_in(document):
    codes = set()
    if not isinstance(document, dict):
        return codes
    for w in document.get("warnings", []):
        codes.add(w["code"])
    if document.get("error"):
        codes.add(document["error"]["code"])
    policy = (document.get("result") or {}).get("policy") or {}
    codes.update(policy.get("reasons", []))
    for x in policy.get("limits", []):
        if x.get("reason"):
            codes.add(x["reason"])
    return codes


def largest_policy():
    """The largest `policy` any input can produce under brief section 13's
    ceilings (at most 10,000,000 task attempts; u64 timestamps and counters):
    every global reason, and all five limits at their longest values. Wall
    times are u64 milliseconds (20 digits); a disk spill total is at most
    10,000,000 x (2^64 - 1) (28 digits); failed attempts at most 10,000,000.
    A percentage is at most 100 x the figure over a baseline of 1, or -100.00."""
    reasons = ["COMPARABLE_NOT_ASSERTED", "FAILED_JOB", "INPUT_BYTES_CHANGED", "NO_SUCCESSFUL_JOB", "PARTIAL_INPUT",
               "SETTINGS_CHANGED", "SOURCE_CHANGED", "VERSION_CHANGED", "ZERO_BASELINE"]
    u64 = str(2 ** 64 - 1)
    spill = str(10_000_000 * (2 ** 64 - 1))
    fails = str(10_000_000)

    def limit(name, figure, value, big):
        return {"name": name, "figure": figure, "limit": value, "before": big, "after": big, "absolute": big,
                "percent": str(100 * int(big)) + ".00", "verdict": "inconclusive", "reason": "UNTIMED_INTERVALS"}

    limits = [limit("max_runtime_increase_pct", "runtime_ms", "10000.00", u64),
              limit("max_stage_covered_increase_pct", "wall_time.stage_covered_ms", "10000.00", u64),
              limit("max_disk_spill_increase_pct", "metrics.disk_spill_bytes", "10000.00", spill),
              limit("max_disk_spill_increase_bytes", "metrics.disk_spill_bytes", u64, spill),
              limit("max_failed_attempts_increase", "tasks.failed", u64, fails)]
    return {"comparable": False, "verdict": "inconclusive", "reasons": reasons,
            "max_runtime_increase_pct": "10000.00", "limits": limits}


def main():
    suite = harness.Suite("test_checks")
    known = registry_codes()
    sizes = []
    for name in harness.check_names():
        for run_spec in harness.check_runs(name):
            label = "%s [%s]" % (name, run_spec["label"])
            run = harness.check(run_spec["args"])
            want = run_spec["expect"]
            if want is None:
                suite.equal(label + " stdout empty", run.out, b"")
                suite.check(label + " usage on stderr", run.err.startswith(b"bloodpipe: ")
                            and b"Run 'bloodpipe check --help' for usage." in run.err, run.err)
            else:
                suite.equal(label + " stdout", run.out, harness.compact(want))
                suite.equal(label + " stderr", run.err, b"")
                unknown = codes_in(want) - known
                suite.check(label + " codes are registered", not unknown, unknown)
                if "--summary" in run_spec["args"] and want["status"] != "error":
                    sizes.append((len(run.out), name))
                    suite.check(label + " summary within 8,192 bytes", len(run.out) <= SUMMARY_CEILING, len(run.out))
            if "expect_file" in run_spec:
                with open(run_spec["expect_file"], "rb") as f:
                    suite.equal(label + " bytes equal the contract example", run.out, f.read())
            suite.equal(label + " exit", run.code, run_spec["exit"])
    print("check summaries: %s" % ", ".join("%s %d" % (n, s) for s, n in sizes))
    worst = DIFF_SUMMARY_CEILING + len(',"policy":') + len(json.dumps(largest_policy(), separators=(",", ":")))
    print("check summary bound: %d bytes (diff summary ceiling %d plus the largest policy)" % (worst, DIFF_SUMMARY_CEILING))
    suite.check("the worst-case check summary stays within 8,192 bytes", worst <= SUMMARY_CEILING, worst)

    for golden, base, cand, args in TEXT_GOLDENS:
        run = harness.check(args + ["--", harness.vector_input(base), harness.vector_input(cand)])
        with open(os.path.join(TEXT, golden), "rb") as f:
            suite.equal("text %s" % golden, run.out, f.read())
        suite.equal("text %s stderr" % golden, run.err, b"")
        for env in ({"LC_ALL": "C", "TZ": "UTC", "COLUMNS": "40"}, {"LC_ALL": "en_US.UTF-8", "TZ": "Asia/Kolkata", "COLUMNS": "200"}):
            again = harness.check(args + ["--", harness.vector_input(base), harness.vector_input(cand)],
                                  env=dict(harness.base_env(), **env))
            suite.equal("text %s under %s" % (golden, env["TZ"]), again.out, run.out)
    # V13: the text puts B against C's increase outside every stage and names no stage as its cause.
    run = harness.check(TEXT_GOLDENS[0][3] + ["--", harness.vector_input("baseline-b"), harness.vector_input("candidate-c")])
    text = run.out.decode("utf-8")
    suite.check("V13: stage-covered time is unchanged in the text", "stage-covered time: 9.00 s -> 9.00 s, 0 ms (0.00%)" in text, text[:400])
    suite.check("V13: no line attributes the change to stage 7",
                not any("stage 7" in line and ("+" in line or "breach" in line) for line in text.splitlines()), text)
    suite.equal("check --help exits 0", harness.run(["check", "--help"]).code, 0)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
