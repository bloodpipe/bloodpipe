#!/usr/bin/env python3
"""FX1 plain captures (US1 scenarios 11 and 15; SC-02; constitution VIII; FR-01.9, RP-10).

For the Spark 3.5.10 and 4.1.4 `plain` captures, the JSON report must equal
`oracle/reduce.py analyse` on the same file; `spark_version` must equal the
capture's MANIFEST.json runtime version; job outcomes must equal
`expected/job-status.json`; the status must be complete with exit 0; and
`settings` must hold `spark.sql.shuffle.partitions` "16" and
`spark.driver.memory` "1g" (hand-checked against each capture's own
environment update) and null for the rest, with no UNTESTED_VERSION.

Slice 002 (task T034; spec SC-02, ARC-05): every FX1 capture (plain,
rolling, Zstandard, the gated codecs, abrupt) and FX2 once present, and a
History Server-style ZIP of each made by tests/inputs/make_sets.py, must give
the reducer's whole report; a codec whose gate failed is refused with
UNSUPPORTED_CODEC. Spark 4.1.4's zstd-rolling capture has the `source` of
spec story 2 scenario 1.
"""

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

import harness  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(HERE), "inputs"))
import make_sets  # noqa: E402

GATED = {"lz4": "LZ4", "snappy": "Snappy", "lzf": "LZF"}

CAPTURES = ["3.5.10", "4.1.4"]
HAND_CHECKED_SETTINGS = {"spark.sql.shuffle.partitions": "16", "spark.driver.memory": "1g"}


def capture_file(version):
    folder = os.path.join(harness.ROOT, "fixtures", "spark", version, "plain", "events")
    names = sorted(os.listdir(folder))
    if len(names) != 1:
        raise SystemExit("expected one event file in %s" % folder)
    return os.path.join(folder, names[0])


def oracle(path):
    proc = subprocess.run([sys.executable, "-I", os.path.join(harness.ORACLE, "reduce.py"), "analyse", "--", path],
                          stdout=subprocess.PIPE, check=True)
    return harness.compact(json.loads(proc.stdout))


def main():
    suite = harness.Suite("test_captures")
    for version in CAPTURES:
        base = os.path.join(harness.ROOT, "fixtures", "spark", version, "plain")
        path = capture_file(version)
        run = harness.run(["analyse", "--json", path])
        suite.equal("%s report equals the reference reducer" % version, run.out, oracle(path))
        suite.equal("%s exit" % version, run.code, 0)
        suite.equal("%s stderr" % version, run.err, b"")
        try:
            got = json.loads(run.out)
        except ValueError:
            suite.check("%s stdout is JSON" % version, False, run.out[:200])
            continue
        with open(os.path.join(base, "MANIFEST.json"), encoding="utf-8") as f:
            manifest = json.load(f)
        with open(os.path.join(base, "expected", "job-status.json"), encoding="utf-8") as f:
            jobs = json.load(f)
        statuses = [j["status"] for group in jobs["groups"].values() for j in group]
        result = got.get("result") or {}
        suite.equal("%s status" % version, got.get("status"), "complete")
        suite.equal("%s spark_version" % version, result.get("source", {}).get("spark_version"),
                    manifest["runtime"]["spark_version"])
        suite.equal("%s job outcomes" % version, result.get("jobs"),
                    {"succeeded": statuses.count("SUCCEEDED"), "failed": statuses.count("FAILED"), "unresolved": 0})
        for key, value in (result.get("settings") or {}).items():
            suite.equal("%s setting %s" % (version, key), value, HAND_CHECKED_SETTINGS.get(key))
        suite.check("%s no UNTESTED_VERSION" % version,
                    all(w["code"] != "UNTESTED_VERSION" for w in got.get("warnings", [])), got.get("warnings"))
        # Slice 003 (T026; CNT-02, WT-03). Spark 3.5.10 writes neither peak on-heap
        # nor off-heap execution memory: none of the capture's 230 task ends
        # carries either key, checked by hand with grep.
        if version == "3.5.10":
            for key in ("max_task_peak_on_heap_execution_bytes", "max_task_peak_off_heap_execution_bytes"):
                suite.equal("3.5.10 %s null" % key, result.get("counters", {}).get(key), None)
                suite.equal("3.5.10 %s 0 samples" % key, result.get("counter_samples", {}).get(key), 0)
        w = result.get("wall_time") or {}
        if result.get("runtime_ms") is not None:
            total = int(w["busy_ms"]) + int(w["job_without_task_ms"]) + int(w["no_job_ms"])
            suite.equal("%s busy + job without task + no job = runtime" % version, str(total), result["runtime_ms"])
            suite.equal("%s busy + idle = runtime" % version, str(int(w["busy_ms"]) + int(w["idle_ms"])), result["runtime_ms"])
    every_capture(suite)
    return suite.finish()


def enabled_codecs():
    text = harness.run(["analyse", "--help"]).out.decode("utf-8", "replace")
    line = [l for l in text.splitlines() if l.startswith("PATH is one event log")]
    return {c for c, n in GATED.items() if line and n in line[0]}


def every_capture(suite):
    on = enabled_codecs()
    out = os.path.join(harness.OUT, "sets", "captures")
    for case, path, is_dir in make_sets.fx1_sets():
        codec = case.split("-", 1)[1]
        off = codec in GATED and codec not in on
        want = harness.compact(harness.error_envelope("UNSUPPORTED_CODEC")) if off else oracle(path)
        run = harness.run(["analyse", "--json", "--", path])
        suite.equal("fx1 %s equals the reducer" % case, run.out, want)
        if case == "4.1.4-zstd-rolling":
            suite.equal("fx1 %s source (story 2 scenario 1)" % case, json.loads(run.out)["result"]["source"],
                        {"family": "spark", "spark_version": "4.1.4", "segments": 7, "compacted": False})
        for tag, method in (("stored", 0), ("deflate", 8)):
            z = make_sets.zip_of(path, os.path.join(out, "%s-%s.zip" % (case, tag)), method=method)
            zrun = harness.run(["analyse", "--json", "--", z])
            # ARC-05: byte-identical (the member names keep the in-progress marker).
            suite.equal("fx1 %s as a %s ZIP equals the directory's report" % (case, tag), zrun.out, want)


if __name__ == "__main__":
    sys.exit(main())
