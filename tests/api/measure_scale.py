#!/usr/bin/env python3
"""Measure `bloodpipe api` at the ceilings of research R9 (task T087; constitution V, X).

For each shape, generates a gen_large.py log at the ceiling (one below the
refusal), runs `bloodpipe api LOG /applications/APP/jobs` and records the
peak resident memory (getrusage of the child), the scratch high-water mark
(the size of TMPDIR, sampled every 50 ms) and the wall time, with the host
record, into tests/.out/scale.md for owner item O3. No figure is published
as a claim: the file is an input to the owner's decision, not a benchmark.

Usage:
    python3 -I tests/api/measure_scale.py [SHAPE[=N] ...]

Without arguments: jobs=100000, stages=100000, executors=100000,
tasks-100k, task-starts=10000000 and task-ends=10000000. Large shapes need
tens of GiB of disk; run on a host that has it.
"""

import json
import os
import platform
import resource
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib  # noqa: E402
import gen_large  # noqa: E402

DEFAULT = ["jobs=100000", "stages=100000", "executors=100000", "tasks-100k", "task-starts=10000000", "task-ends=10000000"]


def dir_bytes(path):
    total = 0
    for base, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.lstat(os.path.join(base, f)).st_size
            except OSError:
                pass
    return total


def app_id(path):
    with open(path, "rb") as f:
        for _ in range(100):
            line = f.readline()
            if line.startswith(b'{"Event":"SparkListenerApplicationStart"'):
                return json.loads(line)["App ID"]
    raise SystemExit("no application start in %s" % path)


def measure(log, tmp):
    high = [0]
    done = threading.Event()

    def sample():
        while not done.is_set():
            high[0] = max(high[0], dir_bytes(tmp))
            time.sleep(0.05)

    t = threading.Thread(target=sample)
    t.start()
    start = time.monotonic()
    proc = subprocess.Popen([lib.binary(), "api", log, "/applications/%s/jobs" % app_id(log)], stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, env=lib.base_env({"TMPDIR": tmp}), cwd=lib.ROOT)
    _pid, status, usage = os.wait4(proc.pid, 0)
    wall = time.monotonic() - start
    done.set()
    t.join()
    err = proc.stderr.read()
    rss = usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024)
    return os.waitstatus_to_exitcode(status), rss, high[0], wall, err


def main(argv):
    lib.binary()
    shapes = argv or DEFAULT
    rows = []
    for spec in shapes:
        shape, _, n = spec.partition("=")
        path = gen_large.generate(shape, int(n) if n else None)
        size = os.path.getsize(path)
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as tmp:
            code, rss, high, wall, err = measure(path, tmp)
        rows.append((spec, size, code, rss, high, wall, err.decode(errors="replace").strip()))
        print("%-24s exit %d, peak RSS %.1f MiB, scratch %.1f MiB, %.1f s" % (spec, code, rss / 2**20, high / 2**20, wall))
        if shape != "tasks-100k":
            os.remove(path)
    os.makedirs(lib.OUT, exist_ok=True)
    out = os.path.join(lib.OUT, "scale.md")
    with open(out, "w") as f:
        f.write("# `bloodpipe api` at the research R9 ceilings\n\n")
        f.write("Host: %s %s, %s, Python %s. Recorded for owner item O3; not a published figure.\n\n"
                % (platform.system(), platform.machine(), platform.platform(), platform.python_version()))
        f.write("| Shape | Log bytes | Exit | Peak RSS (MiB) | Scratch high-water (MiB) | Wall (s) | stderr |\n")
        f.write("| --- | --- | --- | --- | --- | --- | --- |\n")
        for spec, size, code, rss, high, wall, err in rows:
            f.write("| `%s` | %d | %d | %.1f | %.1f | %.1f | %s |\n" % (spec, size, code, rss / 2**20, high / 2**20, wall, err or "none"))
    print("wrote %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
