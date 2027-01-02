#!/usr/bin/env python3
"""Cross-check the reference reducer against the hand-written expectations.

For every oracle/vectors/<name>/expected.json, run the reducer on its input
in tolerant mode, with --strict, and in every listed view, and compare the
whole envelope, key order included. For every oracle/diffs/<name>.json, run
the reducer's diff on the two named inputs in tolerant mode, with --strict and
in every listed view, and compare the whole envelope and the exit code. Exit
0 only when everything matches.

An expected.json gives the tolerant envelope in one of three ways, each
written by hand from the brief and the slices' specs; this script never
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

A diffs/<name>.json names its inputs by vector ("baseline", "candidate": the
vector's events or input_literal) or by repository-relative path
("baseline_path", "candidate_path"), and gives the tolerant envelope as:

- "expect": the full envelope, where a side's result may be written
  {"$vector": NAME} (that vector's hand-written tolerant result with its stage
  rows cut to five, slice 003 Limits.diff_rows), optionally with "set";
- "error" and "side": a diff error envelope with the registry's message.

"strict" ({"error", "side"}) is the --strict expectation; without it, --strict
must give the tolerant envelope, allowed only when that is complete or an
error. "views" lists extra runs: {"args" (options placed before "--"), then
"expect", "expect_file" (also compared byte for byte), "error" with "side",
"same_as_tolerant" with "set", or "text_usage": true for a usage error in text
mode, which prints nothing; "paths" replaces the two inputs with a list of
"baseline", "candidate" or repository-relative paths; "label" names the run}.
diff_runs(name) expands one pair into its runs for tests/golden/test_diffs.py.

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
CHECKS = os.path.join(HERE, "checks")
CONTRACTS = os.path.join(ROOT, "specs", "001-analyse-plain-log", "contracts")
CONTRACTS_003 = os.path.join(ROOT, "specs", "003-findings-and-diff", "contracts")
CONTRACTS_005 = os.path.join(ROOT, "specs", "005-check", "contracts")
SCHEMA_VERSION = "1.4"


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


def diff_usage_message():
    """The diff USAGE message from slice 003's contracts/registry.md "USAGE message" table."""
    with open(os.path.join(CONTRACTS_003, "registry.md"), encoding="utf-8") as f:
        for row in f:
            cells = [c.strip() for c in row.strip().strip("|").split("|")]
            if len(cells) == 2 and cells[0] == "`diff`":
                return re.match(r"`(.*?)`", cells[1]).group(1)
    raise ValueError("no diff USAGE message in slice 003's registry.md")


def check_usage_message():
    """The check USAGE message from slice 005's contracts/registry.md "USAGE message"."""
    with open(os.path.join(CONTRACTS_005, "registry.md"), encoding="utf-8") as f:
        found = re.search(r"^\| `check` \| `(.*?)` \|$", f.read(), re.M)
    if not found:
        raise ValueError("no check USAGE message in slice 005's registry.md")
    return found.group(1)


MESSAGES = registry_messages()
DIFF_USAGE = diff_usage_message()
CHECK_USAGE = check_usage_message()


def error_expectation(code):
    return {"schema_version": SCHEMA_VERSION, "tool_version": "0.2.1", "command": "analyse",
            "status": "error", "result": None, "warnings": [], "warnings_omitted": 0,
            "error": {"code": code, "message": MESSAGES[code]}}


def diff_error_expectation(code, side):
    message = DIFF_USAGE if code == "USAGE" else MESSAGES[code]
    return {"schema_version": SCHEMA_VERSION, "tool_version": "0.2.1", "command": "diff",
            "status": "error", "result": None, "warnings": [], "warnings_omitted": 0,
            "error": {"code": code, "message": message, "side": side}}


def error_exit(code):
    """The registry exit: USAGE 2, the resource codes 6, every other input code and a
    strict rejection 3 (001a registry.md; slice 003 data-model.md exit mapping)."""
    return {"USAGE": 2, "RESOURCE_LIMIT": 6, "ARITHMETIC_OVERFLOW": 6, "INTERNAL_ERROR": 1}.get(code, 3)


