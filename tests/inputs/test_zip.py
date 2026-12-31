#!/usr/bin/env python3
"""ZIP input (IN-08 to IN-13; SO-05).

Every ZIP vector of tasks.md T059 runs in tolerant and --strict mode against
its oracle expectation, and each accepted one gives its plain vector's JSON
byte for byte. The History Server ZIPs of T060 (fixtures/spark/3.5.10/shs-zip)
and, when the opt-in public corpus has been fetched, the Sync Computing
emr.zip and databricks.zip, are compared with oracle/reduce.py. No member
bytes may be extracted: nothing appears beside an archive, and under the test
TMPDIR only a private bloodpipe-* directory could appear, and none may be left.
For every plain vector and both FX1 plain captures, a ZIP built here in four
layouts (Deflate and Stored, at the root and in one folder) must give JSON
byte-identical to the plain file's.
"""

import json
import os
import shutil
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
sys.path.insert(0, HERE)

import harness  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check  # noqa: E402
from test_damaged import DAMAGED  # noqa: E402
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "golden"))
from test_vectors import US1_VECTORS  # noqa: E402

ACCEPTED = ["zip-baseline-b", "zip-stored", "zip-folder", "zip-macos-set", "zip-descriptor", "zip64", "zip-comment"]
REFUSED = [
    "zip-inprogress", "zip-two-attempts", "zip-empty", "zip-rolling", "zip-deep", "zip-nested",
    "zip-nested-content", "zip-compressed-member", "zip-unsafe-absolute", "zip-unsafe-backslash",
    "zip-unsafe-control", "zip-unsafe-dotdot", "zip-unsafe-drive", "zip-unsafe-empty-component",
    "zip-unsafe-long", "zip-unsafe-not-utf8", "zip-unsafe-symlink", "zip-encrypted", "zip-bzip2",
    "zip-bad-cd", "zip-local-mismatch", "zip-crc-mismatch", "zip-stored-flip", "zip-size-overrun",
    "zip-truncated-late", "zip-damaged-late", "zip-damaged-midline", "zip-damaged-early",
    "zip-declared-huge",
]
SHS = ["single.zip", "attempt-1.zip", "two-attempts.zip"]
FETCHED = ["fixtures/fetched/sync-computing-logs/files/tests/logs/emr.zip",
           "fixtures/fetched/sync-computing-logs/files/tests/logs/databricks.zip"]


def oracle(path):
    proc = subprocess.run([sys.executable, "-I", os.path.join(harness.ORACLE, "reduce.py"), "analyse", "--", path],
                          stdout=subprocess.PIPE, check=True)
    return harness.compact(json.loads(proc.stdout))


def listing(folder):
    return sorted(os.listdir(folder))


