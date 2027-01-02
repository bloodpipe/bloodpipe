#!/usr/bin/env python3
"""Write the synthetic Spark listener logs under oracle/vectors/.

This script only lays out events. It computes no expected values and never
imports the reference reducer. Every number it writes comes from brief
section 6 or 12, or from the per-vector choices documented in
oracle/vectors/README.md. Review the diff of every input it writes.

Usage:
    python3 -I oracle/vectors/generate.py            # write every input
    python3 -I oracle/vectors/generate.py --missing  # write only absent inputs

Two inputs are too large to commit and are gitignored: `oversized-line` and
`too-many-jobs`. `--missing` (which oracle/check.py runs first) recreates
them on a fresh clone. `build_all()` returns every input as bytes, so
oracle/check.py can also confirm that the committed files match this script.

Field names and object shapes follow JsonProtocol.scala at Spark tag v4.1.0;
oracle/README.md cites the lines. ZIP inputs are written by a small writer of
our own (`Zip` below) with fixed timestamps and attributes, so every byte is
reproducible.
"""

import copy
import json
import os
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import slice002  # noqa: E402

# Inputs too large to commit; listed in oracle/.gitignore.
GENERATED_ONLY = {"oversized-line", "too-many-jobs", "zip-set-entries"}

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

U64_MAX = 18446744073709551615


# ------------------------------------------------------------------ events

def log_start(version):
    return {"Event": "SparkListenerLogStart", "Spark Version": version}


def app_start(ts, app_id="app-synthetic-0001"):
    event = {"Event": "SparkListenerApplicationStart", "App Name": "synthetic"}
    if app_id is not None:
        event["App ID"] = app_id
    event["Timestamp"] = ts
    event["User"] = "synthetic"
    return event


def app_end(ts):
    return {"Event": "SparkListenerApplicationEnd", "Timestamp": ts}


def env_update(spark_properties):
    return {
        "Event": "SparkListenerEnvironmentUpdate",
        "JVM Information": {"Java Version": "17.0.0 (synthetic)"},
        "Spark Properties": spark_properties,
        "Hadoop Properties": {},
        "System Properties": {"spark.executor.memory": "99g", "user.name": "CANARY-USER"},
        "Metrics Properties": {},
        "Classpath Entries": {},
    }


def stage_info(stage_id, attempt, num_tasks, submitted=None, completed=None, failure=None):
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
    if failure is not None:
        info["Failure Reason"] = failure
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


def job_end(job_id, ts, result="JobSucceeded"):
    """ts None omits Completion Time (slice 003 wall-time-untimed)."""
    event = {"Event": "SparkListenerJobEnd", "Job ID": job_id}
    if ts is not None:
        event["Completion Time"] = ts
    event["Job Result"] = {"Result": result}
    return event


def stage_submitted(stage_id, attempt, num_tasks, ts):
    return {
        "Event": "SparkListenerStageSubmitted",
        "Stage Info": stage_info(stage_id, attempt, num_tasks, submitted=ts),
    }


def stage_completed(stage_id, attempt, num_tasks, submitted, completed, failure=None):
    return {
        "Event": "SparkListenerStageCompleted",
        "Stage Info": stage_info(stage_id, attempt, num_tasks, submitted, completed, failure),
    }


