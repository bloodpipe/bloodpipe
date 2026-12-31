#!/usr/bin/env python3
"""Untrusted text never reaches the output (V07; PRV-01, TXT-03; constitution II).

Plants a canary and the control bytes ESC, BEL and a CSI sequence in every
untrusted text field Bloodpipe touches or skips: App Name, App ID, App
Attempt ID, User, allowlisted settings with non-plain values, other
environment properties, Spark Version (broken so the grammar refuses it),
Failure Reason, Kill Reason, a stack trace, an SQL description, an executor
host name, ZIP member names, and the file name. Slice 002 (task T036; spec
PRV-04): also segment file names, set directory names, status file names
and ZIP folder and member names of a rolling set, in complete, partial and
refused runs. Runs text and JSON modes,
successful and failing, for `analyse` and for `diff` (slice 003 PRV-04, with
a second canary in the candidate, complete, inconclusive and error), and asserts that no canary and no control byte other
than LF appears on stdout or stderr, and that text output is printable ASCII
plus LF.
"""

import json
import os
import shutil
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

import harness  # noqa: E402

CANARY = "CANARY7Q"
CANARY_B = "CANARYB9"
NASTY = CANARY + "\x1b[31m\x07\x1b]0;x\x07"


def events(second_app=False):
    task_info = {"Task ID": 1, "Index": 0, "Attempt": 0, "Launch Time": 1100, "Host": NASTY,
                 "Executor ID": NASTY, "Speculative": False, "Finish Time": 1200}
    out = [
        {"Event": "SparkListenerLogStart", "Spark Version": "4.1.4_" + NASTY},
        {"Event": "SparkListenerEnvironmentUpdate",
         "Spark Properties": {"spark.app.name": NASTY, "spark.executor.memory": "4" + NASTY,
                              "spark.driver.memory": NASTY, "spark.sql.shuffle.partitions": "16"},
         "System Properties": {"user.name": NASTY}, "JVM Information": {"Java Home": NASTY}},
        {"Event": "SparkListenerApplicationStart", "App Name": NASTY, "App ID": "app-" + NASTY,
         "App Attempt ID": NASTY, "User": NASTY, "Timestamp": 1000},
        {"Event": "org.apache.spark.sql.execution.ui.SparkListenerSQLExecutionStart",
         "executionId": 0, "description": "SELECT '" + NASTY + "'", "details": NASTY},
        {"Event": "SparkListenerJobStart", "Job ID": 0, "Submission Time": 1001, "Stage IDs": [0],
         "Properties": {"spark.job.description": NASTY}},
        {"Event": "SparkListenerStageSubmitted",
         "Stage Info": {"Stage ID": 0, "Stage Attempt ID": 0, "Stage Name": NASTY, "Details": NASTY,
                        "Submission Time": 1050}},
        {"Event": "SparkListenerTaskEnd", "Stage ID": 0, "Stage Attempt ID": 0,
         "Task End Reason": {"Reason": "TaskKilled", "Kill Reason": NASTY},
         "Task Info": task_info, "Task Metrics": {"Executor Run Time": 100}},
        {"Event": "SparkListenerTaskEnd", "Stage ID": 0, "Stage Attempt ID": 0,
         "Task End Reason": {"Reason": "ExceptionFailure", "Description": NASTY,
                             "Stack Trace": [{"Declaring Class": NASTY}], "Full Stack Trace": NASTY},
         "Task Info": dict(task_info, **{"Task ID": 2}), "Task Metrics": {"Executor Run Time": 100}},
        {"Event": "SparkListenerStageCompleted",
         "Stage Info": {"Stage ID": 0, "Stage Attempt ID": 0, "Submission Time": 1050,
                        "Completion Time": 1300, "Failure Reason": NASTY}},
        {"Event": "SparkListenerJobEnd", "Job ID": 0, "Completion Time": 1400,
         "Job Result": {"Result": "JobFailed", "Exception": {"Message": NASTY}}},
        {"Event": "SparkListenerExecutorAdded", "Executor ID": NASTY,
         "Executor Info": {"Host": NASTY}},
        {"Event": "SparkListenerApplicationEnd", "Timestamp": 2000},
    ]
    if second_app:
        out.append({"Event": "SparkListenerApplicationStart", "App Name": NASTY,
                    "App ID": "other-" + NASTY, "Timestamp": 1000})
    return "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in out).encode("utf-8")


def clean(label, data, suite, text_mode):
    suite.check(label + ": no canary", CANARY.encode() not in data, data[:300])
    controls = [b for b in data if b < 0x20 and b != 0x0A or b == 0x7F]
    suite.check(label + ": no control byte", not controls, controls[:5])
    if text_mode:
        suite.check(label + ": printable ASCII", all(0x20 <= b < 0x7F or b == 0x0A for b in data), data[:300])


