#!/usr/bin/env python3
"""Measure `serve` at the engine's PATH ceiling and at ADR 0011's worst case
(001c task T046; ADR 0009, ADR 0011; slice 002 task T073; constitution V, X).

Cases:
- `paths-10000`: `ShsLimits.max_paths` (10,000) one-application logs, each its
  own PATH, at the ceiling; and 10,001, past it, which must end with
  RESOURCE_LIMIT, exit 6, before any PATH is read, no scratch left.
- `files-max`: `ShsLimits.max_loaded_files` (1,000,000, the owner's decision
  O3) at its real value: 100 rolling sets of 9,999 segments and their status
  files; and `files-over`, the same and one single-file log (1,000,001 files),
  which must end with RESOURCE_LIMIT, exit 6, and no scratch left.
- `sets-AxB`: A inputs, each a Spark rolling set of B one-line segments with
  its own application ID (ADR 0011's worst case is 10,000 x 10,000, which is
  100 million files; it is measured at scales this host allows and the
  per-file figures recorded).

Each case at its value: one first run and `--warm` warm runs (default 2, the
untimed rule of AGENTS.md) of `serve`, which loads every PATH, writes its
`serving` lines, answers `/applications` (whose application count is
checked), and is stopped with SIGTERM (exit 143). Measured: peak physical
footprint (macOS `/usr/bin/time -l`), peak resident memory (the child's
rusage), the scratch high-water mark (sampled every 50 ms) and the time to
the first `serving` line (rehearsal-only, not a performance figure). The
budget verdict uses the brief's 1.5 GiB `api` budget, pending the owner's
ruling for `serve` (001c plan, owner item O3).

Usage:
    nice python3 -I tests/serve/measure_paths.py [--warm N] [--binary PATH] [--out FILE] CASE...
    CASE is paths-10000, paths-over, files-max, files-over, or sets-AxB (for example sets-100x1000).
"""

import argparse
import datetime
import json
import os
import platform
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "api"))
import harness as H  # noqa: E402
import measure_scale as M  # noqa: E402  (parse_time_l, split_time_stderr, dir_bytes, TIME, BUDGET)
import gen_large  # noqa: E402

BASE = os.path.join(H.OUT, "measure-paths")
MIB = 1024 * 1024
# After the listing's default minDate and minEndDate (2010-01-01).
T0 = 1798569271014
LINE = b'{"Event":"com.example.synthetic.CustomEvent","Payload":{"Count":1}}\n'


def make_sets(d, a, b):
    """A rolling sets of B one-line segments each, application IDs distinct."""
    paths = []
    for i in range(a):
        app = "app-set-%05d" % i
        sd = os.path.join(d, "eventlog_v2_%s" % app)
        os.makedirs(sd)
        for k in range(1, b + 1):
            if k == 1:
                body = ('{"Event":"SparkListenerLogStart","Spark Version":"4.1.4"}\n{"Event":"SparkListenerApplicationStart","App Name":"sets","App ID":"%s","Timestamp":%d,"User":"sets"}\n'
                        % (app, T0 + i)).encode()
            elif k == b:
                body = b'{"Event":"SparkListenerApplicationEnd","Timestamp":%d}\n' % (T0 + 100000 + i)
            else:
                body = LINE
            with open(os.path.join(sd, "events_%d_%s" % (k, app)), "wb") as f:
                f.write(body)
        open(os.path.join(sd, "appstatus_%s" % app), "wb").close()
        paths.append(os.path.basename(sd))
    return paths


