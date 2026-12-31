#!/usr/bin/env python3
"""The JSON field dictionary: help, contracts/fields.md and the schema agree (CLI-06; SO-06).

Parses the rows of specs/001-analyse-plain-log/contracts/fields.md, the
`JSON fields` section of `./bloodpipe analyse --help`, and every leaf and
array path of the full and summary views of schema/report-1.0.schema.json,
under the expansion rule that fields.md states. Fails unless the rows and the
schema paths are the same set for each view, and the help prints the rows in
the file's order, `PATH  TYPE  UNIT  MEANING`, unchanged.
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

import harness  # noqa: E402

METRICS = ["executor_run_ms", "jvm_gc_ms", "input_bytes", "shuffle_read_bytes", "shuffle_write_bytes",
           "disk_spill_bytes", "memory_spill_bytes", "max_task_peak_execution_bytes"]
OUTCOMES = ["success", "failed", "killed", "other", "speculative"]
KEYS = {"coverage": ["records", "ignored", "invalid", "unknown"], "jobs": ["succeeded", "failed", "unresolved"],
        "tasks": OUTCOMES, "standout": METRICS[2:7] + ["failed", "killed", "speculative"]}
SCALARS = {"string", "integer", "boolean", "null", "number"}


def rows(contracts=None):
    """[(section, path, type, unit, meaning)] in file order."""
    out, section = [], None
    with open(os.path.join(contracts or harness.CONTRACTS, "fields.md"), encoding="utf-8") as f:
        for line in f:
            if line.startswith("## "):
                section = line[3:].strip().split(" ")[0]
            elif line.startswith("| `"):
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                out.append((section, cells[0].strip("`"), cells[1], cells[2], cells[3]))
    return out


def analyse_rows():
    """`analyse --help`'s rows: 001a's dictionary with slice 003's additions
    placed as specs/003-findings-and-diff/contracts/fields.md says. Rows with
    the same path replace 001a's (the envelope changes, `findings[].code` and
    `evidence.ratio`); `error.side` is diff only, so analyse leaves it out;
    the new evidence rows follow 001a's evidence rows, the stage `task_time`
    rows follow `result.stages[].slowest_tasks[].speculative`, and the
    `wall_time`, `task_time`, `counters` and `counter_samples` rows follow the
    evidence rows."""
    base = rows()
    new = rows(harness.CONTRACTS_003)
    envelope = {p: r for r in new if r[0] == "Envelope" for p in [r[1]] if p != "error.side"}
    additions = [r for r in new if r[0] == "Full"]
    replaced = {r[1]: r for r in additions if r[1] in {b[1] for b in base if b[0] == "Full"}}
    evidence = [r for r in additions if r[1].startswith("result.findings[].evidence.") and r[1] not in replaced]
    stage_tt = [r for r in additions if r[1].startswith("result.stages[].task_time.")]
    keys = [r for r in additions if r[1].split(".")[1] in ("wall_time", "task_time", "counters", "counter_samples")]
    out = []
    last_evidence = max(i for i, r in enumerate(base) if r[1].startswith("result.findings[].evidence."))
    for i, r in enumerate(base):
        if r[0] == "Envelope" and r[1] in envelope:
            r = (r[0],) + envelope[r[1]][1:]
        elif r[0] == "Full" and r[1] in replaced:
            r = (r[0],) + replaced[r[1]][1:]
        out.append(r)
        if r[1] == "result.stages[].slowest_tasks[].speculative":
            out.extend(("Full",) + x[1:] for x in stage_tt)
        if i == last_evidence:
            out.extend(("Full",) + x[1:] for x in evidence)
            out.extend(("Full",) + x[1:] for x in keys)
    return out


def expand(path):
    if path.endswith(".<metric>"):
        return [path[:-len("<metric>")] + m for m in METRICS]
    if path.endswith(".<outcome>"):
        return [path[:-len("<outcome>")] + o for o in OUTCOMES]
    if path.endswith(".<key>"):
        parent = path[:-len(".<key>")].split(".")[-1].replace("[]", "")
        return [path[:-len("<key>")] + k for k in KEYS[parent]]
    return [path]


def row_paths(view, all_rows):
    sections = {"Envelope", "Full" if view == "full" else "Summary"}
    out = set()
    for section, path, kind, _, _ in all_rows:
        if section in sections and not kind.startswith("object"):
            out.update(expand(path))
    return out


def resolve(node, root):
    while "$ref" in node:
        target = root
        for part in node["$ref"].lstrip("#/").split("/"):
            target = target[part.replace("~1", "/").replace("~0", "~")]
        node = target
    return node


def types_of(node, root):
    node = resolve(node, root)
    found = set()
    if "type" in node:
        found.update(node["type"] if isinstance(node["type"], list) else [node["type"]])
    if "const" in node and "type" not in node:
        c = node["const"]
        found.add("boolean" if isinstance(c, bool) else "integer" if isinstance(c, int)
                  else "string" if isinstance(c, str) else "null" if c is None else "other")
    if "enum" in node and "type" not in node:
        found.add("string")
    for key in ("anyOf", "oneOf"):
        for branch in node.get(key, []):
            found.update(types_of(branch, root))
    return found


def object_branches(node, root):
    node = resolve(node, root)
    out = []
    if "properties" in node or "additionalProperties" in node and node.get("type") == "object":
        out.append(node)
    for key in ("anyOf", "oneOf"):
        for branch in node.get(key, []):
            out.extend(object_branches(branch, root))
    for branch in node.get("allOf", []):
        then = branch.get("then")
        if then is not None:
            out.extend(object_branches(then, root))
    return out


def walk(node, path, root, out):
    kinds = types_of(node, root)
    resolved = resolve(node, root)
    if kinds and kinds <= SCALARS:
        out.add(path)
        return
    if "array" in kinds:
        out.add(path)
        items = resolve(resolved.get("items", {}), root)
        if object_branches(items, root):
            walk(items, path + "[]", root, out)
        return
    for obj in object_branches(resolved, root):
        props = obj.get("properties", {})
        if not props and obj.get("additionalProperties"):
            out.add(path + ".<code>")
        for key, sub in props.items():
            walk(sub, (path + "." if path else "") + key, root, out)


def schema_paths(view, schema):
    out = set()
    for key, sub in schema["properties"].items():
        if key == "result":
            walk({"$ref": "#/$defs/" + ("analysis" if view == "full" else "summary")}, "result", schema, out)
        else:
            walk(sub, key, schema, out)
    return out


def main():
    suite = harness.Suite("test_fields")
    all_rows = rows()
    with open(os.path.join(harness.ROOT, "schema", "report-1.0.schema.json"), encoding="utf-8") as f:
        schema = json.load(f)
    for view in ("full", "summary"):
        want, got = row_paths(view, all_rows), schema_paths(view, schema)
        suite.equal("%s: rows not in the schema" % view, sorted(want - got), [])
        suite.equal("%s: schema paths not in the rows" % view, sorted(got - want), [])
    help_text = harness.run(["analyse", "--help"]).out.decode("utf-8")
    heading = "JSON fields (path, type, unit, meaning):\n"
    suite.check("help has the JSON fields heading", heading in help_text, help_text[-300:])
    listed = help_text.split(heading, 1)[-1].splitlines()
    expected = ["%s  %s  %s  %s" % (p, t, u, m) for _, p, t, u, m in analyse_rows()]
    suite.equal("help rows equal fields.md, in order", listed, expected)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