def diff_exit(document):
    if document is None:
        return 2
    if document["status"] == "error":
        return error_exit(document["error"]["code"])
    return {"complete": 0, "inconclusive": 4}[document["status"]]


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
        return load_expect_file(os.path.join(folder, view["expect_file"]))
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
        # Slice 003 nearest-rank p95, v[(95n + 99) // 100] of 1..n: ranks 1, 8, 19, 19, 20, 95, 190.
        ([reduce.p95(list(range(1, n + 1))) for n in (1, 8, 19, 20, 21, 100, 200)], [1, 8, 19, 19, 20, 95, 190]),
        (reduce.union_length([(0, 10), (10, 20), (5, 8), (30, 31)]), 21),   # touching, nested, disjoint
        (reduce.clip((500, 2500), 1000, 2000), (1000, 2000)),
        (reduce.clip((3000, 4000), 1000, 2000), None),
        (reduce.clip((1500, 1500), 1000, 2000), None),
        # Slice 003 SettingValue equality (data-model.md; T041's cases).
        (len({reduce.setting_meaning(v) for v in ("4g", "4096m", "4294967296b", "4194304k", "4096MB")}), 1),
        (reduce.setting_meaning("512mb") == reduce.setting_meaning("512m"), True),
        (reduce.setting_meaning("1t") == reduce.setting_meaning("1024g"), True),
        (reduce.setting_meaning("4g") == reduce.setting_meaning("4097m"), False),
        (len({reduce.setting_meaning(v) for v in ("true", "TRUE", "True")}), 1),
        (reduce.setting_meaning("true") == reduce.setting_meaning("false"), False),
        (reduce.setting_meaning("0.5") == reduce.setting_meaning("0.50"), True),
        (reduce.setting_meaning("16") == reduce.setting_meaning("16.0"), True),
        (reduce.setting_meaning("0.6") == reduce.setting_meaning("0.61"), False),
        (reduce.setting_meaning("4096") == reduce.setting_meaning("4g"), False),
        (reduce.setting_meaning("1") == reduce.setting_meaning("true"), False),
        (reduce.setting_meaning("999999999999999999p"), ("Size", 999999999999999999 * 2 ** 50)),
        # Signed percentages never "-0.00" (CMP-03).
        (reduce.delta("10000", "9999")["percent"], "-0.01"),
        (reduce.delta("100000", "99999")["percent"], "0.00"),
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


# ---------------------------------------------------------------- diff pairs

def diff_names():
    """Every pair under oracle/diffs/, by name."""
    return sorted(f[:-5] for f in os.listdir(DIFFS) if f.endswith(".json"))


def vector_input(name):
    folder = os.path.join(VECTORS, name)
    return input_path(load(os.path.join(folder, "expected.json")), folder)


def pair_paths(spec):
    """(baseline path, candidate path) of a pair."""
    out = []
    for side in ("baseline", "candidate"):
        if side + "_path" in spec:
            out.append(os.path.join(ROOT, spec[side + "_path"]))
        else:
            out.append(vector_input(spec[side]))
    return out


def side_result(ref, pair):
    """{"$vector": NAME, "set": {...}}: that vector's hand-written tolerant result, stage
    rows cut to five (slice 003 FrozenSide.result), then the pair's own changes."""
    tolerant = resolve(ref["$vector"])
    if tolerant["status"] == "error":
        raise ValueError("%s: $vector %s is an error" % (pair, ref["$vector"]))
    result = tolerant["result"]
    result["stages"] = result["stages"][:reduce.DIFF_ROWS]
    result["stages_omitted"] = max(0, result["stage_count"] - reduce.DIFF_ROWS)
    return patch({"result": result}, {"set": {"result." + k: v for k, v in ref.get("set", {}).items()}},
                 pair)["result"]


def expand(value, pair):
    if isinstance(value, dict):
        if "$vector" in value:
            return side_result(value, pair)
        return {k: expand(v, pair) for k, v in value.items()}
    if isinstance(value, list):
        return [expand(v, pair) for v in value]
    return value


