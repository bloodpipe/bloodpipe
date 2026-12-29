#!/usr/bin/env python3
"""Write the synthetic Spark listener logs under oracle/vectors/.

This script only lays out events. It computes no expected values and never
imports the reference reducer. Every number it writes comes from brief
section 6 or 12, or from the per-vector choices documented in
oracle/vectors/README.md. Run it, then review the diff of every events.jsonl.

Field names and object shapes follow JsonProtocol.scala at Spark tag v4.1.0;
oracle/README.md cites the lines.
"""

import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))

# ExecutorMetricType.metricGetters at v4.1.0, in metricToOffset order. Spark
# writes every name in "Task Executor Metrics"; Bloodpipe never reads them.
EXECUTOR_METRIC_NAMES = [
    "JVMHeapMemory", "JVMOffHeapMemory", "OnHeapExecutionMemory",
    "OffHeapExecutionMemory", "OnHeapStorageMemory", "OffHeapStorageMemory",
    "OnHeapUnifiedMemory", "OffHeapUnifiedMemory", "DirectPoolMemory",
    "MappedPoolMemory", "ProcessTreeJVMVMemory", "ProcessTreeJVMRSSMemory",
    "ProcessTreePythonVMemory", "ProcessTreePythonRSSMemory",
    "ProcessTreeOtherVMemory", "ProcessTreeOtherRSSMemory", "MinorGCCount",
    "MinorGCTime", "MajorGCCount", "MajorGCTime", "TotalGCTime",
    "ConcurrentGCCount", "ConcurrentGCTime",
]


def app_start(ts):
    return {
        "Event": "SparkListenerApplicationStart",
        "App Name": "synthetic",
        "App ID": "app-synthetic-0001",
        "Timestamp": ts,
        "User": "synthetic",
    }


def app_end(ts):
    return {"Event": "SparkListenerApplicationEnd", "Timestamp": ts}


def stage_info(stage_id, attempt, num_tasks, submitted=None, completed=None):
    info = {
        "Stage ID": stage_id,
        "Stage Attempt ID": attempt,
        "Stage Name": "synthetic stage %d" % stage_id,
        "Number of Tasks": num_tasks,
        "RDD Info": [],
        "Parent IDs": [],
        "Details": "",
    }
    if submitted is not None:
        info["Submission Time"] = submitted
    if completed is not None:
        info["Completion Time"] = completed
    info["Accumulables"] = []
    info["Resource Profile Id"] = 0
    info["Shuffle Push Enabled"] = False
    info["Shuffle Push Mergers Count"] = 0
    return info


def job_start(job_id, ts, stages):
    """stages: list of (stage_id, attempt, num_tasks)."""
    return {
        "Event": "SparkListenerJobStart",
        "Job ID": job_id,
        "Submission Time": ts,
        "Stage Infos": [stage_info(s, a, n) for s, a, n in stages],
        "Stage IDs": [s for s, _, _ in stages],
    }


def job_end(job_id, ts):
    return {
        "Event": "SparkListenerJobEnd",
        "Job ID": job_id,
        "Completion Time": ts,
        "Job Result": {"Result": "JobSucceeded"},
    }


def stage_submitted(stage_id, attempt, num_tasks, ts):
    return {
        "Event": "SparkListenerStageSubmitted",
        "Stage Info": stage_info(stage_id, attempt, num_tasks, submitted=ts),
    }


def stage_completed(stage_id, attempt, num_tasks, submitted, completed):
    return {
        "Event": "SparkListenerStageCompleted",
        "Stage Info": stage_info(stage_id, attempt, num_tasks, submitted, completed),
    }


def task_info(t, finished):
    killed = t.get("reason") == "TaskKilled"
    return {
        "Task ID": t["id"],
        "Index": t["index"],
        "Attempt": t.get("attempt", 0),
        "Partition ID": t["index"],
        "Launch Time": t["launch"],
        "Executor ID": "1",
        "Host": "localhost",
        "Locality": "PROCESS_LOCAL",
        "Speculative": t.get("speculative", False),
        "Getting Result Time": 0,
        "Finish Time": t["finish"] if finished else 0,
        "Failed": False,
        "Killed": killed if finished else False,
        "Accumulables": [],
    }


def task_start(stage_id, attempt, t):
    return {
        "Event": "SparkListenerTaskStart",
        "Stage ID": stage_id,
        "Stage Attempt ID": attempt,
        "Task Info": task_info(t, finished=False),
    }


