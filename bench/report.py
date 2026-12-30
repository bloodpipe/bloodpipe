#!/usr/bin/env python3
"""Summarise benchmark runs as Markdown tables, and copy their raw results.

Usage:
    report.py RESULTS.json [RESULTS.json...] [--raw DIR]

Prints one table of cold-start and memory figures and one of warm retrieval
per History Server run, from the run's own results.json. With --raw, copies
each results.json to DIR under a stable name, so the published tables can be
recomputed from the published data.
"""

import argparse
import json
import os
import shutil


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("results", nargs="+")
    ap.add_argument("--raw")
    a = ap.parse_args()
    runs = [json.load(open(p)) for p in a.results]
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
    if a.raw:
        os.makedirs(a.raw, exist_ok=True)
        for p, r in zip(a.results, runs):
            name = "%s-%s-%s-%s.json" % (r["arm"], r["log"]["case"], r["log"]["variant"],
                                         os.path.basename(os.path.dirname(p)).split("-")[0])
            shutil.copyfile(p, os.path.join(a.raw, name))


if __name__ == "__main__":
    main()
