#!/usr/bin/env python3
"""Write the brief's section 6 idle example and section 12 vectors B, C, R, D and M.

Built from the brief's prose only, for sanity-checking the prototype.
Usage: make_vectors.py OUTDIR
"""

import json
import os
import sys


def task_end(tid, index, launch, dur, disk, reason="Success", speculative=False, remote=40, attempt=0):
    srm = {"Local Bytes Read": 60, "Remote Bytes Read To Disk": 10}
    if remote is not None:
        srm["Remote Bytes Read"] = remote
    return {
        "Event": "SparkListenerTaskEnd", "Stage ID": 7, "Stage Attempt ID": 0,
        "Task End Reason": {"Reason": reason},
        "Task Info": {"Task ID": tid, "Index": index, "Attempt": attempt, "Launch Time": launch,
                      "Finish Time": launch + dur, "Speculative": speculative},
        "Task Metrics": {"Executor Run Time": dur, "JVM GC Time": 0, "Disk Bytes Spilled": disk,
                         "Memory Bytes Spilled": 0, "Peak Execution Memory": 0,
                         "Shuffle Read Metrics": srm},
    }


def baseline(app_end=112000, extra=(), drop_remote_on=None):
    ev = [
        {"Event": "SparkListenerLogStart", "Spark Version": "3.5.0"},
        {"Event": "SparkListenerApplicationStart", "App ID": "app-b", "Timestamp": 100000},
        {"Event": "SparkListenerJobStart", "Job ID": 0, "Submission Time": 101000, "Stage IDs": [7]},
        {"Event": "SparkListenerStageSubmitted", "Stage Info": {"Stage ID": 7, "Stage Attempt ID": 0, "Submission Time": 101000}},
    ]
    durs = [1000] * 7 + [8000]
    for i, d in enumerate(durs):
        ev.append(task_end(i, i, 101000, d, 4096 if i == 7 else 0,
                           remote=None if drop_remote_on == i else 40))
    ev.extend(extra)
    ev += [
        {"Event": "SparkListenerStageCompleted", "Stage Info": {"Stage ID": 7, "Stage Attempt ID": 0, "Submission Time": 101000, "Completion Time": 110000}},
        {"Event": "SparkListenerJobEnd", "Job ID": 0, "Completion Time": 110000, "Job Result": {"Result": "JobSucceeded"}},
        {"Event": "SparkListenerApplicationEnd", "Timestamp": app_end},
    ]
    return ev


def write(path, events):
    with open(path, "w") as f:
        for e in events:
            f.write(json.dumps(e) + "\n")


def main(out):
    os.makedirs(out, exist_ok=True)
    write(os.path.join(out, "idle.json"), [
        {"Event": "SparkListenerApplicationStart", "App ID": "idle", "Timestamp": 1000},
        {"Event": "SparkListenerApplicationEnd", "Timestamp": 2000},
    ])
    write(os.path.join(out, "B.json"), baseline())
    write(os.path.join(out, "C.json"), baseline(app_end=115000))
    # Killed speculative copy of index 7, distinct task ID 8, 100 shuffle bytes, no disk spill.
    killed = task_end(8, 7, 102000, 2000, 0, reason="TaskKilled", speculative=True, attempt=1)
    write(os.path.join(out, "R.json"), baseline(extra=[killed]))
    write(os.path.join(out, "D.json"), baseline(extra=[killed, killed]))
    write(os.path.join(out, "M.json"), baseline(drop_remote_on=3))


if __name__ == "__main__":
    main(sys.argv[1])