def task_metrics(t):
    remote = {
        "Remote Blocks Fetched": 1 if t.get("remote", 0) else 0,
        "Local Blocks Fetched": 1 if t.get("local", 0) else 0,
        "Fetch Wait Time": 0,
        "Remote Bytes Read": t.get("remote", 0),
        "Remote Bytes Read To Disk": t.get("remote_to_disk", 0),
        "Local Bytes Read": t.get("local", 0),
        "Total Records Read": 0,
        "Remote Requests Duration": 0,
        "Push Based Shuffle": {
            "Corrupt Merged Block Chunks": 0,
            "Merged Fetch Fallback Count": 0,
            "Merged Remote Blocks Fetched": 0,
            "Merged Local Blocks Fetched": 0,
            "Merged Remote Chunks Fetched": 0,
            "Merged Local Chunks Fetched": 0,
            "Merged Remote Bytes Read": 0,
            "Merged Local Bytes Read": 0,
            "Merged Remote Requests Duration": 0,
        },
    }
    for key in t.get("drop_shuffle_read_keys", []):
        del remote[key]
    return {
        "Executor Deserialize Time": 0,
        "Executor Deserialize CPU Time": 0,
        "Executor Run Time": t["run"],
        "Executor CPU Time": 0,
        "Peak Execution Memory": 0,
        "Peak On Heap Execution Memory": 0,
        "Peak Off Heap Execution Memory": 0,
        "Result Size": 0,
        "JVM GC Time": 0,
        "Result Serialization Time": 0,
        "Memory Bytes Spilled": 0,
        "Disk Bytes Spilled": t.get("disk_spill", 0),
        "Shuffle Read Metrics": remote,
        "Shuffle Write Metrics": {
            "Shuffle Bytes Written": t.get("shuffle_write", 0),
            "Shuffle Write Time": 0,
            "Shuffle Records Written": 0,
        },
        "Input Metrics": {"Bytes Read": t.get("input", 0), "Records Read": 0},
        "Output Metrics": {"Bytes Written": 0, "Records Written": 0},
        "Updated Blocks": [],
    }


def task_end(stage_id, attempt, t):
    reason = t.get("reason", "Success")
    if reason == "TaskKilled":
        end_reason = {
            "Reason": "TaskKilled",
            "Kill Reason": "another attempt succeeded",
            "Accumulator Updates": [],
        }
    else:
        end_reason = {"Reason": reason}
    return {
        "Event": "SparkListenerTaskEnd",
        "Stage ID": stage_id,
        "Stage Attempt ID": attempt,
        "Task Type": "ResultTask",
        "Task End Reason": end_reason,
        "Task Info": task_info(t, finished=True),
        "Task Executor Metrics": {name: 0 for name in EXECUTOR_METRIC_NAMES},
        "Task Metrics": task_metrics(t),
    }


def write(name, events):
    folder = os.path.join(HERE, name)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "events.jsonl"), "w", encoding="utf-8", newline="\n") as f:
        for event in events:
            f.write(json.dumps(event, separators=(",", ":"), ensure_ascii=False))
            f.write("\n")


# Brief section 6: an idle application with start and end records only.
def idle():
    return [app_start(1000), app_end(2000)]


# Brief section 12, baseline B. Stage 7 attempt 0, 101000 to 110000; eight
# successful tasks launched at 101000 with indices and IDs 0 to 7; durations
# 1000 x 7 and 8000; 60 local and 40 remote shuffle bytes each, 10 of the
# remote bytes to disk; disk spill 4096 on task 7 only; Executor Run Time
# equals duration.
def b_tasks():
    tasks = []
    for i in range(8):
        duration = 8000 if i == 7 else 1000
        tasks.append({
            "id": i, "index": i, "launch": 101000, "finish": 101000 + duration,
            "run": duration, "local": 60, "remote": 40, "remote_to_disk": 10,
            "disk_spill": 4096 if i == 7 else 0,
        })
    return tasks