def main():
    suite = harness.Suite("test_zip")
    out = os.path.join(harness.OUT, "zip")
    tmp = os.path.join(out, "tmp")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(tmp)
    env = harness.base_env()
    env["TMPDIR"] = tmp
    for name in ACCEPTED + REFUSED:
        folder = os.path.join(harness.VECTORS, name)
        spec = harness.vector_spec(name)
        path = check.input_path(spec, folder)
        before = listing(folder)
        want = check.resolve(name)
        run = harness.run(["analyse", "--json", "--", path], env=env)
        suite.equal("%s tolerant" % name, run.out.decode("utf-8", "replace"), harness.compact(want).decode())
        strict = check.strict_expectation(name, spec, want)
        srun = harness.run(["analyse", "--json", "--strict", "--", path], env=env)
        suite.equal("%s strict" % name, srun.out.decode("utf-8", "replace"), harness.compact(strict).decode())
        suite.equal("%s extracts nothing beside the archive" % name, listing(folder), before)
    plain_b = harness.compact(harness.expectation("baseline-b"))
    for name in ACCEPTED:
        path = check.input_path(harness.vector_spec(name), os.path.join(harness.VECTORS, name))
        suite.equal("%s equals baseline-b byte for byte" % name,
                    harness.run(["analyse", "--json", path], env=env).out, plain_b)
    shs = os.path.join(harness.ROOT, "fixtures", "spark", "3.5.10", "shs-zip")
    for name in SHS:
        path = os.path.join(shs, name)
        suite.equal("History Server %s equals the reference reducer" % name,
                    harness.run(["analyse", "--json", path], env=env).out, oracle(path))
    for rel in FETCHED:
        path = os.path.join(harness.ROOT, rel)
        if not os.path.exists(path):
            print("test_zip: %s not fetched (opt-in corpus); not compared" % rel)
            # Under tests/run.py --local (slice 004 T050) the fetched samples are required.
            suite.check("%s is fetched for the local report" % rel, os.environ.get("BLOODPIPE_LOCAL_SUITES") != "1", rel)
            continue
        suite.equal("fetched %s equals the reference reducer" % os.path.basename(rel),
                    harness.run(["analyse", "--json", path], env=env).out, oracle(path))
    plain = [harness.vector_input(n) for n in US1_VECTORS + DAMAGED
             if os.path.isfile(check.input_path(harness.vector_spec(n), os.path.join(harness.VECTORS, n)))]
    for version in ("3.5.10", "4.1.4"):
        folder = os.path.join(harness.ROOT, "fixtures", "spark", version, "plain", "events")
        plain.append(os.path.join(folder, sorted(os.listdir(folder))[0]))
    built = os.path.join(out, "built")
    os.makedirs(built)
    for i, path in enumerate(plain):
        want = harness.run(["analyse", "--json", path], env=env).out
        base = os.path.basename(path)
        for method, mname in ((zipfile.ZIP_DEFLATED, "deflate"), (zipfile.ZIP_STORED, "stored")):
            for folder in ("", "folder/"):
                archive = os.path.join(built, "%d-%s-%s.zip" % (i, mname, "folder" if folder else "root"))
                with zipfile.ZipFile(archive, "w", compression=method) as z:
                    z.write(path, folder + base)
                got = harness.run(["analyse", "--json", archive], env=env).out
                suite.equal("%s as %s %s ZIP" % (os.path.relpath(path, harness.ROOT), mname, folder or "root"), got, want)
                os.remove(archive)
    slice_002_sets(suite, built, env)
    suite.equal("no scratch directory left", [n for n in listing(tmp) if n.startswith("bloodpipe-")], [])
    shutil.rmtree(out, ignore_errors=True)
    return suite.finish()


def slice_002_sets(suite, built, env):
    """Task T035 (slice 002 spec ARC-01 to ARC-06): History Server-style /logs
    ZIPs of each FX1 rolling capture, Stored and Deflate, members in either
    order, equal the directory's report; a CRC mismatch in the third member
    is CORRUPT_ARCHIVE before any record. The directory's report is the
    expectation, which tests/golden/test_captures.py checks against the
    reference reducer."""
    import make_sets
    for version in ("3.5.10", "4.1.4"):
        for case in ("plain-rolling", "zstd-rolling"):
            events = os.path.join(harness.ROOT, "fixtures", "spark", version, case, "events")
            if not os.path.isdir(events):
                continue
            directory = os.path.join(events, sorted(os.listdir(events))[0])
            want = harness.run(["analyse", "--json", directory], env=env).out
            for method, mname in ((zipfile.ZIP_STORED, "stored"), (zipfile.ZIP_DEFLATED, "deflate")):
                for reverse in (False, True):
                    z = make_sets.zip_of(directory, os.path.join(built, "%s-%s-%s-%s.zip" % (version, case, mname, reverse)),
                                         method=method, reverse=reverse)
                    suite.equal("%s %s %s ZIP (reversed %s) equals its directory" % (version, case, mname, reverse),
                                harness.run(["analyse", "--json", z], env=env).out, want)
            files = make_sets.read_dir(directory, sidecars=False)
            z = make_sets.write_zip(os.path.join(built, "%s-%s-crc.zip" % (version, case)), files,
                                    folder="set", method=zipfile.ZIP_STORED)
            with open(z, "rb") as f:
                data = bytearray(f.read())
            # The third member's first data byte: past three local headers.
            with zipfile.ZipFile(z) as zf:
                info = zf.infolist()[3]
            at = info.header_offset + 30 + len(info.filename.encode("utf-8"))
            data[at] ^= 1
            with open(z, "wb") as f:
                f.write(data)
            suite.equal("%s %s with a damaged third member" % (version, case),
                        harness.run(["analyse", "--json", z], env=env).out,
                        harness.compact(harness.error_envelope("CORRUPT_ARCHIVE")))


if __name__ == "__main__":
    sys.exit(main())
