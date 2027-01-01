#!/usr/bin/env python3
"""EFF-15: peak physical footprint of `main` against this branch (research R11).

Writes slice 003's two 100,000-attempt memory-workload logs
(tests/limits/test_diff_memory.py `write_log`, seeds 1 and 2), then runs
`analyse --json` on each and `diff --json` on the pair under
`/usr/bin/time -l`, interleaving the two builds (main, branch, main, branch)
within every round so that load drift falls on both alike. Each run is
preceded by the one-, five- and fifteen-minute load averages, and runs one
process at a time. macOS only (peak memory footprint).

Usage:
    nice -n 10 python3 -I specs/011-efficiency/measure_footprint.py MAIN_BINARY BRANCH_BINARY OUT_DIR [ROUNDS]
"""

import json
import os
import re
import statistics
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tests", "limits"))
sys.path.insert(0, os.path.join(ROOT, "tests", "lib"))

from test_diff_memory import write_log  # noqa: E402

BUDGET = 1024 * 1024


def loadavg():
    text = subprocess.run(["sysctl", "-n", "vm.loadavg"], stdout=subprocess.PIPE, text=True).stdout
    return [float(x) for x in text.strip("{} \n").split()]


def run(binary, args, env):
    load = loadavg()
    proc = subprocess.run(["/usr/bin/time", "-l", binary] + args, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=1800)
    err = proc.stderr.decode("utf-8", "replace")
    fp = re.search(r"(\d+)\s+peak memory footprint", err)
    rss = re.search(r"(\d+)\s+maximum resident set size", err)
    real = re.search(r"([\d.]+) real", err)
    return {"exit": proc.returncode, "footprint": int(fp.group(1)) if fp else None,
            "rss": int(rss.group(1)) if rss else None, "real_s": float(real.group(1)) if real else None,
            "load": load, "stdout_bytes": len(proc.stdout)}


def main(argv):
    main_bin, branch_bin, out = argv[0], argv[1], argv[2]
    rounds = int(argv[3]) if len(argv) > 3 else 3
    os.makedirs(out, exist_ok=True)
    tmp = os.path.join(out, "tmp")
    os.makedirs(tmp, exist_ok=True)
    a, b = os.path.join(out, "a.jsonl"), os.path.join(out, "b.jsonl")
    if not os.path.exists(a):
        write_log(a, 1)
    if not os.path.exists(b):
        write_log(b, 2)
    env = dict(os.environ, TMPDIR=tmp, LC_ALL="C", TZ="UTC")
    commands = [("analyse a", ["analyse", "--json", a]), ("analyse b", ["analyse", "--json", b]),
                ("diff a b", ["diff", "--json", a, b])]
    samples = {(c, build): [] for c, _ in commands for build in ("main", "branch")}
    for r in range(1, rounds + 1):
        for name, args in commands:
            for build, binary in (("main", main_bin), ("branch", branch_bin)):
                s = run(binary, args, env)
                s.update(round=r, command=name, build=build)
                print(json.dumps(s), flush=True)
                samples[(name, build)].append(s)
    print()
    print("| Command | main median footprint | branch median footprint | difference | budget |")
    print("| --- | --- | --- | --- | --- |")
    ok = True
    for name, _ in commands:
        m = statistics.median(s["footprint"] for s in samples[(name, "main")])
        br = statistics.median(s["footprint"] for s in samples[(name, "branch")])
        within = br - m <= BUDGET
        ok = ok and within and all(s["exit"] in (0, 4) for k in ("main", "branch") for s in samples[(name, k)])
        print("| `%s` | %d | %d | %+d | %s |" % (name, m, br, br - m, "within" if within else "OVER"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
