#!/usr/bin/env python3
"""Memory of `bloodpipe tui` (specs/006-tui task T028; TMEM-01, TMEM-02;
TSO-05; research R6; docs/blood-upstream.md).

The measure is the peak physical footprint on macOS (`/usr/bin/time -l`,
"peak memory footprint", which counts compressed memory) and the maximum
resident set on Linux (`-v`), as tests/limits/test_diff_memory.py measures
`diff`. Every sample is printed with the host.

- TMEM-01: at the 100,000 stage-attempt ceiling, the 100,000 job ceiling and
  on 100,000 task attempts, the median peak of three `tui` sessions (opened
  under a PTY, drawn once, quit) is at most the median peak of three
  `analyse --json` runs on the same input plus 32 MiB, and never above
  1.5 GiB.
- TMEM-02: at the stage-attempt ceiling, a session of 10,000 keys cycling
  through movement, sorts, the filter and every view raises the peak by at
  most 4 MiB over a session of 10 keys, because Blood's allocator never
  returns freed memory and a per-key allocation that grew would show here.
- `--heavy` adds the 10,000,000 task-attempt ceiling (TMEM-01 only), which
  takes minutes and gigabytes of scratch; it is run by hand when the machine
  is quiet and recorded in ADR 0014.

Usage:
    python3 -I tests/tui/test_memory.py [--heavy]
"""

import os
import platform
import random
import shutil
import statistics
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "limits"))

import tuilib  # noqa: E402
from tuilib import harness, ptysession  # noqa: E402
import test_ceilings as ceilings  # noqa: E402
import test_diff_memory as dm  # noqa: E402

REPEATS = 3
ALLOWANCE = 32 * 1024 ** 2
BUDGET = 1536 * 1024 ** 2
GROWTH = 4 * 1024 ** 2
DARWIN = platform.system() == "Darwin"
FLAG = "-l" if DARWIN else "-v"
KIND = "footprint" if DARWIN else "resident"
# One cycle of keys; w and ? switch views directly, one Esc returns to the
# list, and it is followed by a pause so the next key is not read as Alt.
CYCLE = ["j", "j", "k", "pgdn", "pgup", "s", "f", "G", "g", "enter", "j", "pgdn", "G", "w", "?", "esc"]


def peak(text_bytes):
    return dm.peak_footprint(text_bytes) if DARWIN else dm.peak_rss(text_bytes)


def analyse_peak(path, env):
    samples = []
    for _ in range(REPEATS):
        p = subprocess.run(["/usr/bin/time", FLAG, harness.binary(), "analyse", "--json", path], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=env, timeout=7200)
        if p.returncode not in (0, 4):
            return None, samples
        samples.append(peak(p.stderr))
    return (None if None in samples else statistics.median(samples)), samples


def tui_peak(path, env, keys):
    """The peak of one session: drawn, `keys` pressed, quit; with its exit."""
    s = ptysession.Session(["/usr/bin/time", FLAG, harness.binary(), "tui", "--", path], 120, 40, env=env)
    if not s.wait_text("Coverage: ", 7200):
        s.finish(5)
        return None, {"not drawn": s.raw[-300:]}
    sent = 0
    want = {"enter": "Slowest retained tasks", "w": "Warnings: ", "?": "  Ctrl-C         quit (exit 130)"}
    seen = set()
    while sent < keys:
        for k in CYCLE:
            if sent >= keys:
                break
            s.press(k, gap=0.001)
            sent += 1
            if k == "esc":
                s.pump(0.08)
            if k in want and k not in seen and s.wait_text(want[k], 5):
                seen.add(k)
    s.settle(0.3)
    s.press("q")
    r = s.finish(600)
    r["visited"] = keys < len(CYCLE) or seen == set(want)
    return peak(s.raw), r