def task_info(t, finished):
    killed = t.get("reason") == "TaskKilled"
    failed = t.get("reason") not in (None, "Success", "TaskKilled")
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
        "Getting Result Time": t.get("getting_result", 0),
        "Finish Time": t["finish"] if finished else 0,
        "Failed": failed if finished else False,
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
    read = {
        "Remote Blocks Fetched": 1 if t.get("remote", 0) else 0,
        "Local Blocks Fetched": 1 if t.get("local", 0) else 0,
        "Fetch Wait Time": t.get("fetch_wait", 0),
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
        del read[key]
    metrics = {
        "Executor Deserialize Time": t.get("deser", 0),
        "Executor Deserialize CPU Time": 0,
        "Executor Run Time": t["run"],
        "Executor CPU Time": t.get("cpu", 0),
        "Peak Execution Memory": 0,
        "Peak On Heap Execution Memory": 0,
        "Peak Off Heap Execution Memory": 0,
        "Result Size": 0,
        "JVM GC Time": t.get("gc", 0),
        "Result Serialization Time": t.get("ser", 0),
        "Memory Bytes Spilled": t.get("memory_spill", 0),
        "Disk Bytes Spilled": t.get("disk_spill", 0),
        "Shuffle Read Metrics": read,
        "Shuffle Write Metrics": {
            "Shuffle Bytes Written": t.get("shuffle_write", 0),
            "Shuffle Write Time": t.get("write_time", 0),
            "Shuffle Records Written": 0,
        },
        "Input Metrics": {"Bytes Read": t.get("input", 0), "Records Read": 0},
        "Output Metrics": {"Bytes Written": 0, "Records Written": 0},
        "Updated Blocks": [],
    }
    # Slice 003: Spark 3.5.10 writes neither peak; some vectors drop Bytes Read.
    for key in t.get("drop_metric_keys", []):
        del metrics[key]
    for key in t.get("drop_input_keys", []):
        del metrics["Input Metrics"][key]
    return metrics


def end_reason(reason):
    if reason == "TaskKilled":
        return {"Reason": "TaskKilled", "Kill Reason": "another attempt succeeded",
                "Accumulator Updates": []}
    if reason == "FetchFailed":
        return {"Reason": "FetchFailed",
                "Block Manager Address": {"Executor ID": "2", "Host": "localhost", "Port": 7337},
                "Shuffle ID": 0, "Map ID": 0, "Map Index": 0, "Reduce ID": 1,
                "Message": "synthetic fetch failure"}
    if reason == "TaskCommitDenied":
        return {"Reason": "TaskCommitDenied", "Job ID": 0, "Partition ID": 2, "Attempt Number": 0}
    return {"Reason": reason}


def task_end(stage_id, attempt, t):
    event = {
        "Event": "SparkListenerTaskEnd",
        "Stage ID": stage_id,
        "Stage Attempt ID": attempt,
        "Task Type": "ResultTask",
        "Task End Reason": end_reason(t.get("reason", "Success")),
        "Task Info": task_info(t, finished=True),
        "Task Executor Metrics": {name: 0 for name in EXECUTOR_METRIC_NAMES},
    }
    if not t.get("no_metrics"):
        event["Task Metrics"] = task_metrics(t)
    return event


def unknown_event():
    return {"Event": "com.example.synthetic.CustomEvent", "Payload": {"Count": 1}}


# ------------------------------------------------------------------ writing

def dump(event):
    return json.dumps(event, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def lines_to_bytes(lines, terminators=None, final_lf=True):
    """lines: list of bytes. terminators: optional per-line b'\\n' or b'\\r\\n'."""
    out = bytearray()
    for i, line in enumerate(lines):
        out += line
        last = i == len(lines) - 1
        if last and not final_lf:
            break
        out += terminators[i] if terminators else b"\n"
    return bytes(out)


def events_bytes(events):
    return lines_to_bytes([e if isinstance(e, bytes) else dump(e) for e in events])


# ------------------------------------------------------------------ section 6 and 12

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


# ------------------------------------------------------------------ slice 001: US1

def b_lines():
    """Baseline B as a list of serialised lines (bytes), lines 1 to 22."""
    return [dump(e) for e in section_12()]


def b_with(insert_at=None, extra=(), replace=None, drop=()):
    """Baseline B edited by line number (one-based, before any insertion).

    replace: {line: event or bytes}; drop: line numbers removed;
    insert_at: the new one-based position of the first inserted line.
    """
    events = section_12()
    lines = []
    for number, event in enumerate(events, start=1):
        if number in drop:
            continue
        if replace and number in replace:
            value = replace[number]
            lines.append(value if isinstance(value, bytes) else dump(value))
        else:
            lines.append(dump(event))
    extra = [e if isinstance(e, bytes) else dump(e) for e in extra]
    if insert_at is None:
        lines += extra
    else:
        lines[insert_at - 1:insert_at - 1] = extra
    return lines


def b_task(i):
    return b_tasks()[i]


def killed_no_metrics():
    spec = dict(SPECULATIVE, no_metrics=True)
    return section_12(speculative=spec)


def speculative_counts():
    """B plus a killed speculative attempt (task 8) and a superseded successful one (task 9)."""
    tasks = b_tasks()
    late = dict(SPECULATIVE)
    early = {"id": 9, "index": 6, "attempt": 1, "speculative": True, "reason": "Success",
             "launch": 101500, "finish": 102500, "run": 1000,
             "local": 60, "remote": 40, "remote_to_disk": 10, "disk_spill": 0}
    events = [app_start(100000), job_start(0, 101000, [(7, 0, 8)]), stage_submitted(7, 0, 8, 101000)]
    events += [task_start(7, 0, t) for t in tasks]
    events.append(task_start(7, 0, early))
    events += [task_end(7, 0, t) for t in tasks[:7]]
    events.append(task_end(7, 0, early))
    events.append(task_start(7, 0, late))
    events.append(task_end(7, 0, tasks[7]))
    events.append(task_end(7, 0, late))
    events += [stage_completed(7, 0, 8, 101000, 110000), job_end(0, 110000), app_end(112000)]
    return events


def speculative_success():
    """B plus a successful speculative attempt of index 7 finishing at the same millisecond."""
    spec = dict(SPECULATIVE, reason="Success")
    return section_12(speculative=spec)


def stage_retry():
    t0 = {"id": 0, "index": 0, "launch": 1000, "finish": 2000, "run": 1000}
    t1 = {"id": 1, "index": 1, "launch": 1000, "finish": 2500, "run": 1500, "reason": "FetchFailed"}
    t2 = {"id": 2, "index": 1, "launch": 4000, "finish": 6000, "run": 2000}
    return [
        app_start(1000),
        job_start(0, 1000, [(3, 0, 2)]),
        stage_submitted(3, 0, 2, 1000),
        task_start(3, 0, t0),
        task_start(3, 0, t1),
        task_end(3, 0, t0),
        task_end(3, 0, t1),
        stage_completed(3, 0, 2, 1000, 3000, failure="synthetic fetch failure"),
        stage_submitted(3, 1, 1, 4000),
        task_start(3, 1, t2),
        task_end(3, 1, t2),
        stage_completed(3, 1, 1, 4000, 7000),
        job_end(0, 8000),
        app_end(9000),
    ]


def huge_counters():
    tasks = [
        {"id": 0, "index": 0, "launch": 1000, "finish": 2000, "run": U64_MAX},
        {"id": 1, "index": 1, "launch": 1000, "finish": 2500, "run": U64_MAX},
    ]
    return [
        app_start(1000),
        job_start(0, 1000, [(0, 0, 2)]),
        stage_submitted(0, 0, 2, 1000),
        task_start(0, 0, tasks[0]),
        task_start(0, 0, tasks[1]),
        task_end(0, 0, tasks[0]),
        task_end(0, 0, tasks[1]),
        stage_completed(0, 0, 2, 1000, 3000),
        job_end(0, 3000),
        app_end(5000),
    ]


def many_stages():
    untimed_submit = stage_submitted(5, 0, 0, 0)
    del untimed_submit["Stage Info"]["Submission Time"]
    return [
        app_start(500),
        job_start(0, 1000, [(s, 0, 0) for s in range(6)]),
        stage_submitted(0, 0, 0, 1000),
        stage_submitted(1, 0, 0, 1000),
        stage_submitted(2, 0, 0, 1000),
        stage_submitted(3, 0, 0, 1000),
        stage_submitted(4, 0, 0, 1000),
        stage_completed(4, 0, 0, 1000, 1500),
        stage_completed(0, 0, 0, 1000, 2000),
        stage_completed(2, 0, 0, 1000, 3000),
        stage_completed(1, 0, 0, 1000, 4000, failure="synthetic failure"),
        stage_completed(3, 0, 0, 1000, 4000),
        stage_submitted(1, 1, 0, 4000),
        stage_completed(1, 1, 0, 4000, 4500),
        untimed_submit,
        stage_completed(5, 0, 0, None, 5000),
        job_end(0, 5000),
        app_end(6000),
    ]


def job_end_only():
    return b_with(insert_at=22, extra=[job_end(1, 111000)])


def task_reasons():
    reasons = ["TaskResultLost", "UnknownReason", "TaskCommitDenied", "Resubmitted"]
    tasks = [{"id": i, "index": i, "launch": 1000, "finish": 1500, "run": 100, "reason": r}
             for i, r in enumerate(reasons)]
    return ([app_start(1000), job_start(0, 1000, [(0, 0, 4)]), stage_submitted(0, 0, 4, 1000)]
            + [task_start(0, 0, t) for t in tasks]
            + [task_end(0, 0, t) for t in tasks]
            + [stage_completed(0, 0, 4, 1000, 2000), job_end(0, 2000), app_end(3000)])


def version_first(version):
    return [dump(log_start(version))] + b_lines()


def legacy_attempt_ids():
    lines = []
    for event in section_12():
        event = copy.deepcopy(event)
        if "Stage Info" in event:
            del event["Stage Info"]["Stage Attempt ID"]
        if event["Event"] in ("SparkListenerTaskStart", "SparkListenerTaskEnd"):
            del event["Stage Attempt ID"]
        if event["Event"] == "SparkListenerJobStart":
            for info in event["Stage Infos"]:
                del info["Stage Attempt ID"]
        lines.append(dump(event))
    return lines


def mixed_attempt_ids():
    event = task_end(7, 0, b_task(3))
    del event["Stage Attempt ID"]
    return b_with(replace={15: event})


SETTINGS_PROPERTIES = {
    "spark.app.name": "CANARY-APP-NAME",
    "spark.driver.host": "canary-host.invalid",
    "spark.memory.fraction": "0.6",
    "spark.memory.storageFraction": "0.50",
    "spark.sql.shuffle.partitions": "16",
    "spark.default.parallelism": "016",
    "spark.executor.memory": "4g",
    "spark.executor.cores": "auto",
    "spark.executor.instances": "${EXECUTORS}",
    "spark.driver.memory": "2048M",
    "spark.speculation": "TRUE",
    "spark.sql.adaptive.enabled": True,
    "spark.hadoop.fs.s3a.secret.key": "CANARY-SECRET",
}


def settings(conflict=False, overrides=None):
    """overrides (slice 003) apply to both environment updates, so the second stays
    equal to the first in every allowlisted value and is used silently."""
    first = dict(SETTINGS_PROPERTIES, **(overrides or {}))
    second = dict(first)
    if conflict:
        second["spark.sql.shuffle.partitions"] = "200"
    else:
        second["spark.app.name"] = "CANARY-SECOND-NAME"
    return [dump(env_update(first))] + b_lines() + [dump(env_update(second))]


# ------------------------------------------------------------------ slice 001: US2 damaged inputs

def extra_task_end():
    """A task end for a new task 99 in stage 7 attempt 0, as a dict."""
    t = {"id": 99, "index": 8, "launch": 111000, "finish": 111500, "run": 500,
         "local": 0, "remote": 0}
    return task_end(7, 0, t)


def raw_task_end_99(replacement):
    """Task 99's end as text with `"Executor Run Time":500` replaced verbatim."""
    text = dump(extra_task_end())
    assert text.count(b'"Executor Run Time":500') == 1
    return text.replace(b'"Executor Run Time":500', replacement)


def task_99_replacing(old, new):
    """Task 99's end as text with one unique counter `old` replaced by `new`."""
    text = dump(extra_task_end())
    assert text.count(old) == 1
    return text.replace(old, new)


def deep_unknown(depth):
    """An unknown event whose nesting depth (object = 1) is exactly `depth`."""
    inner = b"[" * (depth - 1) + b"]" * (depth - 1)
    return b'{"Event":"com.example.synthetic.Deep","D":' + inner + b"}"


def task_99_with_host(host_json):
    text = dump(extra_task_end())
    assert text.count(b'"Host":"localhost"') == 1
    return text.replace(b'"Host":"localhost"', b'"Host":' + host_json)


def damaged():
    v = {}
    v["malformed-middle"] = lines_to_bytes(b_with(insert_at=12, extra=[b'{"Event":"SparkListenerTaskEnd","Stage ID":7']))
    v["truncated-last"] = lines_to_bytes(
        b_lines() + [b'{"Event":"SparkListenerJobStart","Job ID":5,'], final_lf=False)
    v["invalid-utf8"] = lines_to_bytes(b_with(extra=[
        b'{"Event":"SparkListenerJobStart","Job ID":5,"Submission Time":111000,"Stage IDs":[],"Note":"\xff"}']))
    v["duplicate-key"] = lines_to_bytes(b_with(extra=[
        b'{"Event":"SparkListenerJobStart","Job ID":5,"Job\\u0020ID":5,"Stage IDs":[]}',
        b'{"Event":"SparkListenerLogStart","Spark Version":"4.1.4","Extra":1,"Extra":2}',
    ]))
    v["negative-counter"] = lines_to_bytes(b_with(extra=[raw_task_end_99(b'"Executor Run Time":-5')]))
    v["above-u64"] = lines_to_bytes(b_with(extra=[raw_task_end_99(b'"Executor Run Time":18446744073709551616')]))
    v["minus-zero"] = lines_to_bytes(b_with(extra=[raw_task_end_99(b'"Executor Run Time":-0')]))
    v["bad-extra-counter"] = lines_to_bytes(b_with(extra=[
        task_99_replacing(b'"Executor CPU Time":0', b'"Executor CPU Time":-1'),
        task_99_replacing(b'"Shuffle Write Time":0', b'"Shuffle Write Time":1.5'),
        task_99_replacing(b'"Merged Remote Bytes Read":0', b'"Merged Remote Bytes Read":18446744073709551616'),
    ]))
    v["lone-surrogate"] = lines_to_bytes(b_with(extra=[task_99_with_host(b'"\\ud800"')]))
    v["deep-nesting"] = lines_to_bytes(b_with(extra=[deep_unknown(128), deep_unknown(129)]))
    v["long-app-id"] = lines_to_bytes(b_with(extra=[app_start(100000, app_id="a" * 1025)]))
    v["form-feed-line"] = lines_to_bytes(b_with(extra=[b"\x0c"]))
    v["bom-mid-file"] = lines_to_bytes(b_with(extra=[
        b"\xef\xbb\xbf" + b'{"Event":"SparkListenerJobStart","Job ID":5,"Stage IDs":[]}']))
    crlf = b_lines()
    v["mixed-crlf-no-final-lf"] = lines_to_bytes(
        crlf, terminators=[b"\r\n" if i % 2 == 0 else b"\n" for i in range(len(crlf))], final_lf=False)
    v["bom-start"] = b"\xef\xbb\xbf" + lines_to_bytes(b_lines())
    v["unknown-extension"] = lines_to_bytes(b_with(insert_at=23, extra=[unknown_event()]))
    late7 = task_end(7, 0, dict(b_task(7), finish=109500))
    v["conflicting-task-end"] = lines_to_bytes(b_with(extra=[late7]))
    v["conflicting-app-end"] = lines_to_bytes(b_with(extra=[app_end(113000)]))
    v["app-start-conflict"] = lines_to_bytes(b_with(extra=[app_start(100500)]))
    v["two-applications"] = lines_to_bytes(b_with(extra=[app_start(100000, app_id="app-synthetic-0002")]))
    v["ambiguous-application"] = lines_to_bytes(b_with(extra=[app_start(100000, app_id=None)]))
    v["unknown-task-reason"] = lines_to_bytes(b_with(replace={15: task_end(7, 0, dict(b_task(3), reason="SomethingNew"))}))
    v["unclassified-job-result"] = lines_to_bytes(b_with(replace={21: job_end(0, 110000, result="JobMaybe")}))
    v["job-without-end"] = lines_to_bytes(b_with(replace={21: job_start(1, 110000, [])}))
    v["missing-app-start"] = lines_to_bytes(b_with(drop={1}))
    v["missing-app-end"] = lines_to_bytes(b_with(drop={22}))
    v["app-end-before-start"] = lines_to_bytes(b_with(replace={22: app_end(99000)}))
    v["stage-end-before-start"] = lines_to_bytes(b_with(replace={20: stage_completed(7, 0, 8, 101000, 100500)}))
    v["unmatched-task-start"] = lines_to_bytes(b_with(insert_at=19, extra=[task_start(7, 0, SPECULATIVE)]))
    v["untimed-success"] = lines_to_bytes(b_with(replace={12: task_end(7, 0, dict(b_task(0), finish=0))}))
    s9 = {"id": 20, "index": 0, "launch": 110000, "finish": 111000, "run": 1000}
    v["stage-without-events"] = lines_to_bytes(b_with(insert_at=22, extra=[task_start(9, 0, s9), task_end(9, 0, s9)]))
    v["invalid-version"] = lines_to_bytes(version_first("v4.1.4"))
    v["contradictory-version"] = lines_to_bytes(version_first("4.1.4") + [dump(log_start("3.5.10"))])
    v["job-start-stage-ids"] = lines_to_bytes(b_with(extra=[job_start(0, 101000, [(7, 0, 8), (6, 0, 8)])]))
    v["ambiguous-application-first"] = lines_to_bytes(
        b_with(replace={1: app_start(100000, app_id=None)}, extra=[app_start(100000)]))
    speculative_text = dump(extra_task_end())
    assert speculative_text.count(b'"Speculative":false') == 1
    v["non-boolean-speculative"] = lines_to_bytes(b_with(extra=[
        speculative_text.replace(b'"Speculative":false', b'"Speculative":"yes"')]))
    v["empty"] = b""
    v["whitespace-only"] = b" \n\t\r\n\n"
    v["metadata-only"] = lines_to_bytes([dump(log_start("4.1.4")), dump(env_update({"spark.sql.shuffle.partitions": "16"}))])
    v["unknown-only"] = lines_to_bytes([dump(unknown_event()), dump(unknown_event())])
    v["invalid-only"] = lines_to_bytes([b'{"Event":', b"not json"])
    v["many-warnings"] = lines_to_bytes(many_warnings(), final_lf=False)
    return v


def many_warnings():
    """Every located warning code, each twice where the registry allows it.

    INVALID_RECORD, DUPLICATE_EVENT, CONFLICTING_EVENT,
    UNKNOWN_TASK_END_REASON, UNCLASSIFIED_JOB_RESULT, CONTRADICTORY_VERSION
    and INVALID_VERSION twice; LEGACY_ATTEMPT_ID once per legacy record (18);
    UNTESTED_VERSION and TRUNCATED_RECORD once, as the registry allows no
    more. OVERSIZED_RECORD has its own vector.
    """
    t3 = task_end(7, 0, dict(b_task(3), reason="SomethingNew"))
    t4 = task_end(7, 0, dict(b_task(4), reason="SomethingElse"))
    b = []
    for line in b_with(replace={15: t3, 16: t4}):
        event = json.loads(line)
        if "Stage Info" in event:
            del event["Stage Info"]["Stage Attempt ID"]
        if event["Event"] in ("SparkListenerTaskStart", "SparkListenerTaskEnd"):
            del event["Stage Attempt ID"]
        b.append(dump(event))
    lines = [dump(log_start("3.4.1"))] + b
    # Lines 2 to 23 are B without Stage Attempt ID; 22 is its job end, 23 its application end.
    lines += [
        b"{",                                                   # 24 INVALID_RECORD
        dump(app_end(112000)),                                  # 25 DUPLICATE_EVENT
        dump(app_end(112000)),                                  # 26 DUPLICATE_EVENT
        dump(app_end(113000)),                                  # 27 CONFLICTING_EVENT
        dump(app_end(114000)),                                  # 28 CONFLICTING_EVENT
        dump(job_end(5, 111000, result="JobMaybe")),            # 29 UNCLASSIFIED_JOB_RESULT
        dump(job_end(6, 111000, result="JobPerhaps")),          # 30 UNCLASSIFIED_JOB_RESULT
        dump(log_start("3.5.10")),                              # 31 CONTRADICTORY_VERSION
        dump(log_start("3.5.9")),                               # 32 CONTRADICTORY_VERSION
        dump(log_start("4.1.4 ")),                              # 33 INVALID_VERSION
        dump(log_start("x")),                                   # 34 INVALID_VERSION
        b"not json",                                            # 35 INVALID_RECORD
        b'{"Event":"SparkListenerJobStart","Job ID":7,',        # 36 TRUNCATED_RECORD
    ]
    return lines


def oversized_line():
    """B, then an unknown event of exactly 16 MiB, then one byte more."""
    limit = 16 * 1024 * 1024

    def padded(size):
        head = b'{"Event":"com.example.synthetic.Big","Pad":"'
        tail = b'"}'
        return head + b"x" * (size - len(head) - len(tail)) + tail

    exact, over = padded(limit), padded(limit + 1)
    assert len(exact) == limit and len(over) == limit + 1
    return lines_to_bytes(b_lines() + [exact, over])


def too_many_jobs():
    """An application start then 100,001 job starts: one past the 100,000 job ceiling."""
    lines = [dump(app_start(1000))]
    lines += [b'{"Event":"SparkListenerJobStart","Job ID":%d,"Stage IDs":[]}' % i for i in range(100001)]
    return lines_to_bytes(lines)


def input_refusals():
    """Inputs refused before replay: (folder, file name, bytes)."""
    b = lines_to_bytes(b_lines())
    return [
        ("json-array", "events", b"[" + b",".join(b_lines()) + b"]\n"),
        ("pretty-printed", "events", json.dumps(app_start(1000), indent=2).encode() + b"\n"),
        ("zstd-content", "events", b"\x28\xb5\x2f\xfd" + b"\x00" * 12),
        ("gzip-content", "events.gz", b"\x1f\x8b\x08\x00" + b"\x00" * 12),
        ("codec-conflict", "events.zst", b),
        ("inprogress", "events.jsonl.inprogress", b),
    ]


# ------------------------------------------------------------------ ZIP mode

DOS_TIME, DOS_DATE = 0, 0x21  # 1980-01-01 00:00:00, fixed.


class Zip:
    """A minimal ZIP writer with every field under the caller's control."""

    def __init__(self):
        self.out = bytearray()
        self.central = []
        self.comment = b""
        self.zip64_eocd = False

    def add(self, name, data, method=8, flags=0, descriptor=False, zip64=False,
            mode=0o100644, raw=None, crc=None, usize=None, local_name=None):
        name = name if isinstance(name, bytes) else name.encode("utf-8")
        if raw is None:
            if method == 8:
                c = zlib.compressobj(6, zlib.DEFLATED, -15)
                raw = c.compress(data) + c.flush()
            else:
                raw = data
        crc = zlib.crc32(data) if crc is None else crc
        usize = len(data) if usize is None else usize
        csize = len(raw)
        if descriptor:
            flags |= 0x08
        offset = len(self.out)
        lname = name if local_name is None else local_name
        local_extra = struct.pack("<HHQQ", 1, 16, usize, csize) if zip64 else b""
        l_crc, l_c, l_u = (0, 0, 0) if descriptor else (crc, csize, usize)
        if zip64 and not descriptor:
            l_c, l_u = 0xFFFFFFFF, 0xFFFFFFFF
        self.out += struct.pack("<IHHHHHIIIHH", 0x04034B50, 45 if zip64 else 20, flags, method,
                                DOS_TIME, DOS_DATE, l_crc, l_c, l_u, len(lname), len(local_extra))
        self.out += lname + local_extra + raw
        if descriptor:
            if zip64:
                self.out += struct.pack("<IIQQ", 0x08074B50, crc, csize, usize)
            else:
                self.out += struct.pack("<IIII", 0x08074B50, crc, csize, usize)
        self.central.append((name, flags, method, crc, csize, usize, offset, zip64, mode))

    def add_dir(self, name):
        self.add(name, b"", method=0, mode=0o40755)

    def bytes(self):
        cd = bytearray()
        for name, flags, method, crc, csize, usize, offset, zip64, mode in self.central:
            extra = b""
            c, u, o = csize, usize, offset
            if zip64:
                extra = struct.pack("<HHQQQ", 1, 24, usize, csize, offset)
                c, u, o = 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF
            cd += struct.pack("<IHHHHHHIIIHHHHHII", 0x02014B50, (3 << 8) | 45 if zip64 else (3 << 8) | 20,
                              45 if zip64 else 20, flags, method, DOS_TIME, DOS_DATE, crc, c, u,
                              len(name), len(extra), 0, 0, 0, (mode << 16) & 0xFFFFFFFF, o)
            cd += name + extra
        cd_offset = len(self.out)
        out = bytearray(self.out) + cd
        n = len(self.central)
        if self.zip64_eocd:
            z64 = len(out)
            out += struct.pack("<IQHHIIQQQQ", 0x06064B50, 44, 45, 45, 0, 0, n, n, len(cd), cd_offset)
            out += struct.pack("<IIQI", 0x07064B50, 0, z64, 1)
            out += struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, 0xFFFF, 0xFFFF, 0xFFFFFFFF, 0xFFFFFFFF,
                               len(self.comment))
        else:
            out += struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, n, n, len(cd), cd_offset, len(self.comment))
        return bytes(out + self.comment)


