#!/usr/bin/env python3
"""The boundary of the History Server exception (task T061; research R21, Governance item 3).

Behaviour, on one synthetic log (baseline-b with one task end lacking `Task
Metrics` and one task whose infos lack `Partition ID`):
- `analyse --json` reports the task as unmeasured, writes compact JSON with
  `schema_version` and `tool_version`, prints no application name, and
  emits only non-negative counters;
- `api` shows the History Server's zeros for that task, the application
  name, and a `partitionId` of -1.

Source, by scanning the tracked .blood files:
- no module under cli/ other than cli/api.blood uses a name defined in shs/;
- shs/ uses no name defined in spark/project.blood or replay/;
- the Long-to-Double cast (`.to_f64()`) and `Double.parseDouble`
  (`parse_f64`) in shs/ occur only in the functions research R20 lists
  (`distribution_value`, `resource_amount`, `average_value`,
  `ms_duration_to_string`, `bytes_to_string`), in `quantile_index` (Spark's
  `(q * count).toLong` on a count, not on a measured value), in Jackson's
  number-node readers of shs/jdom.blood (`x_double`, `as_text`,
  `jd_exact_long`), and in `parse_quantiles`, which reads a request
  parameter, never input.

Spark's default substitutions are checked by behaviour (the goldens and
shs/decode_tests.blood), not by this scan.

Usage:
    python3 -I tests/policy/test_exception_boundary.py
"""

import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

import harness  # noqa: E402

SRC = os.path.join(harness.ROOT, "oracle", "vectors", "baseline-b", "events.jsonl")
CAST_ALLOWED = {"distribution_value", "resource_amount", "average_value", "ms_duration_to_string", "bytes_to_string",
                "quantile_index", "JDoc.x_double", "JDoc.as_text", "jd_exact_long", "parse_quantiles"}
DEF = re.compile(r"^\s*(?:pub\s+)?(?:linear\s+)?(?:fn|struct|enum|const)\s+([A-Za-z_][A-Za-z0-9_]*)")
FN = re.compile(r"^\s*(?:pub\s+|priv\s+)?fn\s+([A-Za-z_][A-Za-z0-9_.]*)\s*\(")
# A Blood raw string: r#"..."# with one or more matching hashes. The scanned
# raw strings are single-line; a raw string's JSON text is data, not code.
RAW_STRING = re.compile(r'r(#+)"(.*?)"\1')


def tracked():
    out = subprocess.run(["git", "ls-files", "-z", "--", "*.blood"], cwd=harness.ROOT, stdout=subprocess.PIPE, check=True)
    files = [f for f in out.stdout.decode().split("\0") if f and not f.startswith("spikes/")]
    untracked = subprocess.run(["git", "ls-files", "-z", "--others", "--exclude-standard", "--", "*.blood"],
                               cwd=harness.ROOT, stdout=subprocess.PIPE, check=True)
    files += [f for f in untracked.stdout.decode().split("\0") if f and not f.startswith("spikes/")]
    return [f for f in files if not f.endswith("_tests.blood")]


def code_lines(rel):
    with open(os.path.join(harness.ROOT, rel), encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            line = RAW_STRING.sub('""', line)
            yield n, re.sub(r'"(?:[^"\\]|\\.)*"', '""', line.split("//", 1)[0])


def defined(files):
    names = set()
    for rel in files:
        for _, line in code_lines(rel):
            m = DEF.match(line)
            if m:
                names.add(m.group(1))
    return names


def uses(rel, names):
    found = set()
    for n, line in code_lines(rel):
        if DEF.match(line) or FN.match(line):
            line = line.split("(", 1)[1] if "(" in line else ""
        for tok in re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", line):
            if tok in names:
                found.add((tok, n))
    return found


def synthetic(path):
    out, metrics_dropped, partition_dropped = [], False, False
    with open(SRC) as f:
        for raw in f:
            ev = json.loads(raw)
            if ev["Event"] == "SparkListenerTaskEnd" and not metrics_dropped:
                ev.pop("Task Metrics", None)
                metrics_dropped = True
            # Task 0's info, at its start and its end, without `Partition ID`.
            if ev["Event"] in ("SparkListenerTaskStart", "SparkListenerTaskEnd") and ev["Task Info"]["Task ID"] == 0:
                ev["Task Info"].pop("Partition ID", None)
                partition_dropped = True
            out.append(json.dumps(ev, separators=(",", ":")))
    with open(path, "w") as f:
        f.write("\n".join(out) + "\n")


def main():
    suite = harness.Suite("test_exception_boundary")
    binary = harness.binary()
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
        log = os.path.join(d, "events.jsonl")
        synthetic(log)
        a = subprocess.run([binary, "analyse", "--json", log], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        suite.equal("analyse exits 0", a.returncode, 0)
        doc = json.loads(a.stdout)
        suite.check("analyse writes compact JSON", b"\n " not in a.stdout and a.stdout.endswith(b"\n"), a.stdout[:80])
        suite.check("analyse carries schema_version and tool_version", "schema_version" in doc and "tool_version" in doc, list(doc))
        suite.equal("analyse reports the task as unmeasured", doc["result"]["unmeasured_attempts"], 1)
        suite.check("analyse prints no application name", b"synthetic\"" not in a.stdout.replace(b"\"synthetic stage", b""), a.stdout[:200])
        negatives = re.findall(rb'":"?-\d', a.stdout)
        suite.check("analyse emits only non-negative counters", not negatives, negatives[:3])
        app = "/applications/app-synthetic-0001"
        r = subprocess.run([binary, "api", log, app + "/stages/7/0/taskList?length=100"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        tasks = json.loads(r.stdout)
        zeroed = [t for t in tasks if t.get("taskMetrics", {}).get("executorRunTime") == 0]
        suite.check("api shows the History Server's zeros", len(zeroed) == 1, [t["taskId"] for t in zeroed])
        suite.check("api writes a partitionId of -1", any(t["partitionId"] == -1 for t in tasks), [t["partitionId"] for t in tasks])
        r = subprocess.run([binary, "api", log, app], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        suite.check("api shows the application name", b'"name" : "synthetic"' in r.stdout, r.stdout[:120])
    files = tracked()
    shs = [f for f in files if f.startswith("shs/")]
    shs_names = defined(shs)
    for rel in files:
        if rel.startswith("cli/") and rel != "cli/api.blood":
            for tok, n in sorted(uses(rel, shs_names)):
                suite.check("%s:%d uses %s from shs/" % (rel, n, tok), False, tok)
    forbidden = defined([f for f in files if f == "spark/project.blood" or f.startswith("replay/")]) - shs_names
    for rel in shs:
        for tok, n in sorted(uses(rel, forbidden)):
            suite.check("%s:%d uses %s from spark/project.blood or replay/" % (rel, n, tok), False, tok)
    for rel in shs:
        current = None
        for n, line in code_lines(rel):
            m = FN.match(line)
            if m:
                current = m.group(1)
            if ".to_f64()" in line or "parse_f64" in line:
                suite.check("%s:%d casts or parses a double in %s" % (rel, n, current), current in CAST_ALLOWED, current)
    suite.check("files were scanned", len(shs) > 20, len(shs))
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
