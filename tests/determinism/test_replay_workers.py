#!/usr/bin/env python3
"""Byte-identical answers at every replay worker count (slice 014, T021;
RPL-08, RPL-12, RSO-01; constitution VI).

`load` parses and decodes lines on W worker threads, W = min(4, the pool's
width - 1), and Blood's BLOOD_THREADS sets that width: BLOOD_THREADS=1 gives
W = 0 (the single-thread path), 2 gives W = 1 and 3 gives W = 2. Part K of
`--shard K/3` runs every committed golden input at BLOOD_THREADS = K + 1 (so
W = 1, 2 and, for part 3, the host's default) against the single-thread
path:

- every input `serve` loads: one `serve` at W = 0 and one at W = K, every
  golden request sent to both; each answer's head (without `Date`) and body
  (with the per-process servlet name fixed, as tests/serve/harness.py does)
  must be identical;
- every input: `api` with one listing-scope and one full-scope request of
  its goldens, at W = 0 and W = K; status, stdout, stderr and exit code must
  be identical (inputs `serve` refuses and inputs the History Server does
  not list are covered here).

Consistency, not an oracle: the goldens are the oracle, and
api/test_goldens.py, api/test_cases.py and serve/test_parity.py hold the
default worker count to them. An input whose log is not on this machine (a
fetched corpus) is skipped and named.

Usage:
    python3 -I tests/determinism/test_replay_workers.py [--shard K/3] [--jobs N] [ID-or-glob ...]
"""

import argparse
import concurrent.futures
import fnmatch
import hashlib
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(TESTS, "serve"))
import harness as H  # noqa: E402

# Part K runs at BLOOD_THREADS = THREADS[K]; None is the host's default.
THREADS = {1: "2", 2: "3", 3: None}
SERIAL = "1"
DATE = re.compile(rb"\r\nDate: [^\r\n]*")
SUBRESOURCES = {"jobs", "executors", "threads", "allexecutors", "allmiscellaneousprocess", "stages",
                "storage", "environment", "logs", "sql", "streaming"}


def listing_route(path):
    """Whether `api` loads `path` in listing scope (contracts/engine.md
    `load_scope`; tests/api/test_cases.py has the same rule)."""
    p = path.split("?", 1)[0]
    if p.startswith("/api/v1"):
        p = p[len("/api/v1"):]
    segs = p.strip("/").split("/")
    if segs == ["version"]:
        return True
    if not segs or segs[0] != "applications":
        return False
    if len(segs) <= 2:
        return True
    if len(segs) == 3:
        return segs[2] == "logs" or segs[2] not in SUBRESOURCES
    return len(segs) == 4 and segs[2] not in SUBRESOURCES and segs[3] == "logs"


def env_for(threads):
    extra = {} if threads is None else {"BLOOD_THREADS": threads}
    return H.base_env(extra)


def serve_answers(paths, env, requests, jobs):
    """Starts one `serve`; answers (started, [(head, body sha256)], exit code, stderr)."""
    srv = H.Serve(paths, env=env, wait=False)
    if not srv.wait_listening():
        return False, [], srv.wait_exit(), srv.err

    def one(path):
        raw = H.rawclient_request("GET", "/api/v1" + path, H.GOLDEN_HEADERS, port=srv.port)
        chunks = []
        res, _ = H.rawclient.exchange("127.0.0.1", srv.port, [{"raw": raw, "method": "GET"}], observe=0.0,
                                      sink=chunks.append, keep_prefix=0)
        if not res or res[0]["head"] is None:
            return (b"(no answer)", "")
        body = H.SERVLET.sub(H.SERVLET_FIXED, b"".join(chunks))
        return (DATE.sub(b"", res[0]["head"]), hashlib.sha256(body).hexdigest())

    try:
        with concurrent.futures.ThreadPoolExecutor(jobs) as ex:
            out = list(ex.map(one, requests))
    finally:
        code = srv.stop()
    return True, out, code, srv.err


def api_answer(log, endpoint, env):
    p = subprocess.run([H.binary(), "api", log, endpoint], capture_output=True, env=env, cwd=H.ROOT, timeout=3600)
    return p.returncode, hashlib.sha256(p.stdout).hexdigest(), p.stderr


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--shard", default=None, help="K/3: run at BLOOD_THREADS for part K")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("ids", nargs="*")
    a = ap.parse_args(argv)
    parts = [1, 2, 3]
    if a.shard:
        k, n = (int(x) for x in a.shard.split("/"))
        if n != 3 or not 1 <= k <= 3:
            raise SystemExit("--shard must be K/3")
        parts = [k]
    suite = H.Suite("test_replay_workers")
    check = H.check_module()
    ids = H.golden_ids(a.ids or ["*"], listed_only=False)
    suite.check("golden inputs found", bool(ids), a.ids)
    serial = env_for(SERIAL)
    for k in parts:
        t0 = time.monotonic()
        env = env_for(THREADS[k])
        label = "BLOOD_THREADS=%s" % (THREADS[k] or "default")
        compared = 0
        for iid in ids:
            man, resp, _blob = check.load_golden(os.path.join(H.COMMITTED, iid))
            logdir, err = check.stage(man)
            if err:
                print("skipped %s: %s" % (iid, err))
                continue
            paths = H.serve_paths(man, logdir)
            requests = [e["path"] for e in resp]
            # api: one listing-scope and one full-scope request (or /applications).
            picks = [next((p for p in requests if listing_route(p)), "/applications"),
                     next((p for p in requests if not listing_route(p)), "/applications/any/jobs")]
            log = paths[0] if len(paths) == 1 else logdir
            for ep in picks:
                want, got = api_answer(log, ep, serial), api_answer(log, ep, env)
                suite.check("%s %s api %s: as at W = 0" % (label, iid, ep), want == got,
                            "exit %s/%s, stderr %r/%r" % (want[0], got[0], want[2][-200:], got[2][-200:]))
            # serve: every golden request.
            s_ok, s_ans, s_code, s_err = serve_answers(paths, serial, requests, a.jobs)
            k_ok, k_ans, k_code, k_err = serve_answers(paths, env, requests, a.jobs)
            same_start = (s_ok, s_code, s_err if not s_ok else b"") == (k_ok, k_code, k_err if not k_ok else b"")
            suite.check("%s %s serve: starts as at W = 0" % (label, iid), same_start,
                        "%r/%r exit %s/%s" % (s_ok, k_ok, s_code, k_code))
            diff = [requests[i] for i in range(min(len(s_ans), len(k_ans))) if s_ans[i] != k_ans[i]]
            suite.check("%s %s serve: %d answers as at W = 0" % (label, iid, len(s_ans)),
                        len(s_ans) == len(k_ans) and not diff, diff[:5])
            compared += len(k_ans)
        print("%s: %d inputs, %d serve answers compared (%.0f s)" % (label, len(ids), compared, time.monotonic() - t0),
              flush=True)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
