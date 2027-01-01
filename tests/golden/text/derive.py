#!/usr/bin/env python3
"""Derives an `analyse` text golden from an oracle expectation (tasks.md T027).

An independent rendering of specs/001-analyse-plain-log/contracts/text-output.md,
specs/003-findings-and-diff/contracts/text-output.md ("analyse additions")
and specs/011-efficiency/contracts/text-output.md (the `analyse` block)
from the hand-written JSON expectation in oracle/vectors/<name>/expected.json.
It shares no code with Bloodpipe and never reads its output. It is checked
against the hand-written goldens of 001a, updated by hand for slice 003,
before it writes a new one.

Usage:
    python3 -I tests/golden/text/derive.py --check
    python3 -I tests/golden/text/derive.py NAME > tests/golden/text/NAME.txt
"""

import os
import sys
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(ROOT, "oracle"))
sys.path.insert(0, os.path.join(ROOT, "oracle", "vectors"))

import check  # noqa: E402

UNITS = ["KiB", "MiB", "GiB", "TiB", "PiB", "EiB", "ZiB", "YiB"]
METRICS = [("executor_run_ms", "executor run time", "ms"), ("jvm_gc_ms", "JVM GC time", "ms"),
           ("input_bytes", "input", "b"), ("shuffle_read_bytes", "shuffle read", "b"),
           ("shuffle_write_bytes", "shuffle write", "b"), ("disk_spill_bytes", "disk spill", "b"),
           ("memory_spill_bytes", "memory spill", "b"),
           ("max_task_peak_execution_bytes", "max task peak execution memory", "b")]


EFFICIENCY = [("wall_ms_per_input_gb", "wall time", "ms per input GB"),
              ("executor_run_ms_per_input_gb", "executor run time", "ms per input GB"),
              ("executor_cpu_ms_per_input_gb", "executor CPU time", "ms per input GB"),
              ("shuffle_read_bytes_per_input_byte", "shuffle read", "bytes per input byte"),
              ("shuffle_write_bytes_per_input_byte", "shuffle write", "bytes per input byte"),
              ("disk_spill_bytes_per_input_byte", "disk spill", "bytes per input byte")]


def num(text):
    return Fraction(text) if text is not None else None


