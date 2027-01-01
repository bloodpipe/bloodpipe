#!/usr/bin/env python3
"""Summarise benchmark runs as Markdown tables, and copy their raw results.

Usage:
    report.py RESULTS.json [RESULTS.json...] [--raw DIR]
    report.py --final [RAW.json...] [--readme README.md] [--check]
    report.py --linux RAW.json... [--check]
    report.py --scripted [RAW.json...] [--check]

Without a mode, prints one table of cold-start and memory figures and one of
warm retrieval per superseded container run (format 1), from the run's own
results.json. With --raw, copies each results.json to DIR under a stable name.

--final reads format-2 runs (by default every format-2 file directly under
bench/results/raw/), copies any input not yet there into bench/results/raw/
under its format-2 name, and writes bench/results/native.md and, with
--readme, the README's block between `<!-- performance:begin -->` and
`<!-- performance:end -->`. --linux writes bench/results/linux.md from the
Linux runners' raw files. --scripted writes eval/results/004-scripted.md from
the `eval-scripted` raw files (by default eval/results/raw/scripted-*.json).
--check writes nothing and exits 1 when any output differs from what it
would write. --root (default: the repository) moves every default path, and
--out, --raw-dir, --hosts-dir, --linux-md and --linux-raw override single
paths, so tests never write into the repository.

The contracts are specs/004-captures-scale-evaluation/contracts/
bench-results.md and readme-performance.md.

Format-2 fields this script reads (anything else is ignored):

    every file   format (2), arm, case, variant, session ("rehearsal" or the
                 final session's ID, a string or an object with "id"),
                 host_record, host_match, host (pinned fields; Linux: chip as
                 the CPU model), log.decoded_bytes, repetitions[]
    every rep    rep, kind ("first" or "warm"), state, reason, exit,
                 scratch_left_bytes, idle.accepted, idle.session,
                 idle.rejections, idle.at_utc
    shs-native   configuration ("memory" or "disk"); per rep listed_s,
                 first_answer_s, all_answers_s (seconds),
                 memory.jvm_peak_rss_bytes, memory.tree_peak_rss_bytes
    bloodpipe-api      per rep wall_ms (Q04's process), all_queries_wall_ms,
                 peak_rss_bytes (the largest of its ten processes),
                 scratch_peak_bytes
    bloodpipe-analyse  per rep wall_ms, peak_rss_bytes, scratch_peak_bytes
    bloodpipe-diff     candidate.case; per rep peak_rss_bytes, wall_ms,
                 sides.baseline.peak_rss_bytes, sides.candidate.peak_rss_bytes
    ref-parser   validated_on (the totals it is validated on); optionally
                 probe.matching and probe.reason; per rep wall_ms,
                 peak_rss_bytes. Never a verdict.
    eval-scripted      runs[] (or repetitions[]): task, instance, tool,
                 correct, steps, wall_ms, output_bytes, idle, optional state

A repetition is summarised only when its state is `validated`, its file has
`host_match` true (not required for Linux runners, which have no pinned
record), its idle record is accepted, and neither the file nor the idle
record is a rehearsal.
"""

import argparse
import glob
import json
import os
import re
import shutil
import statistics
import sys
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
MIB = 2**20
BEGIN, END = "<!-- performance:begin -->", "<!-- performance:end -->"
FULL_WARM = 10     # the most warm repetitions (research R53)
MIN_WARM = 5       # the fewest; between them, the stopping rule decides (bench/stopping.py)
# Brief, accepted changes of 31 December 2026 on the scope of the published comparison: these cases are
# tested for their ceilings but never timed or published, for either tool.
UNTIMED = ("n5m", "n10m", "hot10m", "hot10m-over")
ZSTD_ALLOWANCE_SENTENCE = ("A log whose Zstandard frames declare a window above 8 MiB (Spark's levels 20 and 21) has "
                           "its memory budget raised by the decoder's bound for that window, 2 x window + 128 KiB "
                           "(at most 128.1 MiB at the 64 MiB ceiling), read from the frame headers; such logs are read, "
                           "not refused.")
CEILINGS_SENTENCE = ("The 10-million-task ceiling and the 4 GiB scratch limit are tested, not timed: `hot10m-over` "
                     "must end with `RESOURCE_LIMIT`, and no figure from the 5M or 10M logs is a performance figure; "
                     "see %s.")

# Phrases the generated text may never contain (readme-performance.md "What it may not say").
FORBIDDEN = ("faster than", "slower than", "speed-up", "speedup", "speed up", "times faster", "x faster",
             "shs-baseline", "baseline")


# ------------------------------------------------------------------ format 1: the superseded container baseline

def ms(x):
    return "%.0f" % x if x is not None else "n/a"


def s(x):
    return "%.2f" % (x / 1000) if x is not None else "n/a"


def mib(x):
    return "%.0f" % (x / 2**20) if x else "n/a"


def cell(summary, fmt):
    if not summary:
        return "n/a"
    if summary["n"] == 1:
        return fmt(summary["median"])
    return "%s (%s to %s)" % (fmt(summary["median"]), fmt(summary["min"]), fmt(summary["max"]))


def first_cell(summary, fmt):
    return fmt(summary["median"]) if summary else "n/a"


def label_of(r):
    store = r.get("config", {}).get("store")
    return "%s, %s%s" % (r["log"]["case"], r["log"]["variant"], ", disk store" if store == "disk" else "")


def shs_rows(r):
    sm = r["summary"]
    label = label_of(r)
    rows = []
    for kind in ("first", "warm"):
        k = sm.get(kind) or {}
        if not k.get("cold_first_answer_ms"):
            continue
        f = first_cell if kind == "first" else cell
        rows.append("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
            label, "first run" if kind == "first" else "%d warm runs" % k["cold_first_answer_ms"]["n"],
            f(k["listed_ms"], s), f(k["cold_first_answer_ms"], s), f(k["cold_all_answers_ms"], s),
            f(k["jvm_peak_rss_bytes"], mib), f(k["cgroup_peak_bytes"], mib), f(k["docker_stats_peak_bytes"], mib)))
    return rows


def failed_rows(r):
    out = []
    for run in r["runs"]:
        if not run.get("validated"):
            out.append("| %s | run %d | %s |" % (label_of(r), run["rep"],
                                                     (run.get("error") or "; ".join(run.get("validation_errors") or []))[:300]
                                                     .replace("|", "/").replace("\n", " ")))
    return out


def warm_rows(r, names):
    w = r["summary"].get("warm_retrieval_ms") or {}
    fp = r["summary"].get("first_pass_ms") or {}
    label = label_of(r)
    return ["| %s | %s %s | %s | %s |" % (label, q, names.get(q, ""), cell(fp.get(q), ms), cell(w.get(q), ms))
            for q in sorted(w)]


