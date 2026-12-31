#!/usr/bin/env python3
"""`bloodpipe api` argument handling (task T052; API-01, API-02, API-12).

Oracle: specs/001b-api/contracts/cli.md and 001a's registry. Syntax errors
exit 2 with the fixed USAGE text before PATH is opened, checked with a path
that does not exist (which would otherwise give exit 3).

Usage:
    python3 -I tests/api/test_cli.py
"""

import os
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib  # noqa: E402

USAGE = b"bloodpipe: USAGE: The command line is not valid. Run 'bloodpipe api --help' for usage.\n"
MISSING = "/nonexistent/bloodpipe-test/events"
SMALL = os.path.join(lib.ROOT, "oracle", "vectors", "baseline-b", "events.jsonl")
FAMILIES = [b"/version", b"/applications", b"/jobs", b"/stages", b"taskSummary", b"taskList", b"/executors",
            b"/allexecutors", b"/threads", b"/allmiscellaneousprocess", b"/storage/rdd", b"/environment", b"/sql",
            b"/logs", b"/streaming", b"docs/shs-compatibility.md"]


def main():
    lib.binary()
    failures = []

    def expect(cond, what):
        if not cond:
            failures.append(what)

    for args in ([], [MISSING], [MISSING, "/version", "extra"], ["--json", MISSING, "/version"], [MISSING, "version"]):
        r = lib.api(args)
        expect(r.code == 2 and r.err == USAGE and r.out == b"", "usage for %r: %r" % (args, r))
    for endpoint, reason in (("//applications", b"Ambiguous URI empty segment"), ("/applications/%zz", b"Bad Request"),
                             ("/applications/%C3%28", b"Bad Request")):
        r = lib.api([MISSING, endpoint])
        want = b"bloodpipe: USAGE: The endpoint is not a valid request target (" + reason + b"). Run 'bloodpipe api --help' for usage.\n"
        expect(r.code == 2 and r.err == want and r.out == b"", "target %s: %r" % (endpoint, r))
    r = lib.api(["--help"])
    expect(r.code == 0 and r.err == b"", "--help exit: %r" % r)
    for fam in FAMILIES:
        expect(fam in r.out, "--help names %s" % fam.decode())
    r = lib.api(["--", SMALL, "/version"])
    expect(r.code == 0 and r.out == b'{\n  "spark" : "4.1.4"\n}\n', "-- before PATH: %r" % r)
    r = lib.api([MISSING, "/version"])
    expect(r.code == 3 and b"INPUT_NOT_FOUND" in r.err and r.out == b"", "missing input: %r" % r)
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
        r = lib.api([d, "/version"])
        expect(r.code == 3 and r.out == b"" and b"bloodpipe: " in r.err, "directory: %r" % r)
        zst = os.path.join(d, "events.zst")
        with open(zst, "wb") as f:
            f.write(b"\x28\xb5\x2f\xfd" + b"\x00" * 16)
        # Slice 002 (spec SHS-09): Zstandard content under a name without a
        # Spark codec suffix is answered as the History Server answers that
        # name: /version as always, and an application list with nothing in it.
        r = lib.api([zst, "/version"])
        expect(r.code == 0 and r.out == b'{\n  "spark" : "4.1.4"\n}\n', "zstandard /version: %r" % r)
        r = lib.api([zst, "/applications"])
        expect((r.code, r.out.strip(), r.err) == (0, b"[ ]", b""), "zstandard /applications: %r" % r)
        z = os.path.join(d, "events.zip")
        with zipfile.ZipFile(z, "w") as zf:
            zf.write(SMALL, "events.jsonl")
        r = lib.api([z, "/api/v1/version"])
        expect(r.code == 0 and r.out == b'{\n  "spark" : "4.1.4"\n}\n', "ZIP input with /api/v1: %r" % r)
    r = lib.api([SMALL, "/static/x"])
    expect(r.code == 2 and r.out == b"\n" and r.err == lib.JERSEY_NOTE, "outside /api/v1: %r" % r)
    for f in failures:
        print("FAIL " + f)
    if failures:
        return 1
    print("ok api's command line")
    return 0


if __name__ == "__main__":
    sys.exit(main())
