#!/usr/bin/env python3
"""Bounded fuzzing of `serve`'s head parser (001c task T034; research R12;
brief section 15).

Mutated and random heads, each at most 16 KiB, from a fixed seed, are fed in
batches to the hook program's `fuzz-wire` mode. A run fails on a crash, a
hang (a batch over 60 s), a missing outcome, or an outcome that is neither
`incomplete`, `done N` (0 < N <= the case's length) nor `bad S` with a status
Jetty uses (400, 414, 426, 431, 505). Each failing case is kept under
tests/serve/fuzz_cases/ and replayed on every run.

Usage:
    python3 -I tests/serve/fuzz_wire.py [--seconds S] [--seed N]
"""

import argparse
import os
import random
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import harness as H  # noqa: E402

CASES = os.path.join(HERE, "fuzz_cases")
STATUSES = {b"400", b"414", b"426", b"431", b"505"}
SEEDS = [
    b"GET /api/v1/version HTTP/1.1\r\nHost: 127.0.0.1:18080\r\n\r\n",
    b"HEAD /api/v1/applications?limit=1 HTTP/1.0\r\nConnection: keep-alive\r\n\r\n",
    b"POST /api/v1/version HTTP/1.1\r\nHost: x\r\nContent-Length: 10\r\n\r\n0123456789",
    b"GET http://127.0.0.1/api/v1/version HTTP/1.1\nHost: x\nTransfer-Encoding: chunked\n\n",
    b"\r\n\r\nOPTIONS * HTTP/1.1\r\nHost: x\r\nExpect: 100-continue\r\nContent-Length: 5\r\n\r\n",
    b"GET /api/v1/applications/%41/jobs/%30?status=a+b&status=%2F HTTP/1.1\r\nHost: x\r\nConnection: close, keep-alive\r\n\r\n",
]
TOKENS = [b"\r\n", b"\n", b" ", b"\t", b":", b"%", b"%2F", b"//", b"HTTP/1.1", b"HTTP/1.0", b"HTTP/2.0", b"Host: x",
          b"Content-Length: ", b"Transfer-Encoding: ", b"chunked", b"Connection: ", b"\x00", b"\x7f", b"\xff", b"?",
          b"a" * 100, b"a" * 8000]


def mutate(rng, b):
    b = bytearray(b)
    for _ in range(rng.randint(1, 6)):
        op = rng.randrange(5)
        at = rng.randrange(len(b) + 1)
        if op == 0 and b:
            del b[at % len(b)]
        elif op == 1:
            b[at:at] = bytes([rng.randrange(256)])
        elif op == 2:
            b[at:at] = rng.choice(TOKENS)
        elif op == 3 and b:
            n = rng.randint(1, 64)
            del b[at:at + n]
        else:
            b[at:at] = bytes(rng.randrange(256) for _ in range(rng.randint(1, 32)))
    return bytes(b[:16384])


def case(rng):
    r = rng.random()
    if r < 0.8:
        return mutate(rng, rng.choice(SEEDS))
    return bytes(rng.randrange(256) for _ in range(rng.randint(0, 2048)))


def run_batch(hooks, cases):
    data = b"".join(b"%d\n" % len(c) + c for c in cases)
    try:
        p = subprocess.run([hooks, "fuzz-wire"], input=data, capture_output=True, timeout=60)
    except subprocess.TimeoutExpired:
        return "hang", None
    if p.returncode != 0:
        return "crash (exit %d): %r" % (p.returncode, p.stderr[-300:]), None
    return None, p.stdout.splitlines()


def check(cases, lines):
    """The index of the first case whose outcome is not valid, or None."""
    if lines is None or len(lines) != len(cases):
        return 0
    for i, (c, l) in enumerate(zip(cases, lines)):
        if l == b"incomplete":
            continue
        if l.startswith(b"done "):
            n = int(l.split()[1])
            if 0 < n <= len(c):
                continue
        if l.startswith(b"bad ") and l.split()[1] in STATUSES:
            continue
        return i
    return None


def keep(c):
    os.makedirs(CASES, exist_ok=True)
    import hashlib
    with open(os.path.join(CASES, hashlib.sha256(c).hexdigest()[:16] + ".bin"), "wb") as f:
        f.write(c)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=30)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args(argv)
    suite = H.Suite("fuzz_wire")
    hooks = H.hooks()
    kept = [open(os.path.join(CASES, n), "rb").read() for n in sorted(os.listdir(CASES))] if os.path.isdir(CASES) else []
    if kept:
        err, lines = run_batch(hooks, kept)
        suite.check("every kept case passes (%d)" % len(kept), err is None and check(kept, lines) is None, err)
    rng = random.Random(a.seed)
    t0 = time.monotonic()
    total = 0
    while time.monotonic() - t0 < a.seconds:
        batch = [case(rng) for _ in range(500)]
        err, lines = run_batch(hooks, batch)
        bad = 0 if err else check(batch, lines)
        if err or bad is not None:
            # Find the first failing case alone, keep it, and stop.
            for c in batch:
                e1, l1 = run_batch(hooks, [c])
                if e1 or check([c], l1) is not None:
                    keep(c)
                    suite.check("fuzz case kept: %s" % (e1 or l1), False)
                    break
            break
        total += len(batch)
    print("fuzz_wire: %d cases in %.0f s, seed %d" % (total, time.monotonic() - t0, a.seed))
    suite.check("some cases ran", total > 0)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
