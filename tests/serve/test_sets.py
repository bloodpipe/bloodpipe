#!/usr/bin/env python3
"""`serve` on slice 002's inputs (001c task T045, slice 002's T063; slice 002
SHS-05, SHS-11, SO-10; story 10 scenario 5).

- A Zstandard rolling directory and a plain file of another application are
  both listed, each entry as its own golden lists it (after N1), newest end
  time first.
- Sets the History Server cannot list (a repeated index among the read files,
  gzip content, no status file, a Databricks rollover set) are left out with
  the note naming their position, and the others are still served.
- A rolling directory holding a symbolic link stops startup with
  UNSAFE_DIRECTORY_ENTRY, exit 3, before any port is bound.
- Every listed `fx1-*` and `set-*` golden is answered through `serve` as the
  History Server answered it (the parity harness of test_parity.py).

Usage:
    python3 -I tests/serve/test_sets.py [--no-parity]
"""

import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import harness as H  # noqa: E402

UNLISTED = ["set-plain-repeated-index", "set-zstd-repeated-index", "set-plain-gzip", "set-zstd-no-status", "set-dbc-rollover"]


def staged(check, iid):
    man, resp, blob = check.load_golden(os.path.join(H.COMMITTED, iid))
    logdir, err = check.stage(man)
    if err:
        raise SystemExit("%s: %s" % (iid, err))
    return man, resp, blob, H.serve_paths(man, logdir)


def listing(check, iid):
    man, resp, blob, _ = staged(check, iid)
    ent = [e for e in resp if e["path"] == "/applications"][0]
    logdir = os.path.dirname(H.serve_paths(man, check.stage(man)[0])[0])
    return json.loads(check.read_body(blob, ent, logdir)), man["incomplete"]


def main(argv):
    suite = H.Suite("test_sets")
    check = H.check_module()
    import diff  # noqa: E402  (eval/parity/diff.py)

    # Two applications: a Zstandard rolling directory and a plain file.
    _, _, _, rolling = staged(check, "fx1-4.1.4-zstd-rolling")
    rolling_copy = os.path.join(H.stage_dir("sets"), os.path.basename(rolling[0]))
    shutil.copytree(rolling[0], rolling_copy)
    srv = H.Serve([rolling_copy, H.FX1_PLAIN])
    res, _ = srv.get("/api/v1/applications")
    chunks = []
    import rawclient
    rawclient.exchange("127.0.0.1", srv.port, [{"raw": H.rawclient_request("GET", "/api/v1/applications", port=srv.port)}],
                       observe=0, sink=chunks.append, keep_prefix=0)
    ours = json.loads(b"".join(chunks))
    want = []
    for iid in ("fx1-4.1.4-zstd-rolling", "fx1-4.1.4-plain"):
        lst, inc = listing(check, iid)
        want += lst
    want.sort(key=lambda a: a["attempts"][0]["endTime"], reverse=True)
    suite.equal("both applications are listed, newest end time first",
                [a["id"] for a in ours], [a["id"] for a in want])
    for a, b in zip(ours, want):
        na, nb = diff.normalise(a, False), diff.normalise(b, False)
        suite.equal("%s is listed as its golden lists it (N1)" % a["id"], json.dumps(na), json.dumps(nb))
    suite.equal("stops with 143", srv.stop(), 143)

    # An SQL execution without a plan graph (its SQLExecutionStart removed, as
    # in sync-emr_missing_sql_events): serve answers as the engine does, 404
    # `no such app` for the execution and for any list page holding it.
    graphless = os.path.join(H.stage_dir("graphless"), os.path.basename(H.FX1_PLAIN))
    with open(H.FX1_PLAIN, "rb") as f, open(graphless, "wb") as g:
        for line in f:
            if b'SQLExecutionStart","executionId":3,' not in line:
                g.write(line)
    srv = H.Serve([graphless])
    app = "/api/v1/applications/" + os.path.basename(H.FX1_PLAIN)
    missing = b"no such app: " + os.path.basename(H.FX1_PLAIN).encode()
    for target, status, body in [(app + "/sql", 404, missing), (app + "/sql/3?details=false", 404, missing),
                                 (app + "/sql?offset=0&length=3", 200, None), (app + "/sql/2", 200, None)]:
        res, _ = srv.get(target)
        got = H.status_of(res["head"])
        suite.check("serve %s answers %s" % (target, status), got == status and (body is None or res["prefix"] == body),
                    (got, res.get("prefix", b"")[:120]))
    suite.equal("stops with 143", srv.stop(), 143)

    # Sets the History Server cannot list are left out with a note.
    paths = [H.FX1_PLAIN]
    for iid in UNLISTED:
        _, _, _, p = staged(check, iid)
        paths += p
    srv = H.Serve(paths)
    for i in range(2, len(paths) + 1):
        suite.check("input %d is left out with the note" % i,
                    b"bloodpipe: note: input %d is not listed by the History Server (HISTORY_SERVER_CANNOT_LOAD).\n" % i in srv.err,
                    srv.err)
    chunks = []
    rawclient.exchange("127.0.0.1", srv.port, [{"raw": H.rawclient_request("GET", "/api/v1/applications", port=srv.port)}],
                       observe=0, sink=chunks.append, keep_prefix=0)
    suite.equal("only the listed application is served", [a["id"] for a in json.loads(b"".join(chunks))], [H.FX1_APP])
    suite.equal("stops with 143", srv.stop(), 143)

    # A symbolic link refuses the directory.
    bad = os.path.join(H.stage_dir("sets-link"), os.path.basename(rolling[0]))
    shutil.copytree(rolling[0], bad)
    os.symlink(os.path.join(bad, os.listdir(bad)[0]), os.path.join(bad, "link"))
    port = H.free_port()
    code, out, err = H.run(["serve", "--port", str(port), H.FX1_PLAIN, bad])
    suite.check("a rolling directory holding a symbolic link stops startup: exit 3, UNSAFE_DIRECTORY_ENTRY",
                code == 3 and err.startswith(b"bloodpipe: input 2: UNSAFE_DIRECTORY_ENTRY: "), err)
    suite.check("before any port is bound", H.refused(port) and H.refused(port, "::1"))

    if "--no-parity" not in argv:
        for iid in H.golden_ids(["fx1-*", "set-*"]):
            counts, problems = H.parity(iid)
            print("%-44s %5d responses  exact %5d  normalised %4d  problems %d" % (
                iid, counts["responses"], counts["exact"], counts["normalised"], len(problems)), flush=True)
            for path, probs in problems[:3]:
                print("    %s\n        %s" % (path, "; ".join(probs)[:400]))
            suite.check("%s: every answer equals its golden" % iid, not problems, len(problems))
    shutil.rmtree(os.path.join(H.OUT, "serve-stage"), ignore_errors=True)
    H.cleanup_tmp()
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
