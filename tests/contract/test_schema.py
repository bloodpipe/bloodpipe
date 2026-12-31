#!/usr/bin/env python3
"""The published JSON Schemas (FR-08.3, FR-08.8; SO-02, SO-22; V08; CLI-07, CLI-08).

Run with the harness venv: `.venv/bin/python -I tests/contract/test_schema.py`.
Checks schema/report-1.0.schema.json against the 2020-12 meta-schema and its
contract copy, and validates the 1.0 fixtures against it. Checks
schema/report-1.1.schema.json against the meta-schema; validates every
`analyse` report the golden, damaged and ZIP inputs produce in every view,
every `diff` document and error of oracle/diffs/, every 1.1 fixture in
schema/fixtures/1.1/ and every contract example of both slices against it;
asserts that each error code a vector triggers prints exactly its 1.0
fixture with `schema_version` 1.1 (the only change 1.1 makes to an `analyse`
error); asserts that the 1.1 schema rejects broken documents; and validates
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

SCHEMA = os.path.join(harness.ROOT, "schema", "report-1.0.schema.json")
SCHEMA_11 = os.path.join(harness.ROOT, "schema", "report-1.1.schema.json")
FIXTURES = os.path.join(harness.ROOT, "schema", "fixtures")
FIXTURES_11 = os.path.join(FIXTURES, "1.1")


def as_11(raw):
    """A 1.0 analyse error fixture as a 1.1 producer prints it."""
    return raw.replace(b'{"schema_version":"1.0",', b'{"schema_version":"1.1",', 1)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main():
    suite = harness.Suite("test_schema")
    schema = load(SCHEMA)
    suite.equal("schema equals its contract copy", schema, load(os.path.join(harness.CONTRACTS, "report.schema.json")))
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
    schema = load(SCHEMA_11)
    try:
        jsonschema.Draft202012Validator.check_schema(schema)
        suite.check("1.1 schema is valid 2020-12", True)
    except jsonschema.SchemaError as e:
        suite.check("1.1 schema is valid 2020-12", False, str(e)[:300])
    whole = jsonschema.Draft202012Validator(schema)

    def part(name):
        sub = {"$schema": schema["$schema"], "$defs": schema["$defs"], "$ref": "#/$defs/" + name}
        return jsonschema.Draft202012Validator(sub)

    summary, selection, analysis = part("summary"), part("selection"), part("analysis")

    def valid(label, validator, doc):
        errors = sorted(validator.iter_errors(doc), key=str)
        suite.check(label, not errors, errors[0].message[:300] if errors else "")

    names = US1_VECTORS + DAMAGED + ACCEPTED + REFUSED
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
                fixture = os.path.join(FIXTURES, "error-%s.json" % code)
                if not os.path.exists(fixture):
                    fixture = os.path.join(FIXTURES, "error-strict-%s.json" % code)
                with open(fixture, "rb") as f:
                    suite.equal("%s %s envelope equals %s" % (name, view, os.path.basename(fixture)), run.out, as_11(f.read()))
                continue
            if view == ["--summary"]:
                valid("%s summary alone" % name, summary, doc["result"])
            elif view and view[0] == "--fields":
                valid("%s selection alone" % name, selection, doc["result"])
            else:
                valid("%s analysis alone" % name, analysis, doc["result"])
    usage = harness.run(["analyse", "--json", "--top", "0", "x"])
    triggered.add("USAGE")
    with open(os.path.join(FIXTURES, "error-USAGE.json"), "rb") as f:
        suite.equal("USAGE envelope equals its fixture", usage.out, as_11(f.read()))
    print("test_schema: error codes triggered: %s" % ", ".join(sorted(triggered)))
    for fname in sorted(os.listdir(FIXTURES_11)):
        valid("1.1 fixture %s validates" % fname, whole, load(os.path.join(FIXTURES_11, fname)))
    for folder in (os.path.join(harness.CONTRACTS, "examples"), os.path.join(harness.CONTRACTS_003, "examples")):
        for fname in sorted(os.listdir(folder)):
            if fname.endswith(".json"):
                doc = load(os.path.join(folder, fname))
                if folder.startswith(harness.CONTRACTS + os.sep):
                    doc["schema_version"] = "1.1"
                valid("example %s validates" % fname, whole, doc)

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

    base = load(os.path.join(FIXTURES_11, "analyse-idle.json"))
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
    broken.append(("a 1.1 document declaring 1.0", d))
    dfull = load(os.path.join(FIXTURES_11, "diff-b-vs-c.json"))
    d = copy.deepcopy(dfull)
    d["command"] = "analyse"
    broken.append(("a diff result under command analyse", d))
    d = load(os.path.join(FIXTURES, "error-NO_USABLE_EVENTS.json"))
    d["schema_version"] = "1.1"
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
    d = load(os.path.join(FIXTURES, "error-USAGE.json"))
    d["result"] = copy.deepcopy(base["result"])
    broken.append(("a result present on an error", d))
    for label, doc in broken:
        suite.check("the schema rejects %s" % label, not whole.is_valid(doc), label)
    partial_report = copy.deepcopy(full_b["result"])
    del partial_report["stages"]
    suite.check("a full report missing a key is not a valid analysis", not analysis.is_valid(partial_report), "")
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