def diff_tolerant(name, spec):
    if "error" in spec:
        return diff_error_expectation(spec["error"], spec["side"])
    if "expect" in spec:
        return expand(copy.deepcopy(spec["expect"]), name)
    if "expect_file" in spec:
        return load_expect_file(os.path.join(DIFFS, spec["expect_file"]))
    raise ValueError("%s: a pair needs expect, expect_file or error" % name)


def example_003(path):
    """Slice 003's published contract example as this build prints it: the
    example declares schema 1.1, and the later renumberings (1.2 by slice 002, 1.3 by slice 011, 1.4 by slice 005) change
    only `schema_version` (docs/plan.md coordination notes). Answers the
    bytes."""
    with open(path, "rb") as f:
        text = f.read()
    for old in (b'"schema_version":"1.1"', b'"schema_version": "1.1"'):
        if old in text:
            return text.replace(old, old.replace(b"1.1", SCHEMA_VERSION.encode("ascii")), 1)
    raise ValueError("%s: slice 003's examples are schema 1.1" % os.path.basename(path))


def load_expect_file(path):
    """An expectation file; slice 003's contract examples through example_003."""
    path = os.path.normpath(path)
    if path.startswith(CONTRACTS_003 + os.sep):
        return json.loads(example_003(path))
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def diff_view_expectation(name, view, tolerant):
    if view.get("text_usage"):
        return None
    if "error" in view:
        return diff_error_expectation(view["error"], view.get("side"))
    if "expect_file" in view:
        return load_expect_file(os.path.join(DIFFS, view["expect_file"]))
    if "expect" in view:
        return expand(copy.deepcopy(view["expect"]), name)
    if view.get("same_as_tolerant"):
        return patch(copy.deepcopy(tolerant), view, name)
    raise ValueError("%s: view without an expectation" % name)


def diff_runs(name):
    """Every run of one pair: [{"label", "args", "expect", "exit"}], where args follow
    the word diff, expect is the whole envelope (None for a text-mode usage error,
    which prints nothing on stdout) and exit is the expected exit code."""
    spec = load(os.path.join(DIFFS, name + ".json"))
    baseline, candidate = pair_paths(spec)
    tolerant = diff_tolerant(name, spec)
    runs = [{"label": "tolerant", "args": ["--json", "--", baseline, candidate], "expect": tolerant}]
    if "strict" in spec:
        strict = diff_error_expectation(spec["strict"]["error"], spec["strict"]["side"])
    elif tolerant["status"] in ("complete", "error"):
        strict = tolerant
    else:
        raise ValueError("%s: an inconclusive pair needs a hand-written strict expectation" % name)
    runs.append({"label": "strict", "args": ["--json", "--strict", "--", baseline, candidate],
                 "expect": strict})
    for view in spec.get("views", []):
        named = {"baseline": baseline, "candidate": candidate}
        paths = [named.get(p) or os.path.join(ROOT, p) for p in view.get("paths", ["baseline", "candidate"])]
        run = {"label": view.get("label", " ".join(view["args"])), "args": view["args"] + ["--"] + paths,
               "expect": diff_view_expectation(name, view, tolerant)}
        if "expect_file" in view:
            run["expect_file"] = os.path.normpath(os.path.join(DIFFS, view["expect_file"]))
        runs.append(run)
    for run in runs:
        run["exit"] = diff_exit(run["expect"])
    return runs


def check_diff(name, schema=None):
    out = []
    for run in diff_runs(name):
        document, code = reduce.run_diff(run["args"])
        if run["expect"] is None:
            problems = [] if document is None else ["expected no document, got one"]
        elif document is None:
            problems = ["expected a document, got none"]
        else:
            problems = differences(run["expect"], document)
            if schema is not None:
                problems += ["schema: " + e.message for e in schema.iter_errors(run["expect"])]
        if code != run["exit"]:
            problems.append("exit: expected %d, got %d" % (run["exit"], code))
        if "expect_file" in run and document is not None:
            want = example_003(run["expect_file"]) if run["expect_file"].startswith(CONTRACTS_003 + os.sep) else open(run["expect_file"], "rb").read()
            if (reduce.dumps(document) + "\n").encode("utf-8") != want:
                problems.append("stdout differs from %s byte for byte" % os.path.basename(run["expect_file"]))
        out.append((run["label"], problems))
    return out