def tui_peaks(path, env, keys):
    samples, results = [], []
    for _ in range(REPEATS):
        p, r = tui_peak(path, env, keys)
        samples.append(p)
        results.append(r)
    ok = None not in samples and all(r.get("exit") in (0, 4) and r.get("visited") for r in results)
    return (statistics.median(samples) if ok else None), samples, results


def write_stage_ceiling(path, n=100_000, seed=14):
    """n stage attempts, each with one measured task end; every 13th failed."""
    rng = random.Random(seed)
    with open(path, "w", encoding="utf-8") as f:
        f.write('{"Event":"SparkListenerApplicationStart","App ID":"app-tui-mem","Timestamp":1000}\n')
        f.write('{"Event":"SparkListenerJobStart","Job ID":0,"Submission Time":1001,"Stage IDs":[]}\n')
        for st in range(n):
            info = '"Stage ID":%d,"Stage Attempt ID":0,"Submission Time":2000' % st
            f.write('{"Event":"SparkListenerStageSubmitted","Stage Info":{%s}}\n' % info)
            f.write('{"Event":"SparkListenerTaskEnd","Stage ID":%d,"Stage Attempt ID":0,"Task End Reason":{"Reason":"Success"},'
                    '"Task Info":{"Task ID":%d,"Index":0,"Attempt":0,"Launch Time":2000,"Finish Time":%d,"Speculative":false},'
                    '"Task Metrics":{"Executor Run Time":5,"JVM GC Time":0,"Peak Execution Memory":0,"Memory Bytes Spilled":0,'
                    '"Disk Bytes Spilled":%d,"Shuffle Read Metrics":{"Remote Bytes Read":%d,"Local Bytes Read":%d},'
                    '"Shuffle Write Metrics":{"Shuffle Bytes Written":0},"Input Metrics":{"Bytes Read":0}}}\n'
                    % (st, st, 2000 + rng.randrange(1, 5000), rng.choice([0, 4096, 1 << 30]), rng.randrange(0, 1 << 40),
                       rng.randrange(0, 1 << 20)))
            failure = ',"Failure Reason":"synthetic"' if st % 13 == 0 else ""
            f.write('{"Event":"SparkListenerStageCompleted","Stage Info":{%s,"Completion Time":%d%s}}\n'
                    % (info, 2000 + rng.randrange(1, 100000), failure))
        f.write('{"Event":"SparkListenerJobEnd","Job ID":0,"Completion Time":200000,"Job Result":{"Result":"JobSucceeded"}}\n')
        f.write('{"Event":"SparkListenerApplicationEnd","Timestamp":300000}\n')


def write_tasks(path, n, per_stage, seed=10):
    """n measured, successful task ends in stages of per_stage, with no task
    starts, streamed so the generator's memory stays small."""
    rng = random.Random(seed)
    stages = n // per_stage
    with open(path, "w", encoding="utf-8") as f:
        f.write('{"Event":"SparkListenerApplicationStart","App ID":"app-tui-heavy","Timestamp":1000}\n')
        f.write('{"Event":"SparkListenerJobStart","Job ID":0,"Submission Time":1001,"Stage IDs":[]}\n')
        task = 0
        for st in range(stages):
            info = '"Stage ID":%d,"Stage Attempt ID":0,"Submission Time":2000' % st
            f.write('{"Event":"SparkListenerStageSubmitted","Stage Info":{%s}}\n' % info)
            chunk = []
            for i in range(per_stage):
                chunk.append('{"Event":"SparkListenerTaskEnd","Stage ID":%d,"Stage Attempt ID":0,"Task End Reason":{"Reason":"Success"},'
                             '"Task Info":{"Task ID":%d,"Index":%d,"Attempt":0,"Launch Time":2000,"Finish Time":%d,"Speculative":false},'
                             '"Task Metrics":{"Executor Run Time":5,"JVM GC Time":0,"Peak Execution Memory":0,"Memory Bytes Spilled":0,'
                             '"Disk Bytes Spilled":0,"Shuffle Read Metrics":{"Remote Bytes Read":%d,"Local Bytes Read":0},'
                             '"Shuffle Write Metrics":{"Shuffle Bytes Written":0},"Input Metrics":{"Bytes Read":0}}}\n'
                             % (st, task, i, 2000 + rng.randrange(1, 5000), rng.randrange(0, 1 << 20)))
                task += 1
            f.write("".join(chunk))
            f.write('{"Event":"SparkListenerStageCompleted","Stage Info":{%s,"Completion Time":9000}}\n' % info)
        f.write('{"Event":"SparkListenerJobEnd","Job ID":0,"Completion Time":9001,"Job Result":{"Result":"JobSucceeded"}}\n')
        f.write('{"Event":"SparkListenerApplicationEnd","Timestamp":9002}\n')


