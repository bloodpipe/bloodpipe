#!/usr/bin/env python3
"""`bloodpipe api` ceilings and arithmetic refusals (task T056; API-09; research R9, R20).

Always: a line above 16 MiB and a JSON value nested beyond depth 128 give
RESOURCE_LIMIT, exit 6; the fraction, value-above-2^63 and total-above-2^63
synthetic cases give ARITHMETIC_OVERFLOW, exit 6, with `api`'s message; each
with no stdout byte and no scratch directory left behind.

Scheduled (BLOODPIPE_SCHEDULED=1, or --scheduled): every count ceiling at its
real value, with gen_large.py logs one past it: 100,001 jobs, 100,001 stage
attempts, 100,001 executors, 10,000,001 task starts and 10,000,001 task ends.

Oracle: brief section 13, ADR 0009 and specs/001b-api/contracts/registry.md.

Usage:
    python3 -I tests/api/test_ceilings.py [--scheduled]
"""

import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib  # noqa: E402
import gen_large  # noqa: E402

LIMIT = b"bloodpipe: RESOURCE_LIMIT: A resource limit was reached; reduce the input or change the documented build limits.\n"
OVERFLOW = (b"bloodpipe: ARITHMETIC_OVERFLOW: A value in the input is outside the exact range Bloodpipe supports, "
            b"or would be converted with loss; no answer was given.\n")
START = {"Event": "SparkListenerApplicationStart", "App Name": "c", "App ID": "app-ceiling", "Timestamp": 1, "User": "u"}


def line(ev):
    return json.dumps(ev, separators=(",", ":")).encode() + b"\n"


# A route that loads in full scope (contracts/engine.md `load_scope`): since
# slice 014, `/applications` replays only the listing's lines, so the faults
# these cases carry on other lines would not refuse it. Every case here is
# refused during the load, so which application it names does not matter.
FULL = "/applications/any/environment"


def refuse(path, want, tmp, failures, what):
    env = lib.base_env({"TMPDIR": tmp})
    r = lib.api([path, FULL], env=env, timeout=7200)
    if not (r.code == 6 and r.out == b"" and r.err == want):
        failures.append("%s: %r" % (what, r))
    left = os.listdir(tmp)
    if left:
        failures.append("%s: scratch left %r" % (what, left))


def staged(input_id):
    check = lib._check_module()
    man, _resp, _blob = check.load_golden(os.path.join(lib.COMMITTED, input_id))
    logdir, err = check.stage(man)
    if err:
        raise SystemExit("%s: %s" % (input_id, err))
    return os.path.join(logdir, man["staged_log_directory"][0]["name"])


def main(argv):
    lib.binary()
    failures = []
    scheduled = "--scheduled" in argv or os.environ.get("BLOODPIPE_SCHEDULED") == "1"
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
        tmp = os.path.join(d, "tmp")
        os.mkdir(tmp)
        big = os.path.join(d, "long-line")
        with open(big, "wb") as f:
            f.write(line(START))
            f.write(b'{"Event":"org.example.Unknown","pad":"' + b"a" * (16 * 1024 * 1024) + b'"}\n')
            f.write(line({"Event": "SparkListenerApplicationEnd", "Timestamp": 2}))
        refuse(big, LIMIT, tmp, failures, "a line above 16 MiB")
        deep = os.path.join(d, "deep")
        with open(deep, "wb") as f:
            f.write(line(START))
            f.write(b'{"Event":"org.example.Unknown","x":' + b"[" * 128 + b"]" * 128 + b"}\n")
        refuse(deep, LIMIT, tmp, failures, "depth 129")
        for case in ("synthetic-number-fraction", "synthetic-value-above-2p63", "synthetic-total-above-2p63"):
            refuse(staged(case), OVERFLOW, tmp, failures, case)
        refuse(staged("synthetic-sql-plan-deep"), LIMIT, tmp, failures, "synthetic-sql-plan-deep")
        if scheduled:
            for shape, n in (("jobs", 100_001), ("stages", 100_001), ("executors", 100_001),
                             ("task-starts", 10_000_001), ("task-ends", 10_000_001)):
                path = gen_large.generate(shape, n)
                refuse(path, LIMIT, tmp, failures, "%s %d" % (shape, n))
                os.remove(path)
        else:
            print("the count ceilings at their real values run when scheduled")
    for f in failures:
        print("FAIL " + f)
    if failures:
        return 1
    print("ok every ceiling and arithmetic refusal")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
