#!/usr/bin/env python3
"""Memory budget of `check` (slice 005 spec SO-55, LIM-08; research R6, R9; constitution X).

Writes into tests/.out/ the two synthetic logs of slice 003's memory test
(tests/limits/test_diff_memory.py, whose generator and measurement this
reuses), then measures, three times each, the peak memory of `analyse --json`
on each log and of `check --json --comparable` with every limit on the pair,
and takes each command's median. The figure is the peak physical footprint on
macOS and the maximum resident set on Linux (slice 003's method; the system
allocator keeps freed memory, docs/blood-upstream.md, so the footprint is what
the process holds). The median `check` peak must be at most the larger median
`analyse` peak plus 8 MiB, and within brief section 14's budget for the size,
read as footprint: 192 MiB at 100,000 attempts, 256 MiB at 1,000,000. Every
measurement is printed with the host; none is a performance claim.

CI runs the 100,000-attempt pair, three runs per command. `--tasks 1000000`
is the engineering measurement of research R9 (task T036), run once by hand
on the macOS reference host with nothing else heavy running, two runs per
command (`--warm 2`).

Usage:
    python3 -I tests/limits/test_check_memory.py [--tasks 100000|1000000]
"""

import json
import os
import platform
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
sys.path.insert(0, HERE)

import harness  # noqa: E402
import test_diff_memory as base  # noqa: E402

MIB = 1024 ** 2
BUDGETS = {100_000: 192 * MIB, 1_000_000: 256 * MIB}
LIMITS = ["--comparable", "--max-runtime-increase-pct", "10", "--max-stage-covered-increase-pct", "10",
          "--max-disk-spill-increase-pct", "10", "--max-disk-spill-increase-bytes", "0",
          "--max-failed-attempts-increase", "0"]


def main(argv):
    tasks = 100_000
    if argv[:1] == ["--tasks"] and len(argv) == 2 and int(argv[1]) in BUDGETS:
        tasks = int(argv[1])
    elif argv:
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        return 2
    base.TASKS = tasks
    if tasks == 1_000_000:
        # `--warm 2` (AGENTS.md; spec SO-55): two runs per command; the median
        # of two is the higher sample, so the figure errs on the high side.
        base.REPEATS = 2
    suite = harness.Suite("test_check_memory")
    out = os.path.join(harness.OUT, "check-memory")
    tmp = os.path.join(out, "tmp")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(tmp)
    env = harness.base_env()
    env["TMPDIR"] = tmp
    a, b = os.path.join(out, "a.jsonl"), os.path.join(out, "b.jsonl")
    base.write_log(a, 1)
    base.write_log(b, 2)
    print("test_check_memory: host %s %s, %s; %d attempts per log; inputs %d and %d bytes" % (
        platform.system(), platform.release(), platform.machine(), tasks, os.path.getsize(a), os.path.getsize(b)))
    peaks = []
    for name, path in (("a", a), ("b", b)):
        proc, peak = base.measured(["analyse", "--json", path], env)
        suite.equal("analyse %s exits 0" % name, proc.returncode, 0)
        suite.check("analyse %s peak measured" % name, peak is not None, proc.stderr[-300:])
        doc = json.loads(proc.stdout) if proc.returncode == 0 else {}
        suite.equal("analyse %s sees every attempt" % name, (doc.get("result") or {}).get("tasks", {}).get("success"), tasks)
        print("test_check_memory: analyse %s median peak %s %s bytes" % (name, base.KIND, peak))
        peaks.append(peak or 0)
    proc, peak = measured_check(LIMITS + [a, b], env)
    doc = json.loads(proc.stdout) if proc.stdout.endswith(b"\n") else {}
    suite.check("check exits with a verdict (0, 4 or 5) and a whole document",
                proc.returncode in (0, 4, 5) and doc.get("command") == "check", (proc.returncode, proc.stderr[-300:]))
    print("test_check_memory: check median peak %s %s bytes; relative limit %d bytes; budget %d bytes; verdict %s" % (
        base.KIND, peak, max(peaks) + base.ALLOWANCE, BUDGETS[tasks], ((doc.get("result") or {}).get("policy") or {}).get("verdict")))
    suite.check("check median peak at most the larger analyse median peak plus 8 MiB",
                peak is not None and peak <= max(peaks) + base.ALLOWANCE, (peak, peaks))
    suite.check("check median peak within %d MiB" % (BUDGETS[tasks] // MIB), peak is not None and peak <= BUDGETS[tasks], peak)
    suite.equal("no scratch directory left", [n for n in os.listdir(tmp) if n.startswith("bloodpipe-")], [])
    shutil.rmtree(out, ignore_errors=True)
    return suite.finish()


def measured_check(args, env):
    """slice 003's `measured`, which accepts only exit 0, for `check`, whose
    verdicts exit 0, 4 or 5: the last run and the median peak of three runs."""
    import platform as p
    import subprocess
    flag = "-l" if p.system() == "Darwin" else "-v"
    peaks, prints, proc = [], [], None
    for _ in range(base.REPEATS):
        proc = subprocess.run(["/usr/bin/time", flag, harness.binary(), "check", "--json"] + args,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env=env, timeout=3600)
        if proc.returncode not in (0, 4, 5):
            return proc, None
        peaks.append(base.peak_rss(proc.stderr))
        prints.append(base.peak_footprint(proc.stderr))
    print("test_check_memory: check samples %s; peak footprint %s" % (peaks, prints))
    chosen = prints if p.system() == "Darwin" else peaks
    if None in chosen:
        return proc, None
    return proc, sorted(chosen)[base.REPEATS // 2]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
