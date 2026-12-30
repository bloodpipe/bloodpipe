#!/usr/bin/env python3
"""Write the synthetic corner-case logs of 001b research R17, deterministically.

Usage: make_cases.py [--out DIR] [--check] [--list] [ID-or-glob ...]

Each case is one History Server log directory holding one event log. Small
cases are the committed FX1 4.1.4 plain capture with one change; the
retention cases are written from scratch with that capture's header records
(log start, resource profile, driver, block manager, environment, application
start) and its application end. Nothing comes from a real log, so every case
is synthetic.

The cases are written under goldens/.local/synthetic/<id>/ (gitignored) and
listed in goldens/synthetic/cases.json (committed) with each file's size and
SHA-256. The same generator and the same FX1 capture give the same bytes, so
the History Server goldens of these cases can be committed while the inputs
are regenerated (goldens/golden_inputs.py, family `synthetic`). --check
regenerates every case and fails if a byte differs from cases.json.

Expected answers never come from here: goldens/capture.py records what the
pinned History Server answers for each case.
"""

import argparse
import fnmatch
import hashlib
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
GOLDENS = os.path.dirname(HERE)
REPO = os.path.dirname(GOLDENS)
OUT = os.path.join(GOLDENS, ".local", "synthetic")
CASES_JSON = os.path.join(HERE, "cases.json")

SOURCE_DIR = os.path.join("fixtures", "spark", "4.1.4", "plain")
SOURCE = os.path.join(SOURCE_DIR, "events", "local-1798569272368")
LOG_NAME = "local-1798569272368"

# Line numbers (0-based) in the FX1 capture, checked by _source().
HEADER = range(0, 6)        # log start .. application start
ENV_LINE = 4
APP_START_LINE = 5
FIRST_SQL_START = 6
FIRST_TASK_END = 17
LAST_LINE = 657             # application end
LAST_SQL_END = 656

TWO_63 = 2 ** 63
TWO_53 = 2 ** 53

# Bytes that json.dumps cannot write (lone surrogates, number forms) are
# written through a marker string and substituted in the dumped text.
_RAW = {}


def raw(text):
    key = "\x00RAW%d\x00" % len(_RAW)
    _RAW[key] = text
    return key


def dump(obj):
    s = json.dumps(obj, separators=(",", ":"), ensure_ascii=False)
    for key, text in _RAW.items():
        s = s.replace(json.dumps(key, ensure_ascii=False), text)   # a whole value
        s = s.replace(json.dumps(key, ensure_ascii=False)[1:-1], text)  # inside a string
    return s


def _source():
    path = os.path.join(REPO, SOURCE)
    data = open(path, "rb").read()
    man = json.load(open(os.path.join(REPO, SOURCE_DIR, "MANIFEST.json"), encoding="utf-8"))
    want = [f for f in man.get("files", []) if f.get("path", "").endswith(LOG_NAME)]
    sha = hashlib.sha256(data).hexdigest()
    if not want or want[0]["sha256"] != sha:
        sys.exit("FX1 source does not match its manifest: %s" % SOURCE)
    lines = data.decode("utf-8").split("\n")
    assert lines[-1] == "", "the FX1 capture ends with LF"
    lines = lines[:-1]
    ev = [json.loads(l)["Event"] for l in lines]
    assert ev[0] == "SparkListenerLogStart" and ev[ENV_LINE] == "SparkListenerEnvironmentUpdate"
    assert ev[APP_START_LINE] == "SparkListenerApplicationStart" and ev[LAST_LINE] == "SparkListenerApplicationEnd"
    assert ev[FIRST_TASK_END] == "SparkListenerTaskEnd" and ev[FIRST_SQL_START].endswith("SQLExecutionStart")
    assert ev[LAST_SQL_END].endswith("SQLExecutionEnd") and len(lines) == LAST_LINE + 1
    for i in (ENV_LINE, APP_START_LINE, FIRST_SQL_START, FIRST_TASK_END):
        assert dump(json.loads(lines[i])) == lines[i], "line %d does not round-trip" % i
    return lines, sha