def deflate_with_damage(data, cut_at, damage):
    """Deflate `data[:cut_at]`, end on a full-flush boundary, then add `damage`.

    damage is b"" (data cut short there) or b"\\x07" (a final block with the
    invalid block type 3). Every conforming decoder has emitted exactly
    data[:cut_at] when it detects either.
    """
    c = zlib.compressobj(6, zlib.DEFLATED, -15)
    raw = c.compress(data[:cut_at]) + c.flush(zlib.Z_FULL_FLUSH)
    return raw + damage


def line_end_offset(data, line_number):
    """Byte offset just after the LF that ends `line_number` (one-based)."""
    pos = 0
    for _ in range(line_number):
        pos = data.index(b"\n", pos) + 1
    return pos


def zips():
    b = lines_to_bytes(b_lines())
    v = {}

    def one(**kw):
        z = Zip()
        z.add("application_1_0001", b, **kw)
        return z

    v["zip-baseline-b"] = one().bytes()
    v["zip-stored"] = one(method=0).bytes()
    z = Zip()
    z.add_dir("application_1_0001/")
    z.add("application_1_0001/application_1_0001", b)
    v["zip-folder"] = z.bytes()
    z = Zip()
    z.add_dir("logs/")
    z.add("logs/application_1_0001", b)
    z.add("logs/.DS_Store", b"\x00\x00\x00\x01Bud1")
    z.add_dir("__MACOSX/")
    z.add_dir("__MACOSX/logs/")
    z.add("__MACOSX/logs/._application_1_0001", b"\x00\x05\x16\x07")
    z.add("logs/appstatus_application_1_0001", b"")
    v["zip-macos"] = z.bytes()
    v["zip-descriptor"] = one(descriptor=True).bytes()
    z = one(zip64=True)
    z.zip64_eocd = True
    v["zip64"] = z.bytes()
    z = one()
    z.comment = b"synthetic archive comment"
    v["zip-comment"] = z.bytes()
    z = Zip()
    z.add("application_1_0001.inprogress", b)
    v["zip-inprogress"] = z.bytes()

    z = Zip()
    z.add("application_1_0001_1", b)
    z.add("application_1_0001_2", b)
    v["zip-two-attempts"] = z.bytes()
    z = Zip()
    z.add(".DS_Store", b"\x00")
    z.add_dir("__MACOSX/")
    v["zip-empty"] = z.bytes()
    z = Zip()
    z.add_dir("eventlog_v2_application_1_0001/")
    z.add("eventlog_v2_application_1_0001/events_1_application_1_0001", b)
    z.add("eventlog_v2_application_1_0001/events_2_application_1_0001", b)
    z.add("eventlog_v2_application_1_0001/appstatus_application_1_0001", b"")
    v["zip-rolling"] = z.bytes()
    z = Zip()
    z.add("a/b/application_1_0001", b)
    v["zip-deep"] = z.bytes()
    z = Zip()
    z.add("application_1_0001.zip", b)
    v["zip-nested"] = z.bytes()
    z = Zip()
    z.add("application_1_0001", one().bytes())
    v["zip-nested-content"] = z.bytes()
    z = Zip()
    z.add("application_1_0001", b"\x28\xb5\x2f\xfd" + b"\x00" * 12)
    v["zip-compressed-member"] = z.bytes()

    unsafe = {
        "zip-unsafe-dotdot": b"../evil",
        "zip-unsafe-absolute": b"/evil",
        "zip-unsafe-drive": b"C:/evil",
        "zip-unsafe-backslash": b"logs\\evil",
        "zip-unsafe-empty-component": b"logs//evil",
        "zip-unsafe-control": b"evil\x01name",
        "zip-unsafe-not-utf8": b"evil\xff",
        "zip-unsafe-long": b"n" * 1025,
    }
    for folder, bad in unsafe.items():
        z = Zip()
        z.add("application_1_0001", b)
        z.add(bad, b"x")
        v[folder] = z.bytes()
    z = Zip()
    z.add("application_1_0001", b)
    z.add("link", b"/etc/passwd", method=0, mode=0o120777)
    v["zip-unsafe-symlink"] = z.bytes()

    v["zip-encrypted"] = one(flags=0x01).bytes()
    v["zip-bzip2"] = one(method=12, raw=b"BZh9" + b"\x00" * 8).bytes()
    v["zip-crc-mismatch"] = one(crc=zlib.crc32(b) ^ 1).bytes()
    flipped = b.replace(b'"Timestamp":112000', b'"Timestamp":112001')
    v["zip-stored-flip"] = one(method=0, raw=flipped, crc=zlib.crc32(b)).bytes()
    v["zip-size-overrun"] = one(usize=len(b) - 1).bytes()
    v["zip-local-mismatch"] = one(local_name=b"application_9_9999").bytes()
    good = bytearray(one().bytes())
    cd_at = good.rindex(b"PK\x01\x02")
    good[cd_at:cd_at + 4] = b"PK\x01\x09"
    v["zip-bad-cd"] = bytes(good)
    v["zip-declared-huge"] = one(zip64=True, usize=64 * 1024 ** 3 + 1).bytes()

    all22 = len(b)
    after19 = line_end_offset(b, 19)
    mid20 = after19 + 40
    mid1 = 30
    v["zip-damaged-late"] = one(raw=deflate_with_damage(b, all22, b"\x07")).bytes()
    v["zip-truncated-late"] = one(raw=deflate_with_damage(b, after19, b"")).bytes()
    v["zip-damaged-midline"] = one(raw=deflate_with_damage(b, mid20, b"\x07")).bytes()
    v["zip-damaged-early"] = one(raw=deflate_with_damage(b, mid1, b"\x07")).bytes()
    return v


