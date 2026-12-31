#!/usr/bin/env python3
"""The idle-machine gate for published measurements (slice 004 HST-02 to HST-05; contracts/idle-gate.md).

`preflight()` lists running processes by command name only, outside the
harness's own process tree, and refuses when any name is on the denylist
below, which is the only one (research R43). `gate()` reads the one-minute
load before a repetition: above 1.0, or with preflight refusing, it records a
rejection, waits 60 seconds and retries, up to 30 times, after which the
repetition is incomplete. `--rehearsal` records the same facts without
refusing and marks the session `rehearsal`; bench/report.py never publishes
one. Names are printed, never arguments or paths.

The harness's own tree is the process named by BLOODPIPE_HARNESS_ROOT
(bench/final.sh exports its own PID) or, when unset, this process, together
with every descendant.

Usage:
    python3 -I bench/idle.py preflight [--allow-pid PID]...
    python3 -I bench/idle.py gate [--rehearsal] [--allow-pid PID]...
    python3 -I bench/idle.py dry-run [--seconds 600] [--interval 10]
    python3 -I bench/idle.py --self-test
"""

import datetime
import fnmatch
import json
import os
import re
import statistics
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))

THRESHOLD = 1.0      # Fixed by the accepted change; changing it needs a new accepted change.
WAIT_S = 60
MAX_REJECTIONS = 30

# contracts/idle-gate.md "Preflight": the only denylist. Matched case-insensitively
# against the whole command name (after dropping a login shell's leading dash,
# parentheses and a trailing .exe).
DENYLIST = [
    ("containers", ["docker", "dockerd", "containerd", "com.docker.*", "colima", "limactl", "lima*",
                    "qemu-system-*", "com.apple.virtualization.virtualmachine", "podman"]),
    ("builds", ["blood", "bloodc", "cc1", "clang", "ld", "make", "cargo", "pytest"]),
    ("agents", ["opencode", "claude", "node", "bun", "deno", "python*"]),
    ("jvms", ["java"]),
]


# ------------------------------------------------------------------ process census

def parse_ps(text):
    """[(pid, ppid, name)] from `ps -axco pid=,ppid=,comm=`; a name is reduced to its base name."""
    out = []
    for line in text.splitlines():
        m = re.match(r"\s*(\d+)\s+(\d+)\s+(.+?)\s*$", line)
        if m:
            out.append((int(m.group(1)), int(m.group(2)), os.path.basename(m.group(3)) or m.group(3)))
    return out


def read_proc(root="/proc"):
    """[(pid, ppid, name)] from /proc/<pid>/comm and stat (Linux)."""
    out = []
    for d in os.listdir(root):
        if not d.isdigit():
            continue
        try:
            with open(os.path.join(root, d, "comm")) as f:
                name = f.read().strip()
            with open(os.path.join(root, d, "stat")) as f:
                stat = f.read()
        except OSError:
            continue
        # The name in stat is in parentheses and may hold spaces; ppid follows the state.
        rest = stat[stat.rfind(")") + 1:].split()
        try:
            ppid = int(rest[1])
        except (IndexError, ValueError):
            continue
        out.append((int(d), ppid, name))
    return out


TEST_HOOKS = ("BLOODPIPE_IDLE_TEST_LOAD", "BLOODPIPE_IDLE_TEST_PS", "BLOODPIPE_IDLE_WAIT_S", "BLOODPIPE_IDLE_MAX_REJECTIONS")


def test_override():
    """Self-test hooks (eval/run_tests.py): a fixed load, process list, wait and bound. Recorded in every
    IdleRecord, and bench/report.py never summarises such a record."""
    return any(k in os.environ for k in TEST_HOOKS)


def census():
    if "BLOODPIPE_IDLE_TEST_PS" in os.environ:
        return parse_ps(os.environ["BLOODPIPE_IDLE_TEST_PS"])
    if sys.platform == "darwin":
        p = subprocess.run(["ps", "-axco", "pid=,ppid=,comm="], capture_output=True, text=True)
        return parse_ps(p.stdout)
    return read_proc()


def harness_root():
    try:
        return int(os.environ.get("BLOODPIPE_HARNESS_ROOT") or os.getpid())
    except ValueError:
        return os.getpid()


def tree(procs, root_pid):
    children = {}
    for pid, ppid, _ in procs:
        children.setdefault(ppid, []).append(pid)
    seen, todo = {root_pid}, [root_pid]
    while todo:
        for c in children.get(todo.pop(), []):
            if c not in seen:
                seen.add(c)
                todo.append(c)
    return seen


def _norm(name):
    n = name.strip().lstrip("-").strip("()").lower()
    return n[:-4] if n.endswith(".exe") else n


def denied_class(name):
    n = _norm(name)
    for cls, pats in DENYLIST:
        if any(fnmatch.fnmatchcase(n, p) for p in pats):
            return cls
    return None


def preflight(procs=None, root_pid=None, allow_pids=()):
    """{"preflight": "ok"|"refused", "denied": [names]}; names only, sorted, unique."""
    procs = census() if procs is None else procs
    root_pid = harness_root() if root_pid is None else root_pid
    own = tree(procs, root_pid)
    allow = set(int(p) for p in allow_pids)
    found = set()
    for pid, _, name in procs:
        if pid in own or pid in allow:
            continue
        if denied_class(name):
            found.add(name)
    return {"preflight": "refused" if found else "ok", "denied": sorted(found)}


def print_preflight(res):
    if res["preflight"] == "ok":
        print("preflight: ok")
    else:
        print("preflight: refused; running: %s" % ", ".join(res["denied"]))


