#!/usr/bin/env python3
"""Check Bloodpipe's formatters against the full JVM ground truth (task T017).

Requires tests/.out/gt/ (tests/jvm/run.sh writes it). Runs
jackson/ground_truth_tests.blood, which checks every double, long, date,
string, lone-surrogate string, JSON text, String order and Scala collection
order line, and fails on any mismatch. Then plants 12 corrupted expectations
in a copy of the ground truth as a negative control: the same test must report
each of them, and only them. Oracle: the JVM (research R3; API-03).

Usage:
    python3 -I tests/jackson/test_ground_truth.py
"""

import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GT = os.path.join(ROOT, "tests", ".out", "gt")
CORRUPT = os.path.join(ROOT, "tests", ".out", "gt-corrupt")
FILES = ["doubles.tsv", "longs.tsv", "dates.tsv", "strings.tsv", "lone.tsv", "jsontext.tsv", "compare.tsv", "orders.tsv", "sqlformats.tsv"]
# Two corrupted lines in each of six files: (file, line number, column).
PLANTS = [("doubles.tsv", 17, 2), ("doubles.tsv", 500_000, 2), ("longs.tsv", 3, 1), ("longs.tsv", 90_000, 1),
          ("dates.tsv", 8, 1), ("dates.tsv", 400_000, 1), ("strings.tsv", 66, 1), ("strings.tsv", 1_000_000, 1),
          ("jsontext.tsv", 5, 2), ("jsontext.tsv", 15_000, 1), ("orders.tsv", 50, 2), ("orders.tsv", 12_000, 2)]


def blood():
    for d in [os.path.expanduser("~/.blood/bin")] + os.environ.get("PATH", "").split(os.pathsep):
        p = os.path.join(d, "blood")
        if os.access(p, os.X_OK):
            return p
    raise SystemExit("blood is not on PATH")


def run(gt_dir):
    env = dict(os.environ)
    env["BLOODPIPE_GT_DIR"] = gt_dir
    proc = subprocess.run([blood(), "test", "jackson/ground_truth_tests.blood", "--show-output", "--timeout", "3600"],
                          cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    text = proc.stdout.decode("utf-8", "replace")
    found = set()
    for m in re.finditer(r"gt-mismatch (\S+) (\d+)", text):
        found.add((m.group(1), int(m.group(2))))
    checked = re.search(r"gt-checked (\d+) mismatches (\d+)", text)
    return proc.returncode, found, (int(checked.group(1)) if checked else 0), text


def corrupt_field(value):
    """A different expectation: flip one character of the field."""
    if not value:
        return "00"
    c = value[-1]
    return value[:-1] + ("1" if c != "1" else "2")


def plant():
    if os.path.exists(CORRUPT):
        shutil.rmtree(CORRUPT)
    os.makedirs(CORRUPT)
    for f in FILES:
        targets = {(n, col) for (pf, n, col) in PLANTS if pf == f}
        src, dst = os.path.join(GT, f), os.path.join(CORRUPT, f)
        if not targets:
            os.symlink(src, dst)
            continue
        with open(src, encoding="utf-8") as fi, open(dst, "w", encoding="utf-8") as fo:
            for n, line in enumerate(fi, 1):
                for (tn, col) in targets:
                    if tn == n:
                        parts = line.rstrip("\n").split("\t")
                        parts[col] = corrupt_field(parts[col])
                        line = "\t".join(parts) + "\n"
                fo.write(line)


def main():
    missing = [f for f in FILES if not os.path.exists(os.path.join(GT, f))]
    if missing:
        print("FAIL the JVM ground truth is missing (%s); run tests/jvm/jars.sh and tests/jvm/run.sh" % ", ".join(missing))
        return 1
    code, found, checked, text = run(GT)
    if code != 0 or found:
        print("FAIL %d mismatches against the JVM ground truth (exit %d)" % (len(found), code))
        for f, n in sorted(found)[:40]:
            print("    %s line %d" % (f, n))
        print(text[-2000:])
        return 1
    print("ok %d JVM ground-truth lines match" % checked)
    plant()
    code, found, _, text = run(CORRUPT)
    want = {(f, n) for (f, n, _) in PLANTS}
    if code == 0 or found != want:
        print("FAIL the negative control: planted %d, reported %d (exit %d)" % (len(want), len(found), code))
        print("    missed %s; extra %s" % (sorted(want - found), sorted(found - want)))
        return 1
    print("ok the negative control reports each of the %d planted mismatches" % len(want))
    shutil.rmtree(CORRUPT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
