#!/usr/bin/env python3
"""Measure `bloodpipe api` at the ceilings of ADR 0009 and research R9 (task T087; constitution V, X).

For each ceiling, a gen_large.py log at the ceiling and one past it:

- at the ceiling: one cold run and WARM warm runs of
  `bloodpipe api LOG /applications`, which forces the whole load; peak
  resident memory (the child's getrusage), the scratch directory's
  high-water mark (sampled every 50 ms) and wall time, as median and range;
- past the ceiling: one run, which must end with RESOURCE_LIMIT, exit 6, no
  stdout byte and no scratch directory left behind.

"Cold" is the first run in a new process after the log is written; the page
cache is not purged, which needs root.

When the at-ceiling input is itself refused (the scratch budget can bind
before a count ceiling), the largest count that loads is found by bisection
to within STEP and measured instead, and both are recorded.

Disk rule (owner's instruction): before generating a log the free space must
stay at least FLOOR + the log's estimated size + MARGIN; during a run a
sampler kills `api` if free space falls below FLOOR. Each log is deleted as
soon as its measurements are taken.

Results go to tests/.out/scale.md and tests/.out/scale.json with the host
record and commit; docs/decisions/0009-api-ceilings.md copies them. No
figure is published as a performance claim (principle X).

Usage:
    python3 -I tests/api/measure_scale.py [--warm N] [CEILING ...]
"""

import argparse
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib  # noqa: E402
import gen_large  # noqa: E402

GIB = 1 << 30
FLOOR = 40 * GIB
MARGIN = 5 * GIB

# name -> (shape, at the ceiling, past it, what it bounds, bisection step)
CEILINGS = {
    # gen_large's header adds the driver: N generated executors are N + 1.
    "max_executors": ("executors", 99_999, 100_000, "ShsLimits.max_executors", None),
    "max_jobs": ("jobs", 100_000, 100_001, "Limits.max_jobs (section 13)", None),
    "max_stage_attempts": ("stages", 100_000, 100_001, "Limits.max_stage_attempts (section 13)", None),
    "max_task_starts": ("task-starts", 10_000_000, 10_000_001, "Limits.max_task_starts (section 13)", 50_000),
    "max_task_ends": ("task-ends", 10_000_000, 10_000_001, "Limits.max_task_ends (section 13)", 50_000),
    # A few store entities besides the processes: the driver, its resource
    # profile, the environment.
    "max_entities": ("misc", 9_999_990, 10_000_001, "ShsLimits.max_entities", 10),
    # 1,000-byte IDs: 1,073,000 of them hold 1,073,000,000 bytes of key text,
    # 741,824 under 1 GiB.
    "max_resident_text_bytes": ("text", 1_073_000, 1_074_000, "ShsLimits.max_resident_text_bytes", 1_000),
    "max_record_bytes": ("rdd-partitions", None, None, "ShsLimits.max_record_bytes", 1_000),
}


def free_bytes(path):
    return shutil.disk_usage(path).free


def dir_bytes(path):
    total = 0
    for base, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.lstat(os.path.join(base, f)).st_size
            except OSError:
                pass
    return total


def estimate(shape, n):
    """Bytes of a log of `n` items, from a log of 1,000."""
    path = gen_large.generate(shape, 1000, os.path.join(gen_large.OUT, "estimate"))
    size = os.path.getsize(path)
    os.remove(path)
    return size * max(n, 1000) // 1000


