#!/usr/bin/env python3
"""Disk full at command level (slice 004 task T027; SEC-01, SEC-02; brief V07).

Each command runs with TMPDIR on a 4 MiB file system of its own, so its
scratch writes fail with ENOSPC (store/scratch.blood maps ENOSPC and EDQUOT
to RESOURCE_LIMIT). The store unit tests inject ENOSPC; this test makes the
disk really full, through the commands, for every form of
tests/lib/v07_inputs.py (gzip through `analyse` and `diff` only: `api` and
`serve` refuse it by its name, before any scratch).

- analyse and diff read a 300,000-task log, past the 262,144-record spill
  buffer, so they must spill.
- api and serve read the 100,000-task log, whose catalogue is written to
  scratch (about 29 MiB).

Every run must end with exit 6 and RESOURCE_LIMIT (analyse and diff: the
registry line on stderr, or the JSON error envelope on stdout with --json;
api and serve: the registry line on stderr and nothing on stdout), and leave
the small file system empty. serve must stop rather than listen.

The file system is a RAM disk on macOS (`hdiutil` and `diskutil`, no
privileges needed) and a tmpfs on Linux (`sudo -n mount`, as on GitHub's
runners). If neither can be made, the test fails rather than skips.

Usage:
    python3 -I tests/limits/test_v07_disk_full.py
"""

import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(TESTS, "lib"))
sys.path.insert(0, os.path.join(TESTS, "api"))
import harness  # noqa: E402
import gen_large  # noqa: E402
import v07_inputs  # noqa: E402

SIZE_MIB = 4


class SmallDisk:
    def __init__(self, path):
        self.path, self.dev = path, None
        os.makedirs(path, exist_ok=True)
        if sys.platform == "darwin":
            out = subprocess.run(["hdiutil", "attach", "-nomount", "ram://%d" % (SIZE_MIB * 2048)],
                                 capture_output=True, text=True, check=True).stdout
            self.dev = out.split()[0]
            subprocess.run(["newfs_hfs", "-v", "V07FULL", self.dev], check=True, capture_output=True)
            subprocess.run(["diskutil", "mount", "-mountPoint", path, self.dev], check=True, capture_output=True)
        else:
            subprocess.run(["sudo", "-n", "mount", "-t", "tmpfs", "-o", "size=%dm,mode=1777" % SIZE_MIB, "tmpfs", path],
                           check=True, capture_output=True)

    def entries(self):
        return sorted(n for n in os.listdir(self.path) if not n.startswith(".") or n.startswith(".bloodpipe"))

    def close(self):
        if sys.platform == "darwin":
            subprocess.run(["diskutil", "unmount", "force", self.path], capture_output=True)
            subprocess.run(["hdiutil", "detach", "-force", self.dev], capture_output=True)
        else:
            subprocess.run(["sudo", "-n", "umount", self.path], capture_output=True)


def forms(out, log):
    """The log in every form of tests/lib/v07_inputs.py, as (label, PATH) pairs."""
    _, paths = v07_inputs.build(log, os.path.join(out, "in-" + os.path.basename(log)))
    return list(paths.items())


def app_of(log):
    with open(log, "rb") as f:
        for line in f:
            if line.startswith(b'{"Event":"SparkListenerApplicationStart"'):
                return json.loads(line)["App ID"]


def free_port():
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def main():
    harness.binary()
    out = os.path.join(harness.OUT, "v07-disk-full")
    os.makedirs(out, exist_ok=True)
    big = os.path.join(gen_large.OUT, "local-large-task-ends-300000")
    if not os.path.exists(big):
        gen_large.generate("task-ends", 300_000)
    mid = os.path.join(gen_large.OUT, "local-large-tasks-100k")
    if not os.path.exists(mid):
        gen_large.generate("tasks-100k")
    small = harness.vector_input("baseline-b")
    fails = []
    # Control: with room for scratch, the same inputs succeed, so the failure below is the full disk's.
    for label, argv in [("analyse, plain, room to spare", ["analyse", "--", big]),
                        ("api, plain, room to spare", ["api", mid, "/applications/%s/jobs" % app_of(mid)])]:
        p = subprocess.run([harness.binary()] + argv, stdin=subprocess.DEVNULL, capture_output=True,
                           env=harness.base_env(), timeout=600)
        if p.returncode != 0:
            fails.append("%s: exit %s, %r" % (label, p.returncode, p.stderr[-300:]))
    try:
        disk = SmallDisk(os.path.join(out, "small"))
    except (OSError, subprocess.CalledProcessError) as e:
        print("FAIL: no small file system could be made: %r" % (e,))
        return 1
    try:
        env = dict(harness.base_env(), TMPDIR=disk.path)
        mid_app = app_of(mid)
        runs = []
        for label, path in forms(out, big):
            runs.append(("analyse, " + label, ["analyse", "--", path]))
            runs.append(("analyse --json, " + label, ["analyse", "--json", "--", path]))
            runs.append(("diff, " + label, ["diff", "--", path, small]))
        for label, path in forms(out, mid):
            if label in v07_inputs.NOT_READ_BY_SHS:
                continue
            runs.append(("api, " + label, ["api", path, "/applications/%s/jobs" % mid_app]))
            runs.append(("serve, " + label, ["serve", "--port", str(free_port()), "--", path]))
        for label, argv in runs:
            try:
                p = subprocess.run([harness.binary()] + argv, stdin=subprocess.DEVNULL, capture_output=True,
                                   env=env, timeout=600)
            except subprocess.TimeoutExpired:
                fails.append("%s: still running after 600 s (serve listening?)" % label)
                continue
            err_ok = p.stderr.startswith(b"bloodpipe: ") and b"RESOURCE_LIMIT: " in p.stderr
            if "--json" in argv:
                try:
                    doc = json.loads(p.stdout)
                except ValueError:
                    doc = {}
                out_ok = (doc.get("error") or {}).get("code") == "RESOURCE_LIMIT" or (err_ok and p.stdout == b"")
            else:
                out_ok = p.stdout == b"" and err_ok
            if p.returncode != 6 or not out_ok:
                fails.append("%s: exit %s, stdout %r, stderr %r" % (label, p.returncode, p.stdout[:200], p.stderr[-300:]))
            left = disk.entries()
            if left:
                fails.append("%s: left on the full disk: %r" % (label, left))
                for n in left:
                    q = os.path.join(disk.path, n)
                    shutil.rmtree(q, ignore_errors=True) if os.path.isdir(q) else os.remove(q)
            print("%s: exit %s" % (label, p.returncode))
    finally:
        disk.close()
    for f in fails:
        print("FAIL " + f)
    if fails:
        return 1
    print("ok: every command ends with RESOURCE_LIMIT on a full disk and leaves nothing on it")
    return 0


if __name__ == "__main__":
    sys.exit(main())
