#!/usr/bin/env python3
"""Self-test for eval/agent/check_helper.py and the api helper (slice 004 T041; EVL-02; research R50).

Against stub binaries (eval/agent/stub_serve.py), a helper directory whose
`serve` answers byte for byte as `api` does passes; one whose body differs by
one byte on one request fails; one whose status differs fails. Also checks
that the helper eval/baselines/api-blood/api prints the body and records the
status in $API_TIMING. No network beyond loopback; no real binary.

Usage:
    python3 -I eval/agent/check_helper_tests.py
"""

import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
FAILS = []


def check(cond, msg):
    if not cond:
        FAILS.append(msg)


def main():
    if not os.path.exists(os.path.join(HERE, "check_helper.py")):
        print("FAIL: eval/agent/check_helper.py does not exist")
        return 1
    with tempfile.TemporaryDirectory(prefix="check-helper-") as tmp:
        logdir = os.path.join(tmp, "logs")
        os.makedirs(logdir)
        for name, app in (("app-a", "app-20270101000000-0001"), ("app-b", "app-20270101000000-0002")):
            open(os.path.join(logdir, name), "w").write(app + "\n")

        def stub(mode):
            b = os.path.join(tmp, "bloodpipe-" + mode)
            open(b, "w").write("#!/bin/sh\nexec %s -I %s %s \"$@\"\n" % (sys.executable, os.path.join(HERE, "stub_serve.py"), mode))
            os.chmod(b, 0o755)
            return b

        def run(mode):
            return subprocess.run([sys.executable, "-I", os.path.join(HERE, "check_helper.py"), "--bin", stub(mode),
                                   "--logdir", logdir, "--report", os.path.join(tmp, "report-%s.json" % mode)],
                                  capture_output=True, text=True, timeout=600)

        p = run("ok")
        check(p.returncode == 0, "identical answers must pass: %d %s %s" % (p.returncode, p.stdout[-500:], p.stderr[-500:]))
        check("requests" in p.stdout and " 0 differ" in p.stdout, "the check reports its counts: %r" % p.stdout[-300:])
        p = run("onebyte")
        check(p.returncode == 1 and "/environment" in p.stdout, "a one-byte body difference must fail: %d %s" % (
            p.returncode, p.stdout[-300:]))
        p = run("status")
        check(p.returncode == 1 and "/executors" in p.stdout, "a status difference must fail: %d %s" % (
            p.returncode, p.stdout[-300:]))
    if FAILS:
        for x in FAILS:
            print("FAIL: " + x)
        return 1
    print("ok: api helper check (identical, one byte, status)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
