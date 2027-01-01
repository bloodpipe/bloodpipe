#!/usr/bin/env python3
"""JSON and text goldens for `diff` (spec CMP-01 to CMP-12, CLI-13, CLI-14, FR-08.9; SC-02, SC-04, SO-20, SO-21; AC-06; V06, V13).

For every pair in oracle/diffs/, every run oracle/check.py's `diff_runs`
lists (tolerant, `--strict`, and each view or usage error) is made with
`./bloodpipe diff`: stdout must equal the hand-written envelope, compact and
followed by LF (or be empty where the expectation is none), stderr must be
empty in JSON mode, and the exit code must be the expected one. Text mode is
compared with the hand-derived goldens in tests/golden/text/. Summary sizes
are printed and checked against SO-21; the constructed worst cases at the
schema maxima, which no input can produce through the command line, are the
test "constructed worst cases of diff --summary stay within 6,144 bytes" in
compare/diff_tests.blood (3,958 bytes complete, 3,758 inconclusive). Expected values come only from
oracle/ and the slice 003 contracts, never from Bloodpipe.
"""

import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "contract"))

import harness  # noqa: E402
from test_registry import registry_codes  # noqa: E402

TEXT = os.path.join(HERE, "text")

# (golden, baseline vector, candidate vector, extra args).
TEXT_GOLDENS = [
    ("diff-b-vs-c.txt", "baseline-b", "candidate-c", []),
    ("diff-b-vs-truncated.txt", "baseline-b", "truncated-last", []),
    ("diff-version-changed.txt", "tested-version", "untested-version", []),
    ("diff-settings-changed.txt", "settings", "settings-b2", []),
    ("diff-summary-b-vs-c.txt", "baseline-b", "candidate-c", ["--summary"]),
    ("diff-efficiency-input-doubled.txt", "efficiency-e", "efficiency-e2", []),
    ("diff-efficiency-partial.txt", "efficiency-e", "efficiency-no-end", []),
]

SUMMARY_CEILING = 6144
SUMMARY_MEDIAN = 1152


def codes_in(document):
    codes = set()
    if not isinstance(document, dict):
        return codes
    for w in document.get("warnings", []):
        codes.add(w["code"])
    if document.get("error"):
        codes.add(document["error"]["code"])
    result = document.get("result") or {}
    for code in result.get("reasons", []):
        codes.add(code)
    for side in ("baseline", "candidate"):
        part = result.get(side) or {}
        for f in part.get("findings", []):
            codes.add(f["code"])
    for d in (result.get("deltas") or {}).values():
        if d.get("reason"):
            codes.add(d["reason"])
    return codes


def main():
    suite = harness.Suite("test_diffs")
    known = registry_codes()
    sizes = []
    for name in harness.diff_names():
        for run_spec in harness.diff_runs(name):
            label = "%s [%s]" % (name, run_spec["label"])
            run = harness.diff(run_spec["args"])
            want = run_spec["expect"]
            if want is None:
                suite.equal(label + " stdout empty", run.out, b"")
                suite.check(label + " usage on stderr", run.err.startswith(b"bloodpipe: ")
                            and b"Run 'bloodpipe diff --help' for usage." in run.err, run.err)
            else:
                suite.equal(label + " stdout", run.out, harness.compact(want))
                suite.equal(label + " stderr", run.err, b"")
                unknown = codes_in(want) - known
                suite.check(label + " codes registered", not unknown, sorted(unknown))
            suite.equal(label + " exit", run.code, run_spec["exit"])
            if "--summary" in run_spec["args"] and want is not None and want.get("status") != "error":
                size = len(run.out)
                sizes.append(size)
                print("summary size %s: %d bytes" % (name, size))
                suite.check(label + " within %d bytes" % SUMMARY_CEILING, size <= SUMMARY_CEILING, size)

    if sizes:
        median = statistics.median(sizes)
        print("summary median over %d pairs: %s bytes" % (len(sizes), median))
        suite.check("summary median at most %d bytes" % SUMMARY_MEDIAN, median <= SUMMARY_MEDIAN, median)

    # The contract examples, byte for byte (spec US4 scenarios 6, 10 and 12; US5 scenario 3).
    b = harness.vector_input("baseline-b")
    c = harness.vector_input("candidate-c")
    missing = os.path.join(harness.OUT, "does-not-exist.jsonl")
    examples = [
        ("diff-summary-b-vs-c.json", ["--summary", "--json", b, c], 0),
        ("diff-usage.json", ["--json", b], 2),
        ("diff-baseline-no-usable-events.json", ["--json", harness.vector_input("empty"), missing], 3),
        ("diff-strict-candidate-truncated-record.json", ["--json", "--strict", b, harness.vector_input("truncated-last")], 3),
    ]
    for filename, args, code in examples:
        text = harness.example_003(filename)
        run = harness.diff(args)
        suite.equal("example %s" % filename, run.out, text)
        suite.equal("example %s exit" % filename, run.code, code)

    # A fatal baseline ends the run before the candidate is opened: a missing
    # candidate would otherwise be reported (spec CMP-10).
    run = harness.diff(["--json", harness.vector_input("empty"), missing])
    suite.check("baseline error wins and names the baseline", b'"side":"baseline"' in run.out, run.out)

    for golden, base, cand, extra in TEXT_GOLDENS:
        with open(os.path.join(TEXT, golden), "rb") as f:
            want = f.read()
        run = harness.diff(extra + [harness.vector_input(base), harness.vector_input(cand)])
        suite.equal("text %s" % golden, run.out, want)
        suite.equal("text %s stderr" % golden, run.err, b"")

    # SO-20 and V13: on B against C no line outside the two stage sections and
    # the findings sections names stage 7.
    run = harness.diff([b, c])
    section = None
    for line in run.out.decode("utf-8").splitlines():
        if line.endswith("stage attempts: 1 shown of 1, longest first") or line.endswith("findings: 2"):
            section = "stages"
            continue
        if not line.startswith("  "):
            section = None
        if section is None:
            suite.check("no stage 7 attribution: %r" % line, "stage 7" not in line, line)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
