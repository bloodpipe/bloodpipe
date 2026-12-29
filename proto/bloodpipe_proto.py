#!/usr/bin/env python3
"""Throwaway Bloodpipe prototype for the U0 utility gate.

Plain, single-file JSON Lines Spark event logs only. Standard library only.
Written from docs/brief.md sections 5, 6, 7, 10, 11 and 12. Not the product.
"""

import json
import os
import sys
from decimal import Decimal, ROUND_HALF_UP

SCHEMA_VERSION = "1.0"
TOOL_VERSION = "0.0.0-proto"
U64_MAX = 2**63 - 1

METRIC_KEYS = [
    "executor_run_ms", "jvm_gc_ms", "input_bytes",
    "shuffle_read_bytes", "shuffle_write_bytes",
    "disk_spill_bytes", "memory_spill_bytes", "max_task_peak_execution_bytes",
]

USED_EVENTS = {
    "SparkListenerLogStart", "SparkListenerApplicationStart", "SparkListenerApplicationEnd",
    "SparkListenerJobStart", "SparkListenerJobEnd",
    "SparkListenerStageSubmitted", "SparkListenerStageCompleted",
    "SparkListenerTaskStart", "SparkListenerTaskEnd",
}

IGNORED_EVENTS = {
    "SparkListenerEnvironmentUpdate", "SparkListenerResourceProfileAdded",
    "SparkListenerExecutorAdded", "SparkListenerExecutorRemoved",
    "SparkListenerExecutorMetricsUpdate", "SparkListenerStageExecutorMetrics",
    "SparkListenerBlockManagerAdded", "SparkListenerBlockManagerRemoved",
    "SparkListenerBlockUpdated", "SparkListenerUnpersistRDD",
    "SparkListenerTaskGettingResult", "SparkListenerSpeculativeTaskSubmitted",
    "SparkListenerExecutorBlacklisted", "SparkListenerExecutorUnblacklisted",
    "SparkListenerExecutorExcluded", "SparkListenerExecutorUnexcluded",
    "SparkListenerExecutorBlacklistedForStage", "SparkListenerExecutorExcludedForStage",
    "SparkListenerNodeBlacklisted", "SparkListenerNodeUnblacklisted",
    "SparkListenerNodeExcluded", "SparkListenerNodeUnexcluded",
    "SparkListenerNodeBlacklistedForStage", "SparkListenerNodeExcludedForStage",
    "SparkListenerMiscellaneousProcessAdded", "SparkListenerUnschedulableTaskSetAdded",
    "SparkListenerUnschedulableTaskSetRemoved",
}
IGNORED_PREFIXES = ("org.apache.spark.sql.execution.ui.", "org.apache.spark.sql.streaming.")

FAILED_REASONS = {"ExceptionFailure", "FetchFailed", "ExecutorLostFailure", "TaskResultLost"}
OTHER_REASONS = {"TaskCommitDenied", "Resubmitted"}

# Warning codes that do not make a report partial.
INFO_WARNINGS = {"UNKNOWN_EVENT", "DUPLICATE_EVENT"}


class Fatal(Exception):
    def __init__(self, code, message, exit_code):
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = exit_code


class Usage(Exception):
    pass


# ---------------------------------------------------------------- numbers

def dec2(value):
    """Decimal string rounded half away from zero to two places."""
    d = Decimal(value)
    sign = "-" if d < 0 else ""
    q = abs(d).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return sign + format(q, "f")