# ------------------------------------------------------------------ load gate

def parse_load(text):
    """The one-minute load from `sysctl -n vm.loadavg` or /proc/loadavg; None if unreadable."""
    m = re.search(r"(\d+(?:[.,]\d+)?)", text or "")
    if not m:
        return None
    return float(m.group(1).replace(",", "."))


def read_load():
    if "BLOODPIPE_IDLE_TEST_LOAD" in os.environ:
        return parse_load(os.environ["BLOODPIPE_IDLE_TEST_LOAD"])
    if sys.platform == "darwin":
        p = subprocess.run(["sysctl", "-n", "vm.loadavg"], capture_output=True, text=True)
        return parse_load(p.stdout)
    try:
        with open("/proc/loadavg") as f:
            return parse_load(f.read())
    except OSError:
        return None


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def gate(load=read_load, census=census, sleep=time.sleep, utc=utc_now, rehearsal=False, root_pid=None,
         allow_pids=(), threshold=THRESHOLD, wait_s=None, max_rejections=None):
    """The IdleRecord of one repetition (data-model.md): preflight, load_1m, rejections, accepted."""
    if wait_s is None:
        wait_s = int(os.environ.get("BLOODPIPE_IDLE_WAIT_S") or WAIT_S)
    if max_rejections is None:
        max_rejections = int(os.environ.get("BLOODPIPE_IDLE_MAX_REJECTIONS") or MAX_REJECTIONS)
    rejections = []
    while True:
        pf = preflight(procs=census(), root_pid=root_pid, allow_pids=allow_pids)
        l1 = load()
        rec = {"session": "rehearsal" if rehearsal else "final", "preflight": pf["preflight"],
               "denied": pf["denied"], "load_1m": l1, "threshold": threshold, "at_utc": utc()}
        if test_override():
            rec["test_override"] = True
        if rehearsal:
            rec.update(rejections=[], accepted=True, state="accepted")
            return rec
        if pf["preflight"] == "ok" and l1 is not None and l1 <= threshold:
            rec.update(rejections=rejections, accepted=True, state="accepted")
            return rec
        r = {"load_1m": l1, "at_utc": rec["at_utc"]}
        if pf["denied"]:
            r["denied"] = pf["denied"]
        rejections.append(r)
        if len(rejections) >= max_rejections:
            rec.update(rejections=rejections, accepted=False, state="incomplete")
            return rec
        sleep(wait_s)


# ------------------------------------------------------------------ dry run

def busiest(n=10):
    """The n command names using most CPU now, summed by name (no arguments)."""
    if sys.platform == "darwin":
        p = subprocess.run(["ps", "-axco", "pcpu=,comm="], capture_output=True, text=True)
        rows = p.stdout.splitlines()
    else:
        p = subprocess.run(["ps", "-eo", "pcpu=,comm="], capture_output=True, text=True)
        rows = p.stdout.splitlines()
    by = {}
    for line in rows:
        m = re.match(r"\s*([\d.,]+)\s+(.+?)\s*$", line)
        if m:
            name = os.path.basename(m.group(2))
            by[name] = by.get(name, 0.0) + float(m.group(1).replace(",", "."))
    return [{"name": k, "cpu_percent": round(v, 1)} for k, v in sorted(by.items(), key=lambda x: -x[1])[:n]]


def dry_run(seconds=600, interval=10, load=read_load, sleep=time.sleep):
    samples, top = [], {}
    for _ in range(max(1, int(seconds // interval))):
        samples.append(load())
        for b in busiest():
            top[b["name"]] = top.get(b["name"], 0.0) + b["cpu_percent"]
        sleep(interval)
    xs = [x for x in samples if x is not None]
    n = len(samples)
    return {"samples": n, "interval_s": interval,
            "load_1m": {"min": min(xs), "median": statistics.median(xs), "max": max(xs)} if xs else None,
            "above_threshold": sum(1 for x in xs if x > THRESHOLD),
            "busiest": [{"name": k, "mean_cpu_percent": round(v / n, 1)}
                        for k, v in sorted(top.items(), key=lambda x: -x[1])[:10]]}


# ------------------------------------------------------------------ main

def main(argv):
    if argv == ["--self-test"]:
        return subprocess.run([sys.executable, "-I", os.path.join(HERE, "idle_tests.py")]).returncode
    if not argv:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    cmd, rest = argv[0], argv[1:]
    allow, rehearsal, seconds, interval = [], False, 600, 10
    i = 0
    while i < len(rest):
        if rest[i] == "--allow-pid" and i + 1 < len(rest):
            allow.append(int(rest[i + 1]))
            i += 1
        elif rest[i] == "--rehearsal":
            rehearsal = True
        elif rest[i] == "--seconds" and i + 1 < len(rest):
            seconds = int(rest[i + 1])
            i += 1
        elif rest[i] == "--interval" and i + 1 < len(rest):
            interval = int(rest[i + 1])
            i += 1
        else:
            print(__doc__.strip(), file=sys.stderr)
            return 2
        i += 1
    if cmd == "preflight":
        res = preflight(allow_pids=allow)
        print_preflight(res)
        return 0 if res["preflight"] == "ok" else 1
    if cmd == "gate":
        rec = gate(rehearsal=rehearsal, allow_pids=allow)
        print(json.dumps(rec, indent=1))
        return 0 if rec["accepted"] else 1
    if cmd == "dry-run":
        print(json.dumps(dry_run(seconds, interval), indent=1))
        return 0
    print(__doc__.strip(), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
