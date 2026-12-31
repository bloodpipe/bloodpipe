#!/usr/bin/env python3
"""Inventory ceilings (task T031; slice 002 spec LIM-04, INV-11, SO-13).

10,001 one-line event files give RESOURCE_LIMIT, exit 6, before any record,
and 10,000 are read; a directory of 32,769 entries gives RESOURCE_LIMIT.
Expected values: brief section 13's ceilings (10,000 segments) and the
provisional directory-entry ceiling (32,768) of 002 data-model.md Limits;
the report of the 10,000-segment set comes from the reference reducer. No
scratch directory may be left behind.
"""

import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

import harness  # noqa: E402

LINE = b'{"Event":"com.example.synthetic.CustomEvent","Payload":{"Count":1}}\n'
APP_START = b'{"Event":"SparkListenerApplicationStart","App Name":"synthetic","App ID":"app-limits","Timestamp":1000,"User":"synthetic"}\n'
APP_END = b'{"Event":"SparkListenerApplicationEnd","Timestamp":2000}\n'


def make_set(d, segments, extra_hidden=0):
    os.makedirs(d)
    for k in range(1, segments + 1):
        body = APP_START if k == 1 else APP_END if k == segments else LINE
        with open(os.path.join(d, "events_%d_app-limits" % k), "wb") as f:
            f.write(body)
    open(os.path.join(d, "appstatus_app-limits"), "wb").close()
    for k in range(extra_hidden):
        open(os.path.join(d, ".hidden-%d" % k), "wb").close()


def main():
    suite = harness.Suite("test_inventory_limits")
    out = os.path.join(harness.OUT, "inventory-limits")
    tmp = os.path.join(out, "tmp")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(tmp)
    env = harness.base_env()
    env["TMPDIR"] = tmp
    limit = harness.compact(harness.error_envelope("RESOURCE_LIMIT"))

    ok = os.path.join(out, "segments-10000")
    make_set(ok, 10000)
    run = harness.run(["analyse", "--json", "--", ok], env=env)
    want = subprocess.run([sys.executable, "-I", os.path.join(harness.ORACLE, "reduce.py"), "analyse", "--", ok],
                          stdout=subprocess.PIPE, check=True).stdout
    suite.equal("10,000 segments are read", run.out, harness.compact(json.loads(want)))
    suite.equal("10,000 segments: segments", json.loads(run.out)["result"]["source"]["segments"], 10000)

    over = os.path.join(out, "segments-10001")
    make_set(over, 10001)
    run = harness.run(["analyse", "--json", "--", over], env=env)
    suite.equal("10,001 segments: RESOURCE_LIMIT", run.out, limit)
    suite.equal("10,001 segments: exit 6", run.code, 6)

    entries = os.path.join(out, "entries-32769")
    make_set(entries, 2, extra_hidden=32769 - 3)
    run = harness.run(["analyse", "--json", "--", entries], env=env)
    suite.equal("32,769 entries: RESOURCE_LIMIT", run.out, limit)
    suite.equal("32,769 entries: exit 6", run.code, 6)
    os.remove(os.path.join(entries, ".hidden-0"))
    run = harness.run(["analyse", "--json", "--", entries], env=env)
    suite.equal("32,768 entries are listed", json.loads(run.out)["status"], "complete")

    suite.equal("no scratch directory left", [n for n in os.listdir(tmp) if n.startswith("bloodpipe-")], [])
    shutil.rmtree(out, ignore_errors=True)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
