#!/usr/bin/env python3
"""Export the prototype's data model for captured History Server responses.

Usage: python3 -I spikes/shsjson/tools/export_model.py SLUG...   (from the repo root)

For each SLUG captured by eval/parity/shs_capture.py, this asks the Python
prototype (proto/shs_api.py) every path the History Server answered with JSON,
and writes, under spikes/shsjson/.out/models/<SLUG>/:

  NNNN.model.json  the response's data model, in the typed form model.blood reads
  NNNN.shs.json    the History Server's captured body, byte for byte
  NNNN.proto.json  the prototype's own serialisation of the same model
  index.tsv        NNNN, path

The model carries raw values, not their text: dates as epoch milliseconds,
doubles as IEEE 754 bits. Scala maps are marked by field name and, when they
have more than four entries (or come from a JSON object), their entries are
shuffled with a fixed seed, so the serialiser must compute Scala's order itself.
Standard library only. Captures hold log content: the output stays in the
gitignored .out/ directory.
"""

import base64
import json
import os
import random
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SPIKE = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(SPIKE))
sys.path.insert(0, os.path.join(REPO, "proto"))

import shs_jackson as J  # noqa: E402
import shs_api  # noqa: E402


class DateText(str):
    """J.date's text, remembering the milliseconds it came from."""


_orig_date = J.date


def _date(ms):
    s = DateText(_orig_date(ms))
    s.ms = int(ms)
    return s


J.date = _date

# Fields whose values are Scala immutable maps, and their key kind. "J" marks
# maps decoded by JsonProtocol.mapFromJson (String to String).
SCALA_MAPS = {
    "tasks": "L",
    "executorSummary": "S",
    "killedTasksSummary": "S",
    "resources": "S",
    "executorResources": "S",
    "taskResources": "S",
    "executorLogs": "J",
    "attributes": "J",
    # Decoded by an ordinary object mapper, not mapFromJson: JSON order is insertion order.
    "processLogs": "S",
}


def model(v, rng, field=None):
    if v is None:
        return None
    if v is True or v is False:
        return v
    if isinstance(v, DateText):
        return {"t": str(v.ms)}
    if isinstance(v, float):
        return {"d": "%016x" % struct.unpack(">Q", struct.pack(">d", v))[0]}
    if isinstance(v, int):
        return {"l": str(v)}
    if isinstance(v, str):
        return {"s": v}
    if isinstance(v, (list, tuple)):
        return {"a": [model(x, rng) for x in v]}
    if isinstance(v, dict):
        kind = SCALA_MAPS.get(field)
        if kind is None:
            return {"o": [[k, {"x": 0} if x is None else model(x, rng, k)] for k, x in v.items()]}
        items = [(k, x) for k, x in v.items() if x is not None]
        if kind == "J" and not all(isinstance(x, str) for _, x in items):
            kind = "S"
        if kind == "J" or len(items) > 4:
            rng.shuffle(items)
        return {"m": kind, "e": [[str(k), model(x, rng)] for k, x in items]}
    raise TypeError(type(v))


def export(slug):
    cap = json.load(open(os.path.join(REPO, "eval", "parity", ".out", "shs", slug + ".json")))
    srv = shs_api.Server(os.path.dirname(os.path.join(REPO, cap["staged"])))
    out = os.path.join(SPIKE, ".out", "models", slug)
    os.makedirs(out, exist_ok=True)
    rng = random.Random(20261230)
    index = []
    n = 0
    for path, r in cap["responses"].items():
        if r["status"] != 200 or not (r.get("type") or "").startswith("application/json"):
            continue
        try:
            body = srv.route(path)
        except shs_api.HttpError:
            continue
        if isinstance(body, bytes):
            continue
        obj = shs_api.resolve(body)
        name = "%04d" % n
        n += 1
        with open(os.path.join(out, name + ".model.json"), "w") as f:
            json.dump(model(obj, rng), f, ensure_ascii=True, separators=(",", ":"))
        with open(os.path.join(out, name + ".shs.json"), "wb") as f:
            f.write(base64.b64decode(r["body"]))
        with open(os.path.join(out, name + ".proto.json"), "wb") as f:
            f.write(J.dumps(obj).encode("utf-8"))
        index.append("%s\t%s" % (name, path))
    with open(os.path.join(out, "index.tsv"), "w") as f:
        f.write("\n".join(index) + "\n")
    print("%s: %d JSON responses exported" % (slug, n))


if __name__ == "__main__":
    for s in sys.argv[1:]:
        export(s)
