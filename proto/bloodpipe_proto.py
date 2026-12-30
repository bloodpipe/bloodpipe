#!/usr/bin/env python3
"""Throwaway Bloodpipe prototype for the U0 utility gate.

Plain, single-file JSON Lines Spark event logs only. Standard library only.
Written from docs/brief.md sections 5, 6, 7, 10, 11 and 12 and the accepted
changes at its top (revised contract of 30 December 2026). Not the product.
"""

import json
import os
import re
import sys
from decimal import Decimal, ROUND_HALF_UP

SCHEMA_VERSION = "1.0"
TOOL_VERSION = "0.0.0-proto2"
U64_MAX = 2**63 - 1

METRIC_KEYS = [
    "executor_run_ms", "jvm_gc_ms", "input_bytes",
    "shuffle_read_bytes", "shuffle_write_bytes",
    "disk_spill_bytes", "memory_spill_bytes", "max_task_peak_execution_bytes",
]

SETTING_KEYS = [
    "spark.memory.fraction", "spark.memory.storageFraction", "spark.sql.shuffle.partitions",
    "spark.default.parallelism", "spark.executor.memory", "spark.executor.cores",
    "spark.executor.instances", "spark.driver.memory", "spark.speculation",
    "spark.sql.adaptive.enabled", "spark.dynamicAllocation.enabled",
]
PLAIN_SETTING = re.compile(r"^(?:[0-9]+(?:\.[0-9]+)?|[0-9]+(?:\.[0-9]+)?[kmgtpe]i?b?|true|false)$", re.I)

USED_EVENTS = {
    "SparkListenerLogStart", "SparkListenerApplicationStart", "SparkListenerApplicationEnd",
    "SparkListenerJobStart", "SparkListenerJobEnd",
    "SparkListenerStageSubmitted", "SparkListenerStageCompleted",
    "SparkListenerTaskStart", "SparkListenerTaskEnd", "SparkListenerEnvironmentUpdate",
}

