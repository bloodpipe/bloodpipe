#!/usr/bin/env python3
"""V09 reconciliation (tasks T037 and T051; slice 002 spec SO-11; research R18).

For every FX1 capture with a committed History Server golden, compares
`analyse --json --top 100`'s comparable fields with the golden's `/jobs` and
`/stages` bodies (the pinned History Server 4.1.4's own answers):

* job outcomes (`SUCCEEDED`, `FAILED`, other);
* stage attempts the log has events for, with their outcomes (`COMPLETE`
  succeeded, `FAILED` failed, `ACTIVE` unresolved);
* task counts per stage attempt (complete, failed, killed);
* per-stage-attempt totals: executor run time, JVM GC time, input bytes,
  shuffle read (local plus remote), shuffle write, disk and memory spill.

Every difference must be listed, with its semantic reason, in
eval/results/002-v09.md's table of accepted differences (keyed by capture,
field and reason). The table is written by reading the differences this test
prints, never by editing a golden or the expectation.

With `--goldens DIR` (repeatable; slice 004 T023, contracts/v09-reconciliation.md),
every input with a golden in DIR is reconciled against the History Server of
DIR's version, and only when that is the log's own Spark version: FX1
captures, the local captures, the REF-01 recaptures (`rx-*`) and the eval
cases, each found through its golden manifest's staged source. Accepted
differences are then read from eval/results/004-v09.md (or `--results`), and
`--summary FILE` writes every input's outcome as JSON.
"""

import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

import harness  # noqa: E402

GOLDENS = os.path.join(harness.ROOT, "goldens", "shs-4.1.4")
RESULTS = os.path.join(harness.ROOT, "eval", "results", "002-v09.md")
sys.path.insert(0, os.path.join(harness.ROOT, "goldens"))

METRICS = [("executor_run_ms", ["executorRunTime"]), ("jvm_gc_ms", ["jvmGcTime"]),
           ("input_bytes", ["inputBytes"]), ("shuffle_read_bytes", ["shuffleLocalBytesRead", "shuffleRemoteBytesRead"]),
           ("shuffle_write_bytes", ["shuffleWriteBytes"]), ("disk_spill_bytes", ["diskBytesSpilled"]),
           ("memory_spill_bytes", ["memoryBytesSpilled"])]
OUTCOME = {"COMPLETE": "succeeded", "FAILED": "failed", "ACTIVE": "unresolved"}


def golden_bodies(case, goldens=None):
    import check as gcheck
    d = os.path.join(goldens or GOLDENS, case)
    _, resp, blob = gcheck.load_golden(d)
    out = {}
    for ent in resp:
        path = ent["path"]
        if ent["status"] == 200 and re.fullmatch(r"/applications/[^/]+(/\d+)?/(jobs|stages)", path):
            out[path.rsplit("/", 1)[1]] = json.loads(gcheck.read_body(blob, ent, None))
    return out


def accepted(results=None):
    """(case, field) pairs the results file lists with a reason."""
    RESULTS_ = results or RESULTS
    if not os.path.exists(RESULTS_):
        return set()
    pairs = set()
    for line in open(RESULTS_, encoding="utf-8"):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 3 and re.match(r"`(fx1|rx|eval)-", cells[0]) and cells[2]:
            pairs.add((cells[0].strip("`"), cells[1].strip("`")))
    return pairs


def compare(case, path, goldens=None):
    """Every difference as (field, detail)."""
    run = harness.run(["analyse", "--json", "--top", "100", "--", path])
    doc = json.loads(run.out)
    if doc["status"] == "error":
        return [("status", "analyse refused it with %s" % doc["error"]["code"])]
    g = golden_bodies(case, goldens)
    diffs = []
    jobs = [j["status"] for j in g["jobs"]]
    shs_jobs = {"succeeded": jobs.count("SUCCEEDED"), "failed": jobs.count("FAILED"),
                "unresolved": len(jobs) - jobs.count("SUCCEEDED") - jobs.count("FAILED")}
    if shs_jobs != doc["result"]["jobs"]:
        diffs.append(("jobs", "History Server %s, analyse %s" % (shs_jobs, doc["result"]["jobs"])))
    ours = {(s["stage_id"], s["attempt_id"]): s for s in doc["result"]["stages"]}
    theirs = {(str(s["stageId"]), str(s["attemptId"])): s for s in g["stages"] if s["status"] in OUTCOME}
    # analyse returns at most 100 stage attempts (--top's ceiling); the count
    # covers all of them, and the omitted ones are compared by count only.
    if doc["result"]["stage_count"] != len(theirs):
        diffs.append(("stage attempts", "History Server %d, analyse %d" % (len(theirs), doc["result"]["stage_count"])))
    omitted = doc["result"]["stages_omitted"] > 0
    for key in sorted(set(ours) | set(theirs)):
        a, b = ours.get(key), theirs.get(key)
        label = "stage %s.%s" % key
        if a is None and omitted:
            continue
        if a is None or b is None:
            diffs.append(("stage attempts", "%s only in %s" % (label, "History Server" if a is None else "analyse")))
            continue
        if OUTCOME[b["status"]] != a["outcome"]:
            diffs.append(("stage outcome", "%s: %s vs %s" % (label, b["status"], a["outcome"])))
        for ours_key, shs_key in (("success", "numCompleteTasks"), ("failed", "numFailedTasks"), ("killed", "numKilledTasks")):
            if a["tasks"][ours_key] != b[shs_key]:
                diffs.append(("tasks." + ours_key, "%s: History Server %d, analyse %d" % (label, b[shs_key], a["tasks"][ours_key])))
        for ours_key, shs_keys in METRICS:
            value = a["metrics"][ours_key]
            want = sum(b[k] for k in shs_keys)
            if value is None or int(value) != want:
                diffs.append((ours_key, "%s: History Server %d, analyse %s" % (label, want, value)))
    return diffs


