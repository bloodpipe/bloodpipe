#!/usr/bin/env python3
"""Rolling directories and ZIPs of sets (task T030; slice 002 spec story 2
scenarios 3 to 6, 12 to 14, 16 and 17; INV-01 to INV-12, ARC-01; V04).

Expected values come only from oracle/: each vector's hand-written
expected.json (tolerant and --strict), and the registry's error envelope for
the inputs tests/inputs/make_sets.py builds at run time (a symbolic link, a
FIFO, a sub-directory). The same set created with its entries in forward and
reverse order must give byte-identical output (research R19).
"""

import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
sys.path.insert(0, HERE)

import harness  # noqa: E402
import make_sets  # noqa: E402

ROLLING = [
    "rolling-b3", "rolling-gap", "rolling-leading-gap", "rolling-compacted", "rolling-compacted-gap",
    "rolling-duplicate", "rolling-duplicate-compacted", "rolling-leading-zero", "rolling-two-apps",
    "rolling-repeat", "rolling-no-status", "rolling-two-status", "rolling-inprogress", "rolling-stray",
    "rolling-subdir", "rolling-bad-index", "rolling-huge-index", "rolling-max-index", "rolling-status-only",
    "rolling-no-final-lf", "rolling-v04", "rolling-hidden", "events-isolated", "dir-single-log",
    "dir-two-sets", "input-directory", "zip-rolling", "zip-macos", "zip-macos-set", "zip-set-root",
    "zip-set-folder", "zip-two-sets", "zip-set-zstd", "zip-set-entries",
]

EXIT = {"complete": 0, "partial": 4, "error": None}


def check_vector(suite, name):
    import check  # oracle/check.py, on harness's path

    spec = harness.vector_spec(name)
    path = harness.vector_input(name)
    tolerant = harness.expectation(name)
    strict = check.strict_expectation(name, spec, tolerant)
    for label, args, want in (("tolerant", [], tolerant), ("strict", ["--strict"], strict)):
        run = harness.run(["analyse", "--json"] + args + ["--", path])
        suite.equal("%s %s stdout" % (name, label), run.out.decode("utf-8", "replace"),
                    harness.compact(want).decode())
        code = EXIT[want["status"]]
        if code is None:
            code = 6 if want["error"]["code"] in ("RESOURCE_LIMIT", "ARITHMETIC_OVERFLOW") else 3
        suite.equal("%s %s exit" % (name, label), run.code, code)
        suite.equal("%s %s stderr" % (name, label), run.err, b"")


def main():
    suite = harness.Suite("test_rolling")
    for name in ROLLING:
        check_vector(suite, name)

    out = os.path.join(harness.OUT, "sets", "rolling")
    base = os.path.join(harness.VECTORS, "rolling-b3", "eventlog_v2_app-synthetic-0001")
    files = make_sets.read_dir(base)
    cases = [
        ("link", dict(symlink="link-to-events"), "UNSAFE_DIRECTORY_ENTRY", 3),
        ("hidden-link", dict(symlink=".link"), "UNSAFE_DIRECTORY_ENTRY", 3),
        ("fifo", dict(fifo="pipe"), "UNSAFE_DIRECTORY_ENTRY", 3),
        ("subdir", dict(subdir="nested"), "UNSUPPORTED_LAYOUT", 3),
    ]
    for label, extra, code, exit_code in cases:
        d = make_sets.write_dir(os.path.join(out, label), files, **extra)
        run = harness.run(["analyse", "--json", "--", d], timeout=60)
        suite.equal("%s refused" % label, run.out, harness.compact(harness.error_envelope(code)))
        suite.equal("%s exit" % label, run.code, exit_code)

    # Research R19: entry creation order never changes a byte of output.
    for name in [n for n in ROLLING if not n.startswith(("zip-", "events-", "input-"))]:
        src = harness.vector_input(name)
        if not os.path.isdir(src):
            continue
        if any(os.path.isdir(os.path.join(src, e)) for e in os.listdir(src)):
            continue
        listed = make_sets.read_dir(src)
        fwd = make_sets.write_dir(os.path.join(out, name + "-forward"), listed)
        rev = make_sets.write_dir(os.path.join(out, name + "-reverse"), listed, reverse=True)
        a = harness.run(["analyse", "--json", "--", fwd])
        b = harness.run(["analyse", "--json", "--", rev])
        suite.equal("%s forward and reverse" % name, a.out, b.out)
        c = harness.run(["analyse", "--", fwd])
        d = harness.run(["analyse", "--", rev])
        suite.equal("%s forward and reverse (text)" % name, c.out + c.err, d.out + d.err)
    shutil.rmtree(out, ignore_errors=True)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