# ---------------------------------------------------------------- check (slice 005)
#
# An oracle/checks/<name>.json names a hand-checked diff pair ("diff") and the
# policy flags ("args"), and gives by hand only what check adds: the status and
# the policy ("expect": {"status", "policy"}), or nothing for a pair whose diff
# is an error, which check reports with command "check". The whole envelope is
# the diff pair's envelope with command "check", that status and `policy`
# appended to the result (spec CHK-04). "strict" follows the diff pair's strict
# run unless given. "views" are {"args", then "fields" (the tolerant result cut
# to those keys), "summary": true (the diff pair's --json --summary view plus
# the policy), "expect_file" (compared byte for byte too), "usage": "json" or
# "text", or "expect" with "status" and "policy" for the same diff; "paths"
# replaces the two inputs with a list of "baseline", "candidate" or
# repository-relative paths, as in a diff view}.

def check_names():
    """Every pair under oracle/checks/, by name."""
    return sorted(f[:-5] for f in os.listdir(CHECKS) if f.endswith(".json"))


def check_error_expectation(code, side):
    document = diff_error_expectation(code, side)
    document["command"] = "check"
    if code == "USAGE":
        document["error"]["message"] = CHECK_USAGE
    return document


def as_check(diff_document, added, name):
    """The check envelope from a diff envelope and {"status", "policy"}."""
    if diff_document["status"] == "error":
        if added is not None:
            raise ValueError("%s: the diff pair is an error, so the check gives no policy" % name)
        return check_error_expectation(diff_document["error"]["code"], diff_document["error"]["side"])
    if added is None or set(added) != {"status", "policy"}:
        raise ValueError("%s: a check of a complete or inconclusive diff needs status and policy" % name)
    document = copy.deepcopy(diff_document)
    document["command"] = "check"
    document["status"] = added["status"]
    document["result"]["policy"] = copy.deepcopy(added["policy"])
    return document


def check_exit(document):
    if document is None:
        return 2
    if document["status"] == "error":
        return error_exit(document["error"]["code"])
    return {"complete": 0, "breach": 5, "inconclusive": 4}[document["status"]]


def check_runs(name):
    """Every run of one check pair: [{"label", "args", "expect", "exit"}], args after
    the word check, as diff_runs gives them."""
    spec = load(os.path.join(CHECKS, name + ".json"))
    pair = spec["diff"]
    pair_spec = load(os.path.join(DIFFS, pair + ".json"))
    baseline, candidate = pair_paths(pair_spec)
    runs_of_diff = diff_runs(pair)
    diff_tolerant_doc, diff_strict_doc = runs_of_diff[0]["expect"], runs_of_diff[1]["expect"]
    added = spec.get("expect")
    tolerant = as_check(diff_tolerant_doc, added, name)
    flags = spec["args"]
    runs = [{"label": "tolerant", "args": ["--json"] + flags + ["--", baseline, candidate], "expect": tolerant}]
    if "strict" in spec:
        strict = check_error_expectation(spec["strict"]["error"], spec["strict"]["side"])
    elif diff_strict_doc["status"] == "error":
        strict = check_error_expectation(diff_strict_doc["error"]["code"], diff_strict_doc["error"]["side"])
    else:
        strict = tolerant
    runs.append({"label": "strict", "args": ["--json", "--strict"] + flags + ["--", baseline, candidate],
                 "expect": strict})
    for view in spec.get("views", []):
        named = {"baseline": baseline, "candidate": candidate}
        paths = [named.get(p) or os.path.join(ROOT, p) for p in view.get("paths", ["baseline", "candidate"])]
        run = {"label": view.get("label", " ".join(view["args"])), "args": view["args"] + ["--"] + paths}
        if "usage" in view:
            run["expect"] = check_error_expectation("USAGE", None) if view["usage"] == "json" else None
        elif "fields" in view:
            document = copy.deepcopy(tolerant)
            document["result"] = {k: v for k, v in tolerant["result"].items() if k in view["fields"]}
            run["expect"] = document
        elif view.get("summary"):
            summary = [r for r in runs_of_diff if r["args"][:2] == ["--json", "--summary"]]
            if not summary:
                raise ValueError("%s: diff pair %s has no --json --summary view" % (name, pair))
            run["expect"] = as_check(summary[0]["expect"], added, name)
        elif "expect_file" in view:
            path = os.path.normpath(os.path.join(CHECKS, view["expect_file"]))
            run["expect"] = load(path)
            run["expect_file"] = path
        elif "expect" in view:
            run["expect"] = as_check(diff_tolerant_doc, view["expect"], name)
        else:
            raise ValueError("%s: view without an expectation" % name)
        runs.append(run)
    for run in runs:
        run["exit"] = check_exit(run["expect"])
    return runs