def log_version(ref):
    m = re.match(r"(?:fx1|rx|case):(\d+\.\d+\.\d+)/", ref)
    return m.group(1) if m else None


def main_goldens(dirs, results, summary_path):
    """Reconcile every input with a golden in each DIR against that History Server's version."""
    suite = harness.Suite("test_v09")
    ok = accepted(results)
    summary, compared = [], 0
    for gdir in dirs:
        gdir = os.path.abspath(gdir)
        for case in sorted(os.listdir(gdir)):
            mf = os.path.join(gdir, case, "manifest.json")
            if not os.path.exists(mf):
                continue
            man = json.load(open(mf, encoding="utf-8"))
            shs_version = man["server"]["spark_version"]
            versions = {log_version(r) for r in man["refs"]} - {None}
            rec = {"input": case, "history_server": shs_version, "refs": man["refs"],
                   "golden_dir": os.path.relpath(gdir, harness.ROOT)}
            if not versions:
                rec["outcome"] = "out of scope: not a Spark capture of a known version (synthetic, set or derived)"
                summary.append(rec)
                continue
            if versions != {shs_version}:
                rec["outcome"] = "not on matching version"
                summary.append(rec)
                continue
            if not man["load"]["listed"]:
                rec["outcome"] = "not listed by the History Server"
                summary.append(rec)
                continue
            entries = man["staged_log_directory"]
            if len(entries) != 1:
                rec["outcome"] = "several logs; not a single-log reconciliation"
                summary.append(rec)
                continue
            path = os.path.join(harness.ROOT, entries[0]["source"])
            if not os.path.exists(path):
                rec["outcome"] = "input missing here: %s" % entries[0]["source"]
                summary.append(rec)
                suite.check("%s input present" % case, False, rec["outcome"])
                continue
            compared += 1
            diffs = compare(case, path, gdir)
            rec["outcome"] = "equal" if not diffs else "differs"
            rec["differences"] = [{"field": f, "detail": d, "accepted": (case, f) in ok} for f, d in diffs]
            summary.append(rec)
            for field, detail in diffs:
                listed = (case, field) in ok
                if not listed or "-v" in sys.argv:
                    print("%s %s %s: %s" % ("accepted" if listed else "DIFFERENCE", case, field, detail))
                suite.check("%s %s difference has a written reason" % (case, field), listed, detail)
    if summary_path:
        with open(summary_path, "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=1)
            f.write("\n")
    print("test_v09: %d inputs compared on matching versions" % compared)
    suite.check("inputs compared", compared > 0, compared)
    return suite.finish()


def main():
    dirs, results, summary_path = [], None, None
    argv = sys.argv[1:]
    i = 0
    while i < len(argv):
        if argv[i] in ("--goldens", "--results", "--summary") and i + 1 < len(argv):
            if argv[i] == "--goldens":
                dirs.append(argv[i + 1])
            elif argv[i] == "--results":
                results = argv[i + 1]
            else:
                summary_path = argv[i + 1]
            i += 2
        else:
            i += 1
    if not dirs and os.environ.get("BLOODPIPE_LOCAL_SUITES") == "1":
        # tests/run.py --local: every golden set here, committed and local, on matching versions.
        dirs = [d for d in (os.path.join(harness.ROOT, "goldens", x) for x in
                            ("shs-4.1.4", "shs-3.5.10", ".local/shs-4.1.4", ".local/shs-3.5.10")) if os.path.isdir(d)]
    if dirs:
        return main_goldens(dirs, results or os.path.join(harness.ROOT, "eval", "results", "004-v09.md"), summary_path)
    suite = harness.Suite("test_v09")
    ok = accepted()
    compared = 0
    for case in sorted(os.listdir(GOLDENS)):
        if not case.startswith("fx1-") or not os.path.isdir(os.path.join(GOLDENS, case)):
            continue
        _, version, name = case.split("-", 2)
        events = os.path.join(harness.ROOT, "fixtures", "spark", version, name, "events")
        if not os.path.isdir(events):
            continue
        path = os.path.join(events, sorted(os.listdir(events))[0])
        compared += 1
        for field, detail in compare(case, path):
            listed = (case, field) in ok
            if not listed or "-v" in sys.argv:
                print("%s %s %s: %s" % ("accepted" if listed else "DIFFERENCE", case, field, detail))
            suite.check("%s %s difference has a written reason" % (case, field), listed, detail)
    suite.check("captures compared", compared >= 18, compared)
    print("test_v09: %d captures compared" % compared)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