def edit(lines, i, fn):
    obj = json.loads(lines[i])
    fn(obj)
    out = list(lines)
    out[i] = dump(obj)
    return out


def text(lines):
    return ("\n".join(lines) + "\n").encode("utf-8")


def task_ends(lines, stage=0):
    return [i for i, l in enumerate(lines)
            if l.startswith('{"Event":"SparkListenerTaskEnd","Stage ID":%d,' % stage)]


# ---------------------------------------------------------------------------
# Cases derived from the FX1 capture with one change.

def c_text_surrogates(L):
    def app(o):
        o["App Name"] = "bloodpipe-fixture " + raw("\\ud800") + " \U0001F600"
    def env(o):
        o["Spark Properties"]["spark.bloodpipe.synthetic"] = ("lone " + raw("\\udc00") + " pair "
                                                             + raw("\\ud83d\\ude00") + " raw \U0001F600")
    def sql(o):
        o["description"] = "range " + raw("\\ud800") + " \U0001F600"
    L = edit(L, APP_START_LINE, app)
    L = edit(L, ENV_LINE, env)
    return [(LOG_NAME, text(edit(L, FIRST_SQL_START, sql)))]


def c_text_controls(L):
    def app(o):
        o["App Name"] = "bloodpipe\x1b[31m-fixture\x7f\u009b"
    return [(LOG_NAME, text(edit(L, APP_START_LINE, app)))]


def c_task_end_no_metrics(L):
    return [(LOG_NAME, text(edit(L, FIRST_TASK_END, lambda o: o.pop("Task Metrics"))))]


def c_cpu_time_2p53(L):
    def f(o):
        o["Task Metrics"]["Executor CPU Time"] = TWO_53 + 1
    return [(LOG_NAME, text(edit(L, FIRST_TASK_END, f)))]


def c_no_user(L):
    return [(LOG_NAME, text(edit(L, APP_START_LINE, lambda o: o.pop("User"))))]


def c_no_app_id(L):
    return [(LOG_NAME, text(edit(L, APP_START_LINE, lambda o: o.pop("App ID"))))]