def check_check(name, schema=None):
    out = []
    for run in check_runs(name):
        document, code = reduce.run_check(run["args"])
        if run["expect"] is None:
            problems = [] if document is None else ["expected no document, got one"]
        elif document is None:
            problems = ["expected a document, got none"]
        else:
            problems = differences(run["expect"], document)
            if schema is not None:
                problems += ["schema: " + e.message for e in schema.iter_errors(run["expect"])]
        if code != run["exit"]:
            problems.append("exit: expected %d, got %d" % (run["exit"], code))
        if "expect_file" in run and document is not None:
            if (reduce.dumps(document) + "\n").encode("utf-8") != open(run["expect_file"], "rb").read():
                problems.append("stdout differs from %s byte for byte" % os.path.basename(run["expect_file"]))
        out.append((run["label"], problems))
    return out


def check_summary_sizes():
    """Spec CHK-05 and SO-53: every check --summary document is at most 8,192 bytes."""
    problems, sizes = [], []
    for name in check_names():
        for run in check_runs(name):
            if "--summary" in run["args"] and run["expect"] and run["expect"]["status"] != "error":
                size = len(reduce.dumps(run["expect"]).encode("utf-8")) + 1
                sizes.append("%s %d" % (name, size))
                if size > 8192:
                    problems.append("%s: check summary of %d bytes exceeds 8192" % (name, size))
    print("     check summaries: %s" % (", ".join(sizes) or "none"))
    return problems


def check_check_examples():
    """Slice 005's error examples against the reducer and the registries."""
    problems = []
    folder = os.path.join(CONTRACTS_005, "examples")
    for filename in sorted(os.listdir(folder)):
        if not filename.endswith(".json"):
            continue
        with open(os.path.join(folder, filename), "rb") as f:
            text = f.read()
        example = json.loads(text)
        if example["schema_version"] != SCHEMA_VERSION or example["command"] != "check":
            problems.append("%s: not a schema %s check document" % (filename, SCHEMA_VERSION))
        if example["status"] != "error":
            continue
        code, side = example["error"]["code"], example["error"]["side"]
        if (reduce.dumps(reduce.check_error(code, side)) + "\n").encode("utf-8") != text:
            problems.append("%s: reducer's check %s envelope differs" % (filename, code))
        if example != check_error_expectation(code, side):
            problems.append("%s: differs from the registries' message for %s" % (filename, code))
    return problems