# ------------------------------------------------------------------ slice 003

def one_stage(tasks, app=(500, 4000), stage=(1000, 3000), job=None, stage_id=0):
    """One job running one stage attempt; tasks start and end in list order."""
    job = job or stage
    n = len(tasks)
    return ([app_start(app[0]), job_start(0, job[0], [(stage_id, 0, n)]),
             stage_submitted(stage_id, 0, n, stage[0])]
            + [task_start(stage_id, 0, t) for t in tasks]
            + [task_end(stage_id, 0, t) for t in tasks]
            + [stage_completed(stage_id, 0, n, stage[0], stage[1]), job_end(0, job[1]), app_end(app[1])])


def winner(i, task_id=None, launch=1000, duration=1000, **extra):
    t = {"id": i if task_id is None else task_id, "index": i, "launch": launch,
         "finish": launch + duration, "run": duration}
    t.update(extra)
    return t


def shuffle_read_tail():
    """12 winners of 1000 ms; 11 read 600,000 local + 400,000 remote, task 11 reads
    200,000,000 + 100,000,000."""
    tasks = [winner(i, local=600000, remote=400000) for i in range(11)]
    tasks.append(winner(11, local=200000000, remote=100000000))
    return one_stage(tasks)


def shuffle_read_tail_edges():
    """Stages 1 to 4 in one job, each [1000k, 1000k + 1000], tasks launched at 1000k
    for 1000 ms, local bytes only. The last index of each holds the largest read."""
    designs = [
        (1, [100000000] * 9 + [500000000]),   # exactly 5 x median
        (2, [1000000] * 9 + [268435456]),     # exactly the threshold
        (3, [1000000] * 8 + [300000000]),     # nine winners
        (4, [0] * 9 + [300000000]),           # median 0
    ]
    events = [app_start(1000), job_start(0, 1000, [(s, 0, len(r)) for s, r in designs])]
    next_id = 0
    for stage_id, reads in designs:
        start = 1000 * stage_id
        tasks = []
        for i, value in enumerate(reads):
            tasks.append(winner(i, task_id=next_id, launch=start, local=value))
            next_id += 1
        events.append(stage_submitted(stage_id, 0, len(tasks), start))
        events += [task_start(stage_id, 0, t) for t in tasks]
        events += [task_end(stage_id, 0, t) for t in tasks]
        events.append(stage_completed(stage_id, 0, len(tasks), start, start + 1000))
    return events + [job_end(0, 5000), app_end(6000)]