def section_12(app_end_ts=112000, tasks=None, speculative=None, duplicate_kill=False):
    tasks = tasks if tasks is not None else b_tasks()
    n = len(tasks)
    fast = [t for t in tasks if t["finish"] - t["launch"] == 1000]
    slow = [t for t in tasks if t["finish"] - t["launch"] != 1000]
    events = [
        app_start(100000),
        job_start(0, 101000, [(7, 0, n)]),
        stage_submitted(7, 0, n, 101000),
    ]
    events += [task_start(7, 0, t) for t in tasks]
    events += [task_end(7, 0, t) for t in fast]
    if speculative is not None:
        events.append(task_start(7, 0, speculative))
    events += [task_end(7, 0, t) for t in slow]
    if speculative is not None:
        events.append(task_end(7, 0, speculative))
        if duplicate_kill:
            events.append(task_end(7, 0, speculative))
    events += [
        stage_completed(7, 0, n, 101000, 110000),
        job_end(0, 110000),
        app_end(app_end_ts),
    ]
    return events


# Variant R: one killed speculative attempt of index 7 with a distinct task
# ID (8). The brief fixes "another 100 measured shuffle bytes"; the 60/40/10
# split, the 105000 launch, the 109000 kill and Executor Run Time equal to its
# 4000 ms duration are this vector's choices.
SPECULATIVE = {
    "id": 8, "index": 7, "attempt": 1, "speculative": True, "reason": "TaskKilled",
    "launch": 105000, "finish": 109000, "run": 4000,
    "local": 60, "remote": 40, "remote_to_disk": 10, "disk_spill": 0,
}


def variant_m_tasks():
    tasks = b_tasks()
    tasks[0]["drop_shuffle_read_keys"] = ["Remote Bytes Read"]
    return tasks


# AC-05, seven tasks: B's shape with indices and IDs 0 to 6, the slow
# 8000 ms task as task 6 and its 4096-byte spill moved with it.
def seven_tasks():
    tasks = []
    for i in range(7):
        duration = 8000 if i == 6 else 1000
        tasks.append({
            "id": i, "index": i, "launch": 101000, "finish": 101000 + duration,
            "run": duration, "local": 60, "remote": 40, "remote_to_disk": 10,
            "disk_spill": 4096 if i == 6 else 0,
        })
    return tasks


# AC-02: two overlapping jobs (0 and 1) whose Stage IDs both name stage 3,
# submitted once as attempt 0. All numbers are this vector's choices.
def overlapping_jobs():
    tasks = [
        {"id": 0, "index": 0, "launch": 11000, "finish": 12000, "run": 1000,
         "input": 1000, "shuffle_write": 50},
        {"id": 1, "index": 1, "launch": 11000, "finish": 12500, "run": 1500,
         "input": 1000, "shuffle_write": 50},
    ]
    return [
        app_start(10000),
        job_start(0, 11000, [(3, 0, 2)]),
        stage_submitted(3, 0, 2, 11000),
        job_start(1, 11500, [(3, 0, 2)]),
        task_start(3, 0, tasks[0]),
        task_start(3, 0, tasks[1]),
        task_end(3, 0, tasks[0]),
        task_end(3, 0, tasks[1]),
        stage_completed(3, 0, 2, 11000, 13000),
        job_end(0, 13000),
        job_end(1, 13500),
        app_end(15000),
    ]


# V06 half-millisecond median: two successful tasks of 1000 and 1001 ms.
def half_ms_median():
    tasks = [
        {"id": 0, "index": 0, "launch": 20500, "finish": 21500, "run": 1000},
        {"id": 1, "index": 1, "launch": 20500, "finish": 21501, "run": 1001},
    ]
    return [
        app_start(20000),
        job_start(0, 20500, [(0, 0, 2)]),
        stage_submitted(0, 0, 2, 20500),
        task_start(0, 0, tasks[0]),
        task_start(0, 0, tasks[1]),
        task_end(0, 0, tasks[0]),
        task_end(0, 0, tasks[1]),
        stage_completed(0, 0, 2, 20500, 22000),
        job_end(0, 22000),
        app_end(23000),
    ]


def main():
    write("idle", idle())
    write("baseline-b", section_12())
    write("candidate-c", section_12(app_end_ts=115000))
    write("variant-r", section_12(speculative=SPECULATIVE))
    write("variant-d", section_12(speculative=SPECULATIVE, duplicate_kill=True))
    write("variant-m", section_12(tasks=variant_m_tasks()))
    write("seven-tasks", section_12(tasks=seven_tasks()))
    write("overlapping-jobs", overlapping_jobs())
    write("half-ms-median", half_ms_median())


if __name__ == "__main__":
    main()