def check_self_tests():
    """Deliberate failures in the reducer's policy; each must be detected."""
    problems = []
    original_policy = reduce.policy

    def equality_breaches(full, partial, comparable, given):
        pol, verdict = original_policy(full, partial, comparable, given)
        for x in pol["limits"]:
            if x["verdict"] == "pass" and x["absolute"] not in (None, "0") and not x["absolute"].startswith("-"):
                x["verdict"] = "breach"
        return pol, verdict

    def rounded_compare(full, partial, comparable, given):
        pol, verdict = original_policy(full, partial, comparable, given)
        for x in pol["limits"]:
            if x["verdict"] in ("pass", "breach") and x["percent"] is not None and x["name"].endswith("_pct"):
                x["verdict"] = "breach" if Fraction(x["percent"]) >= Fraction(x["limit"]) else "pass"
        return pol, verdict

    def reasons_ignored(full, partial, comparable, given):
        return original_policy(full, False, True, given) if not partial else original_policy(full, partial, True, given)

    def pass_over_inconclusive(full, partial, comparable, given):
        pol, verdict = original_policy(full, partial, comparable, given)
        if verdict == "inconclusive" and not pol["reasons"]:
            pol["verdict"] = verdict = "pass"
        return pol, verdict

    def partial_unlisted(full, partial, comparable, given):
        pol, verdict = original_policy(full, partial, comparable, given)
        pol["reasons"] = [r for r in pol["reasons"] if r != "PARTIAL_INPUT"]
        return pol, verdict

    for broken, what in [(equality_breaches, "equality treated as a breach"),
                         (rounded_compare, "a comparison on the rounded percent"),
                         (reasons_ignored, "a missing --comparable that fails to suppress a verdict"),
                         (pass_over_inconclusive, "an inconclusive limit outranked by pass"),
                         (partial_unlisted, "PARTIAL_INPUT left out of policy.reasons")]:
        reduce.policy = broken
        try:
            failed = any(p for name in check_names() for _, p in check_check(name))
        finally:
            reduce.policy = original_policy
        if not failed:
            problems.append("%s was not detected" % what)
    return problems


def summary_sizes():
    """SO-21: every non-error diff summary is at most 6,144 bytes; the median is at most 1,152."""
    sizes = []
    for name in diff_names():
        for run in diff_runs(name):
            if run["args"][:2] == ["--json", "--summary"] and run["expect"] and run["expect"]["status"] != "error":
                sizes.append((len(reduce.dumps(run["expect"]).encode("utf-8")) + 1, name))
    problems = ["%s: summary of %d bytes exceeds 6144" % (n, s) for s, n in sizes if s > 6144]
    ordered = sorted(s for s, _ in sizes)
    if ordered:
        mid = len(ordered) // 2
        median = ordered[mid] if len(ordered) % 2 else Fraction(ordered[mid - 1] + ordered[mid], 2)
        print("     diff summaries: %d, median %s bytes, sizes %s" % (
            len(ordered), median, ", ".join("%s %d" % (n, s) for s, n in sorted(sizes, key=lambda x: x[1]))))
        if median > 1152:
            problems.append("median summary size %s exceeds 1152" % median)
    return problems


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
    """001a's error examples (written for schema 1.0; slice 003 changes only
    schema_version for analyse) and slice 003's diff error examples."""
    problems = []
    folder = os.path.join(CONTRACTS, "examples")
    for filename in sorted(os.listdir(folder)):
        if not filename.endswith(".json") or filename.startswith("summary-"):
            continue
        with open(os.path.join(folder, filename), encoding="utf-8") as f:
            example = json.load(f)
        if example["schema_version"] != "1.0":
            problems.append("%s: 001a's examples are schema 1.0" % filename)
        example["schema_version"] = SCHEMA_VERSION
        code = example["error"]["code"]
        if reduce.dumps(reduce.error_envelope(code)) != reduce.dumps(example):
            problems.append("%s: reducer's %s envelope differs" % (filename, code))
        if example != error_expectation(code):
            problems.append("%s: differs from registry.md's message for %s" % (filename, code))
    folder = os.path.join(CONTRACTS_003, "examples")
    for filename in sorted(os.listdir(folder)):
        if not filename.endswith(".json") or "summary" in filename:
            continue
        text = example_003(os.path.join(folder, filename))
        example = json.loads(text)
        code, side = example["error"]["code"], example["error"]["side"]
        produced = (reduce.dumps(reduce.diff_error(code, side)) + "\n").encode("utf-8")
        if produced != text:
            problems.append("%s: reducer's diff %s envelope differs" % (filename, code))
        if example != diff_error_expectation(code, side):
            problems.append("%s: differs from the registries' message for %s" % (filename, code))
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

    # Diff: a wrong delta, a reducer that ignores a partial side, and one that
    # opens the candidate after a fatal baseline must each be detected.
    run = diff_runs("b-vs-c")[0]
    wrong = copy.deepcopy(run["expect"])
    wrong["result"]["deltas"]["outside_stages_ms"]["absolute"] = "0"
    if not differences(wrong, reduce.run_diff(run["args"])[0]):
        problems.append("a wrong diff delta was not detected")

    original_read = reduce.read_input

    def never_partial(*args, **kwargs):
        side = original_read(*args, **kwargs)
        if side.get("status") == "partial":
            side["status"] = "complete"
        return side

    def candidate_first(*args, **kwargs):
        side = original_read(*args, **kwargs)
        if side["error"] is not None and "baseline_opened" not in candidate_first.__dict__:
            candidate_first.baseline_opened = True
            return original_read(os.path.join(VECTORS, "input-missing", "absent.jsonl"))
        candidate_first.baseline_opened = True
        return side

    for broken, pair, what in [(never_partial, "b-vs-truncated", "a reducer that ignores a partial side"),
                               (candidate_first, "empty-vs-b", "a candidate error reported over a fatal baseline")]:
        reduce.read_input = broken
        try:
            failed = any(problems_ for _, problems_ in check_diff(pair))
        finally:
            reduce.read_input = original_read
        if not failed:
            problems.append("%s was not detected" % what)

    # Slice 011: a wrong efficiency value, and a reducer that takes a ratio's
    # delta from the rounded values rather than the exact fractions, must each
    # be detected.
    expected = resolve("efficiency-e")
    wrong = copy.deepcopy(expected)
    wrong["result"]["efficiency"]["shuffle_read_bytes_per_input_byte"]["value"] = "0.61"
    if not differences(wrong, reduce.run_analyse(["--", os.path.join(VECTORS, "efficiency-e", "events.jsonl")])):
        problems.append("a wrong efficiency value was not detected")
    original_fractions = reduce.efficiency_fractions

    def rounded_first(result):
        return {k: (None if f is None else Fraction(reduce.two_places(f)), r)
                for k, (f, r) in original_fractions(result).items()}

    reduce.efficiency_fractions = rounded_first
    try:
        failed = any(problems_ for _, problems_ in check_diff("efficiency-input-doubled"))
    finally:
        reduce.efficiency_fractions = original_fractions
    if not failed:
        problems.append("a ratio delta taken from rounded values was not detected")

    saved = MESSAGES["NO_USABLE_EVENTS"]
    MESSAGES["NO_USABLE_EVENTS"] = saved + " (changed)"
    try:
        if not check_contract_examples():
            problems.append("a changed registry message was not detected")
    finally:
        MESSAGES["NO_USABLE_EVENTS"] = saved
    return problems