def shuffle_read_tail_withheld():
    """Stage 1.0: task 11 of 12 winners reads 300,000,000 (others 1,000,000), plus an
    untimed success (task 12, index 12, Finish Time 0). Stage 2.0: the same reads on
    tasks 13 to 24, but task 13 has no Local Bytes Read."""
    s1 = [winner(i, local=1000000) for i in range(11)] + [winner(11, local=300000000)]
    s1.append({"id": 12, "index": 12, "launch": 1000, "finish": 0, "run": 1000, "local": 1000000})
    s2 = [winner(i, task_id=13 + i, launch=2000, local=1000000) for i in range(11)]
    s2.append(winner(11, task_id=24, launch=2000, local=300000000))
    s2[0]["drop_shuffle_read_keys"] = ["Local Bytes Read"]
    events = [app_start(1000), job_start(0, 1000, [(1, 0, 13), (2, 0, 12)]),
              stage_submitted(1, 0, 13, 1000)]
    events += [task_start(1, 0, t) for t in s1] + [task_end(1, 0, t) for t in s1]
    events += [stage_completed(1, 0, 13, 1000, 2000), stage_submitted(2, 0, 12, 2000)]
    events += [task_start(2, 0, t) for t in s2] + [task_end(2, 0, t) for t in s2]
    return events + [stage_completed(2, 0, 12, 2000, 3000), job_end(0, 3000), app_end(4000)]


