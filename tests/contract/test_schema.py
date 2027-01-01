#!/usr/bin/env python3
"""The published JSON Schemas (FR-08.3, FR-08.8; SO-02, SO-22; V08; CLI-07, CLI-08).

Run with the harness venv: `.venv/bin/python -I tests/contract/test_schema.py`.
Checks schema/report-1.0.schema.json against the 2020-12 meta-schema and its
contract copy, and validates the 1.0 fixtures against it. Checks
schema/report-1.1.schema.json against the meta-schema and validates the 1.1
fixtures in schema/fixtures/1.1/ and slice 003's contract examples against
it. Checks schema/report-1.2.schema.json against the meta-schema and that it
is 1.1 with only slice 002's SRC-03 changes, and validates the 1.2 fixtures
and every contract example of the three earlier slices (with
`schema_version` 1.2) against it. Checks schema/report-1.3.schema.json
against the meta-schema and that it is 1.2 with only slice 011's changes
(specs/011-efficiency/contracts/schema-1.3.md); validates every `analyse`
report the golden, damaged, ZIP, rolling and codec inputs produce in every
view, every `diff` document and error of oracle/diffs/ and the 1.3 fixtures
against it; asserts that each error code a vector triggers prints exactly its
1.0 or 1.2 fixture with `schema_version` 1.3 (the only change to an `analyse`
error); asserts that the 1.3 schema rejects broken documents; and validates
summaries, selections and full reports against their definitions alone.
"""

import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "golden"))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "inputs"))

import jsonschema  # noqa: E402

import harness  # noqa: E402
import check  # noqa: E402
from test_vectors import US1_VECTORS  # noqa: E402
from test_damaged import DAMAGED  # noqa: E402
from test_zip import ACCEPTED, REFUSED  # noqa: E402
from test_rolling import ROLLING  # noqa: E402
from test_codecs import CODEC_VECTORS  # noqa: E402

# Slice 003 published 1.1; slice 002 publishes 1.2 on top of it (002 spec
# SRC-03; docs/plan.md coordination notes); slice 011 publishes 1.3 on top of
# 1.2. 1.0 to 1.2 stay unchanged.
SCHEMA_10 = os.path.join(harness.ROOT, "schema", "report-1.0.schema.json")
SCHEMA_11 = os.path.join(harness.ROOT, "schema", "report-1.1.schema.json")
SCHEMA_12 = os.path.join(harness.ROOT, "schema", "report-1.2.schema.json")
SCHEMA_13 = os.path.join(harness.ROOT, "schema", "report-1.3.schema.json")
FIXTURES = os.path.join(harness.ROOT, "schema", "fixtures")
FIXTURES_11 = os.path.join(FIXTURES, "1.1")
FIXTURES_12 = os.path.join(FIXTURES, "1.2")
FIXTURES_13 = os.path.join(FIXTURES, "1.3")
EFFICIENCY = ["wall_ms_per_input_gb", "executor_run_ms_per_input_gb", "executor_cpu_ms_per_input_gb",
              "shuffle_read_bytes_per_input_byte", "shuffle_write_bytes_per_input_byte",
              "disk_spill_bytes_per_input_byte"]


def error_fixture(code):
    """(path, bytes as a 1.3 producer prints them) for an analyse error code:
    slice 002's own 1.2 fixture when it has one (a new code, or a changed
    message), otherwise the 1.0 fixture, each with `schema_version` 1.3."""
    for name in ("error-%s.json" % code, "error-strict-%s.json" % code):
        path = os.path.join(FIXTURES_12, name)
        if os.path.exists(path):
            with open(path, "rb") as f:
                return path, as_13(f.read())
    for name in ("error-%s.json" % code, "error-strict-%s.json" % code):
        path = os.path.join(FIXTURES, name)
        if os.path.exists(path):
            with open(path, "rb") as f:
                return path, as_13(f.read())
    raise SystemExit("no fixture for %s" % code)


def as_13(raw):
    """A 1.0 or 1.2 analyse error fixture as a 1.3 producer prints it."""
    for old in (b'{"schema_version":"1.0",', b'{"schema_version":"1.2",'):
        if raw.startswith(old):
            return raw.replace(old, b'{"schema_version":"1.3",', 1)
    raise SystemExit("an error fixture of an unexpected version")