def load_schema():
    """The published 1.4 schema (slice 003 T061 for 1.1; slice 002 renumbered it 1.2; slice 011 extended it to 1.3; slice 005 publishes 1.4), which every expectation now targets."""
    import jsonschema  # only with --schema; not needed for the ordinary run
    path = os.path.join(ROOT, "schema", "report-1.4.schema.json")
    if not os.path.exists(path):
        raise SystemExit("--schema needs schema/report-1.4.schema.json")
    return jsonschema.Draft202012Validator(load(path))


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

    pairs = 0
    for name in diff_names():
        pairs += 1
        for label, problems in check_diff(name, schema):
            results += 1
            failures += report("diff %s [%s]" % (name, label), problems)
    failures += report("diff summary sizes (SO-21)", summary_sizes())

    checks = 0
    if os.path.isdir(CHECKS):
        failures += report("check contract examples", check_check_examples())
        failures += report("check self-tests (deliberate failures detected)", check_self_tests())
        for name in check_names():
            checks += 1
            for label, problems in check_check(name, schema):
                results += 1
                failures += report("check %s [%s]" % (name, label), problems)
        failures += report("check summary sizes (SO-53)", check_summary_sizes())

    print("%d runs across %d vectors, %d diff pairs and %d check pairs%s; %d failing" % (
        results, len(envelopes), pairs, checks, ", schema-validated" if schema else "", failures))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
