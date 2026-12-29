#!/usr/bin/env python3
"""Independent reference reducer for Bloodpipe's test oracle.

A small, readable implementation of brief sections 7 (deltas only), 10 and 11
for one plain Spark listener JSON Lines file. It emits the section 6 envelope
for `analyse` and the comparability, reasons and deltas of a `diff`.

Python 3 standard library only. It shares no code with Bloodpipe or with any
existing Spark log parser. Where the brief is ambiguous, the choice made here
is listed in oracle/OPEN-QUESTIONS.md and marked "OQ-n" below.

Usage:
    python3 -I oracle/reduce.py analyse PATH [--top N]
    python3 -I oracle/reduce.py diff BASELINE CANDIDATE
"""

import json
import sys
from decimal import Decimal
from fractions import Fraction

SCHEMA_VERSION = "1.0"
TOOL_VERSION = "0.1.0"

METRIC_KEYS = [
    "executor_run_ms", "jvm_gc_ms", "input_bytes", "shuffle_read_bytes",
    "shuffle_write_bytes", "disk_spill_bytes", "memory_spill_bytes",
    "max_task_peak_execution_bytes",
]

USED_EVENTS = {
    "SparkListenerLogStart", "SparkListenerApplicationStart",
    "SparkListenerApplicationEnd", "SparkListenerJobStart", "SparkListenerJobEnd",
    "SparkListenerStageSubmitted", "SparkListenerStageCompleted",
    "SparkListenerTaskStart", "SparkListenerTaskEnd",
}

# Recognised standard events that Bloodpipe does not use (section 10 table).
IGNORED_EVENTS = {
    "SparkListenerEnvironmentUpdate", "SparkListenerBlockManagerAdded",
    "SparkListenerBlockManagerRemoved", "SparkListenerUnpersistRDD",
    "SparkListenerExecutorAdded", "SparkListenerExecutorRemoved",
    "SparkListenerExecutorMetricsUpdate", "SparkListenerStageExecutorMetrics",
    "SparkListenerBlockUpdated", "SparkListenerResourceProfileAdded",
    "SparkListenerTaskGettingResult", "SparkListenerExecutorBlacklisted",
    "SparkListenerExecutorExcluded", "SparkListenerExecutorUnexcluded",
    "SparkListenerNodeExcluded", "SparkListenerNodeUnexcluded",
    "SparkListenerSpeculativeTaskSubmitted", "SparkListenerUnschedulableTaskSetAdded",
    "SparkListenerUnschedulableTaskSetRemoved", "SparkListenerMiscellaneousProcessAdded",
    "org.apache.spark.sql.execution.ui.SparkListenerSQLExecutionStart",
    "org.apache.spark.sql.execution.ui.SparkListenerSQLExecutionEnd",
    "org.apache.spark.sql.execution.ui.SparkListenerSQLAdaptiveExecutionUpdate",
    "org.apache.spark.sql.execution.ui.SparkListenerSQLAdaptiveSQLMetricUpdates",
    "org.apache.spark.sql.execution.ui.SparkListenerDriverAccumUpdates",
}

FAILED_REASONS = {"ExceptionFailure", "FetchFailed", "ExecutorLostFailure", "TaskResultLost"}
OTHER_REASONS = {"TaskCommitDenied", "Resubmitted", "UnknownReason"}  # OQ-9

MAX_FINDINGS = 50
MAX_WARNING_GROUPS = 50
SLOW_TASKS_PER_STAGE = 5


class Invalid(Exception):
    """A record that is structurally rejected."""


class Fatal(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


# ---------------------------------------------------------------- parsing

def _reject_duplicate_keys(pairs):
    seen = {}
    for key, value in pairs:
        if key in seen:
            raise Invalid("duplicate key")
        seen[key] = value
    return seen


def _reject_constant(name):
    raise Invalid("non-finite number")


def parse_line(text):
    try:
        return json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_constant,
            parse_float=Decimal,
        )
    except (ValueError, Invalid) as exc:
        raise Invalid(str(exc))


def read_records(path):
    """Yield (line_number, text) for every nonblank physical record."""
    with open(path, "rb") as f:
        data = f.read()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise Fatal("INVALID_UTF8", "input is not valid UTF-8")
    if text.startswith("\ufeff"):
        text = text[1:]
    for number, line in enumerate(text.split("\n"), start=1):
        if line.endswith("\r"):
            line = line[:-1]
        if line.strip() == "":
            continue
        yield number, line


