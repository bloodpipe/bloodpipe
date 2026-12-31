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
import shutil
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

import harness  # noqa: E402

VENDOR = [
    "dbc-rollover", "dbc-rollover-zip", "dbc-no-metadata", "dbc-invalid-metadata", "dbc-two-contexts",
    "dbc-repeated-number", "dbc-leading-gap", "dbc-middle-gap", "dbc-stray-json", "dbc-stray-pretty-json", "dbc-nested-part", "dbc-single-part-2",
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


def stored_by_sha():
    """{SHA-256: path} of every extracted corpus member."""
    out = {}
    for dp, _, fs in os.walk(os.path.join(SYNC, "extracted")):
        for name in fs:
            path = os.path.join(dp, name)
            with open(path, "rb") as g:
                out.setdefault(hashlib.sha256(g.read()).hexdigest(), path)
    return out


def analyse_both(suite, label, path, want_status=None, want_code=None):
    """Bloodpipe's report on `path` equals the reducer's; answers it."""
    run = harness.run(["analyse", "--json", "--", path])
    want = reducer(path)
    suite.equal("%s equals the reducer" % label, run.out, want)
    doc = json.loads(want)
    suite.equal("%s exit" % label, run.code, exit_for(doc))
    if want_status is not None:
        suite.equal("%s status" % label, doc["status"], want_status)
    if want_code is not None:
        suite.equal("%s error" % label, (doc.get("error") or {}).get("code"), want_code)
    return doc


def corpus(suite):
    if not os.path.isdir(SYNC):
        print("test_vendor: the Sync Computing corpus is not fetched (opt-in); its samples are skipped")
        # Under tests/run.py --local (slice 004 T050) the samples are the point: a missing corpus fails.
        suite.check("the Sync Computing corpus is fetched for the local report",
                    os.environ.get("BLOODPIPE_LOCAL_SUITES") != "1", SYNC)
        return
    logs = os.path.join(SYNC, "files", "tests", "logs")
    # Story 9 scenario 3: the original archive with its pricing file, and the
    # messy variant whose oldest part is a .zip.gz.
    analyse_both(suite, "sync databricks-rollover.zip", os.path.join(logs, "databricks-rollover.zip"),
                 "error", "UNSUPPORTED_LAYOUT")
    # Both archives hold their set two folders down (databricks-rollover/
    # databricks_example_1/), which ARC-01 and 001a's IN-09 refuse before any
    # member is read; COD-09's NESTED_ARCHIVE for the messy fixture's .zip.gz
    # part is shown by the vector dbc-nested-part (spec implementation
    # clarifications, 31 December 2026).
    analyse_both(suite, "sync databricks-rollover-messy.zip", os.path.join(logs, "databricks-rollover-messy.zip"),
                 "error", "UNSUPPORTED_LAYOUT")
    # The Databricks JSON log and the EMR samples (VEN-07: reducer assertions).
    for name in ("databricks.zip", "emr.zip", "emr_missing_sql_events.zip"):
        doc = analyse_both(suite, "sync " + name, os.path.join(logs, name))
        print("test_vendor: sync %s: %s %s" % (name, doc["status"], (doc.get("error") or {}).get("code") or
                                                (doc["result"] or {}).get("source")))
    with open(MANIFEST, encoding="utf-8") as f:
        manifest = json.load(f)
    by_sha = stored_by_sha()
    members = []
    for m in manifest["members"]:
        suite.check("manifest member %s is fetched" % m["sha256"][:12], m["sha256"] in by_sha, m["sha256"])
        if m["sha256"] in by_sha:
            members.append((m, by_sha[m["sha256"]]))
    if len(members) != len(manifest["members"]):
        return
    # Story 9 scenario 2: the members without the pricing file, as a
    # directory and as a ZIP of it, read in the approved order.
    work = os.path.join(harness.OUT, "vendor", "sync-rollover")
    shutil.rmtree(work, ignore_errors=True)
    folder = os.path.join(work, "dir")
    os.makedirs(folder)
    for _, path in members:
        shutil.copyfile(path, os.path.join(folder, os.path.basename(path)))
    archive = os.path.join(work, "members.zip")
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_STORED) as z:
        for _, path in reversed(members):
            z.write(path, os.path.basename(path))
    import reduce  # noqa: E402  (oracle/reduce.py, on sys.path through harness)
    entries = [(os.path.basename(p), "file", open(p, "rb").read()) for _, p in members]
    facts, segments = reduce.rollover(entries)
    order = [hashlib.sha256(s.raw).hexdigest() for s in segments]
    if manifest.get("approved_by") and manifest.get("approved_on"):
        suite.equal("the reducer reads the members in the approved order", order,
                    [m["sha256"] for m, _ in members])
    else:
        print("test_vendor: %s is not approved yet (approved_by and approved_on are empty); "
              "the approved order is not asserted" % os.path.relpath(MANIFEST, harness.ROOT))
    suite.equal("the members' numbers are as the manifest records", [m["rollover_number"] for m, _ in members],
                list(range(len(members))))
    for label, path in (("sync members as a directory", folder), ("sync members as a ZIP", archive)):
        doc = analyse_both(suite, label, path)
        source = (doc.get("result") or {}).get("source") or {}
        suite.equal("%s family" % label, source.get("family"), "databricks_classic")
        suite.equal("%s segments" % label, source.get("segments"), len(members))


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