IGNORED_EVENTS = {
    "SparkListenerResourceProfileAdded",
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
INFO_WARNINGS = {"UNKNOWN_EVENT", "DUPLICATE_EVENT", "LEGACY_ATTEMPT_ID"}

TASK_KEYS = ["success", "failed", "killed", "other", "speculative", "unmeasured"]
STANDOUT = ["input_bytes", "shuffle_read_bytes", "shuffle_write_bytes", "disk_spill_bytes", "memory_spill_bytes"]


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


def union_ms(intervals):
    total, cur_s, cur_e = 0, None, None
    for s, e in sorted(intervals):
        if cur_e is None or s > cur_e:
            if cur_e is not None:
                total += cur_e - cur_s
            cur_s, cur_e = s, e
        else:
            cur_e = max(cur_e, e)
    if cur_e is not None:
        total += cur_e - cur_s
    return total


# ---------------------------------------------------------------- reducer

class Agg:
    """Resource aggregate over measured terminal attempts for one scope."""

    def __init__(self):
        self.measured = 0
        self.sums = {k: 0 for k in METRIC_KEYS}
        self.samples = {k: 0 for k in METRIC_KEYS}

    def add(self, m):
        if m is None:
            return
        self.measured += 1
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
        return {k: (None if self.measured == 0 or self.samples[k] != self.measured else str(self.sums[k]))
                for k in METRIC_KEYS}

    def sample_counts(self):
        return dict(self.samples)


def project_metrics(tm):
    if not isinstance(tm, dict):
        return None
    m = {}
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


def carries_attempt_id(ev):
    if "Stage Attempt ID" in ev:
        return True
    si = ev.get("Stage Info")
    return isinstance(si, dict) and "Stage Attempt ID" in si


def plain_setting(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, str) and PLAIN_SETTING.match(v.strip()):
        s = v.strip()
        return s.lower() if s.lower() in ("true", "false") else s
    return None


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
    def __init__(self, side, legacy):
        self.side = side
        self.legacy = legacy
        self.legacy_used = False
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
        self.jobs = {}
        self.job_end_seen = {}
        self.stages = {}
        self.settings = None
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

    def attempt(self, obj):
        att = uint(obj, "Stage Attempt ID")
        if att is None and self.legacy:
            self.legacy_used = True
            return 0
        return att

    # -------------------------------------------------- per record

    def dispatch(self, ev, line):
        name = ev.get("Event")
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

    def on_EnvironmentUpdate(self, ev, line):
        sp = ev.get("Spark Properties")
        if isinstance(sp, list):
            sp = {p[0]: p[1] for p in sp if isinstance(p, list) and len(p) == 2 and isinstance(p[0], str)}
        if not isinstance(sp, dict):
            raise ValueError("Spark Properties")
        if self.settings is None:
            self.settings = {k: plain_setting(sp.get(k)) for k in SETTING_KEYS}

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
        jid = uint(ev, "Job ID")
        if jid is None:
            raise ValueError("Job ID")
        self.jobs.setdefault(jid, None)
        self.usable = True

    def on_JobEnd(self, ev, line):
        jid = uint(ev, "Job ID")
        if jid is None:
            raise ValueError("Job ID")
        jr = ev.get("Job Result")
        res = jr.get("Result") if isinstance(jr, dict) else None
        outcome = {"JobSucceeded": "succeeded", "JobFailed": "failed"}.get(res, "unclassified")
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
        sid = uint(si, "Stage ID")
        att = self.attempt(si)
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
        sid = uint(ev, "Stage ID")
        att = self.attempt(ev)
        ti = ev.get("Task Info")
        tid = uint(ti, "Task ID") if isinstance(ti, dict) else None
        if sid is None or att is None or tid is None:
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
            "index": uint(ti, "Index"),
            "attempt": uint(ti, "Attempt"),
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
        if self.legacy_used:
            self.warn("LEGACY_ATTEMPT_ID", None)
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
        for res in self.jobs.values():
            jobs["unresolved" if res is None else res] += 1
        if jobs["unresolved"]:
            self.warn("UNRESOLVED_JOB", None)

        app_agg = Agg()
        app_tasks = {k: 0 for k in TASK_KEYS}
        rows, findings, intervals = [], [], []
        for (sid, att), st in self.stages.items():
            agg = Agg()
            tasks = {k: 0 for k in TASK_KEYS}
            winners = {}
            withhold = False
            for tid, t in st.terminal.items():
                for scope in (tasks, app_tasks):
                    scope[t["outcome"]] += 1
                    if t["speculative"]:
                        scope["speculative"] += 1
                    if t["metrics"] is None:
                        scope["unmeasured"] += 1
                agg.add(t["metrics"])
                app_agg.add(t["metrics"])
                if t["outcome"] != "success":
                    continue
                if t["index"] is None or t["duration"] is None:
                    withhold = True
                    self.warn("UNTIMED_SUCCESSFUL_TASK", None)
                    continue
                cur = winners.get(t["index"])
                if cur is None or (t["finish"], tid) < (cur[1]["finish"], cur[0]):
                    winners[t["index"]] = (tid, t)
            if st.completion_seen is False:
                outcome = "unresolved"
                self.warn("UNRESOLVED_STAGE", None)
            else:
                outcome = "failed" if st.failure else "succeeded"
            duration = None
            if st.submitted is not None and st.completed is not None and st.completed >= st.submitted:
                duration = st.completed - st.submitted
                intervals.append((st.submitted, st.completed))
            durs = [t["duration"] for _, t in winners.values()]
            med_s, med_d, max_v = None, None, None
            if durs:
                med_s, med_d = median_str(durs)
                max_v = max(durs)
            slow = sorted(winners.values(), key=lambda x: (-x[1]["duration"], x[0]))
            row = {
                "stage_id": str(sid), "attempt_id": str(att), "outcome": outcome,
                "duration_ms": None if duration is None else str(duration),
                "tasks": tasks, "metrics": agg.metrics(), "samples": agg.sample_counts(),
                "duration_samples": len(durs), "median_ms": med_s,
                "max_ms": None if max_v is None else str(max_v),
                "slowest_tasks": [{
                    "task_id": str(tid), "index": t["index"], "attempt": t["attempt"],
                    "duration_ms": str(t["duration"]), "speculative": t["speculative"],
                } for tid, t in slow[:5]],
            }
            rows.append((duration, sid, att, row))
            n = len(durs)
            if (not withhold and n >= 8 and med_d is not None and med_d > 0
                    and Decimal(max_v) >= 3 * med_d and Decimal(max_v) - med_d >= 1000):
                findings.append((sid, att, "LONG_TASK_TAIL", {
                    "duration_samples": n, "median_ms": med_s, "max_ms": str(max_v),
                    "ratio": dec2(Decimal(max_v) / med_d), "slowest_task_id": str(slow[0][0]),
                }))
            disk = row["metrics"]["disk_spill_bytes"]
            if disk is not None and int(disk) > 0:
                findings.append((sid, att, "DISK_SPILL", {
                    "disk_spill_bytes": disk, "measured_attempts": row["samples"]["disk_spill_bytes"],
                }))
            if tasks["failed"] > 0:
                findings.append((sid, att, "FAILED_ATTEMPTS", {
                    "failed_count": tasks["failed"],
                    "total_attempts": sum(tasks[k] for k in ("success", "failed", "killed", "other")),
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
            "settings": self.settings or {k: None for k in SETTING_KEYS},
            "stage_count": len(ordered),
            "stages_omitted": max(0, len(ordered) - top),
            "stages": ordered[:top],
            "findings_omitted": max(0, len(finding_rows) - 50),
            "findings": finding_rows[:50],
        }
        extra = {"covered_ms": union_ms(intervals) if intervals else None, "all_stages": ordered}
        return ("partial" if partial else "complete"), result, warning_rows[:50], max(0, len(warning_rows) - 50), extra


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
        os.stat(path)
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
    if data.lstrip()[:1] == b"[":
        raise Fatal("UNSUPPORTED_INPUT", "JSON arrays are not supported.", 3)
    parsed, bad = [], []
    for n, raw in enumerate(data.split(b"\n"), 1):
        if raw.endswith(b"\r"):
            raw = raw[:-1]
        if not raw.strip():
            continue
        try:
            ev = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_dupes, parse_float=Decimal)
        except UnicodeDecodeError:
            bad.append((n, "INVALID_UTF8"))
            continue
        except (ValueError, RecursionError):
            bad.append((n, "INVALID_JSON"))
            continue
        if not isinstance(ev, dict):
            bad.append((n, "INVALID_RECORD"))
        elif not isinstance(ev.get("Event"), str):
            bad.append((n, "MISSING_EVENT_TYPE"))
        else:
            parsed.append((n, ev))
    legacy = not any(carries_attempt_id(ev) for _, ev in parsed)
    red = Reducer(side, legacy)
    red.records = len(parsed) + len(bad)
    red.invalid = len(bad)
    for n, code in bad:
        red.warn(code, n)
    for n, ev in parsed:
        red.dispatch(ev, n)
    return red.finish(top)


# ---------------------------------------------------------------- diff

def compute_comparability(b, c):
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
    if b["settings"] != c["settings"]:
        reasons.add("SETTINGS_CHANGED")
        changed = True
    return ("changed" if changed else "unverified"), sorted(reasons)


def delta(before, after, partial):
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
    return d


def deltas(b, c, partial):
    out = {"runtime_ms": delta(b["runtime_ms"], c["runtime_ms"], partial)}
    for k in METRIC_KEYS:
        out[k] = delta(b["metrics"][k], c["metrics"][k], partial)
    return out


def settings_changes(b, c):
    return {k: [b["settings"][k], c["settings"][k]] for k in SETTING_KEYS if b["settings"][k] != c["settings"][k]}


# ---------------------------------------------------------------- summaries

def nz(v):
    return v is not None and v != "0" and v != 0


def stage_brief(st):
    out = {"stage_id": st["stage_id"], "attempt_id": st["attempt_id"], "duration_ms": st["duration_ms"]}
    if st["outcome"] != "succeeded":
        out["outcome"] = st["outcome"]
    t = st["tasks"]
    out["tasks"] = t["success"] + t["failed"] + t["killed"] + t["other"]
    for k in ("failed", "killed", "speculative"):
        if t[k]:
            out[k] = t[k]
    if st["median_ms"] is not None:
        out["median_ms"] = st["median_ms"]
        out["max_ms"] = st["max_ms"]
    for k in STANDOUT:
        if nz(st["metrics"][k]):
            out[k] = st["metrics"][k]
    return out


def summary_result(status, r, warnings, all_stages):
    totals = {k: v for k, v in r["metrics"].items() if nz(v)}
    nulls = [k for k, v in r["metrics"].items() if v is None]
    return {
        "spark_version": r["source"]["spark_version"],
        "coverage": r["coverage"],
        "runtime_ms": r["runtime_ms"],
        "jobs": r["jobs"],
        "tasks": {k: v for k, v in r["tasks"].items() if v},
        "totals": totals,
        "null_totals": nulls,
        "stage_count": r["stage_count"],
        "top_stages": [stage_brief(s) for s in all_stages[:3]],
        "findings": [[f["code"], f["stage_id"], f["attempt_id"]] for f in r["findings"][:8]],
        "findings_omitted": max(0, len(r["findings"]) - 8) + r["findings_omitted"],
        "warnings": {w["code"]: w["count"] for w in warnings},
    }


def diff_summary(status, bs, br, bx, cs, cr, cx, comp, reasons, dl, partial):
    def side(s, r, x):
        return {"status": s, "runtime_ms": r["runtime_ms"],
                "top_stages": [[t["stage_id"], t["attempt_id"], t["duration_ms"]] for t in x["all_stages"][:3]],
                "findings": [[f["code"], f["stage_id"], f["attempt_id"]] for f in r["findings"][:5]]}

    def pair(before, after):
        if partial or before is None or after is None:
            return {"before": before, "after": after, "change": None}
        return {"before": before, "after": after, "change": after - before}

    bcov, ccov = bx["covered_ms"], cx["covered_ms"]
    brt = None if br["runtime_ms"] is None else int(br["runtime_ms"])
    crt = None if cr["runtime_ms"] is None else int(cr["runtime_ms"])
    bout = None if brt is None or bcov is None else brt - bcov
    cout = None if crt is None or ccov is None else crt - ccov
    metric_changes = {k: [d["absolute"], d["percent"]]
                      for k, d in dl.items() if k != "runtime_ms" and nz(d["absolute"])}
    return {
        "comparability": comp,
        "reasons": reasons,
        "runtime_ms": {"before": br["runtime_ms"], "after": cr["runtime_ms"],
                       "absolute": dl["runtime_ms"]["absolute"], "percent": dl["runtime_ms"]["percent"]},
        "stage_covered_ms": pair(bcov, ccov),
        "outside_stages_ms": pair(bout, cout),
        "metric_changes": metric_changes,
        "unavailable_metrics": [k for k, d in dl.items() if d["reason"] in ("MISSING_METRIC", "PARTIAL_INPUT")],
        "settings_changes": settings_changes(br, cr),
        "baseline": side(bs, br, bx),
        "candidate": side(cs, cr, cx),
    }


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
    return "n/a" if v is None else "%s ms" % v


def text_analyse(status, r, warnings, label=None):
    out = []
    head = "%s: " % label if label else ""
    cov, src = r["coverage"], r["source"]
    out.append("%sCoverage: %s; %d records (%d ignored, %d invalid, %d unknown); %s %s, %d segment"
               % (head, status, cov["records"], cov["ignored"], cov["invalid"], cov["unknown"],
                  src["family"], src["spark_version"] or "version n/a", src["segments"]))
    rt = r["runtime_ms"]
    out.append("Wall time: %s" % ("n/a" if rt is None else "%s ms (%s s)" % (rt, dec2(Decimal(rt) / 1000))))
    j, t = r["jobs"], r["tasks"]
    out.append("Jobs: %d succeeded, %d failed, %d unresolved" % (j["succeeded"], j["failed"], j["unresolved"]))
    out.append("Task attempts: %d success, %d failed, %d killed, %d other; %d speculative, %d unmeasured"
               % (t["success"], t["failed"], t["killed"], t["other"], t["speculative"], t["unmeasured"]))
    out.append("Metrics (sum over measured terminal task attempts):")
    for k in METRIC_KEYS:
        val = ms(r["metrics"][k]) if k.endswith("_ms") else iec(r["metrics"][k])
        out.append("  %-30s %-14s samples %d" % (k, val, r["samples"][k]))
    out.append("Settings: " + ", ".join("%s=%s" % (k, "n/a" if v is None else v) for k, v in r["settings"].items()))
    out.append("Stages: top %d of %d by duration (%d omitted)"
               % (len(r["stages"]), r["stage_count"], r["stages_omitted"]))
    for st in r["stages"]:
        tk = st["tasks"]
        flag = "" if st["outcome"] == "succeeded" else " [%s]" % st["outcome"].upper()
        out.append("  stage %s.%s%s duration %s; tasks %d ok/%d failed/%d killed/%d other/%d speculative; "
                   "median %s, max %s over %d; shuffle read %s; disk spill %s; exec run %s"
                   % (st["stage_id"], st["attempt_id"], flag, ms(st["duration_ms"]),
                      tk["success"], tk["failed"], tk["killed"], tk["other"], tk["speculative"],
                      ms(st["median_ms"]), ms(st["max_ms"]), st["duration_samples"],
                      iec(st["metrics"]["shuffle_read_bytes"]), iec(st["metrics"]["disk_spill_bytes"]),
                      ms(st["metrics"]["executor_run_ms"])))
        if st["slowest_tasks"]:
            out.append("    slowest tasks: " + ", ".join(
                "%s (index %s) %s ms" % (x["task_id"], x["index"], x["duration_ms"]) for x in st["slowest_tasks"]))
    out.append("Findings: %d" % len(r["findings"]))
    for f in r["findings"]:
        out.append("  %s stage %s.%s: %s" % (f["code"], f["stage_id"], f["attempt_id"],
                                             ", ".join("%s=%s" % kv for kv in f["evidence"].items())))
    out.append("Warnings: %d" % len(warnings))
    for w in warnings:
        loc = "" if w["line"] is None else " (first at line %d)" % w["line"]
        out.append("  %s%s x%d%s" % ("" if w["side"] == "input" else w["side"] + " ", w["code"], w["count"], loc))
    return "\n".join(out)


def text_diff(status, res, warnings):
    out = ["Diff: %s; comparability %s; reasons %s"
           % (status, res["comparability"], ", ".join(res["reasons"]))]
    out.append("Deltas (candidate minus baseline):")
    for k, d in res["deltas"].items():
        fmt = (lambda v: ms(v)) if k.endswith("_ms") else (lambda v: iec(v))
        if d["absolute"] is None:
            change = "n/a"
        else:
            a = int(d["absolute"])
            change = ("+" if a > 0 else "") + d["absolute"] + (" ms" if k.endswith("_ms") else " B")
            if d["percent"] is not None:
                p = d["percent"]
                change += " (%s%s%%)" % ("+" if not p.startswith("-") and Decimal(p) != 0 else "", p)
        reason = "" if d["reason"] is None else " [%s]" % d["reason"]
        out.append("  %-30s %s -> %s: %s%s" % (k, fmt(d["before"]), fmt(d["after"]), change, reason))
    out.append("Stage IDs are local to each run; rankings are shown side by side, not matched.")
    for label in ("baseline", "candidate"):
        out.append("")
        out.append(text_analyse(res[label + "_status"], res[label], [], label.capitalize()))
    out.append("")
    out.append("Warnings: %d" % len(warnings))
    for w in warnings:
        loc = "" if w["line"] is None else " (first at line %d)" % w["line"]
        out.append("  %s %s x%d%s" % (w["side"], w["code"], w["count"], loc))
    return "\n".join(out)


def text_compact(obj):
    """Compact text for --summary: one line per top-level key."""
    return "\n".join("%s: %s" % (k, dumps(v)) for k, v in obj.items())


# ---------------------------------------------------------------- help

ROOT_HELP = """usage:
  bloodpipe_proto.py analyse PATH [--json] [--top N] [--summary] [--fields F[,F]]
  bloodpipe_proto.py diff BASELINE CANDIDATE [--json] [--summary] [--fields F[,F]]
  bloodpipe_proto.py analyse --help | diff --help   (lists every JSON field and its unit)
"""

ENVELOPE_HELP = """Envelope (every --json output): schema_version, tool_version, command,
status (complete | partial | inconclusive | error), result (object or null),
warnings (list of {code, side, segment, line, count}), warnings_omitted (count),
error (null or {code, message}). Exit codes: 0 complete, 2 bad usage,
3 unsupported or unusable input, 4 partial analysis or inconclusive diff,
6 resource limit. Byte and millisecond values are exact base-10 strings;
counts are JSON integers; ratios and percentages are 2-decimal strings;
null means missing or undefined, "0" means measured zero.
"""

ANALYSE_HELP = """usage: bloodpipe_proto.py analyse PATH [--json] [--top N] [--summary] [--fields F[,F]]

Reads one plain (uncompressed) single-file Spark event log. Decompress first if needed.
  --json        print one JSON object (the envelope below) instead of text
  --top N       stage rows returned, 1 to 100 (default 5); never changes totals
  --summary     compact report of about 1 KB (fields below); combine with --json
  --fields F,G  emit only these top-level result fields, in the normal envelope

""" + ENVELOPE_HELP + """
result fields (analyse --json):
  source.family                  string, spark
  source.spark_version           string or null
  source.segments                count of files read
  source.compacted               boolean
  coverage.records               count of non-blank records, including invalid ones
  coverage.ignored               count of recognised but unused events
  coverage.invalid               count of malformed or rejected records
  coverage.unknown               count of unrecognised event types
  runtime_ms                     ms, application end minus start (wall time, includes idle time)
  jobs.succeeded|failed|unresolved            counts of jobs
  tasks.success|failed|killed|other           counts of terminal task attempts by outcome
  tasks.speculative                           count of terminal attempts flagged speculative
  tasks.unmeasured                            count of terminal attempts with no Task Metrics
  metrics.executor_run_ms        ms, sum of Executor Run Time over measured attempts
  metrics.jvm_gc_ms              ms, sum of JVM GC Time
  metrics.input_bytes            bytes, sum of Input Metrics.Bytes Read
  metrics.shuffle_read_bytes     bytes, sum of local plus remote shuffle bytes read
  metrics.shuffle_write_bytes    bytes, sum of Shuffle Bytes Written
  metrics.disk_spill_bytes       bytes, sum of Disk Bytes Spilled
  metrics.memory_spill_bytes     bytes, sum of Memory Bytes Spilled
  metrics.max_task_peak_execution_bytes  bytes, maximum Peak Execution Memory of one task
  samples.<metric>               count of measured attempts that reported the metric
                                 (a metric total is null when any measured attempt lacks it)
  settings.<key>                 string or null; allowlisted Spark properties only:
                                 spark.memory.fraction, spark.memory.storageFraction,
                                 spark.sql.shuffle.partitions, spark.default.parallelism,
                                 spark.executor.memory, spark.executor.cores,
                                 spark.executor.instances, spark.driver.memory,
                                 spark.speculation, spark.sql.adaptive.enabled,
                                 spark.dynamicAllocation.enabled
                                 (null when unset or not a plain number, size or boolean)
  stage_count                    count of stage attempts
  stages_omitted                 count of stage attempts beyond --top
  stages[]                       stage attempts, longest first:
    stage_id, attempt_id         strings
    outcome                      succeeded | failed | unresolved
    duration_ms                  ms, stage completion minus submission, or null
    tasks.*                      as tasks above, for this stage attempt
    metrics.*, samples.*         as above, for this stage attempt
    duration_samples             count of successful timed tasks (one per task index)
    median_ms, max_ms            ms over those samples (median may end in .5)
    slowest_tasks[]              up to 5: task_id (string), index, attempt (integers),
                                 duration_ms (ms), speculative (boolean or null)
  findings_omitted               count
  findings[]                     code, stage_id, attempt_id, evidence:
    LONG_TASK_TAIL   duration_samples, median_ms, max_ms, ratio (max/median), slowest_task_id
    DISK_SPILL       disk_spill_bytes, measured_attempts
    FAILED_ATTEMPTS  failed_count, total_attempts
  warning codes include LEGACY_ATTEMPT_ID (no record carried Stage Attempt ID, so attempt 0
  was assumed; informational), UNKNOWN_EVENT, DUPLICATE_EVENT (informational),
  MISSING_APPLICATION_END, UNRESOLVED_JOB, UNRESOLVED_STAGE, INVALID_JSON,
  UNKNOWN_TASK_END_REASON, MISSING_TASK_IDENTITY (these make status partial)

--summary result fields (analyse --summary --json):
  spark_version, coverage, runtime_ms (ms), jobs, tasks (non-zero counts only)
  totals                 non-zero metric totals (units as metrics above)
  null_totals            metric names whose total is null; a metric in neither list is "0"
  stage_count            count
  top_stages[]           3 longest stage attempts: stage_id, attempt_id, duration_ms (ms),
                         outcome (only when not succeeded), tasks (count), and only when
                         non-zero: failed,
                         killed, speculative (counts), median_ms, max_ms (ms),
                         input_bytes, shuffle_read_bytes, shuffle_write_bytes,
                         disk_spill_bytes, memory_spill_bytes (bytes)
  findings               [code, stage_id, attempt_id] for up to 8 findings
  findings_omitted       count
  warnings               {code: count}
"""

DIFF_HELP = """usage: bloodpipe_proto.py diff BASELINE CANDIDATE [--json] [--summary] [--fields F[,F]]

Compares two plain single-file Spark event logs. Stage IDs are local to each run and are
never matched between runs. A difference in numbers does not prove the same workload.
  --json        print one JSON object
  --summary     compact comparison of about 1 KB (fields below); combine with --json
  --fields F,G  emit only these top-level result fields, in the normal envelope

""" + ENVELOPE_HELP + """
result fields (diff --json):
  baseline, candidate    full analyse results (see analyse --help) with the 5 longest stages
  comparability          unverified | changed
  reasons                sorted codes: WORKLOAD_UNVERIFIED (always), INPUT_BYTES_CHANGED,
                         VERSION_CHANGED, SOURCE_CHANGED, SETTINGS_CHANGED (any of these
                         four sets comparability to changed), INPUT_UNKNOWN, VERSION_UNKNOWN,
                         PARTIAL_INPUT
  deltas.<key>           for runtime_ms and every metric key (units as in analyse):
    before, after        values (strings or null)
    absolute             candidate minus baseline (string, same unit) or null
    percent              100 x absolute / before, 2-decimal string, or null
    reason               null, ZERO_BASELINE, MISSING_METRIC or PARTIAL_INPUT
  An incomplete input makes the status inconclusive (exit 4) and suppresses all differences.

--summary result fields (diff --summary --json):
  comparability, reasons as above (status is in the envelope)
  runtime_ms             before, after (ms strings), absolute (ms string), percent
  stage_covered_ms       before, after, change (ms integers): time covered by at least one
                         stage attempt (union of stage intervals, overlaps counted once)
  outside_stages_ms      before, after, change (ms integers): runtime minus stage-covered time
  metric_changes         only metrics whose total changed: {metric: [absolute, percent]}
                         (absolute in the metric's unit as a string; percent 2-decimal string;
                         before and after values are in the full diff)
  unavailable_metrics    metric keys whose delta is missing
  settings_changes       {setting: [before, after]} for allowlisted settings that differ
  baseline, candidate    status, runtime_ms, top_stages [[stage_id, attempt_id, duration_ms]]
                         (3 longest), findings [[code, stage_id, attempt_id]]
"""


# ---------------------------------------------------------------- cli

def parse(argv):
    if not argv or argv[0] in ("-h", "--help"):
        raise Usage("help")
    cmd = argv[0]
    if cmd not in ("analyse", "diff"):
        raise Usage("unknown command")
    if "--help" in argv[1:] or "-h" in argv[1:]:
        raise Usage("help:" + cmd)
    pos, as_json, top, summary, fields, end_opts = [], False, 5, False, None, False
    i = 1
    while i < len(argv):
        a = argv[i]
        if end_opts or not a.startswith("-"):
            pos.append(a)
        elif a == "--":
            end_opts = True
        elif a == "--json":
            as_json = True
        elif a == "--summary":
            summary = True
        elif a == "--fields" or a.startswith("--fields="):
            if a == "--fields":
                i += 1
                if i >= len(argv):
                    raise Usage("--fields needs a comma-separated list")
                val = argv[i]
            else:
                val = a.split("=", 1)[1]
            fields = [f.strip() for f in val.split(",") if f.strip()]
            if not fields:
                raise Usage("--fields needs a comma-separated list")
        elif a == "--top" and cmd == "analyse":
            i += 1
            if i >= len(argv) or not argv[i].isdigit() or not 1 <= int(argv[i]) <= 100:
                raise Usage("--top needs an integer from 1 to 100")
            top = int(argv[i])
        else:
            raise Usage("unknown flag %s" % a)
        i += 1
    if len(pos) != (1 if cmd == "analyse" else 2):
        raise Usage("wrong number of paths")
    return cmd, pos, as_json, top, summary, fields


def select(result, fields):
    if fields is None:
        return result
    unknown = [f for f in fields if f not in result]
    if unknown:
        raise Usage("unknown field %s; valid: %s" % (",".join(unknown), ",".join(result)))
    return {k: result[k] for k in fields}


def main(argv):
    if argv and argv[0] in ("api", "serve"):
        # U3: the History Server REST API answered from the log (docs/shs-compatibility.md).
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import shs_api
        return shs_api.main_api(argv[1:]) if argv[0] == "api" else shs_api.main_serve(argv[1:])
    as_json = "--json" in argv
    command = argv[0] if argv and argv[0] in ("analyse", "diff") else "unknown"
    try:
        cmd, paths, as_json, top, summary, fields = parse(argv)
    except Usage as u:
        msg = str(u)
        if msg.startswith("help"):
            sys.stdout.write({"help:analyse": ANALYSE_HELP, "help:diff": DIFF_HELP}.get(msg, ROOT_HELP))
            return 0
        if as_json:
            print(dumps(envelope(command, "error", None, [], 0, {"code": "INVALID_USAGE", "message": msg})))
        else:
            sys.stderr.write("error INVALID_USAGE: %s\n%s" % (msg, ROOT_HELP))
        return 2
    try:
        if cmd == "analyse":
            status, result, warnings, omitted, extra = analyse_path(paths[0], "input", top)
            code = 0 if status == "complete" else 4
            if summary:
                result = summary_result(status, result, warnings, extra["all_stages"])
                warnings, omitted = [], 0
            result = select(result, fields)
            if as_json:
                print(dumps(envelope("analyse", status, result, warnings, omitted, None)))
            elif summary or fields is not None:
                print(text_compact(result))
            else:
                print(text_analyse(status, result, warnings))
            return code
        bs, br, bw, _, bx = analyse_path(paths[0], "baseline", 5)
        cs, cr, cw, _, cx = analyse_path(paths[1], "candidate", 5)
        partial = bs != "complete" or cs != "complete"
        comp, reasons = compute_comparability(br, cr)
        if partial:
            reasons = sorted(set(reasons) | {"PARTIAL_INPUT"})
        dl = deltas(br, cr, partial)
        status = "inconclusive" if partial else "complete"
        warnings = (bw + cw)[:50]
        omitted = max(0, len(bw) + len(cw) - 50)
        if summary:
            res = diff_summary(status, bs, br, bx, cs, cr, cx, comp, reasons, dl, partial)
            res["warnings"] = {"%s:%s" % (w["side"], w["code"]): w["count"] for w in bw + cw}
            warnings, omitted = [], 0
        else:
            res = {"baseline": br, "candidate": cr, "comparability": comp, "reasons": reasons, "deltas": dl}
        res = select(res, fields)
        if as_json:
            print(dumps(envelope("diff", status, res, warnings, omitted, None)))
        elif summary or fields is not None:
            print(text_compact(res))
        else:
            res["baseline_status"], res["candidate_status"] = bs, cs
            print(text_diff(status, res, warnings))
        return 4 if partial else 0
    except Usage as u:
        if as_json:
            print(dumps(envelope(cmd, "error", None, [], 0, {"code": "INVALID_USAGE", "message": str(u)})))
        else:
            sys.stderr.write("error INVALID_USAGE: %s\n" % u)
        return 2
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
