#!/usr/bin/env python3
"""Generate large event logs of known shape under tests/.out/large/.

Every log is deterministic and streamed to disk line by line, never held in
memory (API-09, API-15; research R9). The shapes:

  tasks-100k         one stage of 100,000 successful tasks
  jobs N             N one-task jobs (a count ceiling of research R9)
  stages N           one job of N one-task stages
  task-starts N      N task starts without ends, in one stage
  task-ends N        N task starts and ends, in one stage
  executors N        N executors added and never removed
  over-4gib          a plain log above 4 GiB: a valid log whose middle is a
                     repeated block of unknown events (Spark skips them), for
                     ZIP64 (`/logs`)

Usage:
    python3 -I tests/api/gen_large.py SHAPE [N] [--out FILE]

Prints the path written. Existing files of the same name are rewritten.
"""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
OUT = os.path.join(ROOT, "tests", ".out", "large")
T0 = 1798569271014


def line(ev):
    return json.dumps(ev, separators=(",", ":")).encode("ascii") + b"\n"


def head(app_id):
    yield line({"Event": "SparkListenerLogStart", "Spark Version": "4.1.4"})
    yield line({"Event": "SparkListenerExecutorAdded", "Timestamp": T0 + 10, "Executor ID": "driver",
                "Executor Info": {"Host": "large-host", "Total Cores": 4, "Log Urls": {}, "Attributes": {},
                                  "Resources": {}, "Resource Profile Id": 0}})
    yield line({"Event": "SparkListenerEnvironmentUpdate", "JVM Information": {"Java Home": "/j", "Java Version": "21",
                                                                               "Scala Version": "2.13"},
                "Spark Properties": {}, "Hadoop Properties": {}, "System Properties": {}, "Metrics Properties": {},
                "Classpath Entries": {}})
    yield line({"Event": "SparkListenerApplicationStart", "App Name": "large", "App ID": app_id, "Timestamp": T0,
                "User": "large"})


def stage_info(sid, n, sub=None, done=None):
    s = {"Stage ID": sid, "Stage Attempt ID": 0, "Stage Name": "s%d" % sid, "Number of Tasks": n, "RDD Info": [],
         "Details": "", "Accumulables": []}
    if sub is not None:
        s["Submission Time"] = sub
    if done is not None:
        s["Completion Time"] = done
    return s


def tinfo(tid, idx, launch, finish=0):
    return {"Task ID": tid, "Index": idx, "Attempt": 0, "Partition ID": idx, "Launch Time": launch,
            "Executor ID": "driver", "Host": "large-host", "Locality": "PROCESS_LOCAL", "Speculative": False,
            "Getting Result Time": 0, "Finish Time": finish, "Failed": False, "Killed": False, "Accumulables": []}


METRICS = {"Executor Deserialize Time": 1, "Executor Run Time": 2, "Result Size": 10, "JVM GC Time": 0,
           "Result Serialization Time": 0, "Memory Bytes Spilled": 0, "Disk Bytes Spilled": 0}


def task_pair(sid, tid, idx, t, end=True):
    yield line({"Event": "SparkListenerTaskStart", "Stage ID": sid, "Stage Attempt ID": 0, "Task Info": tinfo(tid, idx, t)})
    if end:
        yield line({"Event": "SparkListenerTaskEnd", "Stage ID": sid, "Stage Attempt ID": 0, "Task Type": "ResultTask",
                    "Task End Reason": {"Reason": "Success"}, "Task Info": tinfo(tid, idx, t, t + 2),
                    "Task Metrics": METRICS})


def one_stage(sid, n, t, ends=True):
    yield line({"Event": "SparkListenerJobStart", "Job ID": 0, "Submission Time": t,
                "Stage Infos": [stage_info(sid, n)], "Stage IDs": [sid], "Properties": {}})
    yield line({"Event": "SparkListenerStageSubmitted", "Stage Info": stage_info(sid, n, t), "Properties": {}})
    for i in range(n):
        yield from task_pair(sid, i, i, t + 1, ends)
    if ends:
        yield line({"Event": "SparkListenerStageCompleted", "Stage Info": stage_info(sid, n, t, t + 5)})
        yield line({"Event": "SparkListenerJobEnd", "Job ID": 0, "Completion Time": t + 6,
                    "Job Result": {"Result": "JobSucceeded"}})


