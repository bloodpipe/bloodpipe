#!/usr/bin/env python3
"""Cross-check the reference reducer against the hand-written expectations.

For every oracle/vectors/<name>/expected.json, run the reducer on its input
in tolerant mode, with --strict, and in every listed view, and compare the
whole envelope, key order included. For every oracle/diffs/<name>.json, diff
the two named vectors and compare. Exit 0 only when everything matches.

An expected.json gives the tolerant envelope in one of three ways, each
written by hand from the brief and slice 001's spec; this script never
writes an expectation:

- "expect": the full envelope;
- "same_as" another vector plus "set" (dotted-path replacements; an index
  equal to a list's length appends) and "slice" ({path: [start, end]});
- "error": a registry code, expanded to the error envelope with the fixed
  message read from specs/001-analyse-plain-log/contracts/registry.md.

"strict" names the code --strict must return. Without it, --strict must give
the tolerant envelope, which is allowed only when that is complete or an
error. "views" lists extra runs: {"args", then "expect", "expect_file",
"error", or "same_as_tolerant" with "set" and "slice"}.

Before the vectors, it writes any missing generated input
(vectors/generate.py --missing), confirms every committed input equals the
generator's output, checks the contract examples in
specs/001-analyse-plain-log/contracts/examples/ against the reducer's error
envelopes, and runs deliberate-failure self-tests that must fail.

Usage:
    python3 -I oracle/check.py
    uv run --with jsonschema python3 -I oracle/check.py --schema
"""

import copy
import json
import os
import re
import sys
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "vectors"))

import generate  # noqa: E402
import reduce  # noqa: E402

VECTORS = os.path.join(HERE, "vectors")
DIFFS = os.path.join(HERE, "diffs")
CONTRACTS = os.path.join(ROOT, "specs", "001-analyse-plain-log", "contracts")


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- registry, from the spec

def registry_messages():
    """code -> fixed message, parsed from contracts/registry.md (errors and warning meanings)."""
    messages = {}
    with open(os.path.join(CONTRACTS, "registry.md"), encoding="utf-8") as f:
        for row in f:
            cells = [c.strip() for c in row.strip().strip("|").split("|")]
            if len(cells) == 4 and re.fullmatch(r"`[A-Z_]+`", cells[0]):
                message = re.match(r"`(.*?)`", cells[3])
                if message:
                    messages[cells[0].strip("`")] = message.group(1)
    return messages


MESSAGES = registry_messages()


def error_expectation(code):
    return {"schema_version": "1.1", "tool_version": "0.1.0", "command": "analyse",
            "status": "error", "result": None, "warnings": [], "warnings_omitted": 0,
            "error": {"code": code, "message": MESSAGES[code]}}


# ---------------------------------------------------------------- expectations

def patch(expect, spec, name):
    for path, value in spec.get("set", {}).items():
        target, parts = expect, path.split(".")
        for part in parts[:-1]:
            target = target[int(part)] if isinstance(target, list) else target[part]
        last = parts[-1]
        if isinstance(target, list):
            index = int(last)
            if index == len(target):
                target.append(value)
            else:
                target[index] = value
        else:
            if last not in target:
                raise KeyError("%s: no such field %s" % (name, path))
            target[last] = value
    for path, (start, end) in spec.get("slice", {}).items():
        target, parts = expect, path.split(".")
        for part in parts[:-1]:
            target = target[part]
        target[parts[-1]] = target[parts[-1]][start:end]
    return expect


def resolve(name, seen=()):
    """The full tolerant expected envelope for a vector, following same_as chains."""
    if name in seen:
        raise ValueError("same_as cycle at %s" % name)
    spec = load(os.path.join(VECTORS, name, "expected.json"))
    if "expect" in spec:
        return copy.deepcopy(spec["expect"])
    if "error" in spec:
        return error_expectation(spec["error"])
    return patch(resolve(spec["same_as"], seen + (name,)), spec, name)