def spill_tails():
    """Six attempts of stage 0.0: five successes and a failed attempt of index 5.
    Disk and memory spill on tasks 3, 4 (successes) and 5 (failed)."""
    tasks = [winner(i) for i in range(3)]
    tasks.append(winner(3, disk_spill=101, memory_spill=1))
    tasks.append(winner(4, disk_spill=200, memory_spill=2))
    tasks.append(winner(5, duration=500, reason="ExceptionFailure", disk_spill=300, memory_spill=3))
    return one_stage(tasks, app=(500, 3500), stage=(1000, 2500))


def failed_attempts_cost():
    tasks = [
        {"id": 0, "index": 0, "launch": 1000, "finish": 2000, "run": 1000},
        {"id": 1, "index": 1, "launch": 1000, "finish": 1600, "run": 500, "reason": "ExceptionFailure"},
        {"id": 2, "index": 2, "launch": 1000, "finish": 1300, "run": 250, "reason": "FetchFailed"},
        {"id": 3, "index": 1, "attempt": 1, "launch": 1600, "finish": 2600, "run": 1000},
        {"id": 4, "index": 2, "attempt": 1, "launch": 1300, "finish": 2300, "run": 1000},
        {"id": 5, "index": 0, "attempt": 1, "speculative": True, "reason": "TaskKilled",
         "launch": 1500, "finish": 2000, "run": 400},
        {"id": 6, "index": 3, "launch": 1000, "finish": 2000, "run": 1000},
        {"id": 7, "index": 3, "attempt": 1, "speculative": True, "reason": "TaskKilled",
         "launch": 1500, "finish": 0, "run": 300},
    ]
    return one_stage(tasks, app=(500, 4000), stage=(1000, 3000))


