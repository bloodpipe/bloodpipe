#!/usr/bin/env python3
"""One hot stage's scratch stays small (ADR 0009, amendment of 1 January 2027).

A single SQL execution over one stage keeps every task's SQL metric updates
until the execution ends. Before the amendment they cost about 530 bytes of
scratch per task attempt (a second copy of every update made just before it
was orphaned, and 40-byte records), so `api` refused slice 004's hot10m at
the 4 GiB budget. This loads bench/gen/generate.py's `hot100k` case (100,000
task attempts in one stage, about 5.8 SQL metric updates each) through the
test hook program's `--max-scratch-bytes`, which lowers the scratch budget,
so the check is the store's own charge, not a sampled figure:

- at 40 MiB the load succeeds and every answer checked equals the answer
  at the full budget (the fix peaks at 24.2 MiB here, the record log being
  19.0 MiB of it; before it, 60.7 MiB);
- at 20 MiB, below the record log, the load ends with RESOURCE_LIMIT, exit 6,
  nothing listens and no scratch is left: the budget binds.

Usage:
    python3 -I tests/serve/test_hot_stage.py
"""

import glob
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import harness as H  # noqa: E402
import rawclient  # noqa: E402

PASSES = 40 * 1024 * 1024
BINDS = 20 * 1024 * 1024


def hot_log():
    """bench/gen/generate.py's hot100k case, plain, generated once."""
    found = glob.glob(os.path.join(H.ROOT, "bench", ".out", "gen", "hot100k", "plain", "*"))
    if not found:
        subprocess.run([sys.executable, "-I", os.path.join(H.ROOT, "bench", "gen", "generate.py"), "hot100k",
                        "--variants", "plain"], check=True, cwd=H.ROOT, stdout=subprocess.DEVNULL)
        found = glob.glob(os.path.join(H.ROOT, "bench", ".out", "gen", "hot100k", "plain", "*"))
    if len(found) != 1:
        raise SystemExit("hot100k: expected one plain log, found %r" % found)
    return found[0]


def answers(srv, paths):
    out = []
    for p in paths:
        chunks = []
        res, _ = rawclient.exchange("127.0.0.1", srv.port, [{"raw": H.rawclient_request("GET", p, port=srv.port)}],
                                    observe=0, sink=chunks.append, keep_prefix=0)
        out.append((H.status_of(res[0]["head"]) if res and res[0]["head"] else None, b"".join(chunks)))
    return out


def main():
    suite = H.Suite("test_hot_stage")
    log = hot_log()
    app = os.path.basename(log)
    paths = ["/api/v1/applications/%s/%s" % (app, s) for s in
             ("sql", "sql?details=true", "sql/0", "stages", "jobs", "executors")]

    full = H.Serve([log], program=H.hooks())
    want = answers(full, paths)
    suite.equal("at the full budget: serve exits 143", full.stop(), 143)
    suite.check("at the full budget: every answer is 200", all(s == 200 for s, _ in want), [s for s, _ in want])

    low = H.Serve([log], program=H.hooks(), prefix=["--max-scratch-bytes", str(PASSES)], wait=False)
    listening = low.wait_listening()
    suite.check("at 40 MiB of scratch, one hot stage of 100,000 attempts loads", listening, low.err[-400:])
    if listening:
        got = answers(low, paths)
        suite.equal("at 40 MiB: serve exits 143", low.stop(), 143)
        suite.check("at 40 MiB: every answer equals the full budget's", got == want,
                    [p for p, a, b in zip(paths, got, want) if a != b])
    else:
        low.wait_exit()

    bound = H.Serve([log], program=H.hooks(), prefix=["--max-scratch-bytes", str(BINDS)], wait=False)
    code = bound.wait_exit()
    suite.check("at 20 MiB, below the record log: RESOURCE_LIMIT, exit 6",
                code == 6 and b"RESOURCE_LIMIT" in bound.err, (code, bound.err[-300:]))
    suite.check("at 20 MiB: nothing listened", not any(l.startswith(b"bloodpipe: serving ") for l in bound.lines))
    suite.check("no scratch left", not H.scratch_dirs(), H.scratch_dirs())
    H.cleanup_tmp()
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
