#!/usr/bin/env python3
"""The job and stage-attempt ceilings at their real values (LIM-01; SO-03).

Generates into tests/.out/ a log with 100,000 distinct job IDs and one with
100,001, and a log with 100,000 stage attempts and one with 100,001. Every job
starts and ends with JobSucceeded and every stage attempt is submitted and
completed, inside one application start and end. The first of each pair must
be complete with exit 0; the second must give RESOURCE_LIMIT with exit 6: the
JSON error envelope with --json, nothing on stdout in text mode. No
bloodpipe-* directory may be left under the test TMPDIR.
"""

import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

import harness  # noqa: E402

CEILING = 100_000


def write_log(path, jobs, stages):
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps({"Event": "SparkListenerApplicationStart", "App ID": "app-ceiling",
                            "Timestamp": 1000}) + "\n")
        for j in range(jobs):
            f.write('{"Event":"SparkListenerJobStart","Job ID":%d,"Submission Time":1001,"Stage IDs":[]}\n' % j)
            f.write('{"Event":"SparkListenerJobEnd","Job ID":%d,"Completion Time":1002,'
                    '"Job Result":{"Result":"JobSucceeded"}}\n' % j)
        for s in range(stages):
            info = '"Stage Info":{"Stage ID":%d,"Stage Attempt ID":0,"Submission Time":1001' % s
            f.write('{"Event":"SparkListenerStageSubmitted",%s}}\n' % info)
            f.write('{"Event":"SparkListenerStageCompleted",%s,"Completion Time":1002}}\n' % info)
        f.write(json.dumps({"Event": "SparkListenerApplicationEnd", "Timestamp": 2000}) + "\n")


def main():
    suite = harness.Suite("test_ceilings")
    out = os.path.join(harness.OUT, "ceilings")
    tmp = os.path.join(out, "tmp")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(tmp)
    env = harness.base_env()
    env["TMPDIR"] = tmp
    limit = harness.error_envelope("RESOURCE_LIMIT")
    for kind in ("jobs", "stages"):
        at = os.path.join(out, "%s-at.jsonl" % kind)
        over = os.path.join(out, "%s-over.jsonl" % kind)
        n_at = (CEILING, 0) if kind == "jobs" else (0, CEILING)
        n_over = (CEILING + 1, 0) if kind == "jobs" else (0, CEILING + 1)
        write_log(at, *n_at)
        write_log(over, *n_over)
        ok = harness.run(["analyse", "--json", at], env=env)
        try:
            doc = json.loads(ok.out)
            suite.equal("%s at the ceiling: status" % kind, doc["status"], "complete")
            count = doc["result"]["jobs"]["succeeded"] if kind == "jobs" else doc["result"]["stage_count"]
            suite.equal("%s at the ceiling: count" % kind, count, CEILING)
        except (ValueError, KeyError, TypeError):
            suite.check("%s at the ceiling: JSON" % kind, False, ok.out[:200])
        suite.equal("%s at the ceiling: exit" % kind, ok.code, 0)
        js = harness.run(["analyse", "--json", over], env=env)
        suite.equal("%s over: envelope" % kind, js.out, harness.compact(limit))
        suite.equal("%s over: exit" % kind, js.code, 6)
        text = harness.run(["analyse", over], env=env)
        suite.equal("%s over, text: stdout" % kind, text.out, b"")
        suite.equal("%s over, text: stderr" % kind, text.err,
                    ("bloodpipe: RESOURCE_LIMIT: %s\n" % limit["error"]["message"]).encode())
        suite.equal("%s over, text: exit" % kind, text.code, 6)
    left = [n for n in os.listdir(tmp) if n.startswith("bloodpipe-")]
    suite.equal("no scratch directory left", left, [])
    shutil.rmtree(out, ignore_errors=True)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