def main():
    suite = harness.Suite("test_canaries")
    out = os.path.join(harness.OUT, "canaries")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    name = os.path.join(out, "log-" + CANARY + ".jsonl")
    with open(name, "wb") as f:
        f.write(events())
    two = os.path.join(out, "two-" + CANARY + ".jsonl")
    with open(two, "wb") as f:
        f.write(events(second_app=True))
    empty = os.path.join(out, "empty-" + CANARY + ".jsonl")
    open(empty, "wb").close()
    archive = os.path.join(out, "zip-" + CANARY + ".zip")
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("folder-" + CANARY + "/events-" + CANARY, events())
    body = events()
    lines = body.split(b"\n")
    half = len(lines) // 2
    seg1 = b"\n".join(lines[:half]) + b"\n"
    seg2 = b"\n".join(lines[half:])
    tag = "-" + CANARY + "\x1b[31m"
    rolling = os.path.join(out, "eventlog_v2_" + CANARY)
    os.makedirs(rolling)
    for fname, data in (("events_1_" + tag, seg1), ("events_3_" + tag, seg2), ("appstatus_" + tag + ".inprogress", b"")):
        with open(os.path.join(rolling, fname), "wb") as f:
            f.write(data)
    stray = os.path.join(out, "stray-" + CANARY)
    shutil.copytree(rolling, stray)
    with open(os.path.join(stray, "notes-" + CANARY), "wb") as f:
        f.write(b"x")
    zset = os.path.join(out, "set-" + CANARY + ".zip")
    with zipfile.ZipFile(zset, "w") as z:
        for fname in sorted(os.listdir(rolling)):
            with open(os.path.join(rolling, fname), "rb") as f:
                z.writestr("folder-" + CANARY + "/" + fname, f.read())
    cases = [
        ("rolling set with a gap, in progress", [rolling]),
        ("rolling set, strict", ["--strict", rolling]),
        ("rolling set with a stray file", [stray]),
        ("ZIP of a rolling set", [zset]),
        ("complete log", [name]),
        ("partial log, strict", ["--strict", name]),
        ("two applications", [two]),
        ("no usable events", [empty]),
        ("missing path", [os.path.join(out, "missing-" + CANARY)]),
        ("usage error", ["--top", "0", name]),
        ("unknown option", ["--" + CANARY, name]),
        ("ZIP archive", [archive]),
    ]
    for label, args in cases:
        for mode in ("text", "json"):
            extra = ["--json"] if mode == "json" else []
            run = harness.run(["analyse"] + extra + args)
            clean("%s, %s, stdout" % (label, mode), run.out, suite, mode == "text")
            clean("%s, %s, stderr" % (label, mode), run.err, suite, True)
            suite.check("%s, %s: some output" % (label, mode), run.out or run.err, run)

    # Slice 003 (T062; PRV-04): diff, with a different canary in each input,
    # in its file name and in its ZIP member names.
    other = events().replace(CANARY.encode(), CANARY_B.encode())
    cand = os.path.join(out, "cand-" + CANARY_B + ".jsonl")
    with open(cand, "wb") as f:
        f.write(other)
    truncated = os.path.join(out, "trunc-" + CANARY_B + ".jsonl")
    with open(truncated, "wb") as f:
        f.write(other + b'{"Event":"SparkListenerTaskEnd","Stage ID":0,"Task Info":{"Host":"' + CANARY_B.encode())
    cand_zip = os.path.join(out, "zip-" + CANARY_B + ".zip")
    with zipfile.ZipFile(cand_zip, "w") as z:
        z.writestr("folder-" + CANARY_B + "/events-" + CANARY_B, other)
    diff_cases = [
        ("diff complete", [name, cand]),
        ("diff against a ZIP", [archive, cand_zip]),
        ("diff inconclusive", [name, truncated]),
        ("diff strict rejection", ["--strict", name, truncated]),
        ("diff baseline error", [empty, cand]),
        ("diff candidate error", [name, os.path.join(out, "missing-" + CANARY_B)]),
        ("diff usage error", ["--" + CANARY, name, cand]),
    ]
    for label, args in diff_cases:
        for mode in ("text", "json", "summary"):
            extra = {"text": [], "json": ["--json"], "summary": ["--json", "--summary"]}[mode]
            run = harness.diff(extra + args)
            for canary_label, data in (("stdout", run.out), ("stderr", run.err)):
                clean("%s, %s, %s" % (label, mode, canary_label), data, suite, mode == "text" or canary_label == "stderr")
                suite.check("%s, %s, %s: no second canary" % (label, mode, canary_label), CANARY_B.encode() not in data, data[:300])
            suite.check("%s, %s: some output" % (label, mode), run.out or run.err, run)
    shutil.rmtree(out, ignore_errors=True)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
