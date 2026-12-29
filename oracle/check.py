#!/usr/bin/env python3
"""Cross-check the reference reducer against the hand-written expectations.

For every oracle/vectors/<name>/expected.json, run the reducer on its
events.jsonl and compare the whole envelope, key order included. For every
oracle/diffs/<name>.json, diff the two named vectors and compare. Exit 0 only
when everything matches.

An expected.json either holds a full "expect" envelope or names another
vector in "same_as" and lists dotted-path replacements in "set". Either way
the values are written by hand from the brief; this script never writes them.

Usage: python3 -I oracle/check.py
"""

import copy
import json
import os
import sys
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import reduce  # noqa: E402  (the reducer beside this file)

VECTORS = os.path.join(HERE, "vectors")
DIFFS = os.path.join(HERE, "diffs")


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def resolve(name, seen=()):
    """The full expected envelope for a vector, following same_as chains."""
    if name in seen:
        raise ValueError("same_as cycle at %s" % name)
    spec = load(os.path.join(VECTORS, name, "expected.json"))
    if "expect" in spec:
        return spec["expect"]
    expect = copy.deepcopy(resolve(spec["same_as"], seen + (name,)))
    for path, value in spec["set"].items():
        target = expect
        parts = path.split(".")
        for part in parts[:-1]:
            target = target[int(part)] if isinstance(target, list) else target[part]
        last = parts[-1]
        if isinstance(target, list):
            target[int(last)] = value
        else:
            if last not in target:
                raise KeyError("%s: no such field %s" % (name, path))
            target[last] = value
    return expect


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


def main():
    failures = 0
    results = {}

    problems = helper_checks()
    print("%s helpers" % ("ok  " if not problems else "FAIL"))
    for p in problems:
        print("     " + p)
    failures += bool(problems)

    for name in sorted(os.listdir(VECTORS)):
        folder = os.path.join(VECTORS, name)
        if not os.path.isfile(os.path.join(folder, "expected.json")):
            continue
        actual = reduce.analyse(os.path.join(folder, "events.jsonl"))
        results[name] = actual
        problems = differences(resolve(name), actual)
        print("%s vector %s" % ("ok  " if not problems else "FAIL", name))
        for p in problems:
            print("     " + p)
        failures += bool(problems)

    for filename in sorted(os.listdir(DIFFS)):
        if not filename.endswith(".json"):
            continue
        spec = load(os.path.join(DIFFS, filename))
        actual = reduce.diff(results[spec["baseline"]], results[spec["candidate"]])
        problems = differences(spec["expect"], actual)
        print("%s diff %s" % ("ok  " if not problems else "FAIL", spec["name"]))
        for p in problems:
            print("     " + p)
        failures += bool(problems)

    print("%d failing" % failures)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