def generate(shape, n):
    need = estimate(shape, n)
    free = free_bytes(gen_large.OUT)
    if free - need < FLOOR + MARGIN:
        raise SystemExit("disk: %s %d needs about %.1f GiB; %.1f GiB free leaves less than %d GiB"
                         % (shape, n, need / GIB, free / GIB, (FLOOR + MARGIN) // GIB))
    return gen_large.generate(shape, n)


def run_once(log, tmp):
    high = [0]
    low_free = [free_bytes(tmp)]
    killed = [False]
    done = threading.Event()
    proc = subprocess.Popen([lib.binary(), "api", log, "/applications"], stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, env=lib.base_env({"TMPDIR": tmp}), cwd=lib.ROOT)

    def sample():
        while not done.is_set():
            high[0] = max(high[0], dir_bytes(tmp))
            f = free_bytes(tmp)
            low_free[0] = min(low_free[0], f)
            if f < FLOOR and not killed[0]:
                killed[0] = True
                proc.kill()
            time.sleep(0.05)

    t = threading.Thread(target=sample)
    t.start()
    start = time.monotonic()
    out = proc.stdout.read()
    _pid, status, usage = os.wait4(proc.pid, 0)
    wall = time.monotonic() - start
    done.set()
    t.join()
    err = proc.stderr.read()
    rss = usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024)
    left = os.listdir(tmp)
    if killed[0]:
        raise SystemExit("disk: free space fell below %d GiB; the run was stopped" % (FLOOR // GIB))
    return {"exit": os.waitstatus_to_exitcode(status), "rss": rss, "scratch": high[0], "wall": wall,
            "stdout_bytes": len(out), "stderr": err.decode(errors="replace").strip(), "left": left,
            "min_free": low_free[0]}


def runs(log, n_warm):
    out = []
    for _ in range(1 + n_warm):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as tmp:
            out.append(run_once(log, tmp))
        if out[-1]["exit"] != 0:
            break
    return out


def summary(rs):
    def stat(k):
        v = [r[k] for r in rs]
        return {"cold": v[0], "median": statistics.median(v[1:] or v), "min": min(v), "max": max(v)}
    return {"runs": len(rs), "exit": rs[0]["exit"], "rss": stat("rss"), "scratch": stat("scratch"),
            "wall": stat("wall"), "stderr": rs[0]["stderr"], "min_free": min(r["min_free"] for r in rs)}


def loads(shape, n):
    log = generate(shape, n)
    try:
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as tmp:
            r = run_once(log, tmp)
    finally:
        os.remove(log)
    return r["exit"] == 0, r


def bisect(shape, lo, hi, step):
    """The largest n in [lo, hi) that loads, to within step; lo must load."""
    while hi - lo > step:
        mid = (lo + hi) // 2
        ok, _ = loads(shape, mid)
        lo, hi = (mid, hi) if ok else (lo, mid)
        print("  bisect %s: [%d, %d)" % (shape, lo, hi), flush=True)
    return lo


def measure(name, n_warm):
    shape, at, past, what, step = CEILINGS[name]
    rec = {"ceiling": name, "bounds": what, "shape": shape}
    if name == "max_record_bytes":
        # The record is the RDD's v1 view; its size per partition is found by
        # bisection against the real 64 MiB ceiling.
        hi = 100_000
        while loads(shape, hi)[0]:
            hi *= 2
        at = bisect(shape, hi // 2, hi, step)
        past = at + step
        rec["note"] = "at is the largest partition count that loads, to within %d" % step
    rec["at"], rec["past"] = at, past
    log = generate(shape, at)
    try:
        rec["log_bytes"] = os.path.getsize(log)
        rs = runs(log, n_warm)
    finally:
        os.remove(log)
    rec["at_result"] = summary(rs)
    if rs[0]["exit"] != 0 and step:
        lo = 1_000
        while True:
            ok, _ = loads(shape, lo * 2)
            if not ok or lo * 2 >= at:
                break
            lo *= 2
        best = bisect(shape, lo, min(lo * 2, at), step)
        log = generate(shape, best)
        try:
            rec["largest_loading"] = best
            rec["largest_log_bytes"] = os.path.getsize(log)
            rec["largest_result"] = summary(runs(log, n_warm))
        finally:
            os.remove(log)
    ok, r = loads(shape, past)
    rec["past_result"] = {"exit": r["exit"], "stdout_bytes": r["stdout_bytes"], "stderr": r["stderr"],
                          "scratch_left": r["left"], "refused_cleanly": (not ok and r["exit"] == 6 and r["stdout_bytes"] == 0
                                                                       and not r["left"])}
    return rec


def mib(v):
    return "%.1f" % (v / 2**20)


def row(label, n, s):
    return "| %s | %s | %d | %s (%s to %s) | %s (%s to %s) | %.1f (%.1f to %.1f) | %d |\n" % (
        label, format(n, ","), s["exit"], mib(s["rss"]["median"]), mib(s["rss"]["min"]), mib(s["rss"]["max"]),
        mib(s["scratch"]["median"]), mib(s["scratch"]["min"]), mib(s["scratch"]["max"]),
        s["wall"]["median"], s["wall"]["min"], s["wall"]["max"], s["runs"])


def write(results):
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=lib.ROOT, stdout=subprocess.PIPE,
                            text=True).stdout.strip()
    host = "%s %s, %s, Python %s, commit %s" % (platform.system(), platform.machine(), platform.platform(),
                                               platform.python_version(), commit)
    os.makedirs(lib.OUT, exist_ok=True)
    with open(os.path.join(lib.OUT, "scale.json"), "w") as f:
        json.dump({"host": host, "results": results}, f, indent=1)
    with open(os.path.join(lib.OUT, "scale.md"), "w") as f:
        f.write("Host: %s. Request: `/applications`. Figures are the median of the warm runs, with the range "
                "over every run (the first is cold); memory and scratch in MiB, wall time in seconds.\n\n" % host)
        f.write("| Input | Count | Exit | Peak RSS | Scratch high-water | Wall | Runs |\n")
        f.write("| --- | --- | --- | --- | --- | --- | --- |\n")
        for r in results:
            f.write(row("`%s` at `%s`" % (r["shape"], r["ceiling"]), r["at"], r["at_result"]))
            if "largest_result" in r:
                f.write(row("`%s`, largest that loads" % r["shape"], r["largest_loading"], r["largest_result"]))
        f.write("\nPast each ceiling:\n\n")
        for r in results:
            p = r["past_result"]
            f.write("- `%s` %s: exit %d, %s.\n" % (r["shape"], format(r["past"], ","), p["exit"],
                    "refused cleanly" if p["refused_cleanly"] else "NOT refused cleanly: %r" % p))
    print("wrote %s" % os.path.join(lib.OUT, "scale.md"))


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--warm", type=int, default=10)
    ap.add_argument("ceiling", nargs="*")
    a = ap.parse_args(argv)
    for c in a.ceiling:
        if c not in CEILINGS:
            ap.error("unknown ceiling %s; choose from %s" % (c, ", ".join(CEILINGS)))
    lib.binary()
    results = []
    path = os.path.join(lib.OUT, "scale.json")
    if os.path.exists(path):
        with open(path) as f:
            results = [r for r in json.load(f)["results"] if r["ceiling"] not in (a.ceiling or CEILINGS)]
    for name in a.ceiling or CEILINGS:
        print("measuring %s" % name, flush=True)
        results.append(measure(name, a.warm))
        write(results)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
