#!/usr/bin/env python3
"""The JSON field dictionaries: help, every contracts/fields.md and the schemas agree (CLI-06, CLI-15; SO-06, SO-22).

Parses the rows of specs/001-analyse-plain-log/contracts/fields.md, slice
003's, slice 011's and slice 005's additions, the `JSON fields` section of
`./bloodpipe analyse --help`, `diff --help` and `check --help`, and every leaf
and array path of the full and summary views of schema/report-1.4.schema.json,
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
    new_011 = rows(CONTRACTS_011)
    envelope = {p: r for r in new + new_011 if r[0] == "Envelope" for p in [r[1]] if p != "error.side"}
    efficiency = [r for r in new_011 if r[0] == "Full"]
    # Slice 005's envelope changes replace the earlier ones (specs/005-check/contracts/fields.md).
    envelope.update({p: r for r in rows(harness.CONTRACTS_005) if r[0] == "Envelope" for p in [r[1]] if p != "error.side"})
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
            # Slice 011: the efficiency rows follow counter_samples.
            out.extend(("Full",) + x[1:] for x in efficiency)
    return out


CONTRACTS_011 = os.path.join(harness.ROOT, "specs", "011-efficiency", "contracts")
EFFICIENCY = ["wall_ms_per_input_gb", "executor_run_ms_per_input_gb", "executor_cpu_ms_per_input_gb",
              "shuffle_read_bytes_per_input_byte", "shuffle_write_bytes_per_input_byte",
              "disk_spill_bytes_per_input_byte"]


def sections(folder):
    """{heading: [(path, type, unit, meaning)]} of one fields.md, by full heading."""
    out, heading = {}, None
    with open(os.path.join(folder, "fields.md"), encoding="utf-8") as f:
        for line in f:
            if line.startswith("## "):
                heading = line[3:].strip()
                out[heading] = []
            elif line.startswith("| `") and heading:
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                out[heading].append((cells[0].strip("`"), cells[1], cells[2], cells[3]))
    return out


def sections_003():
    """{heading: [(path, type, unit, meaning)]} of slice 003's fields.md, by full heading."""
    return sections(harness.CONTRACTS_003)


def sections(contracts):
    """{heading: [(path, type, unit, meaning)]} of one feature's fields.md, by full heading."""
    out, heading = {}, None
    with open(os.path.join(contracts, "fields.md"), encoding="utf-8") as f:
        for line in f:
            if line.startswith("## "):
                heading = line[3:].strip()
                out[heading] = []
            elif line.startswith("| `") and heading:
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                out[heading].append((cells[0].strip("`"), cells[1], cells[2], cells[3]))
    return out


def diff_rows():
    """`diff --help`'s rows: the envelope rows of `analyse --help` with
    `error.side` after `error.message` (slice 003's envelope changes), then
    the `diff` full result rows, then the `diff` summary rows, each section in
    file order. Sections are "Envelope", "Full" and "Summary"."""
    secs = sections_003()
    side = [r for r in sections(harness.CONTRACTS_005)["Envelope changes"] if r[0] == "error.side"][0]
    out = []
    for r in analyse_rows():
        if r[0] == "Envelope":
            out.append(r)
            if r[1] == "error.message":
                out.append(("Envelope",) + side)
    for r in secs["`diff` full result"]:
        out.append(("Full",) + r)
        if r[0] == "result.deltas.<delta>.reason":
            # Slice 011: efficiency_deltas follows deltas.
            out += [("Full",) + x for x in sections(CONTRACTS_011)["`diff` full result additions"]]
    out += [("Summary",) + r for r in secs["`diff` summary result (`--summary`)"]]
    return out


def check_rows():
    """`check --help`'s rows (slice 005 contracts/fields.md): the `diff`
    envelope rows, then the `check` full result rows, then the `check`
    summary rows, each in file order."""
    secs = sections(harness.CONTRACTS_005)
    out = [r for r in diff_rows() if r[0] == "Envelope"]
    out += [("Full",) + r for r in secs["`check` full result"]]
    out += [("Summary",) + r for r in secs["`check` summary result (`--summary`)"]]
    return out


