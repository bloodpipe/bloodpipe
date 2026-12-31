#!/usr/bin/env python3
"""A stub of spark_log_parser's command line for bench/run_tests.py (slice 004 T035). Never measured.

Writes `parsed-<log name>.json` into the result directory with the same top-level
shape as the real parser, built from the generated case's expected.json.

Usage: stub_ref_parser.py MODE -l LOG -r RESULT_DIR   (MODE: jobs-only or none)
"""

import json
import os
import sys


def main(argv):
    mode = argv[0]
    log = argv[argv.index("-l") + 1]
    res = argv[argv.index("-r") + 1]
    d = os.path.dirname(os.path.abspath(log))
    while not os.path.exists(os.path.join(d, "expected.json")):
        d = os.path.dirname(d)
    exp = json.load(open(os.path.join(d, "expected.json")))
    t = exp["totals"]
    jobs = t["jobs"] if mode == "jobs-only" else t["jobs"] + 5
    out = {"jobData": {"job_id": list(range(jobs))}, "stageData": {"stage_id": [0]},
           "taskData": {"task_id": list(range(t["terminal_attempts"] - 1))}, "metadata": {}}
    os.makedirs(res, exist_ok=True)
    with open(os.path.join(res, "parsed-%s.json" % os.path.basename(log)), "w") as f:
        json.dump(out, f)
    print("--Result saved to: %s" % res)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