def legacy_main(paths, raw):
    runs = [json.load(open(p)) for p in paths]
    print("| Log | Runs | Listed (s) | First answer (s) | All ten answers (s) | JVM peak RSS (MiB) | Container peak (MiB) | docker stats peak (MiB) |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for r in runs:
        if r["arm"] == "shs":
            for row in shs_rows(r):
                print(row)
    bad = [row for r in runs if r["arm"] == "shs" for row in failed_rows(r)]
    if bad:
        print("\n| Log | Run | Failure |\n| --- | --- | --- |")
        for row in bad:
            print(row)
    print("\n| Log | Query | First pass (ms) | Warm retrieval (ms) |\n| --- | --- | --- | --- |")
    for r in runs:
        if r["arm"] == "shs":
            names = {q[0]: "(%s)" % q[1] for q in r["queries"]}
            for row in warm_rows(r, names):
                print(row)
    if raw:
        os.makedirs(raw, exist_ok=True)
        for p, r in zip(paths, runs):
            name = "%s-%s-%s-%s.json" % (r["arm"], r["log"]["case"], r["log"]["variant"],
                                         os.path.basename(os.path.dirname(p)).split("-")[0])
            shutil.copyfile(p, os.path.join(raw, name))


# ------------------------------------------------------------------ format 2: cell summaries and verdicts

class Refused(Exception):
    pass


def num(x):
    """An exact value from a JSON number, so boundary comparisons are exact (a tenth is a tenth)."""
    if x is None or isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    return Fraction(str(x))


def session_id(r):
    v = r.get("session")
    return v.get("id") if isinstance(v, dict) else v


def is_rehearsal(r):
    return session_id(r) == "rehearsal"


def _ms_from_s(key):
    return lambda rep: None if num(rep.get(key)) is None else num(rep.get(key)) * 1000


def _get(key):
    return lambda rep: num(rep.get(key))


def _mem(key):
    return lambda rep: num((rep.get("memory") or {}).get(key))


# Per arm: (metric name, getter, unit, label). The first time and first memory metric are the cell's primary ones.
METRICS = {
    "shs-native": [("listed_ms", _ms_from_s("listed_s"), "ms", "Listed"),
                   ("first_answer_ms", _ms_from_s("first_answer_s"), "ms", "First answer (Q04)"),
                   ("all_answers_ms", _ms_from_s("all_answers_s"), "ms", "All ten answers"),
                   ("jvm_peak_rss_bytes", _mem("jvm_peak_rss_bytes"), "bytes", "JVM peak RSS"),
                   ("tree_peak_rss_bytes", _mem("tree_peak_rss_bytes"), "bytes", "Process-tree peak RSS")],
    "bloodpipe-api": [("wall_ms", _get("wall_ms"), "ms", "Q04, first answer"),
                      ("all_queries_wall_ms", _get("all_queries_wall_ms"), "ms", "All ten queries"),
                      ("peak_rss_bytes", _get("peak_rss_bytes"), "bytes", "Peak RSS, largest of ten processes"),
                      ("scratch_peak_bytes", _get("scratch_peak_bytes"), "bytes", "Scratch high-water mark")],
    "bloodpipe-analyse": [("wall_ms", _get("wall_ms"), "ms", "Time"),
                          ("peak_rss_bytes", _get("peak_rss_bytes"), "bytes", "Peak RSS"),
                          ("scratch_peak_bytes", _get("scratch_peak_bytes"), "bytes", "Scratch high-water mark")],
    "bloodpipe-diff": [("wall_ms", _get("wall_ms"), "ms", "Time"),
                       ("peak_rss_bytes", _get("peak_rss_bytes"), "bytes", "Peak RSS")],
    "ref-parser": [("wall_ms", _get("wall_ms"), "ms", "Time"),
                   ("peak_rss_bytes", _get("peak_rss_bytes"), "bytes", "Peak RSS")],
}
PRIMARY = {"shs-native": ("first_answer_ms", "jvm_peak_rss_bytes"), "bloodpipe-api": ("wall_ms", "peak_rss_bytes"),
           "bloodpipe-analyse": ("wall_ms", "peak_rss_bytes"), "bloodpipe-diff": ("wall_ms", "peak_rss_bytes"),
           "ref-parser": ("wall_ms", "peak_rss_bytes")}

GENERATED = ("smoke", "n100k", "n1m", "hot1m", "n5m", "n10m", "hot10m", "hot10m-over")
LARGE = ("n5m", "n10m", "hot10m")
CASE_WORDS = {"smoke": "2,000-task", "n100k": "100,000-task", "n1m": "1-million-task",
              "hot1m": "1-million-task single-stage", "n5m": "5-million-task", "n10m": "10-million-task",
              "hot10m": "10-million-task single-stage", "hot10m-over": "10,000,001-task single-stage"}
VARIANT_WORDS = {"plain": "plain", "zstd": "Zstandard", "rolling": "rolling", "zstd21": "level-21 Zstandard"}
VARIANT_ORDER = ("plain", "zstd", "rolling", "zstd21")
ARM_ORDER = ("shs-native", "bloodpipe-api", "bloodpipe-analyse", "bloodpipe-diff", "ref-parser")
ARM_WORDS = {"shs-native": "History Server", "bloodpipe-api": "Bloodpipe `api`",
             "bloodpipe-analyse": "Bloodpipe `analyse`", "bloodpipe-diff": "Bloodpipe `diff`",
             "ref-parser": "Lightweight parser (non-claim reference)"}


def zstd_allowance(window):
    """The brief's high-window Zstandard allowance (accepted changes of 1 January 2027, owner decisions on
    memory): 2 x window + 128 KiB for a log whose frames declare a window above 8 MiB, read from the frame
    headers when the run was recorded (log.zstd_max_window_bytes), never inferred from the case name."""
    if not window or window <= 8 * MIB:
        return 0
    return 2 * window + 128 * 1024


def budget_rule(arm, case, decoded, window=None):
    """Section 14's row for this cell (contracts/bench-results.md), or None; a peak budget carries the
    high-window Zstandard allowance of the log's declared window."""
    rule = _budget_rule(arm, case, decoded)
    extra = zstd_allowance(window)
    if rule and rule.get("peak_bytes") is not None and extra:
        rule = dict(rule, peak_bytes=rule["peak_bytes"] + extra, allowance_bytes=extra,
                    text=rule["text"] + " + %s allowance for a %s Zstandard window" % (
                        fmib(extra), fmib(window)))
    return rule


def _budget_rule(arm, case, decoded):
    if case == "hot10m-over":
        return {"kind": "over", "text": "Exit 6, `RESOURCE_LIMIT`, no scratch left"} if arm == "bloodpipe-analyse" else None
    if case in LARGE:
        if arm in ("bloodpipe-analyse", "bloodpipe-api"):
            return {"kind": "complete_or_limit", "text": "Complete or documented resource limit"}
        return None
    if arm != "bloodpipe-analyse":
        return None
    if case == "n100k":
        return {"kind": "limits", "time_ms": 5000, "peak_bytes": 192 * MIB, "text": "≤ 5 s, ≤ 192 MiB"}
    if case in ("n1m", "hot1m"):
        return {"kind": "limits", "time_ms": 60000, "peak_bytes": 256 * MIB, "text": "≤ 60 s, ≤ 256 MiB"}
    if case not in GENERATED and decoded is not None and decoded < 5 * MIB:
        return {"kind": "limits", "time_ms": 500, "peak_bytes": None, "text": "≤ 500 ms"}
    return None


def eligible(r, rep, linux=False):
    """Whether a repetition may enter a summary, and if not, why."""
    if is_rehearsal(r):
        return False, "rehearsal"
    if not linux and r.get("host_match") is not True:
        return False, "host_mismatch"
    if rep.get("state") != "validated":
        return False, rep.get("state") or "no_state"
    i = rep.get("idle")
    if not isinstance(i, dict) or i.get("accepted") is not True:
        return False, "no_accepted_idle_record"
    if i.get("session") == "rehearsal":
        return False, "rehearsal"
    if i.get("test_override"):
        return False, "idle_test_override"
    return True, None


def stats(vals):
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    return {"n": len(vals), "median": statistics.median(vals), "min": min(vals), "max": max(vals)}


def full_protocol(r, reps, okreps, first, warm):
    """One validated first run, then 5 to 10 contiguous validated warm repetitions whose count the stopping
    rule recorded: fewer than 10 only when it decided every verdict (contracts/stopping-rule.md); a cell with no
    verdict always runs 10."""
    if first is None:
        return False
    k = len([x for x in reps if x.get("kind") == "warm"])
    if not (MIN_WARM <= k <= FULL_WARM) or len(warm) != k or not all(i in okreps for i in range(1 + k)):
        return False
    st = r.get("stopping") or {}
    if not st.get("rule") or st.get("warm_used") != k:
        return False
    reason = st.get("reason") or ""
    if k == FULL_WARM:
        return True
    return reason.startswith("every verdict decided")


def cell_summary(r, linux=False):
    """data-model.md CellSummary for one format-2 run file."""
    arm = r["arm"]
    reps = r.get("repetitions") or []
    ok = [x for x in reps if eligible(r, x, linux)[0]]
    okreps = {x.get("rep") for x in ok}
    counts = {k: sum(1 for x in reps if x.get("state") == k)
              for k in ("validated", "failed_validation", "failed", "incomplete")}
    counts["runs"] = len(reps)
    counts["summarised"] = len(ok)
    counts["rejections"] = sum(len((x.get("idle") or {}).get("rejections") or []) for x in reps)
    metrics = METRICS.get(arm, [])
    first = next((x for x in ok if x.get("kind") == "first"), None)
    warm = [x for x in ok if x.get("kind") == "warm"]
    c = {"arm": arm, "case": r.get("case"), "variant": r.get("variant"), "configuration": r.get("configuration"),
         "candidate": (r.get("candidate") or {}).get("case"), "host_record": r.get("host_record"),
         "session": session_id(r), "counts": counts,
         "first": {m: (g(first) if first else None) for m, g, _, _ in metrics},
         "warm": {m: stats([g(x) for x in warm]) for m, g, _, _ in metrics},
         "largest": {m: stats([g(x) for x in ok]) for m, g, _, _ in metrics}}
    c["stopping"] = r.get("stopping") or {}
    c["full_protocol"] = full_protocol(r, reps, okreps, first, warm)
    rule = budget_rule(arm, r.get("case"), (r.get("log") or {}).get("decoded_bytes"),
                       (r.get("log") or {}).get("zstd_max_window_bytes"))
    c["budget_rule"] = rule
    c["budget"], c["outcome"] = None, None
    if rule is None:
        pass
    elif rule["kind"] == "complete_or_limit":
        c["budget"] = "complete_or_limit"
        c["outcome"] = capability(r, reps, c, linux)
    elif not c["full_protocol"]:
        c["budget"] = "not_full_protocol"
    elif rule["kind"] == "over":
        c["budget"] = "pass" if all(x.get("exit") == 6 and not x.get("scratch_left_bytes") for x in ok) else "miss"
    else:
        t, p = PRIMARY[arm]
        med = c["warm"][t]["median"] if c["warm"][t] else None
        peak = c["largest"][p]["max"] if c["largest"][p] else None
        good = med is not None and med <= rule["time_ms"]
        if rule["peak_bytes"] is not None:
            good = good and peak is not None and peak <= rule["peak_bytes"]
        c["budget"] = "pass" if good else "miss"
    if arm == "bloodpipe-diff":
        c["so23"] = so23(ok)
    return c


def capability(r, reps, c, linux):
    """The 5M and 10M outcome: completed, limit (exit 6, no scratch left), miss, or not_full_protocol."""
    ran = [x for x in reps if x.get("state") != "incomplete" and x.get("reason") != "host_mismatch"
           and (x.get("idle") or {}).get("accepted") is True and not is_rehearsal(r)
           and (linux or r.get("host_match") is True)]
    if not ran:
        return "not_full_protocol"
    if any(x.get("state") == "failed" for x in ran):
        return "miss"
    if all(x.get("exit") == 6 for x in ran):
        return "limit" if all(not x.get("scratch_left_bytes") for x in ran) else "miss"
    if any(x.get("exit") not in (0, None) for x in ran) or any(x.get("state") == "failed_validation" for x in ran):
        return "miss"
    return "completed" if c["full_protocol"] else "not_full_protocol"


def so23(ok):
    """Slice 003's SO-23: diff's peak at most the larger analyse peak plus 8 MiB, on every validated run."""
    if not ok:
        return None
    for x in ok:
        sides = x.get("sides") or {}
        side = [num((sides.get(k) or {}).get("peak_rss_bytes")) for k in ("baseline", "candidate")]
        peak = num(x.get("peak_rss_bytes"))
        if peak is None or None in side or peak > max(side) + 8 * MIB:
            return "miss"
    return "pass"


def criteria(api_c, shs_c):
    """Gate 2's criteria 6 and 7 for one case and variant (SHC-07); None on a disk-store History Server cell."""
    out = {"criterion_6": None, "criterion_7": None, "ratio_6": None, "ratio_7": None}
    if shs_c is None or api_c is None or shs_c.get("configuration") != "memory":
        return out
    if not (api_c["full_protocol"] and shs_c["full_protocol"]):
        out["criterion_6"] = out["criterion_7"] = "not_full_protocol"
        return out
    q04, first = api_c["warm"]["wall_ms"], shs_c["warm"]["first_answer_ms"]
    peak, jvm = api_c["warm"]["peak_rss_bytes"], shs_c["warm"]["jvm_peak_rss_bytes"]
    if q04 and first:
        out["criterion_6"] = "pass" if q04["median"] * 10 <= first["median"] else "miss"
        out["ratio_6"] = q04["median"] / first["median"] if first["median"] else None
    if peak and jvm:
        out["criterion_7"] = "pass" if peak["median"] * 4 <= jvm["median"] else "miss"
        out["ratio_7"] = peak["median"] / jvm["median"] if jvm["median"] else None
    return out


# ------------------------------------------------------------------ formatting

def fsecs(ms_):
    if ms_ is None:
        return "n/a"
    v = float(ms_) / 1000
    return ("%.1f s" if v >= 10 else "%.2f s" if v >= 1 else "%.3f s") % v


def fms(ms_):
    if ms_ is None:
        return "n/a"
    return "%.0f ms" % float(ms_) if float(ms_) < 10000 else fsecs(ms_)


def fmib(b):
    if b is None:
        return "n/a"
    v = float(b) / MIB
    if v < 1:
        return "%.0f KiB" % (float(b) / 1024)
    return ("%.0f MiB" if v >= 100 else "%.1f MiB") % v


def fval(v, unit):
    return fsecs(v) if unit == "ms" else fmib(v)


def link(text, target):
    return "[%s](%s)" % (text, target) if target else text


def rel(target, out_path):
    return os.path.relpath(target, os.path.dirname(os.path.abspath(out_path))).replace(os.sep, "/")


def label(case, variant):
    if case in CASE_WORDS:
        return "%s %s log" % (CASE_WORDS[case], VARIANT_WORDS.get(variant, variant))
    return "`%s` capture, %s" % (case, VARIANT_WORDS.get(variant, variant))


def cell_order(c):
    case = c["case"]
    ci = GENERATED.index(case) if case in GENERATED else -1
    vi = VARIANT_ORDER.index(c["variant"]) if c["variant"] in VARIANT_ORDER else len(VARIANT_ORDER)
    ai = ARM_ORDER.index(c["arm"]) if c["arm"] in ARM_ORDER else len(ARM_ORDER)
    return (ci, case or "", vi, c["variant"] or "", ai, c.get("configuration") or "", c.get("candidate") or "")


def counts_text(c):
    k = c["counts"]
    parts = ["%d of %d runs summarised" % (k["summarised"], k["runs"])]
    for state, word in (("failed_validation", "failed validation"), ("failed", "failed"), ("incomplete", "incomplete")):
        if k[state]:
            parts.append("%d %s" % (k[state], word))
    parts.append("%d load rejection%s" % (k["rejections"], "" if k["rejections"] == 1 else "s"))
    return ", ".join(parts)


def host_text(pin):
    mem = pin.get("memory_bytes")
    store = []
    if pin.get("storage_internal"):
        store.append("internal")
    store.append({"ssd": "SSD", "rotational": "rotational disk"}.get(pin.get("storage_medium"), pin.get("storage_medium") or "storage"))
    detail = ", ".join(x for x in (pin.get("storage_protocol"), pin.get("file_system")) if x)
    return "%s (`%s`), %s performance and %s efficiency cores, %s GiB memory, %s %s (build %s), %s%s" % (
        pin.get("chip"), pin.get("model"), pin.get("performance_cores"), pin.get("efficiency_cores"),
        "%g" % (mem / 2**30) if mem else "unknown", pin.get("os_name"), pin.get("os_version"), pin.get("os_build"),
        " ".join(store), " (%s)" % detail if detail else "")


def session_dates(runs, linux=False):
    days = set()
    for r in runs:
        for x in r.get("repetitions") or r.get("runs") or []:
            if (eligible(r, x, linux)[0] if "repetitions" in r else True) and (x.get("idle") or {}).get("at_utc"):
                days.add(x["idle"]["at_utc"][:10])
    days = sorted(days)
    if not days:
        return "an unrecorded date"
    return days[0] if len(days) == 1 else "%s to %s" % (days[0], days[-1])


def table(header, rows):
    out = ["| " + " | ".join(header) + " |", "| " + " | ".join(["---"] * len(header)) + " |"]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return out


def guard(text, what):
    low = text.lower()
    bad = [p for p in FORBIDDEN if p in low]
    if bad or "\u2014" in text:
        raise Refused("%s would contain a forbidden phrase: %s" % (what, ", ".join(bad) or "an em dash"))
    return text


# ------------------------------------------------------------------ loading

def load_runs(paths, skip_arms=("eval-scripted",)):
    runs = []
    for p in paths:
        with open(p) as f:
            r = json.load(f)
        if r.get("format") != 2 or r.get("arm") in skip_arms:
            continue
        r["_path"] = os.path.abspath(p)
        runs.append(r)
    return runs


def raw_name(path):
    parent = os.path.basename(os.path.dirname(os.path.abspath(path)))
    m = re.match(r"^(\d{8}T\d{6}Z)-(.+)$", parent)
    if m and os.path.basename(path) == "results.json":
        return "%s-%s.json" % (m.group(2), m.group(1))
    if os.path.basename(path) == "results.json":
        raise Refused("cannot name the raw copy of %s: its directory has no run stamp" % path)
    return os.path.basename(path)


def cell_key(c):
    return (c["arm"], c["case"], c["variant"], c.get("configuration"), c.get("candidate"))


def summarise_all(runs, linux=False):
    cells, seen = [], {}
    for r in runs:
        if r.get("case") in UNTIMED:
            raise Refused("%s is not published: the 5M and 10M logs are tested for their ceilings, never timed "
                          "(brief, accepted changes of 31 December 2026): %s" % (r.get("case"), r.get("_path")))
        c = cell_summary(r, linux)
        c["_run"] = r
        k = cell_key(c) + ((session_id(r),) if linux else ())
        if k in seen:
            raise Refused("two raw files for one cell (%s): %s and %s" % (
                "/".join(str(x) for x in k if x), seen[k], r["_path"]))
        seen[k] = r["_path"]
        cells.append(c)
    return sorted(cells, key=cell_order)


# ------------------------------------------------------------------ --final

class Ctx:
    def __init__(self, out, raw_of):
        self.out = out
        self.raw_of = raw_of

    def raw(self, c):
        return rel(self.raw_of(c["_run"]), self.out)


def find(cells, arm, case, variant, configuration=None):
    for c in cells:
        if c["arm"] == arm and c["case"] == case and c["variant"] == variant and \
                (configuration is None or c.get("configuration") == configuration):
            return c
    return None


def pairs(cells):
    """(api cell, memory History Server cell, verdicts) for every case and variant with both full protocol."""
    out = []
    for a in cells:
        if a["arm"] != "bloodpipe-api":
            continue
        s_ = find(cells, "shs-native", a["case"], a["variant"], "memory")
        v = criteria(a, s_)
        out.append((a, s_, v))
    return out


def comparison(cells, ctx):
    full = [(a, s_, v) for a, s_, v in pairs(cells) if a["full_protocol"] and s_ and s_["full_protocol"]]
    if not full:
        return ["No log has a full-protocol cell on both the History Server, with the in-memory store, and "
                "Bloodpipe `api`, so no criterion 6 or 7 verdict is published."]
    lines = []
    for a, s_, v in full:
        lines.append("On this machine, for the %s, the History Server took %s to its first answer and Bloodpipe "
                     "took %s." % (label(a["case"], a["variant"]),
                                   link(fsecs(s_["warm"]["first_answer_ms"]["median"]), ctx.raw(s_)),
                                   link(fsecs(a["warm"]["wall_ms"]["median"]), ctx.raw(a))))
    lines += ["", "The table below gives each log's medians over its cells' warm repetitions (5 to 10 each, under the stopping rule), the ratios (Bloodpipe "
              "divided by the History Server) and gate 2's verdicts: criterion 6 needs a Q04 ratio of at most 0.100, "
              "criterion 7 a peak ratio of at most 0.250:", ""]
    rows = []
    for a, s_, v in full:
        rows.append([label(a["case"], a["variant"]),
                     link(fsecs(s_["warm"]["first_answer_ms"]["median"]), ctx.raw(s_)),
                     link(fmib(s_["warm"]["jvm_peak_rss_bytes"]["median"]), ctx.raw(s_)),
                     link(fsecs(a["warm"]["wall_ms"]["median"]), ctx.raw(a)),
                     link(fmib(a["warm"]["peak_rss_bytes"]["median"]), ctx.raw(a)),
                     "%.3f" % float(v["ratio_6"]) if v["ratio_6"] is not None else "n/a",
                     "%.3f" % float(v["ratio_7"]) if v["ratio_7"] is not None else "n/a",
                     v["criterion_6"] or "n/a", v["criterion_7"] or "n/a"])
    return lines + table(["Log", "History Server first answer", "History Server JVM peak", "Bloodpipe `api` Q04",
                          "Bloodpipe `api` peak RSS", "Q04 ratio", "Peak ratio", "Criterion 6", "Criterion 7"], rows)


def verdict_text(c):
    if c["budget"] == "complete_or_limit":
        return c["outcome"]
    return c["budget"] or "no budget"


def budgets(cells, ctx):
    an = [c for c in cells if c["arm"] == "bloodpipe-analyse"]
    if not an:
        return ["No `analyse` cell was measured."]
    rows = []
    for c in an:
        rule = c["budget_rule"]
        med = c["warm"]["wall_ms"]["median"] if c["warm"]["wall_ms"] else None
        peak = c["largest"]["peak_rss_bytes"]["max"] if c["largest"]["peak_rss_bytes"] else None
        rows.append([label(c["case"], c["variant"]), rule["text"] if rule else "No budget",
                     link(fsecs(med), ctx.raw(c)) if med is not None else "n/a",
                     link(fmib(peak), ctx.raw(c)) if peak is not None else "n/a",
                     link(counts_text(c), ctx.raw(c)), verdict_text(c)])
    return ["The table below judges every `analyse` cell against brief section 14's budgets, from the median of its 5 to "
            "10 warm repetitions and the largest peak RSS of all its summarised runs:", ""] + table(
        ["Log", "Budget", "Median time", "Largest peak RSS", "Runs", "Verdict"], rows) + ["", ZSTD_ALLOWANCE_SENTENCE]


OUTCOME_WORDS = {"completed": "Completed", "limit": "Ended with `RESOURCE_LIMIT` (exit 6), a documented limit",
                 "miss": "Miss: neither completed nor ended with a documented limit",
                 "not_full_protocol": "Not full protocol"}


def shs_outcome(c, ctx):
    if c is None:
        return "Not run"
    if c["full_protocol"]:
        return "Completed; first answer median %s, JVM peak median %s" % (
            link(fsecs(c["warm"]["first_answer_ms"]["median"]), ctx.raw(c)),
            link(fmib(c["warm"]["jvm_peak_rss_bytes"]["median"]), ctx.raw(c)))
    first = next((x for x in c["_run"].get("repetitions") or [] if x.get("rep") == 0), {})
    if first.get("state") in ("failed", "failed_validation"):
        return link("The first run failed%s" % (" (%s)" % first["reason"] if first.get("reason") else ""), ctx.raw(c))
    return link("Not full protocol (%s)" % counts_text(c), ctx.raw(c))


def large(cells, ctx):
    keys = []
    for c in cells:
        if c["case"] in LARGE and (c["case"], c["variant"]) not in keys:
            keys.append((c["case"], c["variant"]))
    if not keys:
        return ["No 5M or 10M log was measured."]
    rows = []
    for case, variant in keys:
        an, ap = find(cells, "bloodpipe-analyse", case, variant), find(cells, "bloodpipe-api", case, variant)
        peak = scratch = None
        src = an or ap
        for c in (an, ap):
            if c:
                for x in c["_run"].get("repetitions") or []:
                    if (x.get("idle") or {}).get("accepted") and x.get("state") != "incomplete":
                        p_, s_ = num(x.get("peak_rss_bytes")), num(x.get("scratch_peak_bytes"))
                        peak = p_ if p_ is not None and (peak is None or p_ > peak) else peak
                        scratch = s_ if s_ is not None and (scratch is None or s_ > scratch) else scratch
        rows.append([label(case, variant),
                     link(OUTCOME_WORDS[an["outcome"]], ctx.raw(an)) if an else "Not run",
                     link(OUTCOME_WORDS[ap["outcome"]], ctx.raw(ap)) if ap else "Not run",
                     link(fmib(peak), ctx.raw(src)) if peak is not None else "n/a",
                     link(fmib(scratch), ctx.raw(src)) if scratch is not None else "n/a",
                     shs_outcome(find(cells, "shs-native", case, variant, "memory"), ctx),
                     shs_outcome(find(cells, "shs-native", case, variant, "disk"), ctx)])
    return ["The table below states what happened on the 5M and 10M logs, as capability: Bloodpipe completed or "
            "reached a documented limit, with its peak memory and scratch disclosed, and the History Server's "
            "outcome in each store configuration. No ratio is stated where the History Server failed in memory:",
            ""] + table(["Log", "Bloodpipe `analyse`", "Bloodpipe `api`", "Largest peak RSS", "Scratch high-water mark",
                         "History Server, memory store", "History Server, disk store"], rows)


def misses(cells, ctx, limitations):
    items = []
    for c in cells:
        lab = label(c["case"], c["variant"])
        arm = ARM_WORDS.get(c["arm"], c["arm"])
        cfg = " (%s store)" % c["configuration"] if c.get("configuration") else ""
        if c["budget"] == "miss":
            med = c["warm"]["wall_ms"]["median"] if c["warm"]["wall_ms"] else None
            peak = c["largest"]["peak_rss_bytes"]["max"] if c["largest"]["peak_rss_bytes"] else None
            items.append("%s on the %s missed its budget (%s): median %s, largest peak RSS %s." % (
                arm, lab, c["budget_rule"]["text"], link(fsecs(med), ctx.raw(c)), link(fmib(peak), ctx.raw(c))))
        if c["outcome"] == "limit":
            items.append("%s on the %s ended with `RESOURCE_LIMIT` (exit 6), a documented limit." % (arm, lab))
        if c["outcome"] == "miss":
            items.append("%s on the %s neither completed nor ended with a documented limit (%s)." % (
                arm, lab, link(counts_text(c), ctx.raw(c))))
        if not c["full_protocol"] and c["outcome"] != "limit" and c["arm"] not in ("bloodpipe-diff", "ref-parser"):
            items.append("%s%s is not full protocol on the %s (%s), so it has no verdict." % (
                arm, cfg, lab, link(counts_text(c), ctx.raw(c))))
    for a, s_, v in pairs(cells):
        lab = label(a["case"], a["variant"])
        if v["criterion_6"] == "miss":
            items.append("Criterion 6 missed on the %s: Bloodpipe `api`'s Q04 median was %s and the History Server's "
                         "first-answer median %s; the criterion needs at most a tenth." % (
                             lab, link(fsecs(a["warm"]["wall_ms"]["median"]), ctx.raw(a)),
                             link(fsecs(s_["warm"]["first_answer_ms"]["median"]), ctx.raw(s_))))
        if v["criterion_7"] == "miss":
            items.append("Criterion 7 missed on the %s: Bloodpipe `api`'s peak RSS median was %s and the History "
                         "Server's JVM peak median %s; the criterion needs at most a quarter." % (
                             lab, link(fmib(a["warm"]["peak_rss_bytes"]["median"]), ctx.raw(a)),
                             link(fmib(s_["warm"]["jvm_peak_rss_bytes"]["median"]), ctx.raw(s_))))
        if s_ is None:
            items.append("The History Server has no in-memory cell for the %s, so no criterion 6 or 7 verdict is "
                         "stated for it." % lab)
    lim = link("docs/limitations.md", limitations)
    ceilings = CEILINGS_SENTENCE % lim
    if not items:
        return ["The final session recorded no miss, limit or cell short of the full protocol. %s records "
                "Bloodpipe's other limits." % lim, "", ceilings]
    return ["Every miss, limit and cell short of the full protocol in the final session is listed below; %s records "
            "what each means for users:" % lim, ""] + ["- " + x for x in items] + ["", ceilings]


def every_cell(cells, ctx):
    rows = []
    for c in cells:
        for m, _, unit, name in METRICS.get(c["arm"], []):
            w = c["warm"][m]
            first = c["first"][m]
            if w is None and first is None:
                continue
            rows.append([label(c["case"], c["variant"]) + (" against `%s`" % c["candidate"] if c.get("candidate") else ""),
                         ARM_WORDS.get(c["arm"], c["arm"]), c.get("configuration") or "n/a", name,
                         link(fval(first, unit), ctx.raw(c)) if first is not None else "n/a",
                         link(fval(w["median"], unit), ctx.raw(c)) if w else "n/a",
                         link("%s to %s" % (fval(w["min"], unit), fval(w["max"], unit)), ctx.raw(c)) if w else "n/a",
                         link(counts_text(c), ctx.raw(c)), "yes" if c["full_protocol"] else "no",
                         str(c["stopping"].get("warm_used", "n/a")),
                         (c["stopping"].get("reason") or "not recorded").replace("|", "/")])
    return ["The table below gives, for every cell, the first run and the median and range of the warm repetitions, "
            "from summarised runs only, with how many warm repetitions the stopping rule (research R53) used and "
            "why it stopped:", ""] + table(
        ["Log", "Arm", "Store", "Measure", "First run", "Warm median", "Warm range", "Runs", "Full protocol",
         "Warm repetitions", "Why it stopped"], rows)


def diff_section(cells, ctx):
    ds = [c for c in cells if c["arm"] == "bloodpipe-diff"]
    if not ds:
        return ["No `diff` pair was measured."]
    rows = []
    for c in ds:
        rep = next((x for x in c["_run"].get("repetitions") or [] if eligible(c["_run"], x)[0]), {})
        sides = rep.get("sides") or {}
        rows.append([label(c["case"], c["variant"]) + " against `%s`" % c["candidate"],
                     link(fmib(num(rep.get("peak_rss_bytes"))), ctx.raw(c)) if rep else "n/a",
                     link(fmib(num((sides.get("baseline") or {}).get("peak_rss_bytes"))), ctx.raw(c)) if rep else "n/a",
                     link(fmib(num((sides.get("candidate") or {}).get("peak_rss_bytes"))), ctx.raw(c)) if rep else "n/a",
                     c.get("so23") or "no validated run"])
    return ["The table below gives `diff`'s peak RSS per case pair against slice 003's SO-23 rule (at most the larger "
            "`analyse` peak of the two sides plus 8 MiB, on every validated run); `diff` has no timing verdict:", ""] + \
        table(["Pair", "`diff` peak RSS", "First side's `analyse` peak", "Second side's `analyse` peak", "SO-23"], rows)


def ref_section(cells, ctx):
    rs = [c for c in cells if c["arm"] == "ref-parser"]
    if not rs:
        return ["The lightweight parser has no raw result in this session."]
    rows = []
    for c in rs:
        run = c["_run"]
        probe = run.get("probe") or {}
        on = run.get("validated_on") or probe.get("matching")
        t = c["warm"]["wall_ms"]
        p = c["warm"]["peak_rss_bytes"]
        rows.append([label(c["case"], c["variant"]),
                     link("measured, validated on %s" % ", ".join(on).replace("_", " ") if on else
                          "excluded: %s" % (probe.get("reason") or "no reason recorded"), ctx.raw(c)),
                     link(fsecs(t["median"]), ctx.raw(c)) if t else "n/a",
                     link(fmib(p["median"]), ctx.raw(c)) if p else "n/a"])
    return ["The lightweight parser is a non-claim reference arm: its figures support no claim about Bloodpipe and "
            "get no verdict. The table below gives its probe result and medians:", ""] + table(
        ["Log", "Probe", "Median time", "Median peak RSS"], rows)


def raw_list(runs, ctx):
    names = sorted(rel(ctx.raw_of(r), ctx.out) for r in runs)
    return ["The tables above were produced from these raw files:", ""] + ["- [%s](%s)." % (os.path.basename(n), n)
                                                                         for n in names]


def readme_block(cells, runs, pin, ctx, host_link, limitations, method, linux_lines):
    lines = ["<!-- Generated by `python3 -I bench/report.py --final --readme README.md` from the raw results under "
             "bench/results/raw/; edit the script, not this block. -->", "",
             "The figures below%s come from the final idle-machine session of %s on this machine: %s; see its %s. "
             "Each figure links its raw result, and the method is in %s." % (
                 ", apart from the secondary Linux section," if linux_lines else "", session_dates(runs),
                 host_text(pin), link("host record", host_link), method), "",
             "### History Server and Bloodpipe `api`", ""]
    lines += comparison(cells, ctx)
    lines += ["", "### Section 14 budgets for `analyse`", ""] + budgets(cells, ctx)
    lines += ["", "### Misses and limits", ""] + misses(cells, ctx, limitations)
    if linux_lines:
        lines += ["", "### Secondary figures: Linux x86-64, not pinned hardware", ""] + linux_lines
    return "\n".join(lines) + "\n"


def native_md(cells, runs, pin, ctx, host_link, limitations, method):
    lines = ["# Benchmark results on the macOS reference host", "",
             "<!-- Generated by `python3 -I bench/report.py --final`; edit the script, not this file. -->", "",
             "These tables come from the final idle-machine session of %s on this machine: %s; see its %s. Only validated "
             "repetitions on the pinned host with an accepted idle record are summarised. The method is in %s." % (
                 session_dates(runs), host_text(pin), link("host record", host_link), method), "",
             "## History Server and Bloodpipe `api`", ""]
    lines += comparison(cells, ctx)
    lines += ["", "## Section 14 budgets for `analyse`", ""] + budgets(cells, ctx)
    lines += ["", "## Misses and limits", ""] + misses(cells, ctx, limitations)
    lines += ["", "## Every cell", ""] + every_cell(cells, ctx)
    lines += ["", "## Peak memory of `diff`", ""] + diff_section(cells, ctx)
    lines += ["", "## Lightweight parser", ""] + ref_section(cells, ctx)
    lines += ["", "## Raw files", ""] + raw_list(runs, ctx)
    return "\n".join(lines) + "\n"


def splice(readme_text, blk):
    i, j = readme_text.find(BEGIN), readme_text.find(END)
    if i < 0 or j < i:
        raise Refused("the README has no `%s` ... `%s` markers" % (BEGIN, END))
    return readme_text[:i + len(BEGIN)] + "\n" + blk + readme_text[j:]


def final(a, outputs):
    root = a.root
    raw_dir = a.raw_dir or os.path.join(root, "bench", "results", "raw")
    paths = a.results or sorted(p for p in glob.glob(os.path.join(raw_dir, "*.json")))
    runs = load_runs(paths)
    if not runs:
        raise Refused("no format-2 raw results to publish")
    reh = [r["_path"] for r in runs if is_rehearsal(r)]
    if reh:
        raise Refused("rehearsal results are never published (session: rehearsal): %s" % ", ".join(reh))
    hosts = sorted({str(r.get("host_record")) for r in runs})
    if len(hosts) != 1 or hosts[0] == "None":
        raise Refused("published tables must come from one pinned host record; found: %s" % ", ".join(hosts))
    sessions = sorted({str(session_id(r)) for r in runs})
    if len(sessions) != 1:
        raise Refused("published tables must come from one final session; found: %s" % ", ".join(sessions))
    pin_path = os.path.join(a.hosts_dir or os.path.join(root, "bench", "hosts"), hosts[0])
    if not os.path.exists(pin_path):
        raise Refused("the pinned host record %s does not exist" % pin_path)
    with open(pin_path) as f:
        pin = json.load(f).get("pinned") or {}
    dest = {}
    for r in runs:
        d = os.path.join(raw_dir, raw_name(r["_path"]))
        if os.path.abspath(d) != r["_path"] and os.path.exists(d) and open(d, "rb").read() != open(r["_path"], "rb").read():
            raise Refused("%s already exists with different content" % d)
        dest[id(r)] = os.path.abspath(d)
    cells = summarise_all(runs)
    out = a.out or os.path.join(root, "bench", "results", "native.md")
    ctx = Ctx(out, lambda r: dest[id(r)])
    lim = os.path.join(root, "docs", "limitations.md")
    method = os.path.join(root, "bench", "README.md")
    outputs.append((out, guard(native_md(cells, runs, pin, ctx, rel(pin_path, out), rel(lim, out),
                                         link("bench/README.md", rel(method, out))), "native.md")))
    if a.readme:
        readme = os.path.abspath(a.readme)
        rctx = Ctx(readme, lambda r: dest[id(r)])
        linux_md = a.linux_md or os.path.join(root, "bench", "results", "linux.md")
        linux_lines = None
        if os.path.exists(linux_md):
            lpaths = linux_raw_paths(a, root)
            lruns = load_runs(lpaths)
            linux_lines = linux_body(lruns, readme, link("bench/results/linux.md", rel(linux_md, readme)))
        blk = guard(readme_block(cells, runs, pin, rctx, rel(pin_path, readme), rel(lim, readme),
                                 link("bench/README.md", rel(method, readme)), linux_lines), "the README block")
        with open(readme) as f:
            outputs.append((readme, splice(f.read(), blk)))
    copies = [(r["_path"], dest[id(r)]) for r in runs if dest[id(r)] != r["_path"]]
    return copies


# ------------------------------------------------------------------ --linux

def linux_raw_paths(a, root):
    if a.linux_raw:
        return sorted(glob.glob(a.linux_raw, recursive=True))
    return sorted(glob.glob(os.path.join(root, "bench", "results", "raw", "linux", "**", "*.json"), recursive=True))


def runners(runs):
    by = {}
    for r in runs:
        sid = str(session_id(r))
        day = min((x["idle"]["at_utc"] for x in r.get("repetitions") or [] if (x.get("idle") or {}).get("at_utc")),
                  default="")
        cpu = (r.get("host") or {}).get("cpu_model") or (r.get("host") or {}).get("chip") or "unknown CPU"
        e = by.setdefault(sid, {"session": sid, "first": day, "cpus": set(), "files": []})
        e["first"] = min(e["first"], day) if e["first"] and day else (e["first"] or day)
        e["cpus"].add(cpu)
        e["files"].append(r)
    out = sorted(by.values(), key=lambda e: (e["first"], e["session"]))
    for n, e in enumerate(out):
        e["label"] = "Runner %d" % (n + 1)
    return out


LINUX_METRICS = {"shs-native": [("first_answer_ms", "ms", "First answer (Q04)"), ("jvm_peak_rss_bytes", "bytes", "JVM peak RSS")],
                 "bloodpipe-api": [("wall_ms", "ms", "Q04, first answer"), ("peak_rss_bytes", "bytes", "Peak RSS")],
                 "bloodpipe-analyse": [("wall_ms", "ms", "Time"), ("peak_rss_bytes", "bytes", "Peak RSS")]}


def linux_body(runs, out, full_link):
    """The runner table and the per-runner medians with the between-runner spread."""
    reh = [r["_path"] for r in runs if is_rehearsal(r)]
    if reh:
        raise Refused("rehearsal results are never published (session: rehearsal): %s" % ", ".join(reh))
    if not runs:
        return ["No Linux raw results were found; %s holds the full tables." % full_link]
    rs = runners(runs)
    cells = summarise_all(runs, linux=True)
    for c in cells:
        c["_runner"] = next(e["label"] for e in rs if e["session"] == str(c["session"]))
    lines = ["These figures are secondary. They come from GitHub-hosted `ubuntu-24.04` runners on separate days, "
             "which are not pinned hardware; each figure is quoted with its runner's CPU model and is never compared "
             "with figures from another host. The between-runner spread is the largest runner median minus the "
             "smallest, with its share of the smallest. %s holds the full tables." % full_link, "",
             "The table below lists the runners:", ""]
    rows = []
    for e in rs:
        f0 = rel(e["files"][0]["_path"], out)
        rows.append([e["label"], link(e["first"][:10] or "unrecorded", f0), link("; ".join(sorted(e["cpus"])), f0)])
    lines += table(["Runner", "First run (UTC date)", "CPU model"], rows)
    lines += ["", "The table below gives each runner's median over its warm repetitions (5 to 10 per cell), for full-protocol cells only, "
              "and the between-runner spread:", ""]
    groups = {}
    for c in cells:
        groups.setdefault(cell_key(c), []).append(c)
    rows = []
    for k in sorted(groups, key=lambda k: cell_order(groups[k][0])):
        cs = groups[k]
        c0 = cs[0]
        for m, unit, name in LINUX_METRICS.get(c0["arm"], []):
            meds, cols = [], []
            for e in rs:
                c = next((x for x in cs if x["_runner"] == e["label"]), None)
                if c is None:
                    cols.append("not run")
                elif not c["full_protocol"] or not c["warm"][m]:
                    cols.append(link("not full protocol", rel(c["_run"]["_path"], out)))
                else:
                    v = c["warm"][m]["median"]
                    meds.append(v)
                    cols.append(link(fval(v, unit), rel(c["_run"]["_path"], out)))
            if len(meds) >= 2 and min(meds) > 0:
                spread = "%s (%.1f%%)" % (fval(max(meds) - min(meds), unit), float((max(meds) - min(meds)) / min(meds) * 100))
            else:
                spread = "n/a"
            cfg = " (%s store)" % c0["configuration"] if c0.get("configuration") else ""
            rows.append([label(c0["case"], c0["variant"]), ARM_WORDS.get(c0["arm"], c0["arm"]) + cfg, name] + cols + [spread])
    return lines + table(["Log", "Arm", "Measure"] + [e["label"] for e in rs] + ["Spread"], rows)


def linux(a, outputs):
    root = a.root
    paths = a.results or linux_raw_paths(a, root)
    runs = load_runs(paths)
    if not runs:
        raise Refused("no format-2 Linux raw results")
    out = a.out or os.path.join(root, "bench", "results", "linux.md")
    body = linux_body(runs, out, "This file")
    body[0] = body[0].replace("This file holds the full tables.", "Raw files are listed at the end.")
    lines = ["# Secondary results: Linux x86-64 on GitHub-hosted runners", "",
             "<!-- Generated by `python3 -I bench/report.py --linux`; edit the script, not this file. -->", ""]
    lines += body
    lines += ["", "## Raw files", "", "The tables above were produced from these raw files:", ""]
    lines += ["- [%s](%s)." % (rel(r["_path"], out), rel(r["_path"], out)) for r in sorted(runs, key=lambda r: r["_path"])]
    outputs.append((out, guard("\n".join(lines) + "\n", "linux.md")))
    return []


# ------------------------------------------------------------------ --scripted

def scripted(a, outputs):
    root = a.root
    paths = a.results or sorted(glob.glob(os.path.join(root, "eval", "results", "raw", "scripted-*.json")))
    files, ignored = [], []
    for p in paths:
        with open(p) as f:
            r = json.load(f)
        if r.get("format") != 2 or r.get("arm") != "eval-scripted":
            continue
        if is_rehearsal(r):
            ignored.append(p)
            continue
        r["_path"] = os.path.abspath(p)
        files.append(r)
    for p in ignored:
        print("ignored (rehearsal): %s" % p, file=sys.stderr)
    if not files:
        raise Refused("no final-session eval-scripted raw results")
    hosts = sorted({str(r.get("host_record")) for r in files})
    if len(hosts) != 1 or hosts[0] == "None":
        raise Refused("scripted results must come from one pinned host record; found: %s" % ", ".join(hosts))
    pin_path = os.path.join(a.hosts_dir or os.path.join(root, "bench", "hosts"), hosts[0])
    pin = json.load(open(pin_path)).get("pinned") or {} if os.path.exists(pin_path) else {}
    out = a.out or os.path.join(root, "eval", "results", "004-scripted.md")
    kept, dropped = [], []
    for r in sorted(files, key=lambda r: r["_path"]):
        for x in r.get("runs") or r.get("repetitions") or []:
            i = x.get("idle") or {}
            okay = (r.get("host_match") is True and i.get("accepted") is True and i.get("session") != "rehearsal"
                    and x.get("state") not in ("incomplete", "failed"))
            (kept if okay else dropped).append((r, x))
    groups = {}
    for r, x in kept:
        groups.setdefault((x.get("task"), x.get("tool")), []).append((r, x))
    lines = ["# Scripted recipe runs, slice 004", "",
             "<!-- Generated by `python3 -I bench/report.py --scripted`; edit the script, not this file. -->", "",
             "Each row is one scripted recipe of `eval/run.py`, run during the final idle-machine session of %s on "
             "this machine: %s. Wall time is host time for the recipe's steps on this machine, not an agent session's "
             "time. Only runs with an accepted idle record on the pinned host are counted; rehearsal files are not "
             "read." % (session_dates(files), host_text(pin) if pin else "the host in %s" % hosts[0]), "",
             "## Per task and tool", "",
             "The table below gives, for each task and tool, the correct runs and the medians over its runs:", ""]
    rows = []
    for (task, tool) in sorted(groups, key=lambda k: (str(k[0]), str(k[1]))):
        g = groups[(task, tool)]
        srcs = sorted({rel(r["_path"], out) for r, _ in g})
        st = stats([num(x.get("steps")) for _, x in g])
        wt = stats([num(x.get("wall_ms")) for _, x in g])
        ob = stats([num(x.get("output_bytes")) for _, x in g])
        rows.append([str(task), str(tool), "%d of %d" % (sum(1 for _, x in g if x.get("correct")), len(g)),
                     "%g" % float(st["median"]) if st else "n/a", fms(wt["median"]) if wt else "n/a",
                     "%.0f" % float(ob["median"]) if ob else "n/a",
                     ", ".join(link(os.path.basename(x), x) for x in srcs)])
    lines += table(["Task", "Tool", "Correct", "Median steps", "Median wall time", "Median output bytes", "Raw files"],
                   rows)
    lines += ["", "## Per run", "", "The table below lists every counted run:", ""]
    rows = []
    for r, x in sorted(kept, key=lambda p: (str(p[1].get("task")), str(p[1].get("instance")), str(p[1].get("tool")))):
        src = rel(r["_path"], out)
        rows.append([str(x.get("instance")), str(x.get("task")), str(x.get("tool")),
                     "yes" if x.get("correct") else "no", link(str(x.get("steps")), src),
                     link(fms(num(x.get("wall_ms"))), src), link(str(x.get("output_bytes")), src)])
    lines += table(["Instance", "Task", "Tool", "Correct", "Steps", "Wall time", "Output bytes"], rows)
    if dropped:
        lines += ["", "## Runs not counted", "", "The table below lists runs left out, with the reason:", ""]
        rows = []
        for r, x in dropped:
            i = x.get("idle") or {}
            why = ("host mismatch" if r.get("host_match") is not True else "no accepted idle record"
                   if i.get("accepted") is not True else "rehearsal idle record" if i.get("session") == "rehearsal"
                   else str(x.get("state")))
            rows.append([str(x.get("instance")), str(x.get("tool")), link(why, rel(r["_path"], out)),
                         str(len(i.get("rejections") or []))])
        lines += table(["Instance", "Tool", "Reason", "Load rejections"], rows)
    lines += ["", "## Raw files", "", "The tables above were produced from these raw files:", ""]
    lines += ["- [%s](%s)." % (os.path.basename(r["_path"]), rel(r["_path"], out)) for r in sorted(files, key=lambda r: r["_path"])]
    outputs.append((out, guard("\n".join(lines) + "\n", "004-scripted.md")))
    return []


# ------------------------------------------------------------------ main

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("results", nargs="*")
    ap.add_argument("--raw", help="format 1 only: copy each results.json to DIR")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--final", action="store_true")
    mode.add_argument("--linux", action="store_true")
    mode.add_argument("--scripted", action="store_true")
    ap.add_argument("--readme")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--root", default=REPO)
    ap.add_argument("--out")
    ap.add_argument("--raw-dir")
    ap.add_argument("--hosts-dir")
    ap.add_argument("--linux-md")
    ap.add_argument("--linux-raw")
    a = ap.parse_args(argv)
    if not (a.final or a.linux or a.scripted):
        if not a.results:
            ap.error("give results.json files, or --final, --linux or --scripted")
        legacy_main(a.results, a.raw)
        return 0
    a.root = os.path.abspath(a.root)
    outputs = []
    try:
        copies = (final if a.final else linux if a.linux else scripted)(a, outputs)
    except Refused as e:
        print("refused: %s" % e, file=sys.stderr)
        return 2
    if a.check:
        bad = []
        for path, text in outputs:
            cur = open(path).read() if os.path.exists(path) else None
            if cur != text:
                bad.append(path)
        for p in bad:
            print("differs from the regenerated output: %s" % p, file=sys.stderr)
        return 1 if bad else 0
    for src, dst in copies:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(src, dst)
    for path, text in outputs:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)
        print("wrote %s" % path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