def task_time_vector():
    tasks = [
        {"id": 0, "index": 0, "launch": 1000, "finish": 3000, "run": 1500, "deser": 100, "ser": 50,
         "getting_result": 2900, "gc": 300, "fetch_wait": 200, "write_time": 400000000,
         "cpu": 1000000000},
        {"id": 1, "index": 1, "launch": 1000, "finish": 2000, "run": 1000, "deser": 100, "ser": 0,
         "getting_result": 0, "gc": 100, "fetch_wait": 50, "write_time": 100000000, "cpu": 500000000},
        {"id": 2, "index": 2, "launch": 1000, "finish": 1000, "run": 10, "deser": 5, "ser": 5,
         "getting_result": 0, "gc": 0, "fetch_wait": 0, "write_time": 1000000, "cpu": 3000000},
    ]
    return one_stage(tasks, app=(500, 4000), stage=(1000, 3000))


def wall_time_vector():
    t0 = {"id": 0, "index": 0, "launch": 500, "finish": 2500, "run": 2000}
    t1 = {"id": 1, "index": 1, "launch": 2000, "finish": 4000, "run": 2000}
    t2 = {"id": 2, "index": 0, "launch": 3000, "finish": 5500, "run": 2500}
    t3 = {"id": 3, "index": 1, "launch": 3500, "finish": 4500, "run": 1000}
    t4 = {"id": 4, "index": 0, "launch": 8000, "finish": 9000, "run": 1000}
    return [
        app_start(1000),
        job_start(0, 2000, [(0, 0, 2), (1, 0, 2)]),
        stage_submitted(0, 0, 2, 2000),
        task_start(0, 0, t0), task_start(0, 0, t1),
        stage_submitted(1, 0, 2, 3000),
        task_start(1, 0, t2), task_start(1, 0, t3),
        task_end(0, 0, t0), task_end(0, 0, t1), task_end(1, 0, t3), task_end(1, 0, t2),
        stage_completed(0, 0, 2, 2000, 5000),
        stage_completed(1, 0, 2, 3000, 6000),
        job_end(0, 6000),
        job_start(1, 8000, [(2, 0, 1)]),
        stage_submitted(2, 0, 1, 8000),
        task_start(2, 0, t4), task_end(2, 0, t4),
        stage_completed(2, 0, 1, 8000, 9500),
        job_end(1, 10000),
        job_start(2, 12000, []),
        job_end(2, 13000),
        app_end(20000),
    ]


def wall_time_untimed():
    t0 = {"id": 0, "index": 0, "launch": 2000, "finish": 3000, "run": 1000}
    t1 = {"id": 1, "index": 1, "launch": 2500, "finish": 0, "run": 100, "reason": "ExceptionFailure"}
    t2 = {"id": 2, "index": 0, "launch": 6500, "finish": 7000, "run": 500}
    return [
        app_start(1000),
        job_start(0, 2000, [(0, 0, 2)]),
        stage_submitted(0, 0, 2, 2000),
        task_start(0, 0, t0), task_start(0, 0, t1),
        task_end(0, 0, t0), task_end(0, 0, t1),
        stage_completed(0, 0, 2, 2000, 5000),
        job_end(0, 6000),
        job_start(1, 6500, [(1, 0, 1)]),
        task_start(1, 0, t2), task_end(1, 0, t2),
        stage_completed(1, 0, 1, None, 7000),
        job_end(1, None),
        app_end(10000),
    ]


def counters_3_5():
    tasks = [dict(t, drop_metric_keys=["Peak On Heap Execution Memory", "Peak Off Heap Execution Memory"])
             for t in b_tasks()]
    return [dump(log_start("3.5.10"))] + [dump(e) for e in section_12(tasks=tasks)]


def p95_twenty():
    durations = [1000] * 17 + [3000, 5000, 9000]
    return one_stage([winner(i, duration=d) for i, d in enumerate(durations)],
                     app=(500, 11000), stage=(1000, 10000))


def slice_003():
    v = {}
    v["shuffle-read-tail"] = events_bytes(shuffle_read_tail())
    v["shuffle-read-tail-edges"] = events_bytes(shuffle_read_tail_edges())
    v["shuffle-read-tail-withheld"] = events_bytes(shuffle_read_tail_withheld())
    v["spill-tails"] = events_bytes(spill_tails())
    v["failed-attempts-cost"] = events_bytes(failed_attempts_cost())
    v["task-time"] = events_bytes(task_time_vector())
    v["wall-time"] = events_bytes(wall_time_vector())
    v["wall-time-untimed"] = events_bytes(wall_time_untimed())
    v["counters-3-5"] = lines_to_bytes(counters_3_5())
    v["p95-twenty"] = events_bytes(p95_twenty())
    v["bad-getting-result-time"] = lines_to_bytes(b_with(extra=[
        task_99_replacing(b'"Getting Result Time":0', b'"Getting Result Time":-5')]))
    repeat3 = dump(task_end(7, 0, b_task(3)))
    assert repeat3.count(b'"Executor CPU Time":0') == 1
    v["conflicting-extra-counter"] = lines_to_bytes(b_with(extra=[
        repeat3.replace(b'"Executor CPU Time":0', b'"Executor CPU Time":1')]))
    v["read-bytes-tail"] = events_bytes(section_12(tasks=[
        dict(t, local=360, remote=240) if t["id"] == 7 else t for t in b_tasks()]))
    v["memory-spill-b"] = events_bytes(section_12(tasks=[dict(t, memory_spill=512) if t["id"] == 7 else t
                                                         for t in b_tasks()]))
    v["input-bytes-b"] = events_bytes(section_12(tasks=[dict(t, input=1000) for t in b_tasks()]))
    v["input-bytes-missing"] = events_bytes(section_12(tasks=[
        dict(t, drop_input_keys=["Bytes Read"]) if t["id"] == 3 else t for t in b_tasks()]))
    for folder, overrides in [
        ("settings-b2", {"spark.executor.memory": "8g"}),
        ("settings-same-meaning", {"spark.executor.memory": "4096m", "spark.speculation": "true",
                                   "spark.memory.storageFraction": "0.5"}),
        ("settings-512mb", {"spark.driver.memory": "512mb"}),
        ("settings-512m", {"spark.driver.memory": "512m"}),
        ("settings-malformed-size", {"spark.executor.memory": "4 g"}),
        ("settings-bare-number", {"spark.executor.memory": "4096"}),
    ]:
        v[folder] = lines_to_bytes(settings(overrides=overrides))
    return v


