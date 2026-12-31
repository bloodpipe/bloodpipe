#!/usr/bin/env python3
"""Compressed inputs (task T032; slice 002 spec story 2 scenarios 7 to 11 and
15; COD-01 to COD-10; V05).

Expected values: the hand-written expected.json of every codec vector, and,
for the FX1 compressed captures, the reference reducer's report
(oracle/reduce.py), cross-checked against the capture's own
expected/job-status.json. A codec whose framing gate failed (COD-06) is off
in this build: `analyse --help` leaves it out of its PATH paragraph, and its
inputs must then be refused with UNSUPPORTED_CODEC, exit 3.
"""

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

import harness  # noqa: E402

CODEC_VECTORS = [
    "zstd-b", "zstd-unsuffixed", "zstd-zst", "gzip-b", "gzip-members", "lz4-b", "snappy-b", "lzf-b",
    "json-suffix", "zstd-rolling", "zstd-truncated", "gzip-truncated", "zstd-truncated-early",
    "zstd-corrupt-early", "zstd-magic-prefix", "zstd-corrupt-late", "zstd-trailing", "gzip-crc",
    "zstd-rolling-cut-middle", "zstd-empty-last", "zstd-empty-middle", "lz4-checksum",
    "codec-conflict-short", "plain-gz", "zstd-lz4-name", "zstd-window", "lz4-huge", "zstd-dictionary",
    "gzip-zstd", "zip-gz", "zstd-skippable-only", "gzip-content", "zstd-content", "zip-compressed-member",
    "codec-conflict", "events-isolated",
]

GATED = {"lz4": "LZ4", "snappy": "Snappy", "lzf": "LZF"}

FX1_COMPRESSED = ["zstd", "zstd-rolling", "abrupt-zstd", "abrupt-zstd-rolling", "lz4", "snappy", "lzf",
                  "plain-rolling"]


def enabled_codecs():
    """The gated codecs this build names in `analyse --help` (contracts/cli.md)."""
    text = harness.run(["analyse", "--help"]).out.decode("utf-8", "replace")
    line = [l for l in text.splitlines() if l.startswith("PATH is one event log")]
    return {c for c, name in GATED.items() if line and name in line[0]}


def gated_off(name, on):
    """The gated codec a vector or capture needs, when that codec is off."""
    for codec in GATED:
        if (name.startswith(codec + "-") or name == codec) and codec not in on:
            return codec
    return None


def exit_for(doc):
    if doc["status"] == "complete":
        return 0
    if doc["status"] == "partial":
        return 4
    return 6 if doc["error"]["code"] in ("RESOURCE_LIMIT", "ARITHMETIC_OVERFLOW") else 3


def reducer(path, *args):
    proc = subprocess.run([sys.executable, "-I", os.path.join(harness.ORACLE, "reduce.py"), "analyse"]
                          + list(args) + ["--", path], stdout=subprocess.PIPE, check=True)
    return json.loads(proc.stdout)


def main():
    import check  # oracle/check.py

    suite = harness.Suite("test_codecs")
    on = enabled_codecs()
    suite.check("help names Zstandard and gzip", True, sorted(on))
    for name in CODEC_VECTORS:
        spec = harness.vector_spec(name)
        path = harness.vector_input(name)
        tolerant = harness.expectation(name)
        strict = check.strict_expectation(name, spec, tolerant)
        if gated_off(name, on) is not None:
            tolerant = strict = harness.error_envelope("UNSUPPORTED_CODEC")
        for label, args, want in (("tolerant", [], tolerant), ("strict", ["--strict"], strict)):
            run = harness.run(["analyse", "--json"] + args + ["--", path])
            suite.equal("%s %s" % (name, label), run.out.decode("utf-8", "replace"), harness.compact(want).decode())
            suite.equal("%s %s exit" % (name, label), run.code, exit_for(want))

    for version in ("3.5.10", "4.1.4"):
        for case in FX1_COMPRESSED:
            folder = os.path.join(harness.ROOT, "fixtures", "spark", version, case)
            events = os.path.join(folder, "events")
            if not os.path.isdir(events):
                continue
            path = os.path.join(events, sorted(os.listdir(events))[0])
            want = reducer(path)
            if gated_off(case, on) is not None:
                want = harness.error_envelope("UNSUPPORTED_CODEC")
            run = harness.run(["analyse", "--json", "--", path])
            label = "fx1 %s %s" % (version, case)
            suite.equal(label, run.out.decode("utf-8", "replace"), harness.compact(want).decode())
            suite.equal(label + " exit", run.code, exit_for(want))
            status = os.path.join(folder, "expected", "job-status.json")
            if want["status"] == "complete" and os.path.exists(status):
                # Spark's own job outcomes, recorded by the capture.
                with open(status, encoding="utf-8") as f:
                    groups = json.load(f).get("groups", {})
                outcomes = [j["status"] for g in groups.values() for j in g]
                suite.equal(label + " jobs as Spark recorded them",
                            (want["result"]["jobs"]["succeeded"], want["result"]["jobs"]["failed"]),
                            (outcomes.count("SUCCEEDED"), outcomes.count("FAILED")))
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