def run_once(cwd, names, tmp, want_apps, binary):
    port = H.free_port()
    cmd = [binary, "serve", "--port", str(port), "--bind", "127.0.0.1", "--"] + names
    tfile = None
    if M.footprint_available():
        fd, tfile = tempfile.mkstemp(prefix="time-l-", suffix=".txt", dir=os.path.dirname(tmp))
        os.close(fd)
        cmd = [M.TIME, "-l", "-o", tfile] + cmd
    high = [0]
    done = threading.Event()
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd,
                         env=H.base_env({"TMPDIR": tmp}))

    def sample():
        while not done.is_set():
            high[0] = max(high[0], M.dir_bytes(tmp))
            time.sleep(0.05)
    t = threading.Thread(target=sample)
    t.start()
    t0 = time.monotonic()
    line = p.stderr.readline()
    to_listen = time.monotonic() - t0
    apps = None
    if line.startswith(b"bloodpipe: serving "):
        import rawclient
        chunks = []
        rawclient.exchange("127.0.0.1", port, [{"raw": H.rawclient_request("GET", "/api/v1/applications", port=port)}],
                           observe=0, sink=chunks.append, keep_prefix=0, timeout=3600)
        apps = len(json.loads(b"".join(chunks)))
    # Stop `serve` itself: under /usr/bin/time it is the child, and time must
    # live to report the footprint.
    target = p.pid
    if tfile:
        kids = subprocess.run(["pgrep", "-P", str(p.pid)], capture_output=True, text=True).stdout.split()
        target = int(kids[0]) if kids else p.pid
    if apps is not None:
        os.kill(target, signal.SIGTERM)
    rest = p.stderr.read()
    _, status, usage = os.wait4(p.pid, 0)
    done.set()
    t.join()
    code = os.waitstatus_to_exitcode(status)
    err = line + rest
    rss = usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024)
    footprint, source = rss, "rss"
    if tfile:
        err, _ = M.split_time_stderr(err)
        footprint = M.parse_time_l(open(tfile).read())["footprint"]
        source = "footprint"
        os.remove(tfile)
    left = os.listdir(tmp)
    return {"exit": code, "apps": apps, "want_apps": want_apps, "footprint": footprint, "footprint_source": source,
            "rss": rss, "scratch": high[0], "to_listen_s": round(to_listen, 3), "left": left,
            "stderr_tail": err.decode(errors="replace")[-300:]}


def measure(case, warm, binary):
    d = os.path.join(BASE, case)
    if os.path.exists(d):
        shutil.rmtree(d)
    os.makedirs(d)
    if case in ("files-max", "files-over"):
        names = make_sets(d, 100, 9999)
        if case == "files-over":
            gen_large.generate_paths(1, os.path.join(d, "extra"))
            names.append(os.path.join("extra", "local-path-00000"))
        want = len(names)
    elif case.startswith("paths-"):
        n = 10_001 if case == "paths-over" else int(case.split("-")[1])
        gen_large.generate_paths(n, d)
        names = sorted(os.listdir(d))
        want = n
    else:
        a, b = (int(x) for x in case.split("-")[1].split("x"))
        names = make_sets(d, a, b)
        want = a
    runs = []
    over = case in ("paths-over", "files-over")
    for k in range(1 if over else 1 + warm):
        tmp = tempfile.mkdtemp(dir=BASE, prefix="tmp-")
        r = run_once(d, names, tmp, want, binary)
        r["first"] = k == 0
        runs.append(r)
        shutil.rmtree(tmp)
        print("  %s run %d: exit %d, apps %s, footprint %.1f MiB, rss %.1f MiB, scratch %.1f MiB, %.1f s to listen"
              % (case, k, r["exit"], r["apps"], r["footprint"] / MIB, r["rss"] / MIB, r["scratch"] / MIB, r["to_listen_s"]),
              flush=True)
    shutil.rmtree(d)
    rec = {"case": case, "inputs": len(names), "runs": runs}
    if over:
        r = runs[0]
        rec["refused"] = r["exit"] == 6 and "RESOURCE_LIMIT" in r["stderr_tail"] and not r["left"] and r["apps"] is None
        return rec
    ok = all(r["exit"] == 143 and r["apps"] == want and not r["left"] for r in runs)
    feet = [r["footprint"] for r in runs]
    rec.update(correct=ok, footprint_median=statistics.median(feet), footprint_max=max(feet),
               rss_max=max(r["rss"] for r in runs), scratch_max=max(r["scratch"] for r in runs),
               budget_verdict="pass" if max(feet) <= M.BUDGET else "fail",
               margin_mib=round((M.BUDGET - max(feet)) / MIB, 1))
    return rec


def host():
    return {"machine": platform.machine(), "system": platform.system(), "release": platform.release(),
            "python": platform.python_version(), "load_before": os.getloadavg()[0]}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--warm", type=int, default=2)
    ap.add_argument("--binary", default=None)
    ap.add_argument("--out", default=os.path.join(H.OUT, "measure-paths.json"))
    ap.add_argument("cases", nargs="+")
    a = ap.parse_args(argv)
    os.makedirs(BASE, exist_ok=True)
    rec = {"task": "001c T046", "measured_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "commit": subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=H.ROOT).stdout.strip(),
           "host": host(), "cases": []}
    binary = os.path.abspath(a.binary or H.binary())
    for c in a.cases:
        print(c, flush=True)
        rec["cases"].append(measure(c, a.warm, binary))
        with open(a.out, "w") as f:
            json.dump(rec, f, indent=1)
    rec["host"]["load_after"] = os.getloadavg()[0]
    with open(a.out, "w") as f:
        json.dump(rec, f, indent=1)
    print("wrote", a.out)
    bad = [c["case"] for c in rec["cases"] if not (c.get("correct") or c.get("refused"))]
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