def counter(obj, key):
    """A required non-negative integer field, or Invalid."""
    value = obj.get(key) if isinstance(obj, dict) else None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise Invalid("bad counter %s" % key)
    return value


def optional_counter(obj, key):
    """A non-negative integer, None when absent; Invalid when present but bad."""
    if not isinstance(obj, dict) or key not in obj:
        return None
    return counter(obj, key)


# ---------------------------------------------------------------- state

class Stage:
    def __init__(self, stage_id, attempt_id):
        self.stage_id = stage_id
        self.attempt_id = attempt_id
        self.submitted = None
        self.completed = None
        self.failure = False
        self.seen_completion = False


class Reducer:
    def __init__(self):
        self.records = 0
        self.ignored = 0
        self.invalid = 0
        self.unknown = 0
        self.usable = 0
        self.spark_version = None
        self.app_start = None   # (identity, timestamp)
        self.app_end = None
        self.jobs = {}          # job_id -> outcome or None
        self.stages = {}        # (stage, attempt) -> Stage
        self.task_starts = {}   # (stage, attempt, task_id) -> projection
        self.task_ends = {}     # (stage, attempt, task_id) -> projection
        self.lifecycle = {}     # dedup key -> projection
        self.partial = False
        self.warnings = []      # (code, segment, line)

    # -- helpers

    def warn(self, code, line, partial=False):
        self.warnings.append((code, 1, line))
        if partial:
            self.partial = True

    def once(self, key, projection, line):
        """Exact repeats count once (section 10). Return True if new."""
        if key not in self.lifecycle:
            self.lifecycle[key] = projection
            return True
        if self.lifecycle[key] == projection:
            self.warn("DUPLICATE_EVENT", line)
        else:
            self.warn("CONFLICTING_EVENT", line, partial=True)  # OQ-10
        return False

    def stage(self, stage_id, attempt_id):
        key = (stage_id, attempt_id)
        if key not in self.stages:
            self.stages[key] = Stage(stage_id, attempt_id)
        return self.stages[key]

    # -- dispatch

    def feed(self, line, text):
        self.records += 1
        try:
            event = parse_line(text)
            if not isinstance(event, dict) or not isinstance(event.get("Event"), str):
                raise Invalid("no Event string")
            name = event["Event"]
            if name in USED_EVENTS:
                handler = getattr(self, "on_" + name[len("SparkListener"):])
                handler(event, line)
                self.usable += 1
            elif name in IGNORED_EVENTS:
                self.ignored += 1
            else:
                self.unknown += 1
        except Invalid:
            self.invalid += 1
            self.warn("INVALID_RECORD", line, partial=True)

    def on_LogStart(self, event, line):
        version = event.get("Spark Version")
        if not isinstance(version, str):
            raise Invalid("Spark Version")
        if self.spark_version is not None and self.spark_version != version:
            self.warn("CONTRADICTORY_VERSION", line, partial=True)
            return
        self.spark_version = version

    def on_ApplicationStart(self, event, line):
        ts = counter(event, "Timestamp")
        identity = (event.get("App ID"), event.get("App Attempt ID"))
        if self.app_start is None:
            self.app_start = (identity, ts)
        elif self.app_start == (identity, ts):
            self.warn("DUPLICATE_EVENT", line)
        elif identity[0] is not None and identity != self.app_start[0]:
            raise Fatal("MULTIPLE_APPLICATIONS", "two application identities")
        else:
            raise Fatal("AMBIGUOUS_APPLICATION", "second application start")

    def on_ApplicationEnd(self, event, line):
        ts = counter(event, "Timestamp")
        if self.once(("app_end",), ts, line):
            self.app_end = ts

    def on_JobStart(self, event, line):
        job_id = counter(event, "Job ID")
        stage_ids = event.get("Stage IDs")
        if not isinstance(stage_ids, list):
            raise Invalid("Stage IDs")
        projection = (event.get("Submission Time"), tuple(stage_ids))
        if self.once(("job_start", job_id), projection, line):
            self.jobs.setdefault(job_id, None)

    def on_JobEnd(self, event, line):
        job_id = counter(event, "Job ID")
        result = event.get("Job Result")
        result = result.get("Result") if isinstance(result, dict) else None
        if not isinstance(result, str):
            raise Invalid("Job Result")
        if not self.once(("job_end", job_id), (event.get("Completion Time"), result), line):
            return
        if result == "JobSucceeded":
            self.jobs[job_id] = "succeeded"
        elif result == "JobFailed":
            self.jobs[job_id] = "failed"
        else:
            self.jobs[job_id] = None
            self.warn("UNCLASSIFIED_JOB_RESULT", line, partial=True)

    def _stage_info(self, event):
        info = event.get("Stage Info")
        if not isinstance(info, dict):
            raise Invalid("Stage Info")
        stage_id = counter(info, "Stage ID")
        attempt_id = counter(info, "Stage Attempt ID")  # no legacy default here
        return info, stage_id, attempt_id

    def on_StageSubmitted(self, event, line):
        info, stage_id, attempt_id = self._stage_info(event)
        submitted = optional_counter(info, "Submission Time")
        if self.once(("stage_submitted", stage_id, attempt_id), submitted, line):
            row = self.stage(stage_id, attempt_id)
            if row.submitted is None:
                row.submitted = submitted

    def on_StageCompleted(self, event, line):
        info, stage_id, attempt_id = self._stage_info(event)
        submitted = optional_counter(info, "Submission Time")
        completed = optional_counter(info, "Completion Time")
        failure = "Failure Reason" in info
        projection = (submitted, completed, failure)
        if self.once(("stage_completed", stage_id, attempt_id), projection, line):
            row = self.stage(stage_id, attempt_id)
            if row.submitted is None:
                row.submitted = submitted
            row.completed = completed
            row.failure = failure
            row.seen_completion = True

    def _task_key(self, event):
        stage_id = counter(event, "Stage ID")
        attempt_id = counter(event, "Stage Attempt ID")
        info = event.get("Task Info")
        if not isinstance(info, dict):
            raise Invalid("Task Info")
        task_id = counter(info, "Task ID")
        return (stage_id, attempt_id, task_id), info

    def on_TaskStart(self, event, line):
        key, info = self._task_key(event)
        projection = (info.get("Index"), info.get("Attempt"), info.get("Launch Time"))
        if key in self.task_starts:
            if self.task_starts[key] == projection:
                self.warn("DUPLICATE_EVENT", line)
            else:
                self.warn("CONFLICTING_EVENT", line, partial=True)
            return
        self.task_starts[key] = projection
        self.stage(key[0], key[1])

    def on_TaskEnd(self, event, line):
        key, info = self._task_key(event)
        reason = event.get("Task End Reason")
        reason = reason.get("Reason") if isinstance(reason, dict) else None
        if not isinstance(reason, str):
            raise Invalid("Task End Reason")
        task = {
            "task_id": key[2],
            "index": optional_counter(info, "Index"),
            "attempt": optional_counter(info, "Attempt"),
            "launch": optional_counter(info, "Launch Time"),
            "finish": optional_counter(info, "Finish Time"),
            "speculative": info.get("Speculative") if isinstance(info.get("Speculative"), bool) else None,
            "reason": reason,
            "metrics": project_metrics(event.get("Task Metrics")),
        }
        projection = json.dumps(task, sort_keys=True, default=str)
        if key in self.task_ends:
            if self.task_ends[key]["projection"] == projection:
                self.warn("DUPLICATE_EVENT", line)
            else:
                self.warn("CONFLICTING_EVENT", line, partial=True)
            return
        task["projection"] = projection
        task["line"] = line
        if reason == "Success":
            task["outcome"] = "success"
        elif reason == "TaskKilled":
            task["outcome"] = "killed"
        elif reason in FAILED_REASONS:
            task["outcome"] = "failed"
        elif reason in OTHER_REASONS:
            task["outcome"] = "other"
        else:
            task["outcome"] = "other"
            self.warn("UNKNOWN_TASK_END_REASON", line, partial=True)  # OQ-9
        self.task_ends[key] = task
        self.stage(key[0], key[1])


