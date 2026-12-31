#!/usr/bin/env python3
"""Measure the cost of listing and ordering large inputs (slice 002 task T073).

Usage: python3 -I tests/limits/measure_inventory.py [--out FILE]

Builds two inputs under tests/.out/measure-inventory/ with the generator of
tests/limits/test_inventory_limits.py and times `bloodpipe analyse --json` on
each, under brief section 14's rules: one first run and ten warm
repetitions, the output validated before any timing is kept, the child's own
peak resident memory taken from wait4 and normalised to bytes, and the host
recorded (CPU, memory, OS, compiler, build, storage path, load before and
after). The operating system's file cache is not dropped (that needs root),
so the first run is "first after writing the input", which the record says.

- `segments-10000`: 10,000 one-line event files (the segment ceiling, brief
  section 13) and 10,000 hidden sidecars, as Spark's local file system
  writes a `.crc` file beside each, so 20,001 entries are listed.
- `entries-32768`: 2 event files, the status file and 32,765 hidden entries:
  32,768 entries, the provisional directory-entry ceiling.

Each segment holds one record, so the time is the layer's listing, ordering,
opening and per-segment work, not replay. Writes the figures as JSON (stdout,
or --out).
"""

import datetime
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
sys.path.insert(0, HERE)

import harness  # noqa: E402
import test_inventory_limits as T  # noqa: E402

WARM = 10


def make_sidecars(d, segments):
    for k in range(1, segments + 1):
        open(os.path.join(d, ".events_%d_app-limits.crc" % k), "wb").close()


def rss_bytes(ru_maxrss):
    # macOS reports bytes, Linux kibibytes.
    return ru_maxrss if sys.platform == "darwin" else ru_maxrss * 1024


def measure(path, env, check):
    runs = []
    for k in range(1 + WARM):
        t = time.perf_counter()
        p = subprocess.Popen([harness.binary(), "analyse", "--json", "--", path], stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, env=env)
        # wait4 on the child itself, so the rusage is this run's alone.
        out = p.stdout.read()
        err = p.stderr.read()
        _, status, usage = os.wait4(p.pid, 0)
        elapsed = time.perf_counter() - t
        code = os.waitstatus_to_exitcode(status)
        problem = check(out, code)
        if problem:
            raise SystemExit("%s run %d: %s" % (os.path.basename(path), k, problem))
        runs.append({"wall_s": round(elapsed, 4), "peak_rss_bytes": rss_bytes(usage.ru_maxrss), "exit": code,
                     "first": k == 0})
    warm = runs[1:]
    walls = [r["wall_s"] for r in warm]
    rss = [r["peak_rss_bytes"] for r in warm]
    return {"first": runs[0], "warm_runs": len(warm),
            "warm_wall_s": {"median": round(statistics.median(walls), 4), "min": min(walls), "max": max(walls)},
            "warm_peak_rss_bytes": {"median": int(statistics.median(rss)), "min": min(rss), "max": max(rss)},
            "runs": runs}


def sysctl(name):
    try:
        return subprocess.run(["sysctl", "-n", name], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def host():
    blood = subprocess.run([os.path.join(os.path.expanduser("~"), ".blood", "bin", "blood"), "-V"],
                           capture_output=True, text=True).stdout.strip() or None
    with open(os.path.join(harness.ROOT, "BLOOD_VERSION"), encoding="utf-8") as f:
        pinned = f.read().strip()
    return {"os": platform.platform(), "machine": platform.machine(),
            "cpu": sysctl("machdep.cpu.brand_string") or platform.processor(),
            "cpus": os.cpu_count(), "memory_bytes": int(sysctl("hw.memsize") or 0) or None,
            "blood": blood, "blood_pinned": pinned, "build": "blood build (default options)",
            "storage": "local SSD; inputs under tests/.out/", "file_cache": "not dropped (first run after writing)",
            "load_average_before": os.getloadavg()}


def main(argv):
    out_file = argv[1] if argv[:1] == ["--out"] and len(argv) == 2 else None
    base = os.path.join(harness.OUT, "measure-inventory")
    shutil.rmtree(base, ignore_errors=True)
    os.makedirs(os.path.join(base, "tmp"))
    env = harness.base_env()
    env["TMPDIR"] = os.path.join(base, "tmp")
    record = {"task": "T073", "measured_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "host": host(), "cases": {}}

    seg = os.path.join(base, "eventlog_v2_segments-10000")
    T.make_set(seg, 10000)
    make_sidecars(seg, 10000)
    want = json.loads(subprocess.run([sys.executable, "-I", os.path.join(harness.ORACLE, "reduce.py"), "analyse",
                                      "--", seg], stdout=subprocess.PIPE, check=True).stdout)

    def seg_ok(out, code):
        if code != 4 and code != 0:
            return "exit %d" % code
        doc = json.loads(out)
        if harness.compact(want) != out:
            return "output differs from the reducer's"
        if doc["result"]["source"]["segments"] != 10000:
            return "segments %s" % doc["result"]["source"]["segments"]
        return None

    record["cases"]["segments-10000"] = dict(entries=len(os.listdir(seg)), segments=10000, **measure(seg, env, seg_ok))

    ent = os.path.join(base, "eventlog_v2_entries-32768")
    T.make_set(ent, 2, extra_hidden=32768 - 3)
    want_e = harness.compact(json.loads(subprocess.run([sys.executable, "-I", os.path.join(harness.ORACLE, "reduce.py"),
                                                        "analyse", "--", ent], stdout=subprocess.PIPE, check=True).stdout))

    def ent_ok(out, code):
        if out != want_e:
            return "output differs from the reducer's (exit %d)" % code
        return None

    record["cases"]["entries-32768"] = dict(entries=len(os.listdir(ent)), segments=2, **measure(ent, env, ent_ok))
    record["host"]["load_average_after"] = os.getloadavg()
    left = [n for n in os.listdir(os.path.join(base, "tmp")) if n.startswith("bloodpipe-")]
    if left:
        raise SystemExit("scratch directories left: %s" % left)
    shutil.rmtree(base, ignore_errors=True)
    text = json.dumps(record, indent=1) + "\n"
    if out_file:
        with open(out_file, "w", encoding="utf-8") as f:
            f.write(text)
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
