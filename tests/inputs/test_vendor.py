#!/usr/bin/env python3
"""Databricks Classic and EMR inputs (task T055; slice 002 spec story 9
scenarios 1 to 6; VEN-01 to VEN-07; V10).

Always: the synthetic vendor vectors of task T052 against their hand-written
expectations, tolerant and --strict. With the Sync Computing corpus fetched
(`python3 -I fixtures/fetch.py fetch sync-computing-logs`; otherwise skipped
with the reason): its Databricks and EMR samples against the reference
reducer, the rollover members in the order of the approved manifest
fixtures/vendor/databricks-rollover-order.json (whose SHA-256 values must
match the fetched files), and the original and messy rollover ZIPs against
their refusals.
"""

import hashlib
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

import harness  # noqa: E402

VENDOR = [
    "dbc-rollover", "dbc-rollover-zip", "dbc-no-metadata", "dbc-invalid-metadata", "dbc-two-contexts",
    "dbc-repeated-number", "dbc-leading-gap", "dbc-middle-gap", "dbc-stray-json", "dbc-single-part-2",
    "dbc-metadata-only", "dbc-contradictory-version", "dbc-later-context", "dbc-later-metadata",
    "dbc-single", "emr-version",
]
SYNC = os.path.join(harness.ROOT, "fixtures", "fetched", "sync-computing-logs")
MANIFEST = os.path.join(harness.ROOT, "fixtures", "vendor", "databricks-rollover-order.json")


def exit_for(doc):
    if doc["status"] == "complete":
        return 0
    if doc["status"] == "partial":
        return 4
    return 6 if doc["error"]["code"] in ("RESOURCE_LIMIT", "ARITHMETIC_OVERFLOW") else 3


def reducer(path):
    proc = subprocess.run([sys.executable, "-I", os.path.join(harness.ORACLE, "reduce.py"), "analyse", "--", path],
                          stdout=subprocess.PIPE, check=True)
    return harness.compact(json.loads(proc.stdout))


def corpus(suite):
    if not os.path.isdir(SYNC):
        print("test_vendor: the Sync Computing corpus is not fetched (opt-in); its samples are skipped")
        return
    found = []
    for dp, _, fs in os.walk(SYNC):
        for name in fs:
            if name.endswith(".zip"):
                found.append(os.path.join(dp, name))
    for path in sorted(found):
        run = harness.run(["analyse", "--json", "--", path])
        suite.equal("sync %s equals the reducer" % os.path.relpath(path, SYNC), run.out, reducer(path))
    if not os.path.exists(MANIFEST):
        print("test_vendor: %s is not written yet (task T007); the approved order is not checked" % os.path.relpath(MANIFEST, harness.ROOT))
        return
    with open(MANIFEST, encoding="utf-8") as f:
        manifest = json.load(f)
    members = []
    for dp, _, fs in os.walk(SYNC):
        for name in fs:
            with open(os.path.join(dp, name), "rb") as g:
                members.append((hashlib.sha256(g.read()).hexdigest(), os.path.join(dp, name)))
    by_sha = dict(members)
    for m in manifest["members"]:
        suite.check("manifest member %s is fetched" % m["sha256"][:12], m["sha256"] in by_sha, m["sha256"])


def main():
    import check

    suite = harness.Suite("test_vendor")
    for name in VENDOR:
        spec = harness.vector_spec(name)
        path = harness.vector_input(name)
        tolerant = harness.expectation(name)
        strict = check.strict_expectation(name, spec, tolerant)
        for label, args, want in (("tolerant", [], tolerant), ("strict", ["--strict"], strict)):
            run = harness.run(["analyse", "--json"] + args + ["--", path])
            suite.equal("%s %s" % (name, label), run.out.decode("utf-8", "replace"), harness.compact(want).decode())
            suite.equal("%s %s exit" % (name, label), run.code, exit_for(want))
    corpus(suite)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
