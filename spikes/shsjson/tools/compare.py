#!/usr/bin/env python3
"""Compare serialisations of the exported models, byte for byte.

Usage: python3 -I spikes/shsjson/tools/compare.py SLUG...   (from the repo root)

For each response NNNN of each SLUG, reads from spikes/shsjson/.out/:
  models/SLUG/NNNN.shs.json     the History Server's captured body
  models/SLUG/NNNN.proto.json   the Python prototype's body
  blood/SLUG/NNNN.blood.json    the Blood serialiser's body
  gt/models/SLUG/NNNN.jvm.json  Jackson 2.21.2 and Scala 2.13.17 on the same model
and counts exact matches. A Blood body that differs from the History Server is
then checked against eval/parity/diff.py's documented normalisations (N1, N2),
keeping member order.
Standard library only.
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SPIKE = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(SPIKE))
sys.path.insert(0, os.path.join(REPO, "eval", "parity"))
sys.path.insert(0, os.path.join(REPO, "proto"))

import diff  # noqa: E402  (the U3 harness's normalisations)

OUT = os.path.join(SPIKE, ".out")


EPOCHS = ("startTimeEpoch", "endTimeEpoch", "lastUpdatedEpoch")


def ordered(v):
    """Text that keeps member order, so normalised bodies compare order-sensitively."""
    return json.dumps(v, ensure_ascii=False)


def epochs_fixed(v):
    """Put ApplicationAttemptInfo's three getter members in one fixed order.

    Jackson orders these getter-only properties by Class.getDeclaredMethods(),
    which changes between JVM launches (see FINDINGS.md), so no serialiser can
    match every History Server run byte for byte.
    """
    if isinstance(v, dict):
        out = {k: epochs_fixed(x) for k, x in v.items() if k not in EPOCHS}
        for k in EPOCHS:
            if k in v:
                out[k] = v[k]
        return out
    if isinstance(v, list):
        return [epochs_fixed(x) for x in v]
    return v


def read(*p):
    with open(os.path.join(OUT, *p), "rb") as f:
        return f.read()


def main(slugs):
    total = {"responses": 0, "blood=shs": 0, "blood=shs after N1/N2": 0,
             "blood=shs after N1/N2 and epoch order": 0, "blood!=shs": 0,
             "blood=jvm": 0, "jvm=shs": 0, "proto=shs": 0, "blood=proto": 0}
    rows = []
    for slug in slugs:
        cap = json.load(open(os.path.join(REPO, "eval", "parity", ".out", "shs", slug + ".json")))
        incomplete = any(not a.get("completed", True) for a in
                         [x for app in json.loads(__import__("base64").b64decode(cap["responses"]["/applications"]["body"]))
                          for x in app.get("attempts", [])])
        c = dict.fromkeys(total, 0)
        for line in open(os.path.join(OUT, "models", slug, "index.tsv")):
            name, path = line.rstrip("\n").split("\t", 1)
            shs = read("models", slug, name + ".shs.json")
            proto = read("models", slug, name + ".proto.json")
            blood = read("blood", slug, name + ".blood.json")
            jvm = read("gt", "models", slug, name + ".jvm.json")
            c["responses"] += 1
            c["blood=jvm"] += blood == jvm
            c["jvm=shs"] += jvm == shs
            c["proto=shs"] += proto == shs
            c["blood=proto"] += blood == proto
            if blood == shs:
                c["blood=shs"] += 1
            elif ordered(diff.normalise(json.loads(blood), incomplete)) == ordered(diff.normalise(json.loads(shs), incomplete)):
                c["blood=shs after N1/N2"] += 1
            elif ordered(epochs_fixed(diff.normalise(json.loads(blood), incomplete))) == \
                    ordered(epochs_fixed(diff.normalise(json.loads(shs), incomplete))):
                c["blood=shs after N1/N2 and epoch order"] += 1
            else:
                c["blood!=shs"] += 1
                print("DIFFERS: %s %s" % (slug, path))
        rows.append((slug, c))
        for k in total:
            total[k] += c[k]
    keys = list(total)
    print("| Input | " + " | ".join(keys) + " |")
    print("| --- " * (len(keys) + 1) + "|")
    for slug, c in rows + [("**Total**", total)]:
        print("| `%s` | " % slug + " | ".join("{:,}".format(c[k]) for k in keys) + " |")


if __name__ == "__main__":
    main(sys.argv[1:])
