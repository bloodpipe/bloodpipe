#!/usr/bin/env python3
"""AC-04 equivalence (task T033; slice 002 spec EQ-01, SO-09).

For every form oracle/vectors/forms.py writes (each codec, rolling splits
into two segments and one segment per line, plain and compressed segments,
and a ZIP of each), `analyse --json` must give the plain vector's
hand-written expectation: the same `status`, every `result` member except
`source` byte for byte, and warnings with the same codes and counts
(locations follow the segments). The section 12 vectors and the V06
huge-counters and above-u64 vectors are among them. A codec whose gate
failed (COD-06) is expected to be refused with UNSUPPORTED_CODEC.
"""

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

import harness  # noqa: E402

FORMS = os.path.join(harness.ORACLE, ".out", "forms")
GATED = {"lz4": "LZ4", "snappy": "Snappy", "lzf": "LZF"}


def enabled_codecs():
    text = harness.run(["analyse", "--help"]).out.decode("utf-8", "replace")
    line = [l for l in text.splitlines() if l.startswith("PATH is one event log")]
    return {c for c, n in GATED.items() if line and n in line[0]}


def comparable(doc):
    result = doc["result"]
    rest = None if result is None else {k: v for k, v in result.items() if k != "source"}
    warnings = sorted((w["code"], w["count"]) for w in doc["warnings"])
    return json.dumps(doc["status"]), json.dumps(rest, separators=(",", ":")), warnings


def main():
    subprocess.run([sys.executable, "-I", os.path.join(harness.VECTORS, "forms.py")], check=True,
                   stdout=subprocess.DEVNULL)
    suite = harness.Suite("test_equivalence")
    on = enabled_codecs()
    forms = 0
    for name in sorted(os.listdir(FORMS)):
        want = comparable(harness.expectation(name))
        for form in sorted(os.listdir(os.path.join(FORMS, name))):
            path = os.path.join(FORMS, name, form)
            run = harness.run(["analyse", "--json", "--", path])
            doc = json.loads(run.out)
            codec = form.split(".")[0]
            label = "%s %s" % (name, form)
            forms += 1
            if codec in GATED and codec not in on:
                suite.equal(label, doc["error"] and doc["error"]["code"], "UNSUPPORTED_CODEC")
                continue
            got = comparable(doc)
            suite.equal(label + " status", got[0], want[0])
            suite.equal(label + " result", got[1], want[1])
            suite.equal(label + " warning codes and counts", got[2], want[2])
    suite.check("forms written", forms > 500, forms)
    print("test_equivalence: %d forms" % forms)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