def hundredths(x):
    """x rounded half away from zero to two places (x >= 0)."""
    h = x * 100
    whole = int(h)
    if h - whole >= Fraction(1, 2):
        whole += 1
    return "%d.%02d" % (whole // 100, whole % 100)


def plain(x):
    return str(int(x)) if x.denominator == 1 else "%d.5" % int(x)


def dur(text):
    if text is None:
        return "n/a"
    x = num(text)
    return plain(x) + " ms" if x < 1000 else hundredths(x / 1000) + " s"


def size(text):
    if text is None:
        return "n/a"
    x = num(text)
    if x < 1024:
        return plain(x) + " B"
    unit, k = 1024, 0
    while k < 7 and x >= unit * 1024:
        unit, k = unit * 1024, k + 1
    return hundredths(x / unit) + " " + UNITS[k]


def plural(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def na(v):
    return "n/a" if v is None else v


def task_time(t):
    return "GC %s, fetch wait %s, shuffle write %s, CPU %s; scheduler delay %s" % (
        na(t["gc_ratio"]), na(t["fetch_wait_ratio"]), na(t["shuffle_write_ratio"]),
        na(t["cpu_ratio"]), dur(t["scheduler_delay_ms"]))


def tasks_line(t, unmeasured):
    return "%d success, %d failed, %d killed, %d other; %d speculative; %d without metrics" % (
        t["success"], t["failed"], t["killed"], t["other"], t["speculative"], unmeasured)


def sentence(f):
    e = f["evidence"]
    if f["code"] == "DISK_SPILL":
        return ("disk spill %s (%s B) across %d measured attempts; largest per attempt %s, median %s; "
                "memory spill %s, largest %s, median %s") % (
            size(e["disk_spill_bytes"]), e["disk_spill_bytes"], e["measured_attempts"],
            size(e["max_task_disk_spill_bytes"]), size(e["median_task_disk_spill_bytes"]),
            size(e["memory_spill_bytes"]), size(e["max_task_memory_spill_bytes"]),
            size(e["median_task_memory_spill_bytes"]))
    if f["code"] == "FAILED_ATTEMPTS":
        return "%d failed of %d task attempts, taking %s (executor run time %s); %d killed, taking %s (executor run time %s)" % (
            e["failed_count"], e["total_attempts"], dur(e["failed_duration_ms"]), dur(e["failed_executor_run_ms"]),
            e["killed_count"], dur(e["killed_duration_ms"]), dur(e["killed_executor_run_ms"]))
    if f["code"] == "LONG_TASK_TAIL":
        return ("slowest task %s took %s, %s times the median %s, across %s; %s above the median, p95 %s; "
                "it read %s against a median of %s (ratio %s)") % (
            e["slowest_task_id"], dur(e["max_ms"]), e["ratio"], dur(e["median_ms"]),
            plural(e["duration_samples"], "sample"), dur(e["drag_ms"]), dur(e["p95_ms"]),
            size(e["slowest_read_bytes"]), size(e["median_read_bytes"]), na(e["read_ratio"]))
    return ("task %s read %s of shuffle data, %s times the median %s, across %d winners; "
            "Spark's skew thresholds are 5 times the median and 256.00 MiB") % (
        e["largest_task_id"], size(e["max_shuffle_read_bytes"]), na(e["ratio"]),
        size(e["median_shuffle_read_bytes"]), e["readers"])


def split_line(r):
    w = r["wall_time"]
    if r["runtime_ms"] is None:
        return "Wall time split: n/a"
    s = "Wall time split: stages %s, outside stages %s; tasks running %s, no task running %s (in a job %s, no job %s)" % (
        dur(w["stage_covered_ms"]), dur(w["outside_stages_ms"]), dur(w["busy_ms"]), dur(w["idle_ms"]),
        dur(w["job_without_task_ms"]), dur(w["no_job_ms"]))
    parts = []
    for key, word in (("untimed_stage_attempts", "untimed stage attempt"),
                      ("untimed_task_attempts", "untimed task attempt"), ("untimed_jobs", "untimed job")):
        if w[key]:
            parts.append(plural(w[key], word))
    if parts:
        s += "; inexact, left out: " + ", ".join(parts)
    return s


def render(doc):
    r = doc["result"]
    c = r["coverage"]
    out = ["Coverage: %s, %d records, %d ignored, %d invalid, %d unknown" % (
        doc["status"], c["records"], c["ignored"], c["invalid"], c["unknown"])]
    out.append("Source: spark, Spark version %s, 1 segment" % na(r["source"]["spark_version"]))
    out.append("Wall time: %s" % dur(r["runtime_ms"]))
    out.append(split_line(r))
    j = r["jobs"]
    out.append("Jobs: %d succeeded, %d failed, %d unresolved" % (j["succeeded"], j["failed"], j["unresolved"]))
    out.append("Tasks: " + tasks_line(r["tasks"], r["unmeasured_attempts"]))
    out += ["", "Resource metrics:"]
    for key, label, kind in METRICS:
        v = r["metrics"][key]
        out.append("  %s: %s (%s)" % (label, dur(v) if kind == "ms" else size(v), plural(r["samples"][key], "sample")))
    out += ["", "Task time (each over executor run time, overlapping): " + task_time(r["task_time"])]
    # Slice 011 contracts/text-output.md: the efficiency block before Settings.
    out += ["", "Work per unit of input (input is bytes read, retries included, not dataset size; GB is 10^9 bytes):"]
    for key, label, unit in EFFICIENCY:
        e = r["efficiency"][key]
        out.append("  %s: %s" % (label, "n/a (%s)" % e["reason"] if e["value"] is None else "%s %s" % (e["value"], unit)))
    out += ["", "Settings:"]
    for key, value in r["settings"].items():
        out.append("  %s: %s" % (key, na(value)))
    out.append("")
    if not r["stages"]:
        out.append("Stage attempts: none")
    else:
        out.append("Stage attempts: %d shown of %d, longest first" % (len(r["stages"]), r["stage_count"]))
        for s in r["stages"]:
            outcome = {"succeeded": "succeeded", "failed": "FAILED", "unresolved": "unresolved"}[s["outcome"]]
            out.append("  stage %s attempt %s: %s, %s" % (s["stage_id"], s["attempt_id"], outcome, dur(s["duration_ms"])))
            out.append("    tasks: " + tasks_line(s["tasks"], s["unmeasured_attempts"]))
            out.append("    durations: median %s, max %s (%s)" % (dur(s["median_ms"]), dur(s["max_ms"]),
                                                                    plural(s["duration_samples"], "sample")))
            m = s["metrics"]
            out.append("    executor run time %s, shuffle read %s, shuffle write %s, disk spill %s, memory spill %s" % (
                dur(m["executor_run_ms"]), size(m["shuffle_read_bytes"]), size(m["shuffle_write_bytes"]),
                size(m["disk_spill_bytes"]), size(m["memory_spill_bytes"])))
            out.append("    task time: " + task_time(s["task_time"]))
            if s["slowest_tasks"]:
                out.append("    slowest: " + ", ".join(
                    "task %s %s%s" % (t["task_id"], dur(t["duration_ms"]), " (speculative)" if t["speculative"] else "")
                    for t in s["slowest_tasks"]))
        if r["stages_omitted"]:
            out.append("  and %d more stage attempts" % r["stages_omitted"])
    out.append("")
    if not r["findings"]:
        out.append("Findings: none")
    else:
        out.append("Findings: %d" % (len(r["findings"]) + r["findings_omitted"]))
        for f in r["findings"]:
            out.append("  stage %s attempt %s, %s: %s" % (f["stage_id"], f["attempt_id"], f["code"], sentence(f)))
        if r["findings_omitted"]:
            out.append("  and %d more findings" % r["findings_omitted"])
    out.append("")
    ws = doc["warnings"]
    if not ws:
        out.append("Warnings: none")
    else:
        out.append("Warnings: %d" % (len(ws) + doc["warnings_omitted"]))
        for w in ws:
            where = " (first at line %d)" % w["line"] if w["line"] is not None else ""
            out.append("  %s: %s%s" % (w["code"], plural(w["count"], "occurrence"), where))
        if doc["warnings_omitted"]:
            out.append("  and %d more warning groups" % doc["warnings_omitted"])
    return "\n".join(out) + "\n"


CHECKED = ["idle", "baseline-b", "variant-r", "variant-m", "stage-retry"]


def main(argv):
    if argv == ["--check"]:
        bad = 0
        for name in CHECKED:
            with open(os.path.join(HERE, name + ".txt"), encoding="utf-8") as f:
                want = f.read()
            got = render(check.resolve(name))
            print("%s %s" % ("ok  " if got == want else "FAIL", name))
            bad += got != want
        return 1 if bad else 0
    if len(argv) == 1:
        sys.stdout.write(render(check.resolve(argv[0])))
        return 0
    print(__doc__.strip(), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
