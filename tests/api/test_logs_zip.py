#!/usr/bin/env python3
"""The `/logs` archive read by independent ZIP readers (task T057; API-15).

For a small log and the same log under a non-ASCII file name, `bloodpipe api
PATH /applications/APP/logs` must give a ZIP that Python's zipfile opens,
whose CRCs verify, whose one member carries the log's name and SHA-256, and
which `unzip -t` accepts when Info-ZIP is installed. With `--zip64`
(scheduled), a generated log above 4 GiB must give ZIP64 records and a member
equal to the input. A multi-attempt archive needs two PATHs, which only
`serve` loads; 001c covers it. The oracle is the readers, never Bloodpipe.

Usage:
    python3 -I tests/api/test_logs_zip.py [--zip64]

`--zip64` is implied when BLOODPIPE_SCHEDULED=1 (the scheduled CI job).
"""

import hashlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib  # noqa: E402

SMALL = os.path.join(lib.ROOT, "oracle", "vectors", "baseline-b", "events.jsonl")
APP = "app-synthetic-0001"


def check_archive(path, out_file, expect_zip64):
    """Opens `out_file` with zipfile (and unzip -t); returns a failure text or None."""
    with open(path, "rb") as f:
        want = hashlib.sha256()
        for chunk in iter(lambda: f.read(1 << 20), b""):
            want.update(chunk)
    try:
        z = zipfile.ZipFile(out_file)
    except zipfile.BadZipFile as e:
        return "zipfile cannot open it: %s" % e
    names = z.namelist()
    if names != [os.path.basename(path)]:
        return "member names %r" % names
    info = z.getinfo(names[0])
    if info.flag_bits & 0x8 == 0:
        return "flag bit 3 is not set"
    if (info.flag_bits & 0x800 != 0) != (not names[0].isascii()):
        return "flag bit 11 does not follow the name"
    got = hashlib.sha256()
    with z.open(names[0]) as m:
        for chunk in iter(lambda: m.read(1 << 20), b""):
            got.update(chunk)
    if got.digest() != want.digest():
        return "member bytes differ"
    if expect_zip64 and info.file_size < 0xFFFFFFFF:
        return "not a ZIP64 member"
    if shutil.which("unzip"):
        p = subprocess.run(["unzip", "-tqq", out_file], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if p.returncode != 0:
            return "unzip -t: %r" % p.stdout[:300]
    return None


def app_id(path):
    """The App ID of the log's application start, read from its first lines."""
    import json
    with open(path, "rb") as f:
        for _ in range(100):
            line = f.readline()
            if line.startswith(b'{"Event":"SparkListenerApplicationStart"'):
                return json.loads(line)["App ID"]
    return APP


def run_case(src, name, expect_zip64=False):
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
        log = os.path.join(d, name)
        if os.path.getsize(src) > (1 << 30):
            os.link(src, log)
        else:
            shutil.copyfile(src, log)
        out = os.path.join(d, "out.zip")
        with open(out, "wb") as f:
            r = lib.api([log, "/applications/%s/logs" % app_id(log)], stdout=f, timeout=7200)
        if r.code != 0 or r.err:
            return "exit %s, stderr %r" % (r.code, r.err)
        return check_archive(log, out, expect_zip64)


def main(argv):
    lib.binary()
    failed = 0
    for name in ("events.jsonl", "événements-ログ.jsonl"):
        why = run_case(SMALL, name)
        print("%s %s%s" % ("ok  " if why is None else "FAIL", name, "" if why is None else ": " + why))
        failed += why is not None
    if "--zip64" in argv or os.environ.get("BLOODPIPE_SCHEDULED") == "1":
        big = os.path.join(lib.OUT, "large", "zip64.jsonl")
        if not os.path.exists(big):
            subprocess.run([sys.executable, "-I", os.path.join(HERE, "gen_large.py"), "over-4gib", "--out", big], check=True)
        why = run_case(big, "zip64.jsonl", expect_zip64=True)
        print("%s zip64%s" % ("ok  " if why is None else "FAIL", "" if why is None else ": " + why))
        failed += why is not None
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
