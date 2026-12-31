#!/usr/bin/env python3
"""Memory discipline of `diff` (slice 003 spec LIM-05, SO-23; constitution X).

Writes into tests/.out/ two synthetic logs of 100,000 terminal task attempts
each (one stage attempt per 1,000 tasks, every attempt timed and measured,
distinct seeds), then measures peak memory with /usr/bin/time (-l on macOS,
-v on Linux) for `analyse --json` on each and `diff --json` on the pair,
three times each, and takes each command's median (constitution X). The
memory compared is the maximum resident set on Linux and the peak physical
footprint on macOS: on macOS 15 the resident set also counts 35 to 55 MB of
pages the allocator has freed and marked reusable, which the footprint
leaves out (oracle OQ-36); both are printed for every sample. Because the
baseline's store is released before the candidate is opened, the median
`diff` peak must be at most the larger median `analyse` peak plus 8 MiB.
Every exit must be 0 and no `bloodpipe-*` directory may remain under the
test TMPDIR. Every measurement is printed with the host.
"""

import json
import os
import platform
import random
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

import harness  # noqa: E402

TASKS = 100_000
PER_STAGE = 1_000
ALLOWANCE = 8 * 1024 ** 2
REPEATS = 3
KIND = "footprint" if platform.system() == "Darwin" else "resident"


def write_log(path, seed):
    rng = random.Random(seed)
    stages = TASKS // PER_STAGE
    with open(path, "w", encoding="utf-8") as f:
        f.write('{"Event":"SparkListenerApplicationStart","App ID":"app-mem-%d","Timestamp":1000}\n' % seed)
        f.write('{"Event":"SparkListenerJobStart","Job ID":0,"Submission Time":1001,"Stage IDs":[%s]}\n'
                % ",".join(str(s) for s in range(stages)))
        task = 0
        clock = 2000
        for s in range(stages):
            info = '"Stage ID":%d,"Stage Attempt ID":0,"Submission Time":%d' % (s, clock)
            f.write('{"Event":"SparkListenerStageSubmitted","Stage Info":{%s}}\n' % info)
            end = clock
            for i in range(PER_STAGE):
                launch = clock + rng.randrange(0, 50)
                dur = 10 + rng.randrange(0, 500)
                end = max(end, launch + dur)
                ti = '"Task ID":%d,"Index":%d,"Attempt":0,"Launch Time":%d' % (task, i, launch)
                f.write('{"Event":"SparkListenerTaskStart","Stage ID":%d,"Stage Attempt ID":0,"Task Info":{%s}}\n'
                        % (s, ti))
                metrics = ('"Executor Deserialize Time":%d,"Executor Deserialize CPU Time":%d,"Executor Run Time":%d,'
                           '"Executor CPU Time":%d,"Result Size":%d,"JVM GC Time":%d,"Result Serialization Time":0,'
                           '"Memory Bytes Spilled":0,"Disk Bytes Spilled":%d,"Peak Execution Memory":%d,'
                           '"Shuffle Read Metrics":{"Remote Blocks Fetched":1,"Local Blocks Fetched":1,'
                           '"Fetch Wait Time":%d,"Remote Bytes Read":%d,"Remote Bytes Read To Disk":0,'
                           '"Local Bytes Read":%d,"Total Records Read":%d},'
                           '"Shuffle Write Metrics":{"Shuffle Bytes Written":%d,"Shuffle Write Time":%d,'
                           '"Shuffle Records Written":%d},"Input Metrics":{"Bytes Read":%d,"Records Read":%d},'
                           '"Output Metrics":{"Bytes Written":0,"Records Written":0}') % (
                    rng.randrange(1, 20), rng.randrange(10 ** 5, 10 ** 7), dur - 5, rng.randrange(10 ** 6, 10 ** 9),
                    rng.randrange(1000, 5000), rng.randrange(0, 20), rng.randrange(0, 2) * 4096,
                    rng.randrange(0, 10 ** 7), rng.randrange(0, 10), rng.randrange(0, 10 ** 6),
                    rng.randrange(0, 10 ** 6), rng.randrange(0, 10 ** 4), rng.randrange(0, 10 ** 6),
                    rng.randrange(10 ** 5, 10 ** 7), rng.randrange(0, 10 ** 4), rng.randrange(0, 10 ** 7),
                    rng.randrange(0, 10 ** 4))
                f.write('{"Event":"SparkListenerTaskEnd","Stage ID":%d,"Stage Attempt ID":0,'
                        '"Task End Reason":{"Reason":"Success"},"Task Info":{%s,"Finish Time":%d,'
                        '"Speculative":false,"Getting Result Time":0},"Task Metrics":{%s}}\n'
                        % (s, ti, launch + dur, metrics))
                task += 1
            f.write('{"Event":"SparkListenerStageCompleted","Stage Info":{%s,"Completion Time":%d}}\n' % (info, end))
            clock = end + 10
        f.write('{"Event":"SparkListenerJobEnd","Job ID":0,"Completion Time":%d,'
                '"Job Result":{"Result":"JobSucceeded"}}\n' % clock)
        f.write('{"Event":"SparkListenerApplicationEnd","Timestamp":%d}\n' % (clock + 1))