def median_str(values):
    s = sorted(values)
    n = len(s)
    if n % 2:
        return str(s[n // 2]), Decimal(s[n // 2])
    total = s[n // 2 - 1] + s[n // 2]
    if total % 2:
        return "%d.5" % (total // 2), Decimal(total) / 2
    return str(total // 2), Decimal(total // 2)


def uint(obj, key):
    """Return a non-negative int, None when absent, or raise ValueError when invalid."""
    if not isinstance(obj, dict) or key not in obj:
        return None
    v = obj[key]
    if isinstance(v, bool) or not isinstance(v, int):
        raise ValueError(key)
    if v < 0:
        raise ValueError(key)
    if v > U64_MAX:
        raise Fatal("ARITHMETIC_OVERFLOW", "A counter exceeds the 64-bit range.", 6)
    return v


def ident(obj, key):
    """Integer identifier (may be required); None when absent."""
    return uint(obj, key)


# ---------------------------------------------------------------- reducer

class Agg:
    """Resource aggregate over terminal attempts for one scope."""

    def __init__(self):
        self.attempts = 0
        self.sums = {k: 0 for k in METRIC_KEYS}
        self.samples = {k: 0 for k in METRIC_KEYS}

    def add(self, m):
        self.attempts += 1
        for k in METRIC_KEYS:
            v = m.get(k)
            if v is None:
                continue
            self.samples[k] += 1
            if k == "max_task_peak_execution_bytes":
                self.sums[k] = max(self.sums[k], v)
            else:
                self.sums[k] += v

    def metrics(self):
        out = {}
        for k in METRIC_KEYS:
            if self.attempts == 0 or self.samples[k] != self.attempts:
                out[k] = None
            else:
                out[k] = str(self.sums[k])
        return out

    def sample_counts(self):
        return dict(self.samples)


def project_metrics(tm):
    m = {k: None for k in METRIC_KEYS}
    if not isinstance(tm, dict):
        return m
    m["executor_run_ms"] = uint(tm, "Executor Run Time")
    m["jvm_gc_ms"] = uint(tm, "JVM GC Time")
    m["input_bytes"] = uint(tm.get("Input Metrics"), "Bytes Read")
    sr = tm.get("Shuffle Read Metrics")
    local = uint(sr, "Local Bytes Read")
    remote = uint(sr, "Remote Bytes Read")
    m["shuffle_read_bytes"] = None if local is None or remote is None else local + remote
    m["shuffle_write_bytes"] = uint(tm.get("Shuffle Write Metrics"), "Shuffle Bytes Written")
    m["disk_spill_bytes"] = uint(tm, "Disk Bytes Spilled")
    m["memory_spill_bytes"] = uint(tm, "Memory Bytes Spilled")
    m["max_task_peak_execution_bytes"] = uint(tm, "Peak Execution Memory")
    return m


class Stage:
    def __init__(self, sid, att):
        self.sid = sid
        self.att = att
        self.submitted = None
        self.completed = None
        self.completion_seen = False
        self.failure = False
        self.terminal = {}  # task id -> projection


class Reducer:
    def __init__(self, side):
        self.side = side
        self.records = 0
        self.ignored = 0
        self.invalid = 0
        self.unknown = 0
        self.warnings = {}  # code -> [first_line, count]
        self.version = None
        self.app_identity = None
        self.app_start = None
        self.app_end = None
        self.app_start_seen = None
        self.app_end_seen = None
        self.jobs = {}  # job id -> result or None
        self.job_end_seen = {}
        self.stages = {}
        self.usable = False

    def warn(self, code, line):
        w = self.warnings.get(code)
        if w is None:
            self.warnings[code] = [line, 1]
        else:
            w[1] += 1

    def stage(self, sid, att):
        key = (sid, att)
        st = self.stages.get(key)
        if st is None:
            st = self.stages[key] = Stage(sid, att)
        return st

    # -------------------------------------------------- per record

    def record(self, raw, line):
        self.records += 1
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            self.invalid += 1
            self.warn("INVALID_UTF8", line)
            return
        try:
            ev = json.loads(text, object_pairs_hook=_no_dupes, parse_float=Decimal)
        except (ValueError, RecursionError):
            self.invalid += 1
            self.warn("INVALID_JSON", line)
            return
        if not isinstance(ev, dict):
            self.invalid += 1
            self.warn("INVALID_RECORD", line)
            return
        name = ev.get("Event")
        if not isinstance(name, str):
            self.invalid += 1
            self.warn("MISSING_EVENT_TYPE", line)
            return
        if name in USED_EVENTS:
            try:
                getattr(self, "on_" + name[len("SparkListener"):])(ev, line)
            except ValueError:
                self.invalid += 1
                self.warn("INVALID_FIELD", line)
            return
        if name in IGNORED_EVENTS or name.startswith(IGNORED_PREFIXES):
            self.ignored += 1
            return
        self.unknown += 1
        self.warn("UNKNOWN_EVENT", line)

    def on_LogStart(self, ev, line):
        v = ev.get("Spark Version")
        if not isinstance(v, str):
            raise ValueError("version")
        if self.version is not None and self.version != v:
            self.warn("CONTRADICTORY_VERSION", line)
            return
        self.version = v

    def on_ApplicationStart(self, ev, line):
        ts = uint(ev, "Timestamp")
        if ts is None:
            raise ValueError("Timestamp")
        identity = (ev.get("App ID"), ev.get("App Attempt ID"))
        proj = (identity, ts)
        if self.app_start_seen is not None:
            if self.app_start_seen == proj:
                self.warn("DUPLICATE_EVENT", line)
                return
            if self.app_start_seen[0] != identity or identity[0] is None:
                raise Fatal("MULTIPLE_APPLICATIONS",
                            "The input holds more than one application identity.", 3)
            self.warn("CONFLICTING_EVENT", line)
            return
        self.app_start_seen = proj
        self.app_identity = identity
        self.app_start = ts
        self.usable = True

    def on_ApplicationEnd(self, ev, line):
        ts = uint(ev, "Timestamp")
        if ts is None:
            raise ValueError("Timestamp")
        if self.app_end_seen is not None:
            self.warn("DUPLICATE_EVENT" if self.app_end_seen == ts else "CONFLICTING_EVENT", line)
            return
        self.app_end_seen = ts
        self.app_end = ts
        self.usable = True

    def on_JobStart(self, ev, line):
        jid = ident(ev, "Job ID")
        if jid is None:
            raise ValueError("Job ID")
        self.jobs.setdefault(jid, None)
        self.usable = True

    def on_JobEnd(self, ev, line):
        jid = ident(ev, "Job ID")
        if jid is None:
            raise ValueError("Job ID")
        jr = ev.get("Job Result")
        res = jr.get("Result") if isinstance(jr, dict) else None
        if res == "JobSucceeded":
            outcome = "succeeded"
        elif res == "JobFailed":
            outcome = "failed"
        else:
            outcome = "unclassified"
        proj = (outcome, uint(ev, "Completion Time"))
        if jid in self.job_end_seen:
            self.warn("DUPLICATE_EVENT" if self.job_end_seen[jid] == proj else "CONFLICTING_EVENT", line)
            return
        self.job_end_seen[jid] = proj
        if outcome == "unclassified":
            self.warn("UNCLASSIFIED_JOB_RESULT", line)
            self.jobs[jid] = None
        else:
            self.jobs[jid] = outcome
        self.usable = True

    def _stage_info(self, ev):
        si = ev.get("Stage Info")
        if not isinstance(si, dict):
            raise ValueError("Stage Info")
        sid = ident(si, "Stage ID")
        att = ident(si, "Stage Attempt ID")
        if sid is None or att is None:
            raise ValueError("stage identity")
        return si, sid, att

    def on_StageSubmitted(self, ev, line):
        si, sid, att = self._stage_info(ev)
        st = self.stage(sid, att)
        sub = uint(si, "Submission Time")
        if st.submitted is None and sub is not None:
            st.submitted = sub
        self.usable = True

    def on_StageCompleted(self, ev, line):
        si, sid, att = self._stage_info(ev)
        st = self.stage(sid, att)
        sub = uint(si, "Submission Time")
        comp = uint(si, "Completion Time")
        failed = "Failure Reason" in si
        proj = (sub, comp, failed)
        if st.completion_seen:
            self.warn("DUPLICATE_EVENT" if st.completion_seen == proj else "CONFLICTING_EVENT", line)
            return
        st.completion_seen = proj
        if st.submitted is None and sub is not None:
            st.submitted = sub
        st.completed = comp
        st.failure = failed
        self.usable = True

    def on_TaskStart(self, ev, line):
        self.usable = True

    def on_TaskEnd(self, ev, line):
        sid = ident(ev, "Stage ID")
        att = ident(ev, "Stage Attempt ID")
        ti = ev.get("Task Info")
        if sid is None or att is None or not isinstance(ti, dict):
            self.invalid += 1
            self.warn("MISSING_TASK_IDENTITY", line)
            return
        tid = ident(ti, "Task ID")
        if tid is None:
            self.invalid += 1
            self.warn("MISSING_TASK_IDENTITY", line)
            return
        ter = ev.get("Task End Reason")
        reason = ter.get("Reason") if isinstance(ter, dict) else None
        if reason == "Success":
            outcome = "success"
        elif reason == "TaskKilled":
            outcome = "killed"
        elif reason in FAILED_REASONS:
            outcome = "failed"
        elif reason in OTHER_REASONS:
            outcome = "other"
        else:
            outcome = "other"
            self.warn("UNKNOWN_TASK_END_REASON", line)
        launch = uint(ti, "Launch Time")
        finish = uint(ti, "Finish Time")
        duration = None
        if launch is not None and finish is not None and finish >= launch and finish > 0:
            duration = finish - launch
        spec = ti.get("Speculative")
        proj = {
            "outcome": outcome,
            "index": ident(ti, "Index"),
            "attempt": ident(ti, "Attempt"),
            "speculative": spec if isinstance(spec, bool) else None,
            "finish": finish,
            "duration": duration,
            "metrics": project_metrics(ev.get("Task Metrics")),
        }
        st = self.stage(sid, att)
        prev = st.terminal.get(tid)
        if prev is not None:
            self.warn("DUPLICATE_EVENT" if prev == proj else "CONFLICTING_EVENT", line)
            return
        st.terminal[tid] = proj
        self.usable = True

    # -------------------------------------------------- finalise

    def finish(self, top):
        if not self.usable:
            raise Fatal("NO_USABLE_EVENTS", "The input holds no usable Spark events.", 3)
        runtime = None
        if self.app_start is None:
            self.warn("MISSING_APPLICATION_START", None)
        if self.app_end is None:
            self.warn("MISSING_APPLICATION_END", None)
        if self.app_start is not None and self.app_end is not None:
            if self.app_end >= self.app_start:
                runtime = str(self.app_end - self.app_start)
            else:
                self.warn("CONTRADICTORY_ENDPOINTS", None)

        jobs = {"succeeded": 0, "failed": 0, "unresolved": 0}
        for jid, res in self.jobs.items():
            if res is None:
                jobs["unresolved"] += 1
            else:
                jobs[res] += 1
        for jid in self.job_end_seen:
            if jid not in self.jobs:
                pass
        if jobs["unresolved"]:
            self.warn("UNRESOLVED_JOB", None)

        app_agg = Agg()
        app_tasks = {"success": 0, "failed": 0, "killed": 0, "other": 0}
        rows = []
        findings = []
        for (sid, att), st in self.stages.items():
            agg = Agg()
            tasks = {"success": 0, "failed": 0, "killed": 0, "other": 0}
            winners = {}
            withhold = False
            for tid, t in st.terminal.items():
                tasks[t["outcome"]] += 1
                app_tasks[t["outcome"]] += 1
                agg.add(t["metrics"])
                app_agg.add(t["metrics"])
                if t["outcome"] != "success":
                    continue
                if t["index"] is None or t["duration"] is None:
                    withhold = True
                    self.warn("UNTIMED_SUCCESSFUL_TASK", None)
                    continue
                cur = winners.get(t["index"])
                cand = (t["finish"], tid)
                if cur is None or cand < (cur[1]["finish"], cur[0]):
                    winners[t["index"]] = (tid, t)
            if st.completion_seen is False:
                outcome = "unresolved"
                self.warn("UNRESOLVED_STAGE", None)
            else:
                outcome = "failed" if st.failure else "succeeded"
            duration = None
            if st.submitted is not None and st.completed is not None and st.completed >= st.submitted:
                duration = st.completed - st.submitted
            durs = [t["duration"] for _, t in winners.values()]
            med_s, med_d, max_v = None, None, None
            if durs:
                med_s, med_d = median_str(durs)
                max_v = max(durs)
            slow = sorted(winners.values(), key=lambda x: (-x[1]["duration"], x[0]))
            slowest = [{
                "task_id": str(tid), "index": t["index"], "attempt": t["attempt"],
                "duration_ms": str(t["duration"]), "speculative": t["speculative"],
            } for tid, t in slow[:5]]
            row = {
                "stage_id": str(sid), "attempt_id": str(att), "outcome": outcome,
                "duration_ms": None if duration is None else str(duration),
                "tasks": tasks, "metrics": agg.metrics(), "samples": agg.sample_counts(),
                "duration_samples": len(durs), "median_ms": med_s,
                "max_ms": None if max_v is None else str(max_v),
                "slowest_tasks": slowest,
            }
            rows.append((duration, sid, att, row))
            # findings
            n = len(durs)
            if (not withhold and n >= 8 and med_d is not None and med_d > 0
                    and Decimal(max_v) >= 3 * med_d and Decimal(max_v) - med_d >= 1000):
                findings.append((sid, att, "LONG_TASK_TAIL", {
                    "duration_samples": n, "median_ms": med_s, "max_ms": str(max_v),
                    "ratio": dec2(Decimal(max_v) / med_d),
                    "slowest_task_id": str(slow[0][0]),
                }))
            disk = row["metrics"]["disk_spill_bytes"]
            if disk is not None and int(disk) > 0:
                findings.append((sid, att, "DISK_SPILL", {
                    "disk_spill_bytes": disk,
                    "measured_attempts": row["samples"]["disk_spill_bytes"],
                }))
            if tasks["failed"] > 0:
                findings.append((sid, att, "FAILED_ATTEMPTS", {
                    "failed_count": tasks["failed"], "total_attempts": sum(tasks.values()),
                }))

        timed = sorted([r for r in rows if r[0] is not None], key=lambda r: (-r[0], r[1], r[2]))
        untimed = sorted([r for r in rows if r[0] is None], key=lambda r: (r[1], r[2]))
        ordered = [r[3] for r in timed + untimed]
        findings.sort(key=lambda f: (f[0], f[1], f[2]))
        finding_rows = [{"code": c, "stage_id": str(s), "attempt_id": str(a), "evidence": e}
                        for s, a, c, e in findings]

        warnings = sorted(self.warnings.items())
        partial = any(code not in INFO_WARNINGS for code, _ in warnings)
        warning_rows = [{"code": code, "side": self.side, "segment": 1 if line else None,
                         "line": line, "count": count} for code, (line, count) in warnings]

        result = {
            "source": {"family": "spark", "spark_version": _safe_version(self.version),
                       "segments": 1, "compacted": False},
            "coverage": {"records": self.records, "ignored": self.ignored,
                         "invalid": self.invalid, "unknown": self.unknown},
            "runtime_ms": runtime,
            "jobs": jobs,
            "tasks": app_tasks,
            "metrics": app_agg.metrics(),
            "samples": app_agg.sample_counts(),
            "stage_count": len(ordered),
            "stages_omitted": max(0, len(ordered) - top),
            "stages": ordered[:top],
            "findings_omitted": max(0, len(finding_rows) - 50),
            "findings": finding_rows[:50],
        }
        return ("partial" if partial else "complete"), result, warning_rows[:50], max(0, len(warning_rows) - 50)


def _safe_version(v):
    if v is None:
        return None
    head = v.split("-", 1)
    parts = head[0].split(".")
    if not parts or not all(p.isdigit() for p in parts):
        return None
    if len(head) == 2 and not all(c.isalnum() or c in "._" for c in head[1]):
        return head[0]
    return v


def _no_dupes(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise ValueError("duplicate key")
        d[k] = v
    return d


# ---------------------------------------------------------------- input

def analyse_path(path, side, top):
    try:
        st = os.stat(path)
    except OSError:
        raise Fatal("INPUT_UNAVAILABLE", "The input cannot be opened.", 3)
    if not os.path.isfile(path):
        raise Fatal("UNSUPPORTED_INPUT", "The prototype reads one plain regular file only.", 3)
    with open(path, "rb") as f:
        data = f.read()
    if data[:4] == b"\x28\xb5\x2f\xfd":
        raise Fatal("UNSUPPORTED_INPUT", "Compressed input is not supported by the prototype.", 3)
    if data[:3] == b"\xef\xbb\xbf":
        data = data[3:]
    stripped = data.lstrip()
    if stripped[:1] == b"[":
        raise Fatal("UNSUPPORTED_INPUT", "JSON arrays are not supported.", 3)
    red = Reducer(side)
    for n, raw in enumerate(data.split(b"\n"), 1):
        if raw.endswith(b"\r"):
            raw = raw[:-1]
        if not raw.strip():
            continue
        red.record(raw, n)
    return red.finish(top)


# ---------------------------------------------------------------- diff

def compute_diff(b, c):
    reasons = {"WORKLOAD_UNVERIFIED"}
    changed = False
    bi, ci = b["metrics"]["input_bytes"], c["metrics"]["input_bytes"]
    if bi is None or ci is None:
        reasons.add("INPUT_UNKNOWN")
    elif bi != ci:
        reasons.add("INPUT_BYTES_CHANGED")
        changed = True
    bv, cv = b["source"]["spark_version"], c["source"]["spark_version"]
    if bv is None or cv is None:
        reasons.add("VERSION_UNKNOWN")
    elif bv != cv:
        reasons.add("VERSION_CHANGED")
        changed = True
    if b["source"]["family"] != c["source"]["family"]:
        reasons.add("SOURCE_CHANGED")
        changed = True
    return ("changed" if changed else "unverified"), sorted(reasons)


def deltas(b, c, partial):
    out = {}
    pairs = [("runtime_ms", b["runtime_ms"], c["runtime_ms"])]
    pairs += [(k, b["metrics"][k], c["metrics"][k]) for k in METRIC_KEYS]
    for key, before, after in pairs:
        d = {"before": before, "after": after, "absolute": None, "percent": None, "reason": None}
        if partial:
            d["reason"] = "PARTIAL_INPUT"
        elif before is None or after is None:
            d["reason"] = "MISSING_METRIC"
        else:
            diff = int(after) - int(before)
            d["absolute"] = str(diff)
            if int(before) == 0:
                d["reason"] = "ZERO_BASELINE"
            else:
                d["percent"] = dec2(Decimal(100 * diff) / Decimal(int(before)))
        out[key] = d
    return out


# ---------------------------------------------------------------- render

def envelope(command, status, result, warnings, omitted, error):
    return {"schema_version": SCHEMA_VERSION, "tool_version": TOOL_VERSION, "command": command,
            "status": status, "result": result, "warnings": warnings,
            "warnings_omitted": omitted, "error": error}


def dumps(obj):
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)


def iec(v):
    if v is None:
        return "n/a"
    v = int(v)
    if v < 1024:
        return "%d B" % v
    units = ["KiB", "MiB", "GiB", "TiB", "PiB", "EiB"]
    x = Decimal(v)
    for u in units:
        x = x / 1024
        if x < 1024 or u == units[-1]:
            return "%s %s" % (dec2(x), u)


def ms(v):
    if v is None:
        return "n/a"
    return "%s ms" % v


def text_analyse(status, r, warnings, label=None):
    out = []
    head = "%s: " % label if label else ""
    cov = r["coverage"]
    src = r["source"]
    out.append("%sCoverage: %s; %d records (%d ignored, %d invalid, %d unknown); %s %s, %d segment"
               % (head, status, cov["records"], cov["ignored"], cov["invalid"], cov["unknown"],
                  src["family"], src["spark_version"] or "version n/a", src["segments"]))
    rt = r["runtime_ms"]
    out.append("Wall time: %s" % ("n/a" if rt is None else "%s ms (%s s)" % (rt, dec2(Decimal(rt) / 1000))))
    j, t = r["jobs"], r["tasks"]
    out.append("Jobs: %d succeeded, %d failed, %d unresolved" % (j["succeeded"], j["failed"], j["unresolved"]))
    out.append("Task attempts: %d success, %d failed, %d killed, %d other"
               % (t["success"], t["failed"], t["killed"], t["other"]))
    m, s = r["metrics"], r["samples"]
    out.append("Metrics (sum over terminal task attempts):")
    for k in METRIC_KEYS:
        val = ms(m[k]) if k.endswith("_ms") else iec(m[k])
        out.append("  %-30s %-14s samples %d" % (k, val, s[k]))
    out.append("Stages: top %d of %d by duration (%d omitted)"
               % (len(r["stages"]), r["stage_count"], r["stages_omitted"]))
    for st in r["stages"]:
        tk = st["tasks"]
        flag = "" if st["outcome"] == "succeeded" else " [%s]" % st["outcome"].upper()
        out.append("  stage %s.%s%s duration %s; tasks %d ok/%d failed/%d killed/%d other; "
                   "median %s, max %s over %d; shuffle read %s; disk spill %s; exec run %s"
                   % (st["stage_id"], st["attempt_id"], flag, ms(st["duration_ms"]),
                      tk["success"], tk["failed"], tk["killed"], tk["other"],
                      ms(st["median_ms"]), ms(st["max_ms"]), st["duration_samples"],
                      iec(st["metrics"]["shuffle_read_bytes"]), iec(st["metrics"]["disk_spill_bytes"]),
                      ms(st["metrics"]["executor_run_ms"])))
        if st["slowest_tasks"]:
            out.append("    slowest tasks: " + ", ".join(
                "%s (index %s) %s ms" % (x["task_id"], x["index"], x["duration_ms"]) for x in st["slowest_tasks"]))
    out.append("Findings: %d" % len(r["findings"]))
    for f in r["findings"]:
        ev = ", ".join("%s=%s" % kv for kv in f["evidence"].items())
        out.append("  %s stage %s.%s: %s" % (f["code"], f["stage_id"], f["attempt_id"], ev))
    out.append("Warnings: %d" % len(warnings))
    for w in warnings:
        loc = "" if w["line"] is None else " (first at line %d)" % w["line"]
        out.append("  %s x%d%s" % (w["code"], w["count"], loc))
    return "\n".join(out)


def text_diff(status, res, warnings):
    out = ["Diff: %s; comparability %s; reasons %s"
           % (status, res["comparability"], ", ".join(res["reasons"]))]
    out.append("Deltas (candidate minus baseline):")
    for k, d in res["deltas"].items():
        def fmt(v):
            if v is None:
                return "n/a"
            return ms(v) if k.endswith("_ms") else iec(v)
        if d["absolute"] is None:
            change = "n/a"
        else:
            a = int(d["absolute"])
            sign = "+" if a > 0 else ""
            change = sign + d["absolute"] + (" ms" if k.endswith("_ms") else " B")
            if d["percent"] is not None:
                p = d["percent"]
                change += " (%s%s%%)" % ("+" if not p.startswith("-") and Decimal(p) != 0 else "", p)
        reason = "" if d["reason"] is None else " [%s]" % d["reason"]
        out.append("  %-30s %s -> %s: %s%s" % (k, fmt(d["before"]), fmt(d["after"]), change, reason))
    out.append("Stage IDs are local to each run; rankings are shown side by side, not matched.")
    out.append("")
    out.append(text_analyse(res["baseline_status"], res["baseline"], [], "Baseline"))
    out.append("")
    out.append(text_analyse(res["candidate_status"], res["candidate"], [], "Candidate"))
    out.append("")
    out.append("Warnings: %d" % len(warnings))
    for w in warnings:
        loc = "" if w["line"] is None else " (first at line %d)" % w["line"]
        out.append("  %s %s x%d%s" % (w["side"], w["code"], w["count"], loc))
    return "\n".join(out)


# ---------------------------------------------------------------- cli

USAGE = """usage:
  bloodpipe_proto.py analyse PATH [--json] [--top N]
  bloodpipe_proto.py diff BASELINE CANDIDATE [--json]
"""


def parse(argv):
    if not argv or argv[0] in ("-h", "--help"):
        raise Usage("help")
    cmd = argv[0]
    if cmd not in ("analyse", "diff"):
        raise Usage("unknown command")
    pos, as_json, top, end_opts = [], False, 5, False
    i = 1
    while i < len(argv):
        a = argv[i]
        if end_opts or not a.startswith("-"):
            pos.append(a)
        elif a == "--":
            end_opts = True
        elif a == "--json":
            as_json = True
        elif a == "--top" and cmd == "analyse":
            i += 1
            if i >= len(argv) or not argv[i].isdigit() or not 1 <= int(argv[i]) <= 100:
                raise Usage("--top needs an integer from 1 to 100")
            top = int(argv[i])
        else:
            raise Usage("unknown flag")
        i += 1
    if len(pos) != (1 if cmd == "analyse" else 2):
        raise Usage("wrong number of paths")
    return cmd, pos, as_json, top


def main(argv):
    as_json = "--json" in argv
    command = argv[0] if argv and argv[0] in ("analyse", "diff") else "unknown"
    try:
        cmd, paths, as_json, top = parse(argv)
    except Usage as u:
        if as_json:
            print(dumps(envelope(command, "error", None, [], 0,
                                 {"code": "INVALID_USAGE", "message": str(u)})))
        else:
            sys.stderr.write(USAGE)
        return 0 if str(u) == "help" and not as_json else 2
    try:
        if cmd == "analyse":
            status, result, warnings, omitted = analyse_path(paths[0], "input", top)
            if as_json:
                print(dumps(envelope("analyse", status, result, warnings, omitted, None)))
            else:
                print(text_analyse(status, result, warnings))
            return 0 if status == "complete" else 4
        bs, br, bw, _ = analyse_path(paths[0], "baseline", 5)
        cs, cr, cw, _ = analyse_path(paths[1], "candidate", 5)
        partial = bs != "complete" or cs != "complete"
        comp, reasons = compute_diff(br, cr)
        if partial:
            reasons = sorted(set(reasons) | {"PARTIAL_INPUT"})
        res = {"baseline": br, "candidate": cr, "comparability": comp, "reasons": reasons,
               "deltas": deltas(br, cr, partial)}
        status = "inconclusive" if partial else "complete"
        warnings = (bw + cw)[:50]
        if as_json:
            print(dumps(envelope("diff", status, res, warnings, max(0, len(bw) + len(cw) - 50), None)))
        else:
            res["baseline_status"], res["candidate_status"] = bs, cs
            print(text_diff(status, res, warnings))
        return 4 if partial else 0
    except Fatal as f:
        if as_json:
            print(dumps(envelope(cmd, "error", None, [], 0, {"code": f.code, "message": f.message})))
        else:
            sys.stderr.write("error %s: %s\n" % (f.code, f.message))
        return f.exit_code
    except BrokenPipeError:
        return 1
    except Exception:
        if as_json:
            print(dumps(envelope(cmd, "error", None, [], 0,
                                 {"code": "INTERNAL", "message": "Unexpected internal failure."})))
        else:
            sys.stderr.write("error INTERNAL: unexpected internal failure\n")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