def _truncated(L):
    body = text(L[:LAST_LINE])           # without the application end
    last = (L[LAST_LINE - 1] + "\n").encode("utf-8")
    return body[:len(body) - len(last) + len(last) // 2]  # cut the last line half way, no LF


def c_inprogress_truncated(L):
    return [(LOG_NAME + ".inprogress", _truncated(L))]


def c_truncated_no_suffix(L):
    return [(LOG_NAME, _truncated(L))]


def _metric(name, value):
    def case(L):
        def f(o):
            o["Task Metrics"][name] = raw(value) if isinstance(value, str) else value
        return [(LOG_NAME, text(edit(L, FIRST_TASK_END, f)))]
    return case


def c_total_above_2p63(L):
    ends = task_ends(L)[:2]
    for i in ends:
        L = edit(L, i, lambda o: o["Task Metrics"].__setitem__("Executor Run Time", 5 * 10 ** 18))
    return [(LOG_NAME, text(L))]


def c_sql_plan_deep(L):
    depth = 70
    node = {"nodeName": "LocalTableScan", "simpleString": "LocalTableScan [id#0L]", "children": [],
            "metadata": {}, "metrics": []}
    for k in range(depth - 1):
        node = {"nodeName": "Project", "simpleString": "Project [id#0L]", "children": [node],
                "metadata": {}, "metrics": []}
    t = json.loads(L[LAST_SQL_END])["time"] + 1
    start = {"Event": "org.apache.spark.sql.execution.ui.SparkListenerSQLExecutionStart", "executionId": 7,
             "rootExecutionId": 7, "description": "synthetic plan of %d operators in one chain" % depth,
             "details": "", "physicalPlanDescription": "== Physical Plan ==\n", "sparkPlanInfo": node,
             "time": t, "modifiedConfigs": {}, "jobTags": []}
    end = {"Event": "org.apache.spark.sql.execution.ui.SparkListenerSQLExecutionEnd", "executionId": 7,
           "time": t + 1, "errorMessage": ""}
    return [(LOG_NAME, text(L[:LAST_LINE] + [dump(start), dump(end)] + L[LAST_LINE:]))]


# ---------------------------------------------------------------------------
# Retention cases, written from scratch between the FX1 header and end.

T0 = 1798569280000


def _stage_info(sid, ntasks, sub=None, done=None):
    s = {"Stage ID": sid, "Stage Attempt ID": 0, "Stage Name": "synthetic stage %d" % sid,
         "Number of Tasks": ntasks, "RDD Info": [], "Parent IDs": [], "Details": ""}
    if sub is not None:
        s["Submission Time"] = sub
    if done is not None:
        s["Completion Time"] = done
    s.update({"Accumulables": [], "Resource Profile Id": 0, "Shuffle Push Enabled": False,
              "Shuffle Push Mergers Count": 0})
    return s


def _task_info(tid, index, launch, finish, executor="driver"):
    return {"Task ID": tid, "Index": index, "Attempt": 0, "Partition ID": index, "Launch Time": launch,
            "Executor ID": executor, "Host": "spark-fixture", "Locality": "PROCESS_LOCAL", "Speculative": False,
            "Getting Result Time": 0, "Finish Time": finish, "Failed": False, "Killed": False,
            "Accumulables": []}


def _task_lines(L, sid, tid, index, launch):
    tmpl = json.loads(L[FIRST_TASK_END])
    start = {"Event": "SparkListenerTaskStart", "Stage ID": sid, "Stage Attempt ID": 0,
             "Task Info": _task_info(tid, index, launch, 0)}
    end = {"Event": "SparkListenerTaskEnd", "Stage ID": sid, "Stage Attempt ID": 0, "Task Type": "ResultTask",
           "Task End Reason": {"Reason": "Success"}, "Task Info": _task_info(tid, index, launch, launch + 5),
           "Task Executor Metrics": tmpl["Task Executor Metrics"], "Task Metrics": tmpl["Task Metrics"]}
    return dump(start), dump(end)


def _job(L, jid, sid, ntasks, t, first_tid):
    out = [dump({"Event": "SparkListenerJobStart", "Job ID": jid, "Submission Time": t,
                 "Stage Infos": [_stage_info(sid, ntasks)], "Stage IDs": [sid],
                 "Properties": {"spark.job.description": "synthetic job %d" % jid}}),
           dump({"Event": "SparkListenerStageSubmitted", "Stage Info": _stage_info(sid, ntasks, sub=t),
                 "Properties": {"spark.job.description": "synthetic job %d" % jid}})]
    yield from out
    for k in range(ntasks):
        yield from _task_lines(L, sid, first_tid + k, k, t + 1 + k // 1000)
    done = t + 2 + ntasks // 1000
    yield dump({"Event": "SparkListenerStageCompleted", "Stage Info": _stage_info(sid, ntasks, sub=t, done=done)})
    yield dump({"Event": "SparkListenerJobEnd", "Job ID": jid, "Completion Time": done + 1,
                "Job Result": {"Result": "JobSucceeded"}})


def _write_scratch(path, L, body):
    with open(path, "wb") as f:
        for i in HEADER:
            f.write((L[i] + "\n").encode("utf-8"))
        for line in body:
            f.write((line + "\n").encode("utf-8"))
        f.write((L[LAST_LINE] + "\n").encode("utf-8"))


def c_retain_jobs_stages(L):
    def body():
        for j in range(1001):
            yield from _job(L, j, j, 1, T0 + 20 * j, j)
    return [(LOG_NAME, body)]


def c_retain_tasks(L):
    return [(LOG_NAME, lambda: _job(L, 0, 0, 100001, T0, 0))]


def c_retain_sql(L):
    def body():
        for e in range(1001):
            t = T0 + 20 * e
            yield dump({"Event": "org.apache.spark.sql.execution.ui.SparkListenerSQLExecutionStart",
                        "executionId": e, "rootExecutionId": e, "description": "synthetic query %d" % e,
                        "details": "", "physicalPlanDescription": "== Physical Plan ==\nLocalTableScan (1)\n",
                        "sparkPlanInfo": {"nodeName": "LocalTableScan", "simpleString": "LocalTableScan <empty>",
                                          "children": [], "metadata": {}, "metrics": []},
                        "time": t, "modifiedConfigs": {}, "jobTags": []})
            yield dump({"Event": "org.apache.spark.sql.execution.ui.SparkListenerSQLExecutionEnd",
                        "executionId": e, "time": t + 5, "errorMessage": ""})
    return [(LOG_NAME, body)]


def c_retain_dead_executors(L):
    def body():
        for n in range(1, 102):
            t = T0 + 100 * n
            yield dump({"Event": "SparkListenerExecutorAdded", "Timestamp": t, "Executor ID": str(n),
                        "Executor Info": {"Host": "spark-fixture", "Total Cores": 1, "Log Urls": {},
                                          "Attributes": {}, "Resources": {}, "Resource Profile Id": 0}})
            yield dump({"Event": "SparkListenerExecutorRemoved", "Timestamp": t + 50, "Executor ID": str(n),
                        "Removed Reason": "synthetic removal"})
    return [(LOG_NAME, body)]


# ---------------------------------------------------------------------------

CASES = [
    ("synthetic-text-surrogates", c_text_surrogates,
     "A lone surrogate (escaped) and a supplementary character (escaped pair and raw UTF-8) in App Name, a "
     "Spark property and a SQL description.", "R17; 001b T005; API-11"),
    ("synthetic-text-controls", c_text_controls,
     "ESC (escaped), DEL and U+009B (raw) in App Name.", "R17; 001b T005; API-13"),
    ("synthetic-task-end-no-metrics", c_task_end_no_metrics,
     "The first task end has no Task Metrics.", "R17; 001b T005"),
    ("synthetic-cpu-time-2p53", c_cpu_time_2p53,
     "Executor CPU Time of 2^53 + 1 in one task of a stage with a taskSummary.", "R17, R20; 001b T005"),
    ("synthetic-no-user", c_no_user,
     "The application start has no User.", "R17; 001b T005"),
    ("synthetic-no-app-id", c_no_app_id,
     "The application start has no App ID.", "001b T005"),
    ("synthetic-inprogress-truncated", c_inprogress_truncated,
     "An .inprogress log without its application end whose last line is cut half way, with no LF.",
     "R17; 001b T005"),
    ("synthetic-truncated-no-suffix", c_truncated_no_suffix,
     "The same bytes as synthetic-inprogress-truncated, named without .inprogress.", "R17; 001b T005"),
    ("synthetic-number-1-0", _metric("Executor Deserialize Time", "1.0"),
     "Executor Deserialize Time written as 1.0 where Spark reads an integer.", "R17; 001b T005"),
    ("synthetic-number-1e3", _metric("Result Size", "1e3"),
     "Result Size written as 1e3 where Spark reads an integer.", "R17; 001b T005"),
    ("synthetic-number-neg-0", _metric("JVM GC Time", "-0"),
     "JVM GC Time written as -0 where Spark reads an integer.", "R17; 001b T005"),
    ("synthetic-number-fraction", _metric("Executor Run Time", "1.5"),
     "Executor Run Time written as 1.5 where Spark reads an integer (lossy narrowing).", "R20; 001b T056"),
    ("synthetic-value-above-2p63", _metric("Executor Run Time", str(TWO_63)),
     "Executor Run Time of 2^63, above Long.MaxValue.", "R20; 001b T005"),
    ("synthetic-total-above-2p63", c_total_above_2p63,
     "Two tasks of stage 0 each with Executor Run Time 5 * 10^18, so the stage total exceeds 2^63 - 1.",
     "R20; 001b T005"),
    ("synthetic-sql-plan-deep", c_sql_plan_deep,
     "An extra SQL execution whose plan is one chain of 70 operators, nested beyond depth 128.",
     "docs/shs-compatibility.md (depth ceiling example); 001b T056"),
    ("synthetic-retain-jobs-stages", c_retain_jobs_stages,
     "1,001 jobs, each with one stage of one task (1,001 stages): spark.ui.retainedJobs and retainedStages.",
     "R17; 001b T005"),
    ("synthetic-retain-sql", c_retain_sql,
     "1,001 SQL executions: spark.sql.ui.retainedExecutions.", "R17; 001b T005"),
    ("synthetic-retain-tasks", c_retain_tasks,
     "One stage of 100,001 tasks: spark.ui.retainedTasks.", "R17; 001b T005"),
    ("synthetic-retain-dead-executors", c_retain_dead_executors,
     "101 executors added and removed: spark.ui.retainedDeadExecutors.", "R17; 001b T005"),
]


def generate(ids=None, out=OUT):
    """Write the selected cases under OUT/<id>/ and return their cases.json records."""
    L, src_sha = _source()
    recs = []
    for cid, fn, purpose, refs in CASES:
        if ids and not any(fnmatch.fnmatch(cid, g) for g in ids):
            continue
        d = os.path.join(out, cid)
        if os.path.exists(d):
            shutil.rmtree(d)
        os.makedirs(d)
        files = []
        for name, data in fn(L):
            p = os.path.join(d, name)
            if callable(data):
                _write_scratch(p, L, data())
            else:
                with open(p, "wb") as f:
                    f.write(data)
            files.append({"name": name, "bytes": os.path.getsize(p), "sha256": sha_file(p)})
        recs.append({"id": cid, "purpose": purpose, "refs": refs, "files": files})
    return recs, src_sha


def sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_cases():
    return json.load(open(CASES_JSON, encoding="utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--check", action="store_true", help="regenerate and compare with cases.json")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("ids", nargs="*")
    a = ap.parse_args()
    if a.list:
        for cid, _, purpose, _ in CASES:
            print("%-34s %s" % (cid, purpose))
        return
    recs, src_sha = generate(a.ids or None, a.out)
    if a.check:
        want = {c["id"]: c["files"] for c in load_cases()["cases"]}
        bad = [r["id"] for r in recs if want.get(r["id"]) != r["files"]]
        for r in recs:
            print("%-34s %s" % (r["id"], "differs from cases.json" if r["id"] in bad else "same bytes"))
        sys.exit(1 if bad else 0)
    if a.ids:
        print("cases.json is written only when every case is generated", file=sys.stderr)
    else:
        doc = {"note": "Synthetic corner cases of specs/001b-api/research.md R17, written by "
                       "goldens/synthetic/make_cases.py under goldens/.local/synthetic/<id>/. "
                       "Their History Server goldens come from goldens/capture.py.",
               "generator": "goldens/synthetic/make_cases.py",
               "source": {"path": SOURCE.replace(os.sep, "/"), "sha256": src_sha,
                          "manifest": (SOURCE_DIR + "/MANIFEST.json").replace(os.sep, "/")},
               "cases": recs}
        with open(CASES_JSON, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=1, ensure_ascii=False)
            f.write("\n")
    for r in recs:
        print("%-34s %s" % (r["id"], ", ".join("%s %d bytes" % (x["name"], x["bytes"]) for x in r["files"])))


if __name__ == "__main__":
    main()