def end(t):
    yield line({"Event": "SparkListenerApplicationEnd", "Timestamp": t})


def shape_tasks(n):
    yield from head("local-large-tasks")
    yield from one_stage(0, n, T0 + 100)
    yield from end(T0 + 1000)


def shape_jobs(n):
    yield from head("local-large-jobs")
    for j in range(n):
        t = T0 + 100 + j
        yield line({"Event": "SparkListenerJobStart", "Job ID": j, "Submission Time": t,
                    "Stage Infos": [stage_info(j, 1)], "Stage IDs": [j], "Properties": {}})
        yield line({"Event": "SparkListenerJobEnd", "Job ID": j, "Completion Time": t + 1,
                    "Job Result": {"Result": "JobSucceeded"}})
    yield from end(T0 + 100 + n + 10)


def shape_stages(n):
    yield from head("local-large-stages")
    t = T0 + 100
    yield line({"Event": "SparkListenerJobStart", "Job ID": 0, "Submission Time": t,
                "Stage Infos": [stage_info(s, 1) for s in range(n)], "Stage IDs": list(range(n)), "Properties": {}})
    for s in range(n):
        yield line({"Event": "SparkListenerStageSubmitted", "Stage Info": stage_info(s, 1, t), "Properties": {}})
        yield line({"Event": "SparkListenerStageCompleted", "Stage Info": stage_info(s, 1, t, t + 1)})
    yield line({"Event": "SparkListenerJobEnd", "Job ID": 0, "Completion Time": t + 2, "Job Result": {"Result": "JobSucceeded"}})
    yield from end(t + 3)


def shape_task_starts(n):
    yield from head("local-large-task-starts")
    yield from one_stage(0, n, T0 + 100, ends=False)


def shape_executors(n):
    yield from head("local-large-executors")
    for x in range(n):
        yield line({"Event": "SparkListenerExecutorAdded", "Timestamp": T0 + 100 + x, "Executor ID": str(x + 1),
                    "Executor Info": {"Host": "h%d" % x, "Total Cores": 1, "Log Urls": {}, "Attributes": {},
                                      "Resources": {}, "Resource Profile Id": 0}})
    yield from end(T0 + 100 + n + 1)


def shape_over_4gib(_n):
    yield from head("local-large-over-4gib")
    yield from one_stage(0, 4, T0 + 100)
    # Unknown events are skipped by Spark's replay; each block is 1 MiB of them.
    filler = line({"Event": "org.example.BloodpipeFiller", "pad": "x" * 1000})
    block = filler * (1048576 // len(filler))
    target = (4 << 30) + (64 << 20)
    written = 0
    while written < target:
        yield block
        written += len(block)
    yield from end(T0 + 2000)


SHAPES = {
    "tasks-100k": (lambda n: shape_tasks(100_000), None),
    "jobs": (shape_jobs, 100_000),
    "stages": (shape_stages, 100_000),
    "task-starts": (shape_task_starts, 10_000_000),
    "task-ends": (shape_tasks, 10_000_000),
    "executors": (shape_executors, 100_000),
    "over-4gib": (shape_over_4gib, None),
}


def generate(shape, n=None, out=None):
    """Write one log and return its path."""
    fn, default = SHAPES[shape]
    count = n if n is not None else default
    name = "local-large-%s%s" % (shape, "" if count is None else "-%d" % count)
    path = out or os.path.join(OUT, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb", buffering=1 << 20) as f:
        for chunk in fn(count):
            f.write(chunk)
    os.replace(tmp, path)
    return path


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("shape", choices=sorted(SHAPES))
    ap.add_argument("n", nargs="?", type=int)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    print(generate(a.shape, a.n, a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