def expand_check(path):
    """slice 005's placeholders: `<diff result path>` and `<diff summary result path>`."""
    for token, view in (("<diff result path>", "Full"), ("<diff summary result path>", "Summary")):
        if token in path:
            prefix = path.split(token)[0]
            return [prefix + x[len("result."):] for section, p, kind, _, _ in diff_rows()
                    if section == view and not kind.startswith("object") for x in expand_diff(p)]
    return expand_diff(path)


def check_row_paths(view):
    """In the summary view, the `result.policy` row stands for every
    `result.policy` row of the full result (slice 005 contracts/fields.md)."""
    sections_ = {"Envelope", "Full" if view == "full" else "Summary"}
    rows_ = check_rows()
    out = set()
    for section, path, kind, _, _ in rows_:
        if section in sections_ and not kind.startswith("object"):
            out.update(expand_check(path))
        if view == "summary" and section == "Summary" and path == "result.policy":
            out.update(p for s_, p, k, _, _ in rows_
                       if s_ == "Full" and p.startswith("result.policy.") and not k.startswith("object"))
    return out


DELTAS = ["runtime_ms"] + METRICS + ["stage_covered_ms", "outside_stages_ms", "busy_ms", "idle_ms",
                                     "job_without_task_ms", "no_job_ms"]
DELTA_KEYS = ["before", "after", "absolute", "percent", "reason"]
COUNTERS = []


def expand_diff(path):
    """slice 003's placeholders (contracts/fields.md, "New expansion placeholders")."""
    if ".<analyse result path>" in path:
        prefix = path.split("<analyse result path>")[0]
        out = []
        for section, p, kind, _, _ in analyse_rows():
            if section == "Full" and not kind.startswith("object"):
                out += [prefix + x[len("result."):] for x in expand(p)]
        return out
    if path.startswith("result.candidate.<key>"):
        return [p.replace("result.baseline.", "result.candidate.", 1)
                for section, p, kind, _, _ in diff_rows()
                if section == "Summary" and p.startswith("result.baseline.") and not kind.startswith("object")
                for p in expand_diff(p)]
    if ".<efficiency>." in path:
        return [x for k in EFFICIENCY for x in expand_diff(path.replace("<efficiency>", k))]
    if "<delta>" in path or "<metric delta>" in path:
        keys = DELTAS if "<delta>" in path else METRICS
        token = "<delta>" if "<delta>" in path else "<metric delta>"
        return [x for k in keys for x in expand_diff(path.replace(token, k))]
    if path.endswith(".<key>") and path.split(".")[1] in DELTAS + ["deltas"]:
        return [path[:-len("<key>")] + k for k in DELTA_KEYS]
    return expand(path)


def expand(path):
    if ".<efficiency>." in path:
        return [x for k in EFFICIENCY for x in expand(path.replace("<efficiency>", k))]
    if path.endswith(".<counter>"):
        return [path[:-len("<counter>")] + c for c in counters()]
    if path.endswith(".<metric>"):
        return [path[:-len("<metric>")] + m for m in METRICS]
    if path.endswith(".<outcome>"):
        return [path[:-len("<outcome>")] + o for o in OUTCOMES]
    if path.endswith(".<key>"):
        parent = path[:-len(".<key>")].split(".")[-1].replace("[]", "")
        return [path[:-len("<key>")] + k for k in KEYS[parent]]
    return [path]


def counters():
    """The 27 counter keys, in order, from slice 003's `result.counters.*` rows."""
    return [r[0][len("result.counters."):] for r in sections_003()[
        "Full result additions (`analyse`; printed in the places listed below the table)"]
        if r[0].startswith("result.counters.")]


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
        elif "if" not in branch:
            # A plain allOf entry, as in 1.1's diff_analysis (slice 003 contracts/fields.md).
            out.extend(object_branches(branch, root))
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


