#!/usr/bin/env python3
"""`tests/run.py --report OUT` writes a machine-readable test report (PUB-01 source; research R52).

Runs tests/run.py on a two-suite subset: one suite that passes and one that
fails, both written to a temporary directory so the check needs no binary.
The report must list each suite ID with `pass` or `fail`, the commit, the
platform and the date, and must hold no absolute path. A `--local` run marks
the report `local` and lists the local-only suites only.
"""

import datetime
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(HERE)
ROOT = os.path.dirname(TESTS)
RUN = os.path.join(TESTS, "run.py")


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


def run(args):
    return subprocess.run([sys.executable, "-I", RUN] + args, cwd=ROOT,
                          capture_output=True, text=True, timeout=600)


def main():
    with tempfile.TemporaryDirectory(prefix="test-report-") as tmp:
        good = os.path.join(tmp, "good_suite.py")
        bad = os.path.join(tmp, "bad_suite.py")
        with open(good, "w") as f:
            f.write("import sys\nsys.exit(0)\n")
        with open(bad, "w") as f:
            f.write("import sys\nprint('expected failure')\nsys.exit(1)\n")
        out = os.path.join(tmp, "report.json")
        p = run(["--suite", good, "--suite", bad, "--report", out])
        if p.returncode != 1:
            fail("a run with a failing suite must exit 1, got %d: %s" % (p.returncode, p.stderr[-400:]))
        if not os.path.exists(out):
            fail("--report did not write %s" % out)
        rep = json.load(open(out))
        for key in ("format", "commit", "platform", "date", "suites"):
            if key not in rep:
                fail("report has no %r" % key)
        if not isinstance(rep["commit"], str) or len(rep["commit"]) < 7:
            fail("commit %r is not a git commit" % rep["commit"])
        if rep["platform"] not in ("macos-arm64", "macos-x86_64", "linux-x86_64", "linux-arm64"):
            fail("platform %r is not one of the named platforms" % rep["platform"])
        try:
            datetime.date.fromisoformat(rep["date"])
        except (TypeError, ValueError):
            fail("date %r is not an ISO date" % rep["date"])
        got = {s["id"]: s["result"] for s in rep["suites"]}
        want = {"good_suite.py": "pass", "bad_suite.py": "fail"}
        if got != want:
            fail("suites %r, want %r" % (got, want))
        text = json.dumps(rep)
        for private in (tmp, os.path.expanduser("~"), ROOT):
            if private in text:
                fail("report holds a host path")
        if rep.get("local") is not False:
            fail("a default run must be marked local: false")

        # --local runs the local-only suites only and marks the report.
        p = run(["--local", "--list"])
        if p.returncode != 0:
            fail("--local --list exits %d: %s" % (p.returncode, p.stderr[-400:]))
        local = [l for l in p.stdout.splitlines() if l.strip()]
        p = run(["--list"])
        default = [l for l in p.stdout.splitlines() if l.strip()]
        if set(local) & set(default):
            fail("a suite is listed both as local-only and in the default run: %s" % sorted(set(local) & set(default)))
        out2 = os.path.join(tmp, "report-local.json")
        p = run(["--local", "--suite", good, "--report", out2])
        if p.returncode != 0:
            fail("--local with a passing suite exits %d" % p.returncode)
        rep2 = json.load(open(out2))
        if rep2.get("local") is not True:
            fail("a --local report must be marked local: true")
    print("ok: tests/run.py --report")
    return 0


if __name__ == "__main__":
    sys.exit(main())
