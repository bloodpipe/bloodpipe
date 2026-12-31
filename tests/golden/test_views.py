#!/usr/bin/env python3
"""The --summary and --fields views (CLI-07, CLI-08; SO-06).

For every vector of the US1 and US2 lists and both FX1 plain captures,
`analyse --summary --json` must equal `oracle/reduce.py analyse --summary` and
be at most 4,096 bytes; every size is printed. The median over the non-error
summaries of the vectors must be at most 1,024 bytes; the FX1 capture sizes
are reported separately. `analyse --json --fields` for three field sets must
equal the oracle's, and `analyse --summary` text on baseline B must equal the
worked example in contracts/text-output.md.
"""

import json
import os
import re
import statistics
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "inputs"))

import harness  # noqa: E402
import check  # noqa: E402
from test_vectors import US1_VECTORS  # noqa: E402
from test_damaged import DAMAGED  # noqa: E402
from test_zip import ACCEPTED, REFUSED  # noqa: E402

FIELD_SETS = ["runtime_ms,tasks", "stages,findings", "settings,coverage,samples"]


def oracle(args):
    proc = subprocess.run([sys.executable, "-I", os.path.join(harness.ORACLE, "reduce.py"), "analyse"] + args,
                          stdout=subprocess.PIPE, check=True)
    return harness.compact(json.loads(proc.stdout))


def main():
    suite = harness.Suite("test_views")
    sizes = []
    inputs = []
    for name in US1_VECTORS + DAMAGED + ACCEPTED + REFUSED:
        inputs.append((name, check.input_path(harness.vector_spec(name), os.path.join(harness.VECTORS, name))))
    for name, path in inputs:
        run = harness.run(["analyse", "--summary", "--json", "--", path])
        suite.equal("%s summary" % name, run.out, oracle(["--summary", "--", path]))
        suite.check("%s summary at most 4,096 bytes" % name, len(run.out) <= 4096, len(run.out))
        if b'"status":"error"' not in run.out:
            sizes.append(len(run.out))
        print("summary %s: %d bytes" % (name, len(run.out)))
    # Slice 002 (task T036; contracts/cli.md): the text layout's source line
    # carries the family, segment count and compaction. 001a's summary layout
    # has no source line, so its JSON and text stay as the oracle gives them
    # (spec.md implementation clarifications, 31 December 2026).
    for name, want in (("rolling-b3", "Source: spark, Spark version n/a, 3 segments\n"),
                       ("rolling-compacted", ", compacted\n"),
                       ("dbc-rollover", "Source: databricks_classic, Spark version 4.1.4, 3 segments\n"),
                       ("emr-version", "Source: emr, Spark version 3.0.1-amzn-0, 1 segment\n")):
        path = harness.vector_input(name)
        summary = harness.run(["analyse", "--summary", "--json", "--", path])
        suite.equal("%s summary" % name, summary.out, oracle(["--summary", "--", path]))
        run = harness.run(["analyse", "--", path])
        line = [l + "\n" for l in run.out.decode("utf-8").split("\n") if l.startswith("Source: ")]
        suite.check("%s text source line" % name, len(line) == 1 and line[0].endswith(want), line)
    median = statistics.median(sizes)
    print("summary median over %d non-error vector summaries: %d bytes" % (len(sizes), median))
    suite.check("median summary at most 1,024 bytes", median <= 1024, median)
    for version in ("3.5.10", "4.1.4"):
        folder = os.path.join(harness.ROOT, "fixtures", "spark", version, "plain", "events")
        path = os.path.join(folder, sorted(os.listdir(folder))[0])
        run = harness.run(["analyse", "--summary", "--json", path])
        suite.equal("FX1 %s summary" % version, run.out, oracle(["--summary", "--", path]))
        suite.check("FX1 %s summary at most 4,096 bytes" % version, len(run.out) <= 4096, len(run.out))
        print("summary FX1 %s plain capture: %d bytes" % (version, len(run.out)))
    for name in ("baseline-b", "many-stages", "many-warnings", "stage-retry"):
        path = harness.vector_input(name)
        for fields in FIELD_SETS:
            run = harness.run(["analyse", "--json", "--fields", fields, path])
            suite.equal("%s --fields %s" % (name, fields), run.out, oracle(["--fields", fields, "--", path]))
        run = harness.run(["analyse", "--json", "--fields", "stages", "--top", "1", path])
        suite.equal("%s --fields stages --top 1" % name, run.out, oracle(["--fields", "stages", "--top", "1", "--", path]))
    with open(os.path.join(harness.CONTRACTS, "text-output.md"), encoding="utf-8") as f:
        example = re.findall(r"```text\n(.*?)```", f.read(), re.S)[-1]
    text = harness.run(["analyse", "--summary", harness.vector_input("baseline-b")])
    suite.equal("baseline-b summary text", text.out.decode("utf-8"), example)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