def as_version(doc, version):
    doc = copy.deepcopy(doc)
    doc["schema_version"] = version
    return doc


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main():
    suite = harness.Suite("test_schema")
    schema = load(SCHEMA_10)
    suite.equal("schema 1.0 equals its contract copy", schema, load(os.path.join(harness.CONTRACTS, "report.schema.json")))
    old = load(SCHEMA_11)
    new = load(SCHEMA_12)
    for key in ("$id", "title", "description"):
        old.pop(key)
        new.pop(key)
    old["properties"]["schema_version"] = new["properties"]["schema_version"]
    old["$defs"]["analysis"]["properties"]["source"] = new["$defs"]["analysis"]["properties"]["source"]
    suite.equal("schema 1.2 is 1.1 with only SRC-03's changes", new, old)
    suite.equal("schema 1.2 schema_version", new["properties"]["schema_version"], {"const": "1.2"})
    suite.equal("schema 1.2 $id", load(SCHEMA_12)["$id"], "https://github.com/haemodynamics/bloodpipe/schema/report-1.2.schema.json")
    suite.equal("schema 1.2 source", load(SCHEMA_12)["$defs"]["analysis"]["properties"]["source"]["properties"],
                {"family": {"enum": ["spark", "databricks_classic", "emr"]},
                 "spark_version": {"oneOf": [{"type": "null"}, {"$ref": "#/$defs/spark_version"}]},
                 "segments": {"type": "integer", "minimum": 1, "maximum": 10000},
                 "compacted": {"type": "boolean"}})
    try:
        jsonschema.Draft202012Validator.check_schema(schema)
        suite.check("schema is valid 2020-12", True)
    except jsonschema.SchemaError as e:
        suite.check("schema is valid 2020-12", False, str(e)[:300])
    whole_10 = jsonschema.Draft202012Validator(schema)
    for fname in sorted(os.listdir(FIXTURES)):
        if fname.endswith(".json"):
            errors = list(whole_10.iter_errors(load(os.path.join(FIXTURES, fname))))
            suite.check("1.0 fixture %s validates against 1.0" % fname, not errors, errors[0].message[:200] if errors else "")
    schema_11 = load(SCHEMA_11)
    try:
        jsonschema.Draft202012Validator.check_schema(schema_11)
        suite.check("1.1 schema is valid 2020-12", True)
    except jsonschema.SchemaError as e:
        suite.check("1.1 schema is valid 2020-12", False, str(e)[:300])
    whole_11 = jsonschema.Draft202012Validator(schema_11)
    schema = load(SCHEMA_12)
    try:
        jsonschema.Draft202012Validator.check_schema(schema)
        suite.check("1.2 schema is valid 2020-12", True)
    except jsonschema.SchemaError as e:
        suite.check("1.2 schema is valid 2020-12", False, str(e)[:300])
    whole_12 = jsonschema.Draft202012Validator(schema)

    # Slice 011: 1.3 is 1.2 with only contracts/schema-1.3.md's changes.
    old = load(SCHEMA_12)
    new = load(SCHEMA_13)
    suite.equal("schema 1.3 schema_version", new["properties"]["schema_version"], {"const": "1.3"})
    suite.equal("schema 1.3 $id", new["$id"], "https://github.com/haemodynamics/bloodpipe/schema/report-1.3.schema.json")
    defs = new["$defs"]
    suite.equal("schema 1.3 efficiency keys", defs["efficiency"]["required"], EFFICIENCY)
    suite.equal("schema 1.3 efficiency_deltas keys", defs["efficiency_deltas"]["required"], EFFICIENCY)
    suite.equal("schema 1.3 efficiency reasons", defs["efficiency_entry"]["properties"]["reason"]["enum"],
                [None, "MISSING_INPUT", "INCOMPLETE_INPUT", "ZERO_INPUT", "MISSING_METRIC", "INCOMPLETE_METRIC"])
    suite.equal("schema 1.3 ratio delta reasons", defs["ratio_delta"]["properties"]["reason"]["enum"],
                [None, "PARTIAL_INPUT", "MISSING_METRIC", "ZERO_BASELINE"])
    for key in ("$id", "title", "description"):
        old.pop(key)
        new.pop(key)
    old["properties"]["schema_version"] = new["properties"]["schema_version"]
    for name in ("efficiency_entry", "efficiency", "ratio_delta", "efficiency_deltas"):
        old["$defs"][name] = new["$defs"][name]
    old["$defs"]["analysis"]["required"] = old["$defs"]["analysis"]["required"] + ["efficiency"]
    old["$defs"]["analysis"]["properties"]["efficiency"] = {"$ref": "#/$defs/efficiency"}
    old["$defs"]["selection"]["properties"]["efficiency"] = {"$ref": "#/$defs/analysis/properties/efficiency"}
    old["$defs"]["diff"]["required"] = old["$defs"]["diff"]["required"] + ["efficiency_deltas"]
    old["$defs"]["diff"]["properties"]["efficiency_deltas"] = {"$ref": "#/$defs/efficiency_deltas"}
    old["$defs"]["diff_selection"]["properties"]["efficiency_deltas"] = {"$ref": "#/$defs/diff/properties/efficiency_deltas"}
    suite.equal("schema 1.3 is 1.2 with only slice 011's changes", json.dumps(new, sort_keys=True), json.dumps(old, sort_keys=True))
    schema = load(SCHEMA_13)
    try:
        jsonschema.Draft202012Validator.check_schema(schema)
        suite.check("1.3 schema is valid 2020-12", True)
    except jsonschema.SchemaError as e:
        suite.check("1.3 schema is valid 2020-12", False, str(e)[:300])
    whole = jsonschema.Draft202012Validator(schema)

    def part(name):
        sub = {"$schema": schema["$schema"], "$defs": schema["$defs"], "$ref": "#/$defs/" + name}
        return jsonschema.Draft202012Validator(sub)

    summary, selection, analysis = part("summary"), part("selection"), part("analysis")

    def valid(label, validator, doc):
        errors = sorted(validator.iter_errors(doc), key=str)
        suite.check(label, not errors, errors[0].message[:300] if errors else "")

    # Slice 002 (task T036): every rolling, ZIP-set and codec vector too.
    names = US1_VECTORS + DAMAGED + ACCEPTED + REFUSED + [n for n in ROLLING + CODEC_VECTORS if n not in REFUSED + DAMAGED]
    triggered = set()
    for name in names:
        path = check.input_path(harness.vector_spec(name), os.path.join(harness.VECTORS, name))
        for view in ([], ["--summary"], ["--fields", "runtime_ms,stages"], ["--strict"]):
            run = harness.run(["analyse", "--json"] + view + ["--", path])
            doc = json.loads(run.out)
            valid("%s %s validates" % (name, view or "full"), whole, doc)
            if doc["status"] == "error":
                code = doc["error"]["code"]
                triggered.add(code)
                # An error code has its own fixture; a --strict warning code its strict one.
                fixture, want = error_fixture(code)
                suite.equal("%s %s envelope equals %s" % (name, view, os.path.relpath(fixture, FIXTURES)), run.out, want)
                continue
            if view == ["--summary"]:
                valid("%s summary alone" % name, summary, doc["result"])
            elif view and view[0] == "--fields":
                valid("%s selection alone" % name, selection, doc["result"])
            else:
                valid("%s analysis alone" % name, analysis, doc["result"])
    usage = harness.run(["analyse", "--json", "--top", "0", "x"])
    triggered.add("USAGE")
    suite.equal("USAGE envelope equals its fixture", usage.out, error_fixture("USAGE")[1])
    print("test_schema: error codes triggered: %s" % ", ".join(sorted(triggered)))
    for fname in sorted(os.listdir(FIXTURES_13)):
        valid("1.3 fixture %s validates" % fname, whole, load(os.path.join(FIXTURES_13, fname)))
    for fname in sorted(os.listdir(FIXTURES_12)):
        doc = load(os.path.join(FIXTURES_12, fname))
        valid("1.2 fixture %s validates against 1.2" % fname, whole_12, doc)
        valid("1.2 fixture %s as 1.3 validates" % fname, whole, as_version(doc, "1.3"))
    for fname in sorted(os.listdir(FIXTURES_11)):
        doc = load(os.path.join(FIXTURES_11, fname))
        valid("1.1 fixture %s validates against 1.1" % fname, whole_11, doc)
        valid("1.1 fixture %s as 1.2 validates against 1.2" % fname, whole_12, as_version(doc, "1.2"))
    for fname in sorted(os.listdir(os.path.join(harness.CONTRACTS_003, "examples"))):
        if fname.endswith(".json"):
            doc = load(os.path.join(harness.CONTRACTS_003, "examples", fname))
            valid("003 example %s validates against 1.1" % fname, whole_11, doc)
    for folder in (os.path.join(harness.CONTRACTS, "examples"), os.path.join(harness.CONTRACTS_003, "examples")):
        for fname in sorted(os.listdir(folder)):
            if fname.endswith(".json"):
                doc = as_version(load(os.path.join(folder, fname)), "1.2")
                valid("example %s as 1.2 validates against 1.2" % fname, whole_12, doc)

    # Every diff document and error of oracle/diffs/, as Bloodpipe prints it.
    diff_v, diff_summary_v, diff_selection_v = part("diff"), part("diff_summary"), part("diff_selection")
    for name in harness.diff_names():
        for spec in harness.diff_runs(name):
            if spec["expect"] is None:
                continue
            run = harness.diff(spec["args"])
            doc = json.loads(run.out)
            valid("diff %s [%s] validates" % (name, spec["label"]), whole, doc)
            if doc["status"] == "error":
                continue
            if "--summary" in spec["args"]:
                valid("diff %s summary alone" % name, diff_summary_v, doc["result"])
            elif "--fields" in spec["args"]:
                valid("diff %s selection alone" % name, diff_selection_v, doc["result"])
            else:
                valid("diff %s full alone" % name, diff_v, doc["result"])

    base = load(os.path.join(FIXTURES_13, "analyse-idle.json"))
    full_b = json.loads(harness.run(["analyse", "--json", harness.vector_input("baseline-b")]).out)
    broken = []
    d = copy.deepcopy(base)
    del d["warnings_omitted"]
    broken.append(("a missing envelope key", d))
    d = copy.deepcopy(base)
    d["status"] = "inconclusive"
    broken.append(("status inconclusive for analyse", d))
    d = copy.deepcopy(base)
    d["status"] = "done"
    broken.append(("an unknown status", d))
    d = copy.deepcopy(base)
    d["command"] = "check"
    broken.append(("command check", d))
    d = copy.deepcopy(base)
    d["schema_version"] = "1.0"
    broken.append(("a 1.3 document declaring 1.0", d))
    d = copy.deepcopy(base)
    d["schema_version"] = "1.1"
    broken.append(("a 1.3 document declaring 1.1", d))
    d = copy.deepcopy(base)
    d["schema_version"] = "1.2"
    broken.append(("a 1.3 document declaring 1.2", d))
    d = copy.deepcopy(full_b)
    d["result"]["source"]["family"] = "databricks"
    broken.append(("an unknown source family", d))
    d = copy.deepcopy(full_b)
    d["result"]["source"]["segments"] = 0
    broken.append(("zero segments", d))
    d = copy.deepcopy(full_b)
    d["result"]["source"]["segments"] = 10001
    broken.append(("10,001 segments", d))
    dfull = load(os.path.join(FIXTURES_13, "diff-efficiency-input-doubled.json"))
    d = copy.deepcopy(dfull)
    d["command"] = "analyse"
    broken.append(("a diff result under command analyse", d))
    d = load(os.path.join(FIXTURES, "error-NO_USABLE_EVENTS.json"))
    d["schema_version"] = "1.3"
    d["error"]["side"] = "baseline"
    broken.append(("an analyse error with side", d))
    d = copy.deepcopy(full_b)
    d["result"]["findings"][0]["code"] = "SKEW"
    broken.append(("a fifth finding code", d))
    d = copy.deepcopy(dfull)
    d["result"]["settings_changes"] = [{"setting": "spark.executor.memory", "before": None, "after": "8g"}]
    broken.append(("a settings change with a null before", d))
    d = copy.deepcopy(dfull)
    d["result"]["settings_changes"] = [{"setting": "spark.app.name", "before": "4g", "after": "8g"}]
    broken.append(("a settings change for an unknown setting", d))
    d = copy.deepcopy(dfull)
    d["result"]["settings_changes"] = [{"setting": "spark.executor.memory", "before": "%dg" % i, "after": "1g"} for i in range(2, 14)]
    broken.append(("a twelfth settings change", d))
    d = copy.deepcopy(dfull)
    d["result"]["deltas"]["runtime_ms"]["percent"] = "-0.00"
    broken.append(("a negative zero percentage", d))
    d = copy.deepcopy(dfull)
    d["warnings"] = [{"code": "DUPLICATE_EVENT", "side": "input", "segment": None, "line": None, "count": 1}]
    broken.append(("a diff warning with side input", d))
    d = copy.deepcopy(base)
    d["result"]["runtime_ms"] = 1000
    broken.append(("a number where an exact string belongs", d))
    d = copy.deepcopy(full_b)
    del d["result"]["findings"][0]["evidence"]
    broken.append(("a finding missing evidence", d))
    d = as_version(load(os.path.join(FIXTURES, "error-USAGE.json")), "1.3")
    d["result"] = copy.deepcopy(base["result"])
    broken.append(("a result present on an error", d))
    # Slice 011: broken efficiency entries and ratio deltas.
    full_e = load(os.path.join(FIXTURES_13, "analyse-efficiency-e.json"))
    d = copy.deepcopy(full_e)
    d["result"]["efficiency"]["wall_ms_per_input_gb"]["reason"] = "ZERO_INPUT"
    broken.append(("an efficiency value with a reason", d))
    d = copy.deepcopy(base)
    d["result"]["efficiency"]["wall_ms_per_input_gb"]["reason"] = None
    broken.append(("a null efficiency value without a reason", d))
    d = copy.deepcopy(base)
    d["result"]["efficiency"]["wall_ms_per_input_gb"]["reason"] = "ZERO_BASELINE"
    broken.append(("an efficiency reason from another list", d))
    d = copy.deepcopy(full_e)
    d["result"]["efficiency"]["wall_ms_per_input_gb"]["value"] = "6000"
    broken.append(("an efficiency value without two places", d))
    d = copy.deepcopy(full_e)
    d["result"]["efficiency"]["cores_per_tb"] = {"value": None, "reason": "MISSING_INPUT"}
    broken.append(("an unknown efficiency key", d))
    d = copy.deepcopy(dfull)
    d["result"]["efficiency_deltas"]["disk_spill_bytes_per_input_byte"]["absolute"] = "-0.00"
    broken.append(("a negative zero ratio delta", d))
    d = copy.deepcopy(dfull)
    d["result"]["efficiency_deltas"]["wall_ms_per_input_gb"]["reason"] = "UNTIMED_INTERVALS"
    broken.append(("UNTIMED_INTERVALS on a ratio delta", d))
    for label, doc in broken:
        suite.check("the schema rejects %s" % label, not whole.is_valid(doc), label)
    partial_report = copy.deepcopy(full_b["result"])
    del partial_report["stages"]
    suite.check("a full report missing a key is not a valid analysis", not analysis.is_valid(partial_report), "")
    # Slice 011: a full result lacking the new key is not a full result (the
    # whole schema would accept it as a --fields selection).
    no_efficiency = copy.deepcopy(full_e["result"])
    del no_efficiency["efficiency"]
    suite.check("a full analyse result without efficiency is not a valid analysis", not analysis.is_valid(no_efficiency), "")
    no_deltas = copy.deepcopy(dfull["result"])
    del no_deltas["efficiency_deltas"]
    suite.check("a full diff result without efficiency_deltas is not a valid diff", not diff_v.is_valid(no_deltas), "")
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