def project_metrics(metrics):
    """Map one Task Metrics object to the section 11 dictionary.

    A value of None means the counter is absent from this attempt.
    """
    out = {key: None for key in METRIC_KEYS}
    if metrics is None:
        return out
    if not isinstance(metrics, dict):
        raise Invalid("Task Metrics")
    out["executor_run_ms"] = optional_counter(metrics, "Executor Run Time")
    out["jvm_gc_ms"] = optional_counter(metrics, "JVM GC Time")
    out["input_bytes"] = optional_counter(metrics.get("Input Metrics"), "Bytes Read")
    read = metrics.get("Shuffle Read Metrics")
    local = optional_counter(read, "Local Bytes Read")
    remote = optional_counter(read, "Remote Bytes Read")
    out["shuffle_read_bytes"] = None if local is None or remote is None else local + remote
    out["shuffle_write_bytes"] = optional_counter(
        metrics.get("Shuffle Write Metrics"), "Shuffle Bytes Written")
    out["disk_spill_bytes"] = optional_counter(metrics, "Disk Bytes Spilled")
    out["memory_spill_bytes"] = optional_counter(metrics, "Memory Bytes Spilled")
    out["max_task_peak_execution_bytes"] = optional_counter(metrics, "Peak Execution Memory")
    return out