def strict_expectation(name, spec, tolerant):
    if "strict" in spec:
        return error_expectation(spec["strict"])
    if tolerant["status"] in ("complete", "error"):
        return tolerant
    raise ValueError("%s: a partial vector needs a hand-written strict expectation" % name)


def view_expectation(name, view, tolerant, folder):
    if "expect" in view:
        return view["expect"]
    if "error" in view:
        return error_expectation(view["error"])
    if "expect_file" in view:
        with open(os.path.join(folder, view["expect_file"]), encoding="utf-8") as f:
            return json.load(f)
    if view.get("same_as_tolerant"):
        return patch(copy.deepcopy(tolerant), view, name)
    raise ValueError("%s: view without an expectation" % name)


def input_path(spec, folder):
    if spec.get("input_literal") is not None:
        return spec["input_literal"]
    return os.path.join(folder, spec["events"])


# ---------------------------------------------------------------- comparison

def differences(expected, actual, path="$"):
    out = []
    if isinstance(expected, dict) and isinstance(actual, dict):
        if list(expected) != list(actual):
            out.append("%s: keys %s != %s" % (path, list(expected), list(actual)))
        for key in expected:
            if key in actual:
                out += differences(expected[key], actual[key], "%s.%s" % (path, key))
    elif isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            out.append("%s: length %d != %d" % (path, len(expected), len(actual)))
        for i, (e, a) in enumerate(zip(expected, actual)):
            out += differences(e, a, "%s[%d]" % (path, i))
    elif type(expected) is not type(actual) or expected != actual:
        out.append("%s: expected %s, got %s" % (path, json.dumps(expected), json.dumps(actual)))
    if path == "$" and not out and reduce.dumps(expected) != reduce.dumps(actual):
        out.append("$: compact serialisations differ")
    return out


def helper_checks():
    """Hand-computed cases for the exact arithmetic helpers (section 6, V06)."""
    cases = [
        (reduce.two_places(Fraction(8)), "8.00"),
        (reduce.two_places(Fraction(25)), "25.00"),
        (reduce.two_places(Fraction(1, 200)), "0.01"),     # 0.005 rounds away from zero
        (reduce.two_places(Fraction(-1, 200)), "-0.01"),
        (reduce.two_places(Fraction(1, 300)), "0.00"),
        (reduce.two_places(Fraction(-1, 300)), "0.00"),    # no negative zero
        (reduce.two_places(Fraction(2, 3)), "0.67"),
        (reduce.two_places(Fraction(1000, 3)), "333.33"),
        (reduce.ms_text(reduce.median([1000, 1001])), "1000.5"),
        (reduce.ms_text(reduce.median([3, 1, 2])), "2"),
        (reduce.ms_text(reduce.median([1, 2, 3, 4])), "2.5"),
        (reduce.median([]), None),
    ]
    return ["helper %d: expected %r, got %r" % (i, want, got)
            for i, (got, want) in enumerate(cases) if got != want]


# ---------------------------------------------------------------- runs

def run_vector(name, schema=None):
    """Every (label, problems) for one vector."""
    folder = os.path.join(VECTORS, name)
    spec = load(os.path.join(folder, "expected.json"))
    path = input_path(spec, folder)
    tolerant = resolve(name)
    runs = [("tolerant", tolerant, reduce.run_analyse(["--", path]))]
    runs.append(("strict", strict_expectation(name, spec, tolerant),
                 reduce.run_analyse(["--strict", "--", path])))
    for view in spec.get("views", []):
        runs.append((" ".join(view["args"]), view_expectation(name, view, tolerant, folder),
                     reduce.run_analyse(view["args"] + ["--", path])))
    out = []
    tolerant_actual = runs[0][2]
    for label, expected, actual in runs:
        problems = differences(expected, actual)
        if schema is not None:
            problems += ["schema: " + e.message for e in schema.iter_errors(expected)]
        out.append((label, problems))
    return out, tolerant_actual


def check_inputs():
    """Write missing generated inputs, then confirm committed inputs match the generator."""
    generate.main(["--missing"])
    problems = []
    for rel, value in generate.build_all().items():
        if callable(value):
            continue
        with open(os.path.join(VECTORS, rel), "rb") as f:
            if f.read() != value:
                problems.append("%s differs from generate.py's output" % rel)
    return problems


