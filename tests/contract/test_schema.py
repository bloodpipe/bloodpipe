#!/usr/bin/env python3
"""The published JSON Schema (FR-08.3; SO-02; V08; CLI-07, CLI-08).

Run with the harness venv: `.venv/bin/python -I tests/contract/test_schema.py`.
Checks schema/report-1.0.schema.json against the 2020-12 meta-schema and
against its contract copy; validates every report the golden, damaged and ZIP
inputs produce in every view, every file in schema/fixtures/ and every file in
contracts/examples/; asserts that each error code a vector triggers prints
exactly its schema/fixtures/error-<code>.json; asserts that the schema rejects
broken documents; and validates summaries against the `summary` definition
alone, selections against `selection` alone, and full reports against
`analysis` alone.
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

# Slice 002 publishes 1.1 (002 spec SRC-03); 1.0 stays unchanged beside it.
SCHEMA = os.path.join(harness.ROOT, "schema", "report-1.1.schema.json")
SCHEMA_1_0 = os.path.join(harness.ROOT, "schema", "report-1.0.schema.json")
FIXTURES = os.path.join(harness.ROOT, "schema", "fixtures")


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main():
    suite = harness.Suite("test_schema")
    schema = load(SCHEMA)
    suite.equal("schema 1.0 equals its contract copy", load(SCHEMA_1_0), load(os.path.join(harness.CONTRACTS, "report.schema.json")))
    old = load(SCHEMA_1_0)
    new = load(SCHEMA)
    for key in ("$id", "title", "description"):
        old.pop(key)
        new.pop(key)
    old["properties"]["schema_version"] = new["properties"]["schema_version"]
    old["$defs"]["analysis"]["properties"]["source"] = new["$defs"]["analysis"]["properties"]["source"]
    suite.equal("schema 1.1 is 1.0 with only SRC-03's changes", new, old)
    suite.equal("schema 1.1 source", load(SCHEMA)["$defs"]["analysis"]["properties"]["source"]["properties"],
                {"family": {"enum": ["spark", "databricks_classic", "emr"]},
                 "spark_version": {"oneOf": [{"type": "null"}, {"$ref": "#/$defs/spark_version"}]},
                 "segments": {"type": "integer", "minimum": 1, "maximum": 10000},
                 "compacted": {"type": "boolean"}})
    try:
        jsonschema.Draft202012Validator.check_schema(schema)
        suite.check("schema is valid 2020-12", True)
    except jsonschema.SchemaError as e:
        suite.check("schema is valid 2020-12", False, str(e)[:300])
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
                fixture = os.path.join(FIXTURES, "error-%s.json" % code)
                if not os.path.exists(fixture):
                    fixture = os.path.join(FIXTURES, "error-strict-%s.json" % code)
                with open(fixture, "rb") as f:
                    suite.equal("%s %s envelope equals %s" % (name, view, os.path.basename(fixture)), run.out, f.read())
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
        suite.equal("USAGE envelope equals its fixture", usage.out, f.read())
    print("test_schema: error codes triggered: %s" % ", ".join(sorted(triggered)))
    for fname in sorted(os.listdir(FIXTURES)):
        valid("fixture %s validates" % fname, whole, load(os.path.join(FIXTURES, fname)))
    examples = os.path.join(harness.CONTRACTS, "examples")
    for fname in sorted(os.listdir(examples)):
        if fname.endswith(".json"):
            valid("example %s validates" % fname, whole, load(os.path.join(examples, fname)))
    base = load(os.path.join(FIXTURES, "analyse-idle.json"))
    full_b = json.loads(harness.run(["analyse", "--json", harness.vector_input("baseline-b")]).out)
    broken = []
    d = copy.deepcopy(base)
    del d["warnings_omitted"]
    broken.append(("a missing envelope key", d))
    d = copy.deepcopy(base)
    d["status"] = "inconclusive"
    broken.append(("status inconclusive", d))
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
