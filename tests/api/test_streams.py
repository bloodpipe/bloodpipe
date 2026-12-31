#!/usr/bin/env python3
"""`bloodpipe api` streams under failure (task T055; API-12, API-14; scenario 10).

- Jersey's 404: stdout `\\n`, the fixed note, exit 2.
- `/logs` on a large log, read slowly through a pipe while the input is
  replaced: exit 3 with the answer-phase INPUT_CHANGED line and a truncated
  ZIP that no reader accepts.
- A closed pipe: OUTPUT_FAILED, exit 1.
- SIGINT during load and during writing: INTERRUPTED, exit 130, with the
  phase's message, and no scratch directory left.
- stderr never holds anything but registry lines and the Jersey note.

Oracle: specs/001b-api/contracts/registry.md and contracts/cli.md.

Usage:
    python3 -I tests/api/test_streams.py
"""

import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib  # noqa: E402
import gen_large  # noqa: E402

LINE_CHANGED = b"bloodpipe: INPUT_CHANGED: The input changed after it was loaded; the archive is incomplete.\n"
LINE_OUTPUT = b"bloodpipe: OUTPUT_FAILED: The answer could not be written.\n"
LINE_INT_LOAD = b"bloodpipe: INTERRUPTED: Interrupted; no answer was written.\n"
LINE_INT_ANSWER = b"bloodpipe: INTERRUPTED: Interrupted; the answer is incomplete.\n"


def large():
    path = os.path.join(gen_large.OUT, "local-large-tasks-100k")
    if not os.path.exists(path):
        gen_large.generate("tasks-100k")
    return path


def app_id(path):
    with open(path, "rb") as f:
        for line in f:
            if line.startswith(b'{"Event":"SparkListenerApplicationStart"'):
                return json.loads(line)["App ID"]
    raise SystemExit("no application start in %s" % path)


def spawn(args, env):
    return subprocess.Popen([lib.binary(), "api"] + args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, env=env, cwd=lib.ROOT)


def first_bytes(proc, n=1):
    got = b""
    while len(got) < n:
        chunk = proc.stdout.read1(65536) if hasattr(proc.stdout, "read1") else proc.stdout.read(1)
        if not chunk:
            break
        got += chunk
    return got


def main():
    lib.binary()
    failures = []

    def expect(cond, what):
        if not cond:
            failures.append(what)

    big = large()
    app = "/applications/%s" % app_id(big)
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
        tmp = os.path.join(d, "tmp")
        os.mkdir(tmp)
        env = lib.base_env({"TMPDIR": tmp})

        r = lib.api([big, app + "/stages/abc"], env=env)
        expect(r.code == 2 and r.out == b"\n" and r.err == lib.JERSEY_NOTE, "Jersey 404: %r" % r)

        # /logs while the input is replaced.
        log = os.path.join(d, "events")
        shutil.copyfile(big, log)
        p = spawn([log, app + "/logs"], env)
        head = first_bytes(p, 4)
        repl = log + ".new"
        shutil.copyfile(big, repl)
        with open(repl, "ab") as f:
            f.write(b"\n")
        os.replace(repl, log)
        rest = p.stdout.read()
        err = p.stderr.read()
        code = p.wait()
        body = head + rest
        try:
            zipfile.ZipFile(io.BytesIO(body)).testzip()
            readable = True
        except zipfile.BadZipFile:
            readable = False
        expect(head.startswith(b"PK"), "the archive started before the change: %r" % head[:8])
        expect(code == 3 and err == LINE_CHANGED and not readable, "replaced input: exit %s, %r, readable %s" % (code, err, readable))

        # A closed pipe.
        p = spawn([big, app + "/stages/0/0/taskList?length=100000"], env)
        first_bytes(p, 1)
        p.stdout.close()
        err = p.stderr.read()
        code = p.wait()
        expect(code == 1 and err == LINE_OUTPUT, "closed pipe: exit %s, %r" % (code, err))

        # SIGINT during load.
        p = spawn([big, app + "/jobs"], env)
        time.sleep(0.3)
        p.send_signal(signal.SIGINT)
        out, err = p.communicate()
        code = p.wait()
        expect(code == 130 and out == b"" and err == LINE_INT_LOAD, "SIGINT at load: exit %s, %r" % (code, err))
        expect(os.listdir(tmp) == [], "scratch left after SIGINT at load: %r" % os.listdir(tmp))

        # SIGINT while writing: the reader stops reading, so api waits in its
        # write loop with the body incomplete.
        p = spawn([big, app + "/stages/0/0/taskList?length=100000"], env)
        first_bytes(p, 1)
        p.send_signal(signal.SIGINT)
        out, err = p.communicate()
        code = p.wait()
        expect(code == 130 and err == LINE_INT_ANSWER, "SIGINT while writing: exit %s, %r" % (code, err))
        expect(os.listdir(tmp) == [], "scratch left after SIGINT while writing: %r" % os.listdir(tmp))

    for f in failures:
        print("FAIL " + f)
    if failures:
        return 1
    print("ok streams end with the registry's codes, exits and messages")
    return 0


if __name__ == "__main__":
    sys.exit(main())
