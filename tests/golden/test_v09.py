#!/usr/bin/env python3
"""V09 reconciliation (tasks T037 and T051; slice 002 spec SO-11; research R18).

For every FX1 capture with a committed History Server golden, compares
`analyse --json --top 100`'s comparable fields with the golden's `/jobs` and
`/stages` bodies (the pinned History Server 4.1.4's own answers):

* job outcomes (`SUCCEEDED`, `FAILED`, other);
* stage attempts the log has events for, with their outcomes (`COMPLETE`
  succeeded, `FAILED` failed, `ACTIVE` unresolved);
* task counts per stage attempt (complete, failed, killed);
* per-stage-attempt totals: executor run time, JVM GC time, input bytes,
  shuffle read (local plus remote), shuffle write, disk and memory spill.

Every difference must be listed, with its semantic reason, in
eval/results/002-v09.md's table of accepted differences (keyed by capture,
field and reason). The table is written by reading the differences this test
prints, never by editing a golden or the expectation.
"""

import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

import harness  # noqa: E402

GOLDENS = os.path.join(harness.ROOT, "goldens", "shs-4.1.4")
RESULTS = os.path.join(harness.ROOT, "eval", "results", "002-v09.md")
sys.path.insert(0, os.path.join(harness.ROOT, "goldens"))

METRICS = [("executor_run_ms", ["executorRunTime"]), ("jvm_gc_ms", ["jvmGcTime"]),
           ("input_bytes", ["inputBytes"]), ("shuffle_read_bytes", ["shuffleLocalBytesRead", "shuffleRemoteBytesRead"]),
           ("shuffle_write_bytes", ["shuffleWriteBytes"]), ("disk_spill_bytes", ["diskBytesSpilled"]),
           ("memory_spill_bytes", ["memoryBytesSpilled"])]
OUTCOME = {"COMPLETE": "succeeded", "FAILED": "failed", "ACTIVE": "unresolved"}


def golden_bodies(case):
    import check as gcheck
    d = os.path.join(GOLDENS, case)
    _, resp, blob = gcheck.load_golden(d)
    out = {}
    for ent in resp:
        path = ent["path"]
        if ent["status"] == 200 and re.fullmatch(r"/applications/[^/]+(/\d+)?/(jobs|stages)", path):
            out[path.rsplit("/", 1)[1]] = json.loads(gcheck.read_body(blob, ent, None))
    return out


def accepted():
    """(case, field) pairs the results file lists with a reason."""
    if not os.path.exists(RESULTS):
        return set()
    pairs = set()
    for line in open(RESULTS, encoding="utf-8"):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 3 and cells[0].startswith("`fx1-") and cells[2]:
            pairs.add((cells[0].strip("`"), cells[1].strip("`")))
    return pairs


def compare(case, path):
    """Every difference as (field, detail)."""
    run = harness.run(["analyse", "--json", "--top", "100", "--", path])
    doc = json.loads(run.out)
    if doc["status"] == "error":
        return [("status", "analyse refused it with %s" % doc["error"]["code"])]
    g = golden_bodies(case)
    diffs = []
    jobs = [j["status"] for j in g["jobs"]]
    shs_jobs = {"succeeded": jobs.count("SUCCEEDED"), "failed": jobs.count("FAILED"),
                "unresolved": len(jobs) - jobs.count("SUCCEEDED") - jobs.count("FAILED")}
    if shs_jobs != doc["result"]["jobs"]:
        diffs.append(("jobs", "History Server %s, analyse %s" % (shs_jobs, doc["result"]["jobs"])))
    ours = {(s["stage_id"], s["attempt_id"]): s for s in doc["result"]["stages"]}
    theirs = {(str(s["stageId"]), str(s["attemptId"])): s for s in g["stages"] if s["status"] in OUTCOME}
    # analyse returns at most 100 stage attempts (--top's ceiling); the count
    # covers all of them, and the omitted ones are compared by count only.
    if doc["result"]["stage_count"] != len(theirs):
        diffs.append(("stage attempts", "History Server %d, analyse %d" % (len(theirs), doc["result"]["stage_count"])))
    omitted = doc["result"]["stages_omitted"] > 0
    for key in sorted(set(ours) | set(theirs)):
        a, b = ours.get(key), theirs.get(key)
        label = "stage %s.%s" % key
        if a is None and omitted:
            continue
        if a is None or b is None:
            diffs.append(("stage attempts", "%s only in %s" % (label, "History Server" if a is None else "analyse")))
            continue
        if OUTCOME[b["status"]] != a["outcome"]:
            diffs.append(("stage outcome", "%s: %s vs %s" % (label, b["status"], a["outcome"])))
        for ours_key, shs_key in (("success", "numCompleteTasks"), ("failed", "numFailedTasks"), ("killed", "numKilledTasks")):
            if a["tasks"][ours_key] != b[shs_key]:
                diffs.append(("tasks." + ours_key, "%s: History Server %d, analyse %d" % (label, b[shs_key], a["tasks"][ours_key])))
        for ours_key, shs_keys in METRICS:
            value = a["metrics"][ours_key]
            want = sum(b[k] for k in shs_keys)
            if value is None or int(value) != want:
                diffs.append((ours_key, "%s: History Server %d, analyse %s" % (label, want, value)))
    return diffs


def main():
    suite = harness.Suite("test_v09")
    ok = accepted()
    compared = 0
    for case in sorted(os.listdir(GOLDENS)):
        if not case.startswith("fx1-") or not os.path.isdir(os.path.join(GOLDENS, case)):
            continue
        _, version, name = case.split("-", 2)
        events = os.path.join(harness.ROOT, "fixtures", "spark", version, name, "events")
        if not os.path.isdir(events):
            continue
        path = os.path.join(events, sorted(os.listdir(events))[0])
        compared += 1
        for field, detail in compare(case, path):
            listed = (case, field) in ok
            if not listed or "-v" in sys.argv:
                print("%s %s %s: %s" % ("accepted" if listed else "DIFFERENCE", case, field, detail))
            suite.check("%s %s difference has a written reason" % (case, field), listed, detail)
    suite.check("captures compared", compared >= 18, compared)
    print("test_v09: %d captures compared" % compared)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
