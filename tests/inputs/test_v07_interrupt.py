#!/usr/bin/env python3
"""An interrupt while an input is read, in every form (slice 004 task T027; SEC-01, SEC-02; brief V07).

Every command reads the 100,000-task log of tests/api/gen_large.py (about
95 MB decoded) as plain, Zstandard, Snappy, LZF, gzip, a two-segment
rolling set, a Databricks log, an EMR log and a ZIP holding one stored
member, built by tests/lib/v07_inputs.py, which explains why LZ4 is left
out. `api` and `serve` refuse a gzip log by its name, before reading it,
so only `analyse` and `diff` read that form. The reading layer polls the
signal watcher every 8 MiB of decoded lines, whatever the codec, and in
the ZIP branch every 64 MiB of stored bytes (source/reading.blood); before
this test, only plain and Zstandard inputs reached those polls.

Each command first runs uninterrupted and must succeed. Then it runs again
and receives SIGINT while it holds its input open (tests/lib/openfiles.py):
the process is stopped (SIGSTOP) at such a moment, signalled and resumed,
so the signal is pending when it next polls (for `serve`, during its load).
Each interrupted run must stop with exit 130, the registry's INTERRUPTED
line, nothing on stdout, and no scratch left.

Usage:
    python3 -I tests/inputs/test_v07_interrupt.py
"""

import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(TESTS, "lib"))
sys.path.insert(0, os.path.join(TESTS, "api"))
import harness  # noqa: E402
import gen_large  # noqa: E402
import v07_inputs  # noqa: E402
import openfiles  # noqa: E402

INT_ANALYSE = b"bloodpipe: INTERRUPTED: Interrupted; no report was written.\n"
INT_API = b"bloodpipe: INTERRUPTED: Interrupted; no answer was written.\n"
INT_SERVE = b"bloodpipe: INTERRUPTED: Interrupted; the server stopped.\n"


def free_port():
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def timed(argv, tmp):
    """One uninterrupted run: its duration and exit status (serve: the time until it listens)."""
    env = dict(harness.base_env(), TMPDIR=tmp)
    t0 = time.monotonic()
    p = subprocess.Popen([harness.binary()] + argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.PIPE, env=env)
    if argv[0] == "serve":
        while True:
            line = p.stderr.readline()
            if not line or line.startswith(b"bloodpipe: serving "):
                break
        d = time.monotonic() - t0
        p.send_signal(signal.SIGTERM)
        p.communicate(timeout=60)
        return d, 0 if line.startswith(b"bloodpipe: serving ") else p.returncode
    p.communicate(timeout=600)
    return time.monotonic() - t0, p.returncode


def interrupted(argv, tmp, line, fails, label, held):
    """Runs argv uninterrupted (it must succeed), then again, stopped at a moment it holds `held` open,
    sent SIGINT and resumed, and checks the stop."""
    d, code = timed(argv, tmp)
    if code != 0:
        fails.append("%s: the uninterrupted run exits %s" % (label, code))
        return
    env = dict(harness.base_env(), TMPDIR=tmp)
    p = subprocess.Popen([harness.binary()] + argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, env=env)
    # The signal arrives while the run holds its input open: it is stopped at such a moment, signalled
    # and resumed. A process that is merely alive may not have opened its input yet, or may have closed it.
    if not openfiles.stop_while_reading(p, held):
        p.communicate()
        fails.append("%s: never caught holding its input open (exit %s)" % (label, p.returncode))
        return
    p.send_signal(signal.SIGINT)
    p.send_signal(signal.SIGCONT)
    out, err = p.communicate(timeout=120)
    if p.returncode != 130 or out != b"" or not err.endswith(line):
        fails.append("%s: exit %s, stdout %d bytes, stderr %r" % (label, p.returncode, len(out), err[-300:]))
    left = os.listdir(tmp)
    if left:
        fails.append("%s: scratch left: %r" % (label, left))
    print("%s: uninterrupted %.2f s; SIGINT while reading gives exit %s" % (label, d, p.returncode))


def main():
    harness.binary()
    out = os.path.join(harness.OUT, "v07-interrupt")
    os.makedirs(out, exist_ok=True)
    log = os.path.join(gen_large.OUT, "local-large-tasks-100k")
    if not os.path.exists(log):
        gen_large.generate("tasks-100k")
    app, paths = v07_inputs.build(log, os.path.join(out, "in"))
    fails = []
    for form, path in paths.items():
        cases = [
            ("analyse, " + form, ["analyse", "--json", "--", path], INT_ANALYSE),
            ("diff, " + form, ["diff", "--json", "--", path, path], INT_ANALYSE),
            ("api, " + form, ["api", path, "/applications/%s/jobs" % app], INT_API),
            ("serve, %s, during load" % form, ["serve", "--port", str(free_port()), "--", path], INT_SERVE),
        ]
        if form in v07_inputs.NOT_READ_BY_SHS:
            cases = cases[:2]
        for label, argv, line in cases:
            tmp = tempfile.mkdtemp(prefix="v07i-", dir=out)
            try:
                interrupted(argv, tmp, line, fails, label, path)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
    shutil.rmtree(os.path.join(out, "in"), ignore_errors=True)
    for f in fails:
        print("FAIL " + f)
    if fails:
        return 1
    print("ok: every command stops on SIGINT while reading every form, with no scratch left")
    return 0


if __name__ == "__main__":
    sys.exit(main())
