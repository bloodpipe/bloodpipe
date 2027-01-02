#!/usr/bin/env python3
"""A stub Bloodpipe binary for bench/run_tests.py (slice 004 T031). Never measured.

Answers `analyse PATH --json` from the generated case's expected.json and
`api PATH QUERY` from the History Server reference answers the harness saved,
both found from PATH, so bench/run.py's validation applies unchanged.

Usage (from a test wrapper script):
    stub_bloodpipe.py MODE analyse PATH --json
    stub_bloodpipe.py MODE api PATH QUERY
    stub_bloodpipe.py MODE diff BASE CANDIDATE --json

Modes: ok; wrong (analyse reports one task too few); flaky (the output differs
on every call); limit (exit 6 with RESOURCE_LIMIT); limit-dirty (the same,
leaving a file in TMPDIR); crash (exit 134); partial (a partial
report, exit 4, for any input).
"""

import json
import os
import sys
import time


def case_root(path):
    d = os.path.abspath(path)
    while d != "/":
        if os.path.exists(os.path.join(d, "expected.json")):
            return d
        d = os.path.dirname(d)
    sys.exit("stub: no expected.json above %s" % path)


def main(argv):
    mode, cmd, rest = argv[0], argv[1], argv[2:]
    ballast = bytearray(8 * 2**20)
    for k in range(0, len(ballast), 4096):
        ballast[k] = 1
    if mode in ("limit", "limit-dirty"):
        if mode == "limit-dirty":
            open(os.path.join(os.environ.get("TMPDIR", "/tmp"), "left-behind"), "w").write("x" * 100)
        sys.stdout.write(json.dumps({"status": "error", "code": "RESOURCE_LIMIT"}) + "\n")
        sys.stderr.write("bloodpipe: RESOURCE_LIMIT: more than 10000000 task attempts\n")
        return 6
    if mode == "crash":
        return 134
    if mode == "partial":
        sys.stdout.write(json.dumps({"status": "partial", "result": {}}) + "\n")
        return 4
    root = case_root(rest[0])
    exp = json.load(open(os.path.join(root, "expected.json")))
    if cmd == "analyse":
        t = exp["totals"]
        out = {"status": "complete", "result": {
            "tasks": {"success": t["complete"] - (1 if mode == "wrong" else 0), "killed": t["killed"],
                      "failed": t["failed"], "other": 0, "speculative": t.get("speculative", 0)},
            "jobs": {"succeeded": t["jobs"] - t["failed_jobs"], "failed": t["failed_jobs"]}}}
        if mode == "flaky":
            out["nonce"] = time.monotonic_ns()
        sys.stdout.write(json.dumps(out, sort_keys=True) + "\n")
        return 0
    if cmd == "api":
        bench_out = os.path.dirname(os.path.dirname(root))
        case = os.path.basename(root)
        ans = None
        for v in ("plain", "zstd", "rolling"):
            p = os.path.join(bench_out, "answers", "%s-%s.json" % (case, v))
            if os.path.exists(p):
                ans = json.load(open(p))
                break
        for q in ans["answers"].values():
            if q["path"] == rest[1]:
                sys.stdout.write(q["canonical"])
                return 0
        return 2
    if cmd == "diff":
        sys.stdout.write(json.dumps({"status": "complete", "comparison": {}}) + "\n")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