def schema_paths(view, schema, command="analyse"):
    """Every path of one command's view. With the 1.1 schema, each top-level
    property is narrowed by the `then` (diff) or `else` (analyse) branch of
    its `if` on `command` (slice 003 contracts/fields.md)."""
    narrowed = dict(schema["properties"])
    for branch in schema.get("allOf", []):
        cond = branch.get("if", {}).get("properties", {}).get("command")
        if cond is not None:
            if "else" in branch:
                chosen = branch["then"] if cond.get("const") == command else branch["else"]
            elif cond.get("const") == command:
                chosen = branch["then"]  # 1.4: one branch per command, without else
            else:
                continue
            for key, sub in chosen.get("properties", {}).items():
                if key in ("error",):
                    narrowed[key] = sub
    if command == "diff":
        result = "diff" if view == "full" else "diff_summary"
    elif command == "check":
        result = "check" if view == "full" else "check_summary"
    else:
        result = "analysis" if view == "full" else "summary"
    out = set()
    for key, sub in narrowed.items():
        if key == "result":
            walk({"$ref": "#/$defs/" + result}, "result", schema, out)
        else:
            walk(sub, key, schema, out)
    return out


def diff_row_paths(view):
    sections = {"Envelope", "Full" if view == "full" else "Summary"}
    out = set()
    for section, path, kind, _, _ in diff_rows():
        if section in sections and not kind.startswith("object"):
            out.update(expand_diff(path))
    return out


def main():
    suite = harness.Suite("test_fields")
    with open(os.path.join(harness.ROOT, "schema", "report-1.0.schema.json"), encoding="utf-8") as f:
        schema_10 = json.load(f)
    with open(os.path.join(harness.ROOT, "schema", "report-1.4.schema.json"), encoding="utf-8") as f:
        schema = json.load(f)
    # 001a's dictionary still describes the 1.0 schema exactly.
    for view in ("full", "summary"):
        want, got = row_paths(view, rows()), schema_paths(view, schema_10)
        suite.equal("1.0 %s: rows not in the schema" % view, sorted(want - got), [])
        suite.equal("1.0 %s: schema paths not in the rows" % view, sorted(got - want), [])
    # Slices 003, 002, 011 and 005: analyse, diff and check against the 1.4 schema, each view separately.
    for view in ("full", "summary"):
        want, got = row_paths(view, analyse_rows()), schema_paths(view, schema, "analyse")
        suite.equal("analyse %s: rows not in the schema" % view, sorted(want - got), [])
        suite.equal("analyse %s: schema paths not in the rows" % view, sorted(got - want), [])
        want, got = diff_row_paths(view), schema_paths(view, schema, "diff")
        suite.equal("diff %s: rows not in the schema" % view, sorted(want - got), [])
        suite.equal("diff %s: schema paths not in the rows" % view, sorted(got - want), [])
        # Slice 005 (SO-52).
        want, got = check_row_paths(view), schema_paths(view, schema, "check")
        suite.equal("check %s: rows not in the schema" % view, sorted(want - got), [])
        suite.equal("check %s: schema paths not in the rows" % view, sorted(got - want), [])
    heading = "JSON fields (path, type, unit, meaning):\n"
    for command, expected_rows in (("analyse", analyse_rows()), ("diff", diff_rows()), ("check", check_rows())):
        help_text = harness.run([command, "--help"]).out.decode("utf-8")
        suite.check("%s help has the JSON fields heading" % command, heading in help_text, help_text[-300:])
        listed = help_text.split(heading, 1)[-1].splitlines()
        expected = ["%s  %s  %s  %s" % (p, t, u, m) for _, p, t, u, m in expected_rows]
        suite.equal("%s help rows equal fields.md, in order" % command, listed, expected)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
