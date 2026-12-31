#!/usr/bin/env python3
"""Self-test for eval/run.py's native History Server arm, idle gate and format-2 output (slice 004 T040).

Runs eval/run.py on task T01 with the `jq` and `shs` tools, the `shs` arm
served by bench/stub_shs.py through a test lock (never a JVM), and checks:
under `--shs native` no Docker is required or called; the idle gate runs
before every recipe run and its record is written; results go to a format-2
raw file (arm `eval-scripted`), under eval/.out/ for `--rehearsal` runs and
under eval/results/raw/scripted-<stamp>.json only for final-session runs;
each History Server's cold start is recorded separately. Needs the frozen
eval inputs (eval/capture/fetch_public.py) and jq; uses no network.

Usage:
    python3 -I eval/run_tests.py
"""

import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
BENCH = os.path.join(REPO, "bench")
sys.path.insert(0, BENCH)

FAILS = []


def check(cond, msg):
    if not cond:
        FAILS.append(msg)


QUIET_PS = "    1     0 launchd\n  100     1 WindowServer\n"


def main():
    if not shutil.which("jq"):
        print("FAIL: jq is required")
        return 1
    import host
    tmp = tempfile.mkdtemp(prefix="eval-run-tests-")
    try:
        exp = {"app_id": "app-none", "executors": 1, "jobs": [], "stages": [
            {"stage_id": 0, "attempt_id": 0, "status": "COMPLETE", "num_tasks": 1, "complete": 1, "failed": 0,
             "killed": 0, "terminal_attempts": 1, "executor_run_ms": 1, "shuffle_write_bytes": 0,
             "shuffle_read_bytes": 0, "memory_spill_bytes": 0, "disk_spill_bytes": 0}],
               "sql_executions": 0, "totals": {"terminal_attempts": 1},
               "largest_stage_attempt": {"stage_id": 0, "attempt_id": 0}}
        exp_path = os.path.join(tmp, "expected.json")
        json.dump(exp, open(exp_path, "w"))
        argv = [sys.executable, "-I", os.path.join(BENCH, "stub_shs.py"), "--expected", exp_path, "-Xmx2g"]
        lock = os.path.join(tmp, "lock.json")
        json.dump({"format": 1, "command": {"mac-aarch64": argv, "linux-x64": argv},
                   "config": {"environment": {"SPARK_DAEMON_MEMORY": "2g"}, "properties": {}}}, open(lock, "w"))
        pin = os.path.join(tmp, "host.json")
        host.write_pin(pin, host.collect())
        marker = os.path.join(tmp, "docker-called")
        fake_docker = os.path.join(tmp, "docker")
        with open(fake_docker, "w") as f:
            f.write("#!/bin/sh\ntouch '%s'\nexit 1\n" % marker)
        os.chmod(fake_docker, 0o755)
        out = os.path.join(tmp, "eval-out")
        raw = os.path.join(tmp, "raw")
        env = dict(os.environ, DOCKER=fake_docker, BLOODPIPE_SHS_LOCK=lock, BLOODPIPE_HOST_PIN=pin,
                   BLOODPIPE_SPARK_HOME=tmp, BLOODPIPE_JAVA_HOME=tmp, BLOODPIPE_EVAL_OUT=out,
                   BLOODPIPE_EVAL_RAW=raw, BLOODPIPE_EVAL_SHS_TIMEOUT="2")

        def run(*args, extra=None):
            e = dict(env)
            e.update(extra or {})
            return subprocess.run([sys.executable, "-I", os.path.join(HERE, "run.py"), "--tools", "jq,shs",
                                   "--tasks", "T01", "--shs", "native"] + list(args),
                                  capture_output=True, text=True, env=e, timeout=900)

        p = run("--rehearsal")
        check(p.returncode == 0, "rehearsal run exits %d: %s %s" % (p.returncode, p.stdout[-600:], p.stderr[-600:]))
        check(not os.path.exists(marker), "--shs native must never call Docker")
        files = sorted(glob.glob(os.path.join(out, "scripted-*.json")))
        check(len(files) == 1, "one rehearsal raw file under eval/.out: %r" % files)
        check(not os.path.exists(raw) or not os.listdir(raw), "a rehearsal must not write to eval/results/raw")
        if files:
            r = json.load(open(files[0]))
            check(r.get("format") == 2 and r.get("arm") == "eval-scripted" and r.get("session") == "rehearsal",
                  "format-2 header: %r" % {k: r.get(k) for k in ("format", "arm", "session")})
            check(r.get("host_record") == "host.json" and "host_match" in r, "host record")
            runs = r.get("runs") or []
            tools = sorted({x.get("tool") for x in runs})
            check(tools == ["jq", "shs"] and len(runs) >= 2, "runs for both tools: %r" % tools)
            for x in runs:
                i = x.get("idle") or {}
                check(i.get("session") == "rehearsal" and "load_1m" in i, "idle record before each run: %r" % i)
                for k in ("task", "instance", "tool", "steps", "wall_ms", "output_bytes", "state", "correct"):
                    check(k in x, "run record lacks %s" % k)
            cs = r.get("shs_cold_starts") or []
            check(cs and all("cold_to_listed_ms" in c and c.get("server") == "native" for c in cs),
                  "native cold starts recorded separately: %r" % cs[:1])
            check(os.path.expanduser("~") not in json.dumps(r), "the raw file holds the home path")

        # A final-session run: the gate enforces (here on a fixed quiet census and load) and the
        # raw file goes to eval/results/raw.
        p = run("--session", "final-test", extra={"BLOODPIPE_IDLE_TEST_LOAD": "0.4", "BLOODPIPE_IDLE_TEST_PS": QUIET_PS})
        check(p.returncode == 0, "final run exits %d: %s" % (p.returncode, p.stderr[-600:]))
        files = sorted(glob.glob(os.path.join(raw, "scripted-*.json")))
        check(len(files) == 1, "one final raw file under eval/results/raw: %r" % files)
        if files:
            r = json.load(open(files[0]))
            check(r.get("session") == "final-test", "session id recorded: %r" % r.get("session"))
            check(all((x.get("idle") or {}).get("accepted") is True and (x.get("idle") or {}).get("session") == "final"
                      for x in r.get("runs") or []), "final-session idle records accepted")
        # The gate refuses a busy machine: with a load above 1.0 the runs never start (fast retry bound).
        p = run("--session", "final-busy", extra={"BLOODPIPE_IDLE_TEST_LOAD": "3.0", "BLOODPIPE_IDLE_TEST_PS": QUIET_PS,
                                                  "BLOODPIPE_IDLE_WAIT_S": "0", "BLOODPIPE_IDLE_MAX_REJECTIONS": "2"})
        files = sorted(glob.glob(os.path.join(raw, "scripted-*.json")))
        busy = [json.load(open(f)) for f in files if json.load(open(f)).get("session") == "final-busy"]
        check(busy and all(x.get("state") == "incomplete" and x.get("steps") == 0 for x in busy[0].get("runs") or []),
              "a refused gate leaves the run incomplete and unrun: %r" % (busy[0]["runs"][:1] if busy else None))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if FAILS:
        for x in FAILS:
            print("FAIL: " + x)
        return 1
    print("ok: eval/run.py native History Server, idle gate, format-2 raw output")
    return 0


if __name__ == "__main__":
    sys.exit(main())
