#!/usr/bin/env python3
"""Damaged, unsupported and refused inputs (FR-02, FR-02.1, FR-02.2, SC-04; AC-03; V05).

Every damaged vector of tasks.md T058 is run in tolerant and --strict mode
against its oracle expectation; every refused input of make_inputs.py must
give its registry code and exit 3 (expected codes written from
contracts/registry.md and research R4); `coverage.records` must equal the
harness's independent nonblank line count for every report; and both FX1
abrupt-plain captures must equal oracle/reduce.py.
"""

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
sys.path.insert(0, HERE)

import harness  # noqa: E402
import make_inputs  # noqa: E402
import check  # noqa: E402  (oracle/check.py)

# T058 names `missing-stage-attempt`; the accepted change on legacy attempt
# IDs (data-model.md Legacy attempt IDs) makes that case the quarantine of
# `mixed-attempt-ids`, which the oracle holds instead.
DAMAGED = [
    "truncated-last", "malformed-middle", "invalid-utf8", "oversized-line", "duplicate-key",
    "negative-counter", "above-u64", "mixed-attempt-ids", "bom-mid-file",
    "mixed-crlf-no-final-lf", "unknown-extension", "conflicting-task-end", "conflicting-app-end",
    "unknown-task-reason", "unclassified-job-result", "missing-app-start", "missing-app-end",
    "app-end-before-start", "stage-end-before-start", "unmatched-task-start", "untimed-success",
    "stage-without-events", "invalid-version", "contradictory-version", "two-applications",
    "ambiguous-application", "empty", "whitespace-only", "metadata-only", "unknown-only",
    "invalid-only", "deep-nesting", "long-app-id", "minus-zero", "lone-surrogate",
    "app-start-conflict", "form-feed-line", "many-warnings", "bad-extra-counter",
    "ambiguous-application-first", "job-start-stage-ids", "job-without-end",
    "non-boolean-speculative", "bom-start", "inprogress", "settings-conflict", "too-many-jobs",
    "codec-conflict", "gzip-content", "json-array", "pretty-printed", "zstd-content",
]

# Slice 002 decodes gzip and Zstandard (and LZ4, Snappy and LZF once their
# gate passes), so plain.gz and the FX1 compressed captures are no longer
# refused here: tests/inputs/test_codecs.py checks them against the oracle.
# A directory is now read as a possible set; one that is not a set is
# UNSUPPORTED_LAYOUT (slice 002 spec INV-01, INV-12).
REFUSED = {
    "array.json": "UNSUPPORTED_FORMAT", "pretty.json": "UNSUPPORTED_FORMAT",
    "x.zstd": "CODEC_CONFLICT", "x.lz4": "CODEC_CONFLICT",
    "directory": "UNSUPPORTED_LAYOUT", "fifo": "UNSUPPORTED_INPUT", "socket": "UNSUPPORTED_INPUT",
    "dev-null": "UNSUPPORTED_INPUT", "missing": "INPUT_NOT_FOUND",
    "unreadable.jsonl": "INPUT_UNREADABLE",
}

EXIT_FOR_STATUS = {"complete": 0, "partial": 4}


def oracle(path):
    proc = subprocess.run([sys.executable, "-I", os.path.join(harness.ORACLE, "reduce.py"), "analyse", "--", path],
                          stdout=subprocess.PIPE, check=True)
    return harness.compact(json.loads(proc.stdout))


def exit_for(doc):
    if doc["status"] == "error":
        code = doc["error"]["code"]
        return 6 if code in ("RESOURCE_LIMIT", "ARITHMETIC_OVERFLOW") else 3
    return EXIT_FOR_STATUS[doc["status"]]


def main():
    suite = harness.Suite("test_damaged")
    subprocess.run([sys.executable, "-I", os.path.join(harness.VECTORS, "generate.py"), "--missing"],
                   check=True, stdout=subprocess.DEVNULL)
    for name in DAMAGED:
        folder = os.path.join(harness.VECTORS, name)
        spec = harness.vector_spec(name)
        path = check.input_path(spec, folder)
        want = check.resolve(name)
        run = harness.run(["analyse", "--json", "--", path])
        suite.equal("%s tolerant" % name, run.out.decode("utf-8", "replace"), harness.compact(want).decode())
        suite.equal("%s tolerant exit" % name, run.code, exit_for(want))
        strict = check.strict_expectation(name, spec, want)
        srun = harness.run(["analyse", "--json", "--strict", "--", path])
        suite.equal("%s strict" % name, srun.out.decode("utf-8", "replace"), harness.compact(strict).decode())
        suite.equal("%s strict exit" % name, srun.code, exit_for(strict))
        if want["status"] != "error" and os.path.isfile(path):
            got = json.loads(run.out)
            suite.equal("%s records equal nonblank lines" % name,
                        got["result"]["coverage"]["records"], harness.nonblank_lines(path))
    inputs = make_inputs.layout()
    root = os.geteuid() == 0
    for name, code in REFUSED.items():
        if name == "unreadable.jsonl" and root:
            continue
        for mode in ("json", "text"):
            args = ["analyse"] + (["--json"] if mode == "json" else []) + ["--", inputs[name]]
            run = harness.run(args, timeout=10)
            if mode == "json":
                suite.equal("%s refused (json)" % name, run.out, harness.compact(harness.error_envelope(code)))
            else:
                suite.equal("%s refused (text)" % name, run.out, b"")
                suite.check("%s stderr names %s" % (name, code), run.err.startswith(("bloodpipe: %s: " % code).encode()), run.err)
            suite.equal("%s exit (%s)" % (name, mode), run.code, 3)
    inprogress = json.loads(harness.run(["analyse", "--json", inputs["x.inprogress"]]).out)
    suite.equal("x.inprogress status", inprogress["status"], "partial")
    suite.check("x.inprogress warns", any(w["code"] == "IN_PROGRESS_INPUT" for w in inprogress["warnings"]),
                inprogress["warnings"])
    for args in (["-"], ["--", "-"], ["https://example.invalid/x"]):
        run = harness.run(["analyse", "--json"] + args)
        suite.equal("%s refused" % args, run.out, harness.compact(harness.error_envelope("UNSUPPORTED_INPUT")))
        suite.equal("%s exit" % args, run.code, 3)
    glob = harness.run(["analyse", "--json", inputs["a*b.jsonl"]])
    suite.equal("a*b.jsonl read as that one file", glob.out, harness.compact(harness.expectation("baseline-b")))
    for version in ("3.5.10", "4.1.4"):
        folder = os.path.join(harness.ROOT, "fixtures", "spark", version, "abrupt-plain", "events")
        path = os.path.join(folder, sorted(os.listdir(folder))[0])
        run = harness.run(["analyse", "--json", path])
        suite.equal("abrupt-plain %s equals the reference reducer" % version, run.out, oracle(path))
        got = json.loads(run.out)
        suite.equal("abrupt-plain %s records" % version, got["result"]["coverage"]["records"], harness.nonblank_lines(path))
    os.chmod(inputs["unreadable.jsonl"], 0o600)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
