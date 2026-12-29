#!/usr/bin/env python3
"""Differential corruption fuzz: the spike against the reference zstd tool.

Applies seeded random damage (byte flips, truncations, insertions) to clean
vectors and compares outcomes. The safety property: whenever the spike reports
a clean stream, the reference must also accept it and produce identical bytes.
Disagreements in the other direction (the spike refuses, the reference accepts)
are reported but are not unsafe.

Usage: python3 -I tools/fuzz_diff.py ZSPIKE VECTOR_DIR CASES [SEED]
"""
import json
import os
import random
import subprocess
import sys
import tempfile

ZSTD = "/opt/homebrew/bin/zstd"
BASES = ["jni-tiny", "jni-noflush", "cli-check", "cli-multi", "skip-mid"]


def mutate(rng, data):
    d = bytearray(data)
    kind = rng.choice(["flip", "flip", "flip", "truncate", "insert", "delete"])
    if kind == "flip":
        for _ in range(rng.randint(1, 3)):
            d[rng.randrange(len(d))] ^= 1 << rng.randrange(8)
    elif kind == "truncate":
        d = d[:rng.randrange(len(d))]
    elif kind == "insert":
        at = rng.randrange(len(d) + 1)
        d[at:at] = bytes(rng.randrange(256) for _ in range(rng.randint(1, 8)))
    else:
        at = rng.randrange(len(d))
        del d[at:at + rng.randint(1, 8)]
    return kind, bytes(d)


def main(argv):
    exe, vdir, cases = argv[1], argv[2], int(argv[3])
    rng = random.Random(int(argv[4]) if len(argv) > 4 else 1)
    bases = {b: open(os.path.join(vdir, b + ".zst"), "rb").read() for b in BASES}
    tally = {}
    unsafe = 0
    with tempfile.TemporaryDirectory() as tmp:
        src, out = os.path.join(tmp, "in.zst"), os.path.join(tmp, "out")
        for i in range(cases):
            base = rng.choice(BASES)
            kind, data = mutate(rng, bases[base])
            with open(src, "wb") as fh:
                fh.write(data)
            ref = subprocess.run([ZSTD, "-dcq", "--memory=64MB"], input=data, capture_output=True)
            p = subprocess.run([exe, "decode", src, "--chunk", str(rng.choice([1, 13, 4096, 65536])),
                                "--out", out], capture_output=True, text=True)
            r = json.loads(p.stdout)
            got = open(out, "rb").read()
            spike_ok = r["fault"] is None
            ref_ok = ref.returncode == 0
            key = ("spike_ok" if spike_ok else "spike_" + r["fault"]) + "/" + ("ref_ok" if ref_ok else "ref_err")
            tally[key] = tally.get(key, 0) + 1
            if spike_ok and (not ref_ok or got != ref.stdout):
                unsafe += 1
                print("UNSAFE case %d base=%s kind=%s spike accepted, reference %s" % (
                    i, base, kind, "differs" if ref_ok else "refused"))
            if not spike_ok and ref_ok and os.environ.get("FUZZ_SAVE"):
                keep = os.path.join(os.environ["FUZZ_SAVE"], "stricter-%d-%s-%s.zst" % (i, base, kind))
                with open(keep, "wb") as fh:
                    fh.write(data)
            if not spike_ok and got != ref.stdout[:len(got)] and ref_ok:
                print("note case %d: partial output is not a prefix of the reference output" % i)
    for k in sorted(tally):
        print("%-40s %d" % (k, tally[k]))
    print("unsafe acceptances: %d of %d" % (unsafe, cases))
    return 1 if unsafe else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
