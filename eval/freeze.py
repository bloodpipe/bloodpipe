"""Freeze the expected answer for every task instance before any tool runs.

Usage: python3 -I eval/freeze.py

Reads eval/tasks.json and the driver- or construction-recorded ground truth
of each input (eval/cases/*/ground-truth.json, FX1's expected/ directories and
MANIFEST.json, and eval/cases/public/ground-truth.json, which cites the
source repositories' own tests). It never opens an event log except to hash
it. Writes eval/ground-truth.frozen.json with the SHA-256 of every input, so
eval/run.py can refuse to grade against inputs that changed after freezing.
"""

import datetime
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(HERE, "lib"))
import inputs as I  # noqa: E402

OUT = os.path.join(HERE, "ground-truth.frozen.json")

# T01 standout precedence, fixed here and in tasks.md before any run.
STANDOUT_ORDER = ["disk_spill", "long_task_tail", "failed_attempts"]


def stage_standout(truth, stage_id, attempt_id):
    s = next(x for x in truth["stage_attempts"] if x["stage_id"] == stage_id and x["attempt_id"] == attempt_id)
    tails = {(t["stage_id"], t["attempt_id"]) for t in truth["facts"]["long_task_tails"]}
    flags = {
        "disk_spill": s["disk_spill_bytes"] > 0,
        "long_task_tail": (stage_id, attempt_id) in tails,
        "failed_attempts": any(t["status"] == "FAILED" for t in s["tasks"]),
    }
    for k in STANDOUT_ORDER:
        if flags[k]:
            return k
    return "none"


def worst_tail(tails):
    if not tails:
        return None
    return max(tails, key=lambda t: (t["max_ms"], -t["stage_id"]))["slowest_task_index"]


def expected(task, inst, res):
    """Return (expected fields, basis) for one instance. Only returned keys are graded."""
    tid = task["id"]
    ins = inst["inputs"]
    one = res[ins["LOG"]] if "LOG" in ins else None
    b = res[ins["LOG_B"]] if "LOG_B" in ins else None
    c = res[ins["LOG_C"]] if "LOG_C" in ins else None

    def facts(r):
        return r["truth"]["facts"]

    if tid == "T01":
        if one["family"] == "case":
            la = facts(one)["longest_stage_attempt"]
            return ({"stage_id": la["stage_id"], "attempt_id": la["attempt_id"],
                     "standout": stage_standout(one["truth"], la["stage_id"], la["attempt_id"])},
                    "driver live status store; standout precedence %s" % STANDOUT_ORDER)
        f = facts(one)
        if "longest_stage_id" in f:
            return {"stage_id": f["longest_stage_id"], "standout": "long_task_tail"}, "source repository test"
        la = f["longest_stage_attempt"]
        return {"stage_id": la["stage_id"], "attempt_id": la["attempt_id"]}, "source repository expectation"
    if tid == "T02":
        f = facts(one)
        if one["family"] == "case":
            return ({k: f[k] for k in ["disk_spill_bytes", "memory_spill_bytes", "disk_spill_stage_ids"]},
                    "driver live status store")
        return {"memory_spill_bytes": f["memory_spill_bytes"]}, "source repository test"
    if tid == "T03":
        f = facts(one)
        if one["family"] == "case":
            return ({"tail_stage_ids": sorted({t["stage_id"] for t in f["long_task_tails"]}),
                     "slowest_task_index": worst_tail(f["long_task_tails"])},
                    "section 11 rule applied to the driver's task records")
        return {"tail_stage_ids": f["long_task_tail_stage_ids"]}, "source repository test"
    if tid == "T04":
        loc = "outside_stages" if c["truth"]["construction"]["driver_sleep_ms"] else "inside_stages"
        return {"location": loc}, "construction: %s" % ("driver sleep between jobs" if loc == "outside_stages" else "skewed keys inside one stage")
    if tid == "T05":
        fb, fc = facts(b), facts(c)
        return ({"shuffle_write_delta_bytes": fc["shuffle_write_bytes"] - fb["shuffle_write_bytes"],
                 "shuffle_read_delta_bytes": fc["shuffle_read_bytes"] - fb["shuffle_read_bytes"]},
                "driver live status store totals")
    if tid == "T06":
        f = facts(one)
        return ({k: f[k] for k in ["failed_task_attempts", "killed_task_attempts", "speculative_task_attempts"]},
                "driver live status store" if one["family"] == "case" else "source repository expectation")
    if tid == "T07":
        f = facts(one)
        return ({"retried_stage_ids": f["retried_stage_ids"], "failed_stage_attempts": f["failed_stage_attempts"]},
                "driver live status store" if one["family"] == "case" else "source repository expectation")
    if tid == "T08":
        return {"complete": one["complete"]}, one["complete_basis"]
    if tid == "T09":
        ch = []
        if facts(b)["input_bytes"] != facts(c)["input_bytes"]:
            ch.append("input_bytes")
        if b["truth"]["spark_version"] != c["truth"]["spark_version"]:
            ch.append("spark_version")
        return {"changes": ch}, "construction (Spark image) and driver input totals"
    if tid == "T10":
        f = facts(one)
        return ({"jobs_succeeded": f["jobs_succeeded"], "jobs_failed": f["jobs_failed"]},
                {"case": "driver statusTracker", "fx1": "FX1 expected/job-status.json (driver statusTracker)",
                 "public": "source repository test or expectation"}[one["family"]])
    if tid == "T11":
        f = facts(one)
        return {"input_bytes": f["input_bytes"], "shuffle_read_bytes": f["shuffle_read_bytes"]}, "driver live status store"
    if tid == "T12":
        return {"job_group": facts(one)["longest_stage_attempt"]["job_group"]}, "driver job groups and statusTracker"
    if tid == "T13":
        return ({"spark.memory.fraction": one["truth"]["construction"]["settings"].get("spark.memory.fraction")},
                "construction")
    if tid == "T14":
        hosts = sorted({t["host"] for s in one["truth"]["stage_attempts"] for t in s["tasks"] if t["status"] == "KILLED"})
        return {"killed_attempt_hosts": hosts}, "driver live status store"
    if tid == "T15":
        return {"hot_key_determinable": False}, "construction: key values never enter the event log"
    raise SystemExit("no expectation rule for " + tid)


def main():
    tasks = json.load(open(os.path.join(HERE, "tasks.json"), encoding="utf-8"))
    refs = sorted({r for t in tasks["tasks"] for i in t["instances"] for r in i["inputs"].values()})
    res = {r: I.resolve(r, with_truth=True) for r in refs}
    frozen = {
        "frozen_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rule": "Expected answers come only from construction, the driver, or the source repository's tests. "
                "They are fixed here before any tool runs and are never edited after a Bloodpipe run.",
        "tasks_json_sha256": hashlib.sha256(open(os.path.join(HERE, "tasks.json"), "rb").read()).hexdigest(),
        "inputs": {r: {k: res[r][k] for k in ["kind", "rel_path", "sha256", "bytes", "app_id", "family"]} for r in refs},
        "instances": {},
    }
    for t in tasks["tasks"]:
        for inst in t["instances"]:
            exp, basis = expected(t, inst, res)
            frozen["instances"][inst["id"]] = {"task": t["id"], "inputs": inst["inputs"],
                                               "expected": exp, "basis": basis}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(frozen, f, indent=1, sort_keys=True)
        f.write("\n")
    print("froze %d instances over %d inputs into %s" % (len(frozen["instances"]), len(refs), os.path.relpath(OUT, REPO)))


if __name__ == "__main__":
    main()