def mib(x):
    return "n/a" if x is None else "%.1f MiB" % (x / 1024 ** 2)


def main():
    heavy = "--heavy" in sys.argv[1:]
    suite = harness.Suite("tui/test_memory")
    out = os.path.join(tuilib.OUT, "memory")
    tmp = os.path.join(out, "tmp")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(tmp)
    env = tuilib.env(TMPDIR=tmp)
    # A control run with macOS libmalloc's large-block cache off (ADR 0014,
    # the 10,000,000 re-check): `MallocLargeCache=0 tests/tui/test_memory.py`.
    if os.environ.get("MallocLargeCache") is not None:
        env["MallocLargeCache"] = os.environ["MallocLargeCache"]
    print("tui/test_memory: MallocLargeCache=%s" % env.get("MallocLargeCache", "(unset)"))
    load = os.getloadavg()[0] if hasattr(os, "getloadavg") else None
    print("tui/test_memory: host %s %s, %s, load %s, %s" % (platform.system(), platform.machine(), platform.platform(),
                                                             load, time.strftime("%Y-%m-%d %H:%M:%S")))
    stages = os.path.join(out, "stages-100k.jsonl")
    write_stage_ceiling(stages)
    jobs = os.path.join(out, "jobs-100k.jsonl")
    ceilings.write_log(jobs, ceilings.CEILING, 0)
    tasks = os.path.join(out, "tasks-100k.jsonl")
    dm.write_log(tasks, 1)
    inputs = [("100,000 stage attempts", stages), ("100,000 jobs", jobs), ("100,000 task attempts", tasks)]
    if heavy:
        big = os.path.join(out, "tasks-10m.jsonl")
        write_tasks(big, 10_000_000, 1_000)
        inputs.append(("10,000,000 task attempts", big))
    for label, path in inputs:
        a, a_samples = analyse_peak(path, env)
        t, t_samples, results = tui_peaks(path, env, 0)
        print("tui/test_memory: %s: analyse %s samples %s; tui %s samples %s" % (label, KIND, a_samples, KIND, t_samples))
        suite.check("%s: measured" % label, a is not None and t is not None, (a_samples, t_samples, results))
        if a is None or t is None:
            continue
        suite.check("%s: tui %s at most analyse %s + 32 MiB" % (label, mib(t), mib(a)), t <= a + ALLOWANCE, (t, a))
        suite.check("%s: tui under 1.5 GiB" % label, t <= BUDGET, t)
        suite.equal("%s: no scratch left" % label, [n for n in os.listdir(tmp) if n.startswith("bloodpipe-")], [])
    few, few_samples, _ = tui_peaks(stages, env, 10)
    many, many_samples, many_results = tui_peaks(stages, env, 10_000)
    print("tui/test_memory: 10 keys %s samples %s; 10,000 keys samples %s" % (KIND, few_samples, many_samples))
    suite.check("10 and 10,000 keys measured", few is not None and many is not None, many_results)
    if few is not None and many is not None:
        suite.check("10,000 keys add at most 4 MiB: %s against %s" % (mib(many), mib(few)), many <= few + GROWTH, (many, few))
    shutil.rmtree(out, ignore_errors=True)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