# ------------------------------------------------------------------ slice 011

# Vector E (slice 011 spec US1 scenario 1): baseline B with every task reading
# 250,000,000 input bytes, 90,000,000 local and 60,000,000 remote shuffle
# bytes, writing 50,000,000 shuffle bytes, and spending 500,000 ns of executor
# CPU per millisecond of run time. Everything else, disk spill included, is B's.
def e_tasks(**changes):
    tasks = []
    for t in b_tasks():
        e = dict(t, input=250_000_000, local=90_000_000, remote=60_000_000,
                 shuffle_write=50_000_000, cpu=t["run"] * 500_000)
        for key, value in changes.items():
            e[key] = value(e) if callable(value) else value
        tasks.append(e)
    return tasks


def efficiency_extreme():
    """huge-counters with 1 input byte and Executor CPU Time 2^64 - 1 on each
    of its two tasks (research R9): the largest scaled numerators over the
    smallest positive input, printed in full."""
    events = huge_counters()
    for e in events:
        if e["Event"] == "SparkListenerTaskEnd":
            e["Task Metrics"]["Input Metrics"]["Bytes Read"] = 1
            e["Task Metrics"]["Executor CPU Time"] = U64_MAX
    return events


def slice_011():
    v = {}
    v["efficiency-e"] = events_bytes(section_12(tasks=e_tasks()))
    v["efficiency-e2"] = events_bytes(section_12(tasks=e_tasks(input=500_000_000)))
    v["efficiency-e3"] = events_bytes(section_12(tasks=e_tasks(local=180_000_000, remote=120_000_000)))
    v["efficiency-no-cpu"] = events_bytes(section_12(tasks=e_tasks(drop_metric_keys=["Executor CPU Time"])))
    v["efficiency-cpu-incomplete"] = events_bytes(section_12(tasks=[
        dict(t, drop_metric_keys=["Executor CPU Time"]) if t["id"] == 3 else t for t in e_tasks()]))
    v["efficiency-no-end"] = lines_to_bytes([dump(e) for e in section_12(tasks=e_tasks())][:-1])
    v["efficiency-no-spill"] = events_bytes(section_12(tasks=e_tasks(disk_spill=0)))
    v["efficiency-extreme"] = events_bytes(efficiency_extreme())
    return v


# ------------------------------------------------------------------ registry of inputs

def build_all():
    """Every input as {relative path: bytes}."""
    files = {}

    def jsonl(folder, events_or_lines):
        files["%s/events.jsonl" % folder] = (
            events_or_lines if isinstance(events_or_lines, bytes) else events_bytes(events_or_lines))

    jsonl("idle", idle())
    jsonl("baseline-b", section_12())
    jsonl("candidate-c", section_12(app_end_ts=115000))
    jsonl("variant-r", section_12(speculative=SPECULATIVE))
    jsonl("variant-d", section_12(speculative=SPECULATIVE, duplicate_kill=True))
    jsonl("variant-m", section_12(tasks=variant_m_tasks()))
    jsonl("seven-tasks", section_12(tasks=seven_tasks()))
    jsonl("overlapping-jobs", overlapping_jobs())
    jsonl("half-ms-median", half_ms_median())

    jsonl("killed-no-metrics", killed_no_metrics())
    jsonl("speculative-counts", speculative_counts())
    jsonl("speculative-success", speculative_success())
    jsonl("stage-retry", stage_retry())
    jsonl("huge-counters", huge_counters())
    jsonl("many-stages", many_stages())
    jsonl("job-end-only", lines_to_bytes(job_end_only()))
    jsonl("task-reasons", task_reasons())
    jsonl("untested-version", lines_to_bytes(version_first("3.4.1")))
    jsonl("tested-version", lines_to_bytes(version_first("4.1.4")))
    jsonl("legacy-attempt-ids", lines_to_bytes(legacy_attempt_ids()))
    jsonl("mixed-attempt-ids", lines_to_bytes(mixed_attempt_ids()))
    jsonl("settings", lines_to_bytes(settings()))
    jsonl("settings-conflict", lines_to_bytes(settings(conflict=True)))

    for folder, data in damaged().items():
        jsonl(folder, data)
    for folder, data in slice_003().items():
        jsonl(folder, data)
    for folder, data in slice_011().items():
        jsonl(folder, data)
    for folder, name, data in input_refusals():
        files["%s/%s" % (folder, name)] = data
    files["input-directory/events.d/placeholder.txt"] = b"A directory is not an event log.\n"
    for folder, data in zips().items():
        files["%s/events.zip" % folder] = data

    for rel, data in slice002.build(b_lines, lines_to_bytes, app_start, Zip).items():
        files[rel] = data
    files["zip-set-entries/events.zip"] = slice002.zip_set_entries(Zip)
    for rel, data in slice002.build_vendor(b_lines, lines_to_bytes, Zip).items():
        files[rel] = data

    for folder, data in slice_005().items():
        jsonl(folder, data)

    files["oversized-line/events.jsonl"] = oversized_line
    files["too-many-jobs/events.jsonl"] = too_many_jobs
    return files


# ------------------------------------------------------------------ slice 005: check

def slice_005():
    """The vectors of slice 005's check pairs (specs/005-check tasks.md T004),
    each baseline B with one change, or the idle log with none of its time."""
    spill = b_tasks()
    spill[7]["disk_spill"] = 8192  # candidate-spill: task 7 spills twice B's bytes
    missing = b_tasks()
    missing[2]["drop_metric_keys"] = ["Disk Bytes Spilled"]  # missing-disk-spill
    return {
        "candidate-spill": section_12(tasks=spill),
        "missing-disk-spill": section_12(tasks=missing),
        # zero-runtime: an application that starts and ends at the same instant, with no job.
        "zero-runtime": [app_start(1000), app_end(1000)],
    }


def materialise(value):
    return value() if callable(value) else value


def main(argv):
    missing_only = "--missing" in argv
    for rel, value in build_all().items():
        path = os.path.join(HERE, rel)
        if missing_only and os.path.exists(path):
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(materialise(value))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
