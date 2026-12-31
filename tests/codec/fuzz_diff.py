#!/usr/bin/env python3
"""Differential fuzz of the codec decoders (tasks T003 and T074; research R10).

Write mode damages the clean codec vectors of tests/codec/make_vectors.py and
the small FX1 captures of each codec at random (bit flips, truncations,
insertions, deletions) with a fixed seed, writes each case under the
gitignored tests/.out/fuzz/<codec>/, and records the reference outcome in
reference.tsv: `clean` with the SHA-256 of the decoded bytes, or `refused`.
The reference decoders are oracle/streams.py's, written from each format's
description (they extend fixtures/capture/scan.py's with checksums,
concatenated streams and the window ceiling, which scan.py does not check).

codec/fuzz_tests.blood then decodes every case with Bloodpipe's decoder and
writes blood.tsv beside reference.tsv. Compare mode fails on any unsafe
acceptance: a case Bloodpipe reports clean whose bytes differ from a clean
reference, or that the reference refuses. Bloodpipe refusing what the
reference accepts is safe and only counted.

Usage:
    python3 -I tests/codec/fuzz_diff.py write --seed N [--cases 3000]
    blood test codec/fuzz_tests.blood
    python3 -I tests/codec/fuzz_diff.py compare
"""

import hashlib
import os
import random
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "oracle"))

import streams  # noqa: E402

OUT = os.path.join(ROOT, "tests", ".out", "fuzz")
EXT = {"zstd": "zst", "gzip": "gz", "lz4": "lz4", "snappy": "snappy", "lzf": "lzf"}
FX1_SUFFIX = {"zstd": ".zstd", "lz4": ".lz4", "snappy": ".snappy", "lzf": ".lzf"}
FX1_MAX = 512 * 1024


def seeds_for(codec):
    """The clean inputs damage starts from."""
    out = []
    with open(os.path.join(ROOT, "codec", "vectors", "expected.tsv")) as f:
        for line in f:
            if line.startswith("#"):
                continue
            c, name, cls = line.split("\t")[:3]
            if c == codec and cls == "clean":
                with open(os.path.join(ROOT, "codec", "vectors", c, "%s.%s" % (name, EXT[c])), "rb") as g:
                    out.append(g.read())
    suffix = FX1_SUFFIX.get(codec)
    if suffix:
        for dp, _, fs in os.walk(os.path.join(ROOT, "fixtures", "spark")):
            for name in fs:
                full = os.path.join(dp, name)
                if name.endswith(suffix) and os.path.getsize(full) <= FX1_MAX:
                    with open(full, "rb") as g:
                        out.append(g.read())
    return out


def damage(rng, data):
    data = bytearray(data)
    for _ in range(rng.randint(1, 3)):
        kind = rng.choice(["flip", "cut", "insert", "delete"])
        if not data:
            break
        at = rng.randrange(len(data))
        if kind == "flip":
            data[at] ^= 1 << rng.randrange(8)
        elif kind == "cut":
            del data[at:]
        elif kind == "insert":
            data[at:at] = bytes(rng.randrange(256) for _ in range(rng.randint(1, 8)))
        else:
            del data[at:at + rng.randint(1, 8)]
    return bytes(data)


def reference(codec, data):
    try:
        out, fault = streams.decode(codec, data, 64 * 1024 ** 3)
    except Exception:  # an unexpected decoder exception counts as a refusal
        return "refused", "-"
    if fault is None:
        return "clean", hashlib.sha256(out).hexdigest()
    return "refused", "-"


def write(seed, cases):
    shutil.rmtree(OUT, ignore_errors=True)
    rng = random.Random(seed)
    for codec in EXT:
        d = os.path.join(OUT, codec)
        os.makedirs(d)
        base = seeds_for(codec)
        rows = []
        for n in range(cases):
            data = damage(rng, rng.choice(base))
            with open(os.path.join(d, "%d.bin" % n), "wb") as f:
                f.write(data)
            outcome, digest = reference(codec, data)
            rows.append("%d\t%s\t%s" % (n, outcome, digest))
        with open(os.path.join(d, "reference.tsv"), "w") as f:
            f.write("\n".join(rows) + "\n")
    print("seed %d: %d cases per codec under %s" % (seed, cases, os.path.relpath(OUT, ROOT)))
    return 0


def compare():
    unsafe = 0
    for codec in EXT:
        d = os.path.join(OUT, codec)
        ref = dict(l.split("\t", 1) for l in open(os.path.join(d, "reference.tsv")).read().split("\n") if l)
        mine_path = os.path.join(d, "blood.tsv")
        if not os.path.exists(mine_path):
            print("%s: blood.tsv missing; run blood test codec/fuzz_tests.blood" % codec)
            return 1
        mine = dict(l.split("\t", 1) for l in open(mine_path).read().split("\n") if l)
        counts = {}
        for n, r in ref.items():
            b = mine.get(n)
            key = (r.split("\t")[0], b.split("\t")[0] if b else "missing")
            counts[key] = counts.get(key, 0) + 1
            if b is None or (b.startswith("clean") and b != r):
                unsafe += 1
                print("UNSAFE %s case %s: blood %s, reference %s" % (codec, n, b, r))
        summary = ", ".join("blood %s / reference %s: %d" % (k[1], k[0], v) for k, v in sorted(counts.items()))
        print("%s: %s" % (codec, summary))
    print("unsafe acceptances: %d" % unsafe)
    return 1 if unsafe else 0


def main(argv):
    if argv[:1] == ["write"] and "--seed" in argv:
        seed = int(argv[argv.index("--seed") + 1])
        cases = int(argv[argv.index("--cases") + 1]) if "--cases" in argv else 3000
        return write(seed, cases)
    if argv == ["compare"]:
        return compare()
    print(__doc__.strip(), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
