#!/usr/bin/env python3
"""Rerun tools/gen_pow10.py and require the committed table byte for byte.

The power-of-ten table behind Java's Double.toString (jackson/jdouble.blood)
is generated from its definition with exact integers, never copied from
OpenJDK (ADR 0006 decision 2; API-03). This check reruns the generator into
tests/.out/ and fails if the committed jackson/pow10_table.blood differs.

Usage:
    python3 -I tests/jackson/test_pow10.py
"""

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GEN = os.path.join(ROOT, "tools", "gen_pow10.py")
TABLE = os.path.join(ROOT, "jackson", "pow10_table.blood")
OUT = os.path.join(ROOT, "tests", ".out", "pow10_table.blood")


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    proc = subprocess.run([sys.executable, "-I", GEN], cwd=ROOT, stdout=subprocess.PIPE, check=True)
    with open(OUT, "wb") as f:
        f.write(proc.stdout)
    with open(TABLE, "rb") as f:
        committed = f.read()
    if proc.stdout != committed:
        print("FAIL jackson/pow10_table.blood differs from tools/gen_pow10.py's output (%s)" % OUT)
        return 1
    print("ok jackson/pow10_table.blood equals the generator's output (%d bytes)" % len(committed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