# ---------------------------------------------------------------- aggregation

def task_counts(tasks):
    counts = {"success": 0, "failed": 0, "killed": 0, "other": 0}
    for task in tasks:
        counts[task["outcome"]] += 1
    return counts


def aggregate(tasks):
    """Return (metrics, samples) for a population of terminal attempts."""
    totals, samples = {}, {}
    for key in METRIC_KEYS:
        values = [t["metrics"][key] for t in tasks]
        measured = [v for v in values if v is not None]
        samples[key] = len(measured)
        if not measured or len(measured) != len(values):
            totals[key] = None
        elif key == "max_task_peak_execution_bytes":
            totals[key] = max(measured)
        else:
            totals[key] = sum(measured)
    return totals, samples


def duration(task):
    if task["launch"] is None or task["finish"] is None or task["finish"] < task["launch"]:
        return None
    if task["finish"] == 0:
        return None
    return task["finish"] - task["launch"]


def winners(tasks):
    """One successful timed attempt per task index (section 11).

    Returns (winner list, usable flag). usable is False when a successful
    attempt lacks an index or a duration.
    """
    best = {}
    usable = True
    for task in tasks:
        if task["outcome"] != "success":
            continue
        d = duration(task)
        if task["index"] is None or d is None:
            usable = False
            continue
        current = best.get(task["index"])
        candidate = (task["finish"], task["task_id"])
        if current is None or candidate < (current["finish"], current["task_id"]):
            best[task["index"]] = task
    return list(best.values()), usable


