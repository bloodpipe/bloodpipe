#!/usr/bin/env python3
"""Runs the spike over every Zstandard event-log file FX1 captured from Spark.

Reads fixtures/spark/ only (never writes there). For each file it prints the
framing (tools/zframes.py), the spike's report and the reference decoder's
verdict, and fails if the spike accepts a stream the reference refuses, or the
outputs differ, or a refused stream's partial output is not a prefix of the
reference output. Where FX1's MANIFEST.json records what Spark's own reader
(EventLogFileReader.openEventLog) decoded, the spike's bytes, newline count and
SHA-256 must match it too.

Usage: python3 -I tools/check_spark.py ZSPIKE FIXTURES_SPARK_DIR
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zframes  # noqa: E402

ZSTD = "/opt/homebrew/bin/zstd"


def spark_decodes(root):
    """Map absolute file path -> Spark reader's decoded record from MANIFEST.json."""
    found = {}
    for d, _, files in os.walk(root):
        if "MANIFEST.json" in files:
            m = json.load(open(os.path.join(d, "MANIFEST.json")))
            for f in m.get("files", []):
                if "decoded_sha256" in f:
                    found[os.path.normpath(os.path.join(d, f["path"]))] = f
    return found


def main(argv):
    exe, root = argv[1], argv[2]
    spark = spark_decodes(root)
    paths = []
    for d, _, files in os.walk(root):
        for f in files:
            if ".zstd" in f:
                paths.append(os.path.join(d, f))
    paths.sort()
    bad = 0
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "out")
        for p in paths:
            data = open(p, "rb").read()
            s = zframes.summary(data)
            ref = subprocess.run([ZSTD, "-dcq", "--memory=64MB"], input=data, capture_output=True)
            r = json.loads(subprocess.run([exe, "decode", p, "--sha256", "--lines", "--out", out],
                                          capture_output=True, text=True).stdout)
            got = open(out, "rb").read()
            problems = []
            if r["fault"] is None:
                if ref.returncode != 0 or got != ref.stdout:
                    problems.append("accepted but reference differs")
            elif not (got.startswith(ref.stdout) or ref.stdout.startswith(got)):
                # The zstd tool withholds its last partial output buffer on error, so
                # either side can be the longer one; neither may contradict the other.
                problems.append("partial output disagrees with reference output")
            sp = spark.get(os.path.normpath(p))
            spark_note = "spark_reader=n/a"
            if sp is not None:
                same = (sp["decoded_bytes"] == r["decoded"] and sp["decoded_sha256"] == r["sha256"]
                        and sp["decoded_newlines"] == r["lines"])
                spark_note = "spark_reader: bytes=%d match=%s" % (sp["decoded_bytes"], same)
                if not same:
                    problems.append("differs from Spark's own reader")
            if problems:
                bad += 1
            print("%s %s" % ("FAIL" if problems else "ok  ", os.path.relpath(p, root)))
            print("     framing: bytes=%d frames=%d checksummed=%d skippable=%d max_window=%d "
                  "content_size=%d max_blocks=%d walker_error=%s" % (
                      s["bytes"], s["frames"], s["checksummed"], s["skippable"], s["max_window"],
                      s["with_content_size"], s["max_blocks_per_frame"], s["error"]))
            print("     spike:   fault=%s decoded=%d verified=%d frames=%d lines=%d" % (
                r["fault"], r["decoded"], r["verified"], r["frames"], r["lines"]))
            print("     ref:     exit=%d bytes=%d sha_match=%s %s %s" % (
                ref.returncode, len(ref.stdout),
                hashlib.sha256(ref.stdout).hexdigest() == r["sha256"], spark_note, "; ".join(problems)))
    print("%d problem file(s) of %d" % (bad, len(paths)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
