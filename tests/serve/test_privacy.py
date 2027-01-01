#!/usr/bin/env python3
"""Nothing from a client or a log reaches the terminal (001c task T031;
constitution II Check; SRV-03, SRV-05).

- Targets carrying a fake secret, markup and ANSI escapes get Jersey's 404
  page with the target escaped as tests/serve/shs/extra.shs.txt shows Jetty
  escaping it (the pages themselves are compared byte for byte by
  test_wire.py); a raw control byte gets the captured bad-message answer.
- With a synthetic log whose application name, user and file name carry a
  fake secret and ANSI controls, stderr never contains them or the PATH,
  whether the log is served, left unlisted, or refused.
- Bodies are the engine's (principle II's exception for `api` and `serve`).

Usage:
    python3 -I tests/serve/test_privacy.py
"""

import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import harness as H  # noqa: E402

CANARY = "SECRET-CANARY-7f3a"
ANSI = "\x1b[31m"


def canary_log(d, user=True):
    name = os.path.join(d, "app-%s-%s" % (CANARY, "ok" if user else "nouser"))
    lines = open(H.FX1_PLAIN, encoding="utf-8").read().splitlines()
    out = []
    for l in lines:
        if l.startswith('{"Event":"SparkListenerApplicationStart"'):
            ev = json.loads(l)
            ev["App Name"] = "name " + CANARY + ANSI
            ev["App ID"] = "local-" + CANARY + ("" if user else "-2")
            if user:
                ev["User"] = "user " + CANARY + ANSI
            else:
                del ev["User"]
            l = json.dumps(ev, separators=(",", ":"))
        out.append(l)
    with open(name, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    return name


def clean(err, paths):
    return CANARY.encode() not in err and b"\x1b" not in err and not any(p.encode() in err for p in paths)


def main():
    suite = H.Suite("test_privacy")
    d = H.stage_dir("privacy")
    good = canary_log(d)
    nouser = canary_log(d, user=False)
    srv = H.Serve([good, nouser])
    for target in ("/api/v1/no%3Cscript%3E%22%27%26%1B%5B31m" + CANARY,
                   "/api/v1/applications/%3Cscript%3E" + CANARY + "/jobs",
                   "/api/v1/applications/local-" + CANARY,
                   "/api/v1/applications/local-" + CANARY + "/environment"):
        res, _ = srv.get(target)
        suite.check("%s answered" % target[:40], res["head"] is not None)
        if b"text/html" in (res.get("ctype") or b""):
            suite.check("%s: the page escapes markup" % target[:40], b"<script>" not in res["prefix"], res["prefix"][:300])
    res, _ = srv.get("/api/v1/ver\x01sion")
    suite.check("a raw control byte gets the captured bad-message answer",
                res["prefix"] == b"<h1>Bad Message 400</h1><pre>reason: Illegal character CNTL=0x1</pre>", res.get("prefix"))
    suite.equal("the server stops with 143", srv.stop(), 143)
    suite.check("stderr carries no canary, no control and no PATH while serving", clean(srv.err, [good, nouser, d]), srv.err)
    suite.check("the unlisted log is named by position only", b"input 2 is not listed" in srv.err, srv.err)

    bad = os.path.join(d, "eventlog_v2_" + CANARY)
    shutil.copytree(os.path.join(H.ROOT, "fixtures", "spark", "4.1.4", "zstd-rolling", "events",
                                 "eventlog_v2_local-1798569004930"), bad)
    os.symlink(os.path.join(bad, "appstatus_local-1798569004930"), os.path.join(bad, "link-" + CANARY))
    code, out, err = H.run(["serve", "--port", str(H.free_port()), good, bad])
    suite.check("a refused PATH's line carries no canary and no PATH", code == 3 and clean(err, [good, bad, d]), err)
    code, out, err = H.run(["serve", "--port", str(H.free_port()), os.path.join(d, "missing-" + CANARY)])
    suite.check("a missing PATH's line carries no canary and no PATH", code == 3 and clean(err, [d]), err)
    shutil.rmtree(d)
    H.cleanup_tmp()
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