def peak_rss(stderr):
    text = stderr.decode("utf-8", "replace")
    if platform.system() == "Darwin":
        m = re.search(r"(\d+)\s+maximum resident set size", text)
        return int(m.group(1)) if m else None
    m = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", text)
    return int(m.group(1)) * 1024 if m else None


def peak_footprint(stderr):
    """macOS only: the kernel's peak physical footprint, which leaves out pages
    the allocator has freed and marked reusable; printed beside RSS."""
    m = re.search(r"(\d+)\s+peak memory footprint", stderr.decode("utf-8", "replace"))
    return int(m.group(1)) if m else None


def measured(args, env):
    """The last run and the median peak of REPEATS runs, printing every sample."""
    flag = "-l" if platform.system() == "Darwin" else "-v"
    peaks, prints, proc = [], [], None
    for _ in range(REPEATS):
        proc = subprocess.run(["/usr/bin/time", flag, harness.binary()] + args, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=1800)
        if proc.returncode != 0:
            return proc, None
        peaks.append(peak_rss(proc.stderr))
        prints.append(peak_footprint(proc.stderr))
    print("test_diff_memory: %s samples %s; peak footprint %s" % (args[0], peaks, prints))
    chosen = prints if platform.system() == "Darwin" else peaks
    if None in chosen:
        return proc, None
    return proc, sorted(chosen)[REPEATS // 2]


def main():
    suite = harness.Suite("test_diff_memory")
    out = os.path.join(harness.OUT, "diff-memory")
    tmp = os.path.join(out, "tmp")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(tmp)
    env = harness.base_env()
    env["TMPDIR"] = tmp
    a, b = os.path.join(out, "a.jsonl"), os.path.join(out, "b.jsonl")
    write_log(a, 1)
    write_log(b, 2)
    print("test_diff_memory: host %s %s, %s; inputs %d and %d bytes" % (
        platform.system(), platform.release(), platform.machine(), os.path.getsize(a), os.path.getsize(b)))
    peaks = []
    for name, path in (("a", a), ("b", b)):
        proc, peak = measured(["analyse", "--json", path], env)
        suite.equal("analyse %s exits 0" % name, proc.returncode, 0)
        suite.check("analyse %s peak measured" % name, peak is not None, proc.stderr[-300:])
        doc = json.loads(proc.stdout) if proc.returncode == 0 else {}
        suite.equal("analyse %s sees every attempt" % name, (doc.get("result") or {}).get("tasks", {}).get("success"), TASKS)
        print("test_diff_memory: analyse %s median peak %s %s bytes" % (name, KIND, peak))
        peaks.append(peak or 0)
    proc, peak = measured(["diff", "--json", a, b], env)
    suite.equal("diff exits 0", proc.returncode, 0)
    print("test_diff_memory: diff median peak %s %s bytes; limit %d bytes" % (KIND, peak, max(peaks) + ALLOWANCE))
    suite.check("diff median peak at most the larger analyse median peak plus 8 MiB",
                peak is not None and peak <= max(peaks) + ALLOWANCE, (peak, peaks))
    suite.equal("no scratch directory left", [n for n in os.listdir(tmp) if n.startswith("bloodpipe-")], [])
    shutil.rmtree(out, ignore_errors=True)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