def check_contract_examples():
    folder = os.path.join(CONTRACTS, "examples")
    problems = []
    for filename in sorted(os.listdir(folder)):
        if not filename.endswith(".json") or filename.startswith("summary-"):
            continue
        with open(os.path.join(folder, filename), "rb") as f:
            text = f.read()
        code = json.loads(text)["error"]["code"]
        produced = (reduce.dumps(reduce.error_envelope(code)) + "\n").encode("utf-8")
        if produced != text:
            problems.append("%s: reducer's %s envelope differs" % (filename, code))
        if json.loads(text) != error_expectation(code):
            problems.append("%s: differs from registry.md's message for %s" % (filename, code))
    return problems


def self_tests():
    """Deliberate failures: each must be detected, or the check itself is broken."""
    problems = []
    expected = resolve("variant-d")
    actual = reduce.run_analyse(["--", os.path.join(VECTORS, "variant-d", "events.jsonl")])
    wrong = copy.deepcopy(expected)
    wrong["result"]["metrics"]["shuffle_read_bytes"] = "1000"
    if not differences(wrong, actual):
        problems.append("a wrong expected value was not detected")
    reordered = copy.deepcopy(expected)
    reordered["result"] = dict(reversed(list(reordered["result"].items())))
    if not differences(reordered, actual):
        problems.append("a key-order change was not detected")

    original = reduce.Reducer.apply

    def leaky(self, line, kind, payload):
        if kind == "task_end":
            key = (payload["stage_id"], payload["attempt_id"], payload["task_id"])
            if key in self.task_ends:
                payload = dict(payload, task_id=payload["task_id"] + 1000)
        return original(self, line, kind, payload)

    reduce.Reducer.apply = leaky
    try:
        leaked = reduce.run_analyse(["--", os.path.join(VECTORS, "variant-d", "events.jsonl")])
    finally:
        reduce.Reducer.apply = original
    if not differences(expected, leaked):
        problems.append("a reducer that counts duplicates twice was not detected")

    saved = MESSAGES["NO_USABLE_EVENTS"]
    MESSAGES["NO_USABLE_EVENTS"] = saved + " (changed)"
    try:
        if not check_contract_examples():
            problems.append("a changed registry message was not detected")
    finally:
        MESSAGES["NO_USABLE_EVENTS"] = saved
    return problems


def load_schema():
    import jsonschema  # only with --schema; not needed for the ordinary run
    schema = load(os.path.join(CONTRACTS, "report.schema.json"))
    return jsonschema.Draft202012Validator(schema)


def report(label, problems):
    print("%s %s" % ("ok  " if not problems else "FAIL", label))
    for p in problems[:20]:
        print("     " + p)
    return bool(problems)


def main(argv):
    schema = load_schema() if "--schema" in argv else None
    failures = 0
    failures += report("inputs match generate.py", check_inputs())
    failures += report("helpers", helper_checks())
    failures += report("contract examples", check_contract_examples())
    failures += report("self-tests (deliberate failures detected)", self_tests())

    results, envelopes = 0, {}
    for name in sorted(os.listdir(VECTORS)):
        if not os.path.isfile(os.path.join(VECTORS, name, "expected.json")):
            continue
        runs, actual = run_vector(name, schema)
        envelopes[name] = actual
        for label, problems in runs:
            results += 1
            failures += report("vector %s [%s]" % (name, label), problems)

    for filename in sorted(os.listdir(DIFFS)):
        if not filename.endswith(".json"):
            continue
        spec = load(os.path.join(DIFFS, filename))
        actual = reduce.diff(envelopes[spec["baseline"]], envelopes[spec["candidate"]])
        failures += report("diff %s" % spec["name"], differences(spec["expect"], actual))

    print("%d runs across %d vectors%s; %d failing" % (
        results, len(envelopes), ", schema-validated" if schema else "", failures))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
