"""Derive ground-truth facts from driver-recorded job, stage and task records.

Input is the distilled driver record written by eval/capture/publish.py. No
function here reads an event log. The section 11 rules of docs/brief.md are
applied to the driver's own task records: duration samples take one
successful timed attempt per task index per stage attempt (earliest finish,
then lowest task ID), and LONG_TASK_TAIL needs at least eight samples, a
positive median, a maximum of at least three times the median and at least
1,000 ms above it.
"""

from fractions import Fraction


def group_stage_ids(truth, group):
    ids = set()
    for j in truth["jobs"]:
        if j["group"] == group:
            ids.update(j["stage_ids"])
    return sorted(ids)


def median(values):
    v = sorted(values)
    n = len(v)
    if n == 0:
        return None
    if n % 2:
        return Fraction(v[n // 2])
    return Fraction(v[n // 2 - 1] + v[n // 2], 2)


def winners(tasks):
    best = {}
    for t in tasks:
        if t["status"] != "SUCCESS" or t["duration_ms"] is None or t["launch_ms"] is None:
            continue
        key = (t["launch_ms"] + t["duration_ms"], t["task_id"])
        if t["index"] not in best or key < best[t["index"]][0]:
            best[t["index"]] = (key, t)
    return [v[1] for v in best.values()]


def tail(stage):
    w = winners(stage["tasks"])
    if len(w) < 8:
        return None
    med = median([t["duration_ms"] for t in w])
    top = max(w, key=lambda t: (t["duration_ms"], -t["task_id"]))
    mx = top["duration_ms"]
    if med <= 0 or mx < 3 * med or mx - med < 1000:
        return None
    return {"stage_id": stage["stage_id"], "attempt_id": stage["attempt_id"],
            "samples": len(w), "median_ms": str(float(med)), "max_ms": mx,
            "slowest_task_id": top["task_id"], "slowest_task_index": top["index"]}


def case_facts(truth):
    st = truth["stage_attempts"]
    timed = [s for s in st if s["duration_ms"] is not None]
    longest = max(timed, key=lambda s: (s["duration_ms"], -s["stage_id"], -s["attempt_id"]))
    tasks = [t for s in st for t in s["tasks"]]
    sum_ = lambda k: sum(s[k] for s in st)  # noqa: E731
    stage_group = {}
    for j in truth["jobs"]:
        for sid in j["stage_ids"]:
            stage_group.setdefault(sid, j["group"])
    return {
        "jobs_succeeded": sum(1 for j in truth["jobs"] if j["status"] == "SUCCEEDED"),
        "jobs_failed": sum(1 for j in truth["jobs"] if j["status"] == "FAILED"),
        "stage_attempts_timed": len(timed),
        "longest_stage_attempt": {"stage_id": longest["stage_id"], "attempt_id": longest["attempt_id"],
                                  "duration_ms": longest["duration_ms"],
                                  "job_group": stage_group.get(longest["stage_id"])},
        "long_task_tails": [t for t in (tail(s) for s in st) if t],
        "disk_spill_bytes": sum_("disk_spill_bytes"),
        "memory_spill_bytes": sum_("memory_spill_bytes"),
        "disk_spill_stage_ids": sorted({s["stage_id"] for s in st if s["disk_spill_bytes"] > 0}),
        "input_bytes": sum_("input_bytes"),
        "shuffle_read_bytes": sum_("shuffle_read_bytes"),
        "shuffle_write_bytes": sum_("shuffle_write_bytes"),
        "executor_run_ms": sum_("executor_run_ms"),
        "sum_stage_duration_ms": sum(s["duration_ms"] for s in timed),
        "failed_task_attempts": sum(1 for t in tasks if t["status"] == "FAILED"),
        "killed_task_attempts": sum(1 for t in tasks if t["status"] == "KILLED"),
        "speculative_task_attempts": sum(1 for t in tasks if t["speculative"]),
        "retried_stage_ids": sorted({s["stage_id"] for s in st if s["attempt_id"] > 0}),
        "failed_stage_attempts": sum(1 for s in st if s["status"] == "FAILED"),
    }