def median(values):
    ordered = sorted(values)
    n = len(ordered)
    if n == 0:
        return None
    if n % 2 == 1:
        return Fraction(ordered[n // 2])
    return Fraction(ordered[n // 2 - 1] + ordered[n // 2], 2)


def two_places(fraction):
    """Round half away from zero to two places (section 6), exactly."""
    magnitude = abs(Fraction(fraction)) * 100
    whole, remainder = divmod(magnitude.numerator, magnitude.denominator)
    if remainder * 2 >= magnitude.denominator:
        whole += 1
    text = "%d.%02d" % (whole // 100, whole % 100)
    return "-" + text if fraction < 0 and whole != 0 else text


def ms_text(fraction):
    """Exact millisecond string; a half becomes ".5" (OQ-1)."""
    if fraction is None:
        return None
    if fraction.denominator == 1:
        return str(fraction.numerator)
    if fraction.denominator == 2:
        return "%d.5" % (fraction.numerator // 2)
    raise AssertionError("median is always a whole or half millisecond")


def text_or_null(value):
    return None if value is None else str(value)


def stage_row(row, tasks):
    metrics, samples = aggregate(tasks)
    won, usable = winners(tasks)
    durations = [duration(t) for t in won]
    med = median(durations)
    top = sorted(won, key=lambda t: (-duration(t), t["task_id"]))[:SLOW_TASKS_PER_STAGE]
    stage_duration = None
    if row.submitted is not None and row.completed is not None and row.completed >= row.submitted:
        stage_duration = row.completed - row.submitted
    if row.seen_completion:
        outcome = "failed" if row.failure else "succeeded"
    else:
        outcome = "unresolved"
    report = {
        "stage_id": str(row.stage_id),
        "attempt_id": str(row.attempt_id),
        "outcome": outcome,
        "duration_ms": text_or_null(stage_duration),
        "tasks": task_counts(tasks),
        "metrics": {k: text_or_null(v) for k, v in metrics.items()},
        "samples": samples,
        "duration_samples": len(durations),
        "median_ms": ms_text(med),
        "max_ms": text_or_null(max(durations) if durations else None),
        "slowest_tasks": [
            {
                "task_id": str(t["task_id"]),
                "index": text_or_null(t["index"]),
                "attempt": text_or_null(t["attempt"]),
                "duration_ms": str(duration(t)),
                "speculative": t["speculative"],
            }
            for t in top
        ],
    }
    def finding(code, evidence):
        return {"code": code, "stage_id": str(row.stage_id),
                "attempt_id": str(row.attempt_id), "evidence": evidence}

    findings = []
    if usable and len(durations) >= 8 and med > 0:
        biggest = max(durations)
        if biggest >= 3 * med and biggest - med >= 1000:
            findings.append(finding("LONG_TASK_TAIL", {
                "duration_samples": len(durations),
                "median_ms": ms_text(med),
                "max_ms": str(biggest),
                "ratio": two_places(Fraction(biggest) / med),
                "slowest_task_id": str(top[0]["task_id"]),
            }))
    if metrics["disk_spill_bytes"] is not None and metrics["disk_spill_bytes"] > 0:
        findings.append(finding("DISK_SPILL", {
            "disk_spill_bytes": str(metrics["disk_spill_bytes"]),
            "measured_attempts": samples["disk_spill_bytes"],
        }))
    failed = report["tasks"]["failed"]
    if failed > 0:
        findings.append(finding("FAILED_ATTEMPTS", {
            "failed_count": failed, "total_attempts": len(tasks)}))
    return report, stage_duration, findings, usable


def finish(reducer, top_n):
    r = reducer
    if r.usable == 0:
        raise Fatal("NO_USABLE_EVENTS", "no usable events")

    runtime = None
    if r.app_start is None:
        r.warn("MISSING_APPLICATION_START", None, partial=True)
    if r.app_end is None:
        r.warn("MISSING_APPLICATION_END", None, partial=True)
    if r.app_start is not None and r.app_end is not None:
        if r.app_end >= r.app_start[1]:
            runtime = r.app_end - r.app_start[1]
        else:
            r.warn("CONTRADICTORY_ENDPOINTS", None, partial=True)

    jobs = {"succeeded": 0, "failed": 0, "unresolved": 0}
    for outcome in r.jobs.values():
        jobs[outcome or "unresolved"] += 1
    if jobs["unresolved"]:
        r.warn("UNRESOLVED_JOB", None, partial=True)

    for key in r.task_starts:
        if key not in r.task_ends:
            r.warn("UNMATCHED_TASK_START", None, partial=True)

    all_tasks = list(r.task_ends.values())
    metrics, samples = aggregate(all_tasks)

    rows, findings = [], []
    for key in sorted(r.stages):
        row = r.stages[key]
        tasks = [t for k, t in r.task_ends.items() if (k[0], k[1]) == key]
        report, stage_duration, stage_findings, usable = stage_row(row, tasks)
        if report["outcome"] == "unresolved":
            r.warn("UNRESOLVED_STAGE", None, partial=True)
        if not usable:
            r.warn("UNTIMED_SUCCESS", None, partial=True)
        rows.append((stage_duration, row.stage_id, row.attempt_id, report))
        findings.extend(stage_findings)

    timed = sorted((x for x in rows if x[0] is not None), key=lambda x: (-x[0], x[1], x[2]))
    untimed = sorted((x for x in rows if x[0] is None), key=lambda x: (x[1], x[2]))
    ranked = [x[3] for x in timed + untimed]

    findings.sort(key=lambda f: (int(f["stage_id"]), int(f["attempt_id"]), f["code"]))

    result = {
        "source": {
            "family": "spark",
            "spark_version": r.spark_version,  # OQ-11: version text not validated here
            "segments": 1,
            "compacted": False,
        },
        "coverage": {"records": r.records, "ignored": r.ignored,
                     "invalid": r.invalid, "unknown": r.unknown},
        "runtime_ms": text_or_null(runtime),
        "jobs": jobs,
        "tasks": task_counts(all_tasks),
        "metrics": {k: text_or_null(v) for k, v in metrics.items()},
        "samples": samples,
        "stage_count": len(ranked),
        "stages_omitted": max(0, len(ranked) - top_n),
        "stages": ranked[:top_n],
        "findings_omitted": max(0, len(findings) - MAX_FINDINGS),
        "findings": findings[:MAX_FINDINGS],
    }
    return result


def group_warnings(raw, side="input"):
    groups = {}
    for code, segment, line in raw:
        if code not in groups:
            groups[code] = {"code": code, "side": side,
                            "segment": segment if line is not None else None,
                            "line": line, "count": 0}
        groups[code]["count"] += 1
    ordered = [groups[c] for c in sorted(groups)]
    return ordered[:MAX_WARNING_GROUPS], max(0, len(ordered) - MAX_WARNING_GROUPS)


def analyse(path, top_n=5):
    reducer = Reducer()
    try:
        for line, text in read_records(path):
            reducer.feed(line, text)
        result = finish(reducer, top_n)
    except Fatal as exc:
        return {
            "schema_version": SCHEMA_VERSION, "tool_version": TOOL_VERSION,
            "command": "analyse", "status": "error", "result": None,
            "warnings": [], "warnings_omitted": 0,
            "error": {"code": exc.code, "message": exc.message},
        }
    warnings, omitted = group_warnings(reducer.warnings)
    return {
        "schema_version": SCHEMA_VERSION,
        "tool_version": TOOL_VERSION,
        "command": "analyse",
        "status": "partial" if reducer.partial else "complete",
        "result": result,
        "warnings": warnings,
        "warnings_omitted": omitted,
        "error": None,
    }


# ---------------------------------------------------------------- diff

def delta(before, after):
    out = {"before": before, "after": after, "absolute": None, "percent": None, "reason": None}
    if before is None or after is None:
        out["reason"] = "MISSING_METRIC"
        return out
    difference = int(after) - int(before)
    out["absolute"] = str(difference)  # OQ-3: no leading "+"
    if int(before) == 0:
        out["reason"] = "ZERO_BASELINE"
    else:
        out["percent"] = two_places(Fraction(100 * difference, int(before)))
    return out


def diff(baseline, candidate):
    """Comparability, reasons and deltas for two analyse envelopes (section 7)."""
    a, b = baseline["result"], candidate["result"]
    partial = baseline["status"] != "complete" or candidate["status"] != "complete"
    reasons = {"WORKLOAD_UNVERIFIED"}
    changed = False
    ia, ib = a["metrics"]["input_bytes"], b["metrics"]["input_bytes"]
    if ia is None or ib is None:
        reasons.add("INPUT_UNKNOWN")
    elif ia != ib:
        reasons.add("INPUT_BYTES_CHANGED")
        changed = True
    va, vb = a["source"]["spark_version"], b["source"]["spark_version"]
    if va is None or vb is None:
        reasons.add("VERSION_UNKNOWN")
    elif va != vb:
        reasons.add("VERSION_CHANGED")
        changed = True
    if a["source"]["family"] != b["source"]["family"]:
        reasons.add("SOURCE_CHANGED")
        changed = True
    deltas = {}
    for key in ["runtime_ms"] + METRIC_KEYS:
        before = a["runtime_ms"] if key == "runtime_ms" else a["metrics"][key]
        after = b["runtime_ms"] if key == "runtime_ms" else b["metrics"][key]
        if partial:
            deltas[key] = {"before": before, "after": after, "absolute": None,
                           "percent": None, "reason": "PARTIAL_INPUT"}
        else:
            deltas[key] = delta(before, after)
    return {
        "status": "inconclusive" if partial else "complete",
        "comparability": "changed" if changed else "unverified",
        "reasons": sorted(reasons),
        "deltas": deltas,
    }


# ---------------------------------------------------------------- CLI

def dumps(document):
    return json.dumps(document, separators=(",", ":"), ensure_ascii=False)


def main(argv):
    if len(argv) >= 2 and argv[0] == "analyse":
        top_n = 5
        if len(argv) == 4 and argv[2] == "--top":
            top_n = int(argv[3])
        print(dumps(analyse(argv[1], top_n)))
        return 0
    if len(argv) == 3 and argv[0] == "diff":
        print(dumps(diff(analyse(argv[1]), analyse(argv[2]))))
        return 0
    print(__doc__.strip(), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
