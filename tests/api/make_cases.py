#!/usr/bin/env python3
"""Write the synthetic corner cases of research R17 under tests/.out/cases/.

Each case is one event log, derived deterministically from the committed FX1
Spark 4.1.4 plain capture or written from scratch, in its own directory
tests/.out/cases/<id>/, with `cases.json` listing every case's ID, purpose,
file name and SHA-256. The goldens owner adds them to goldens/golden_inputs.py
and captures their goldens from the pinned History Server (owner item O4);
until a golden exists, the tests that use a case skip it with that reason.
Nothing here decides what the History Server answers.

Merge cases use 001c's two-attempt pair (tests/serve/inputs/attempts/), not a
second pair.

Usage:
    python3 -I tests/api/make_cases.py [--out DIR]
"""

import argparse
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
FX1 = os.path.join(ROOT, "fixtures", "spark", "4.1.4", "plain", "events", "local-1798569272368")
OUT = os.path.join(ROOT, "tests", ".out", "cases")

T0 = 1798569271014


def fx1_lines():
    with open(FX1, "rb") as f:
        return [l for l in f.read().split(b"\n") if l]


def dump(ev):
    """One event line as Spark writes it: compact, keys in the given order."""
    return json.dumps(ev, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def raw_dump(ev):
    """As dump, but with escapes left to the caller (ensure_ascii keeps \\uXXXX)."""
    return json.dumps(ev, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def edit(lines, event, fn, nth=0):
    """Apply fn to the nth parsed line whose Event is `event`; returns new lines."""
    out, seen = [], 0
    for l in lines:
        ev = json.loads(l)
        if ev.get("Event") == event:
            if seen == nth:
                r = fn(ev)
                out.append(r if isinstance(r, bytes) else dump(r))
                seen += 1
                continue
            seen += 1
        out.append(l)
    if seen <= nth:
        raise SystemExit("no %s number %d" % (event, nth))
    return out


def text_replace(lines, event, old, new, nth=0):
    """Replace bytes `old` by `new` in the nth line of `event`, keeping every other byte."""
    out, seen = [], 0
    for l in lines:
        if l.startswith(b'{"Event":"%s"' % event.encode()):
            if seen == nth:
                if old not in l:
                    raise SystemExit("%r not in %s" % (old, event))
                l = l.replace(old, new, 1)
            seen += 1
        out.append(l)
    return out


def drop_key(ev, key):
    ev = dict(ev)
    ev.pop(key)
    return ev


# ---------------------------------------------------------------- generated logs

def base_events(app_id, name="bloodpipe-case", user="case"):
    return [
        {"Event": "SparkListenerLogStart", "Spark Version": "4.1.4"},
        {"Event": "SparkListenerResourceProfileAdded", "Resource Profile Id": 0,
         "Executor Resource Requests": {"cores": {"Resource Name": "cores", "Amount": 1, "Discovery Script": "", "Vendor": ""}},
         "Task Resource Requests": {"cpus": {"Resource Name": "cpus", "Amount": 1.0}}},
        {"Event": "SparkListenerExecutorAdded", "Timestamp": T0 + 10, "Executor ID": "driver",
         "Executor Info": {"Host": "case-host", "Total Cores": 4, "Log Urls": {}, "Attributes": {}, "Resources": {},
                           "Resource Profile Id": 0}},
        {"Event": "SparkListenerBlockManagerAdded", "Block Manager ID": {"Executor ID": "driver", "Host": "case-host", "Port": 40000},
         "Maximum Memory": 455501414, "Timestamp": T0 + 20, "Maximum Onheap Memory": 455501414, "Maximum Offheap Memory": 0},
        {"Event": "SparkListenerEnvironmentUpdate", "JVM Information": {"Java Home": "/opt/java", "Java Version": "21", "Scala Version": "version 2.13.17"},
         "Spark Properties": {"spark.app.name": name}, "Hadoop Properties": {}, "System Properties": {}, "Metrics Properties": {},
         "Classpath Entries": {}},
        {"Event": "SparkListenerApplicationStart", "App Name": name, "App ID": app_id, "Timestamp": T0, "User": user},
    ]


def stage_info(sid, ntasks, submitted=None, completed=None):
    st = {"Stage ID": sid, "Stage Attempt ID": 0, "Stage Name": "stage %d" % sid, "Number of Tasks": ntasks,
          "RDD Info": [], "Parent IDs": [], "Details": "", "Accumulables": [], "Resource Profile Id": 0,
          "Shuffle Push Enabled": False, "Shuffle Push Mergers Count": 0}
    if submitted is not None:
        st["Submission Time"] = submitted
    if completed is not None:
        st["Completion Time"] = completed
    return st


def task_info(tid, index, launch, finish=0, executor="driver"):
    return {"Task ID": tid, "Index": index, "Attempt": 0, "Partition ID": index, "Launch Time": launch,
            "Executor ID": executor, "Host": "case-host", "Locality": "PROCESS_LOCAL", "Speculative": False,
            "Getting Result Time": 0, "Finish Time": finish, "Failed": False, "Killed": False, "Accumulables": []}


def task_metrics(run_time, cpu_time=1000):
    return {"Executor Deserialize Time": 1, "Executor Deserialize CPU Time": 1, "Executor Run Time": run_time,
            "Executor CPU Time": cpu_time, "Peak Execution Memory": 0, "Result Size": 100, "JVM GC Time": 0,
            "Result Serialization Time": 0, "Memory Bytes Spilled": 0, "Disk Bytes Spilled": 0,
            "Shuffle Read Metrics": {"Remote Blocks Fetched": 0, "Local Blocks Fetched": 0, "Fetch Wait Time": 0,
                                     "Remote Bytes Read": 0, "Remote Bytes Read To Disk": 0, "Local Bytes Read": 0,
                                     "Total Records Read": 0, "Remote Requests Duration": 0},
            "Shuffle Write Metrics": {"Shuffle Bytes Written": 0, "Shuffle Write Time": 0, "Shuffle Records Written": 0},
            "Input Metrics": {"Bytes Read": 0, "Records Read": 0},
            "Output Metrics": {"Bytes Written": 0, "Records Written": 0}, "Updated Blocks": []}


def task_end(sid, tid, index, launch, finish, metrics=True, cpu_time=1000):
    ev = {"Event": "SparkListenerTaskEnd", "Stage ID": sid, "Stage Attempt ID": 0, "Task Type": "ResultTask",
          "Task End Reason": {"Reason": "Success"}, "Task Info": task_info(tid, index, launch, finish),
          "Task Executor Metrics": {}}
    if metrics:
        ev["Task Metrics"] = task_metrics(finish - launch, cpu_time)
    return ev


def job(jid, sid, ntasks, t, first_tid, props=None):
    """A job with one stage of `ntasks` successful tasks, starting at time t."""
    evs = [{"Event": "SparkListenerJobStart", "Job ID": jid, "Submission Time": t,
            "Stage Infos": [stage_info(sid, ntasks)], "Stage IDs": [sid], "Properties": props or {}},
           {"Event": "SparkListenerStageSubmitted", "Stage Info": stage_info(sid, ntasks, submitted=t), "Properties": props or {}}]
    for i in range(ntasks):
        tid = first_tid + i
        evs.append({"Event": "SparkListenerTaskStart", "Stage ID": sid, "Stage Attempt ID": 0,
                    "Task Info": task_info(tid, i, t + 1)})
        evs.append(task_end(sid, tid, i, t + 1, t + 3))
    evs.append({"Event": "SparkListenerStageCompleted", "Stage Info": stage_info(sid, ntasks, submitted=t, completed=t + 4)})
    evs.append({"Event": "SparkListenerJobEnd", "Job ID": jid, "Completion Time": t + 5, "Job Result": {"Result": "JobSucceeded"}})
    return evs


def app_end(t):
    return {"Event": "SparkListenerApplicationEnd", "Timestamp": t}


def write_events(evs):
    return [dump(e) for e in evs]


# ---------------------------------------------------------------- the cases

def case_text_edges(lines):
    """Lone surrogate and supplementary character in App Name, a property and an SQL description."""
    ls = text_replace(lines, "SparkListenerApplicationStart", b'"App Name":"bloodpipe-fixture"',
                      b'"App Name":"lone \\uD800 and \\ud83d\\ude00 \xf0\x9f\x98\x80 name"')
    ls = text_replace(ls, "SparkListenerEnvironmentUpdate", b'"spark.app.name":"bloodpipe-fixture"',
                      b'"spark.app.name":"bloodpipe \\uDC00\\uD800 \xf0\x90\x80\x80 fixture"')
    ls = text_replace(ls, "org.apache.spark.sql.execution.ui.SparkListenerSQLExecutionStart",
                      b'"description":"range, repartition and aggregate"',
                      b'"description":"range \\uDBFF, repartition \\uD834\\uDD1E and aggregate"')
    return ls


def case_controls(lines):
    """ESC, DEL and U+009B in App Name."""
    return text_replace(lines, "SparkListenerApplicationStart", b'"App Name":"bloodpipe-fixture"',
                        b'"App Name":"esc \\u001b[31m del \x7f csi \xc2\x9b end"')


def case_no_task_metrics(lines):
    """A task end without Task Metrics."""
    return edit(lines, "SparkListenerTaskEnd", lambda ev: drop_key(ev, "Task Metrics"), nth=3)


def case_cpu_2_53(lines):
    """Executor CPU Time of 2^53 + 1 in a stage that has a task summary."""
    def fn(ev):
        ev["Task Metrics"]["Executor CPU Time"] = (1 << 53) + 1
        return ev
    return edit(lines, "SparkListenerTaskEnd", fn, nth=0)


def case_no_user(lines):
    return edit(lines, "SparkListenerApplicationStart", lambda ev: drop_key(ev, "User"))


def case_no_app_id(lines):
    return edit(lines, "SparkListenerApplicationStart", lambda ev: drop_key(ev, "App ID"))


def truncated(lines):
    """Every line, the last one cut in half with no LF after it."""
    body = b"\n".join(lines[:-1]) + b"\n"
    last = lines[-1]
    return body + last[: len(last) // 2]


def case_number_forms(lines):
    """Numbers written as 1.0, 1e3 and -0 where Spark reads integers."""
    ls = text_replace(lines, "SparkListenerTaskEnd", b'"Executor Run Time":', b'"Executor Run Time":1e3,"X":', nth=1)
    ls = text_replace(ls, "SparkListenerTaskEnd", b'"Result Size":', b'"Result Size":2.0,"X":', nth=2)
    ls = text_replace(ls, "SparkListenerTaskEnd", b'"JVM GC Time":', b'"JVM GC Time":-0,"X":', nth=3)
    return ls


def case_above_long(lines):
    """A value above 2^63 - 1 where Spark reads a Long."""
    return text_replace(lines, "SparkListenerTaskEnd", b'"Memory Bytes Spilled":', b'"Memory Bytes Spilled":9223372036854775808,"X":', nth=0)


def case_total_above_long(lines):
    """Two task metrics whose stage total is above 2^63 - 1."""
    big = (1 << 62) + 1

    def fn(ev):
        ev["Task Metrics"]["Disk Bytes Spilled"] = big
        return ev
    ls = edit(lines, "SparkListenerTaskEnd", fn, nth=0)
    return edit(ls, "SparkListenerTaskEnd", fn, nth=1)


def case_retention_jobs():
    evs = base_events("local-retention-jobs")
    t = T0 + 1000
    for j in range(1001):
        evs += job(j, j, 1, t + 10 * j, j)
    evs.append(app_end(t + 20000))
    return write_events(evs)


def case_retention_stages():
    evs = base_events("local-retention-stages")
    t = T0 + 1000
    sids = list(range(1001))
    evs.append({"Event": "SparkListenerJobStart", "Job ID": 0, "Submission Time": t,
                "Stage Infos": [stage_info(s, 1) for s in sids], "Stage IDs": sids, "Properties": {}})
    for s in sids:
        ts = t + 10 * s
        evs.append({"Event": "SparkListenerStageSubmitted", "Stage Info": stage_info(s, 1, submitted=ts), "Properties": {}})
        evs.append({"Event": "SparkListenerTaskStart", "Stage ID": s, "Stage Attempt ID": 0, "Task Info": task_info(s, 0, ts + 1)})
        evs.append(task_end(s, s, 0, ts + 1, ts + 3))
        evs.append({"Event": "SparkListenerStageCompleted", "Stage Info": stage_info(s, 1, submitted=ts, completed=ts + 4)})
    evs.append({"Event": "SparkListenerJobEnd", "Job ID": 0, "Completion Time": t + 20000, "Job Result": {"Result": "JobSucceeded"}})
    evs.append(app_end(t + 20001))
    return write_events(evs)


def case_retention_tasks():
    evs = base_events("local-retention-tasks")
    t = T0 + 1000
    evs += job(0, 0, 100001, t, 0)
    evs.append(app_end(t + 10))
    return write_events(evs)


def case_retention_sql():
    evs = base_events("local-retention-sql")
    t = T0 + 1000
    plan = {"nodeName": "LocalTableScan", "simpleString": "LocalTableScan [x]", "children": [], "metadata": {},
            "metrics": [{"name": "number of output rows", "accumulatorId": 1, "metricType": "sum"}]}
    for e in range(1001):
        evs.append({"Event": "org.apache.spark.sql.execution.ui.SparkListenerSQLExecutionStart", "executionId": e,
                    "rootExecutionId": e, "description": "query %d" % e, "details": "", "physicalPlanDescription": "plan",
                    "sparkPlanInfo": plan, "time": t + 10 * e, "modifiedConfigs": {}, "jobTags": []})
        evs.append({"Event": "org.apache.spark.sql.execution.ui.SparkListenerSQLExecutionEnd", "executionId": e,
                    "time": t + 10 * e + 5, "errorMessage": ""})
    evs.append(app_end(t + 20000))
    return write_events(evs)


def case_retention_executors():
    evs = base_events("local-retention-executors")
    t = T0 + 1000
    for x in range(101):
        eid = str(x + 1)
        evs.append({"Event": "SparkListenerExecutorAdded", "Timestamp": t + 10 * x, "Executor ID": eid,
                    "Executor Info": {"Host": "case-host-%d" % x, "Total Cores": 2, "Log Urls": {}, "Attributes": {},
                                      "Resources": {}, "Resource Profile Id": 0}})
        evs.append({"Event": "SparkListenerExecutorRemoved", "Timestamp": t + 10 * x + 5, "Executor ID": eid,
                    "Removed Reason": "case removal %d" % x})
    evs.append(app_end(t + 20000))
    return write_events(evs)


CASES = [
    ("text-edges", "Lone surrogate and supplementary character in App Name, a Spark property and an SQL description.", "fx1", case_text_edges),
    ("control-bytes", "ESC, DEL and U+009B in App Name.", "fx1", case_controls),
    ("no-task-metrics", "A task end without Task Metrics.", "fx1", case_no_task_metrics),
    ("cpu-2-53", "Executor CPU Time of 2^53 + 1 in a stage that has a task summary.", "fx1", case_cpu_2_53),
    ("no-user", "An application start without User.", "fx1", case_no_user),
    ("no-app-id", "An application start without App ID.", "fx1", case_no_app_id),
    ("number-forms", "Numbers written as 1e3, 2.0 and -0 where Spark reads integers.", "fx1", case_number_forms),
    ("above-long", "A value above 2^63 - 1 where Spark reads a Long.", "fx1", case_above_long),
    ("total-above-long", "Task metrics whose stage total is above 2^63 - 1.", "fx1", case_total_above_long),
    ("retention-jobs", "1,001 jobs: one more than the History Server retains.", "scratch", case_retention_jobs),
    ("retention-stages", "1,001 stages: one more than the History Server retains.", "scratch", case_retention_stages),
    ("retention-tasks", "100,001 tasks in one stage: one more than the History Server retains per stage.", "scratch", case_retention_tasks),
    ("retention-sql", "1,001 SQL executions: one more than the History Server retains.", "scratch", case_retention_sql),
    ("retention-executors", "101 dead executors: one more than the History Server retains.", "scratch", case_retention_executors),
]


def write_case(out, cid, name, data):
    d = os.path.join(out, cid)
    os.makedirs(d, exist_ok=True)
    for old in os.listdir(d):
        os.remove(os.path.join(d, old))
    p = os.path.join(d, name)
    with open(p, "wb") as f:
        f.write(data)
    return hashlib.sha256(data).hexdigest()


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args(argv)
    base = fx1_lines()
    listing = []
    for cid, purpose, origin, fn in CASES:
        lines = fn(base) if origin == "fx1" else fn()
        name = "local-case-%s" % cid
        data = b"\n".join(lines) + b"\n"
        sha = write_case(a.out, cid, name, data)
        listing.append({"id": cid, "purpose": purpose, "origin": origin, "file": name, "sha256": sha})
    # The truncated in-progress pair: the same bytes with and without the suffix.
    data = truncated(base)
    for cid, name, purpose in [
            ("inprogress-truncated", "local-case-truncated.inprogress",
             "An .inprogress log whose last line is cut in half."),
            ("complete-truncated", "local-case-truncated",
             "The same bytes as inprogress-truncated, without the .inprogress suffix.")]:
        sha = write_case(a.out, cid, name, data)
        listing.append({"id": cid, "purpose": purpose, "origin": "fx1", "file": name, "sha256": sha})
    with open(os.path.join(a.out, "cases.json"), "w", encoding="utf-8") as f:
        json.dump({"source": "tests/api/make_cases.py", "fx1_input": os.path.relpath(FX1, ROOT),
                   "cases": listing}, f, indent=1)
        f.write("\n")
    for c in listing:
        print("%-22s %s  %s" % (c["id"], c["sha256"][:16], c["purpose"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
