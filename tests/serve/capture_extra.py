#!/usr/bin/env python3
"""Capture the History Server answers `serve`'s wire tests need (001c task T004).

Usage:
  capture_extra.py [--wire] [--attempts]       both by default
  capture_extra.py --input PATH --out DIR      one generated input, goldens layout

The pinned History Server 4.1.4 (FX1's image, by digest) runs in one
container with `--network none`, no published port and only the staged log
directory mounted read-only, as goldens/capture.py runs it; requests are made
from inside the container. Never run while another Spark container runs.

--wire writes tests/serve/shs/extra.shs.txt: the cases the SP1 capture and the
goldens lack (research R9): head-size boundaries found by bisection, oversized
heads and request lines, unknown versions, malformed lines, a raw control
byte, request bodies, methods and paths outside `/api/v1`, HTTP/1.0 and
keep-alive variants, a 500 on HTTP/1.0 keep-alive, bodies of exactly 8,192
and 8,193 bytes, escaped targets, and idle and slow-head timing. The inputs
are the committed FX1 4.1.4 plain capture, its abrupt capture renamed so the
History Server answers 500 (as spikes/serve/shs/capture.sh does), and two
synthetic logs whose `/environment` body is padded to 8,192 and 8,193 bytes,
written to tests/serve/inputs/ with tests/serve/inputs/MANIFEST.md.

--attempts derives a two-attempt pair from the FX1 4.1.4 plain capture (the
application start's `App Attempt ID` set to 1 and 2, files named as Spark names
attempt logs, nothing else changed) into tests/serve/inputs/attempts/, and
records the History Server's answers to eval/parity/endpoints.py's requests
into tests/serve/shs/attempts/ in the goldens' layout.

Every output is checked with fixtures/capture/scan.py before it is kept.
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SHS_DIR = os.path.join(HERE, "shs")
INPUTS = os.path.join(HERE, "inputs")
sys.path.insert(0, os.path.join(ROOT, "goldens"))
import capture as C  # noqa: E402  (the goldens' container, wait and fetch helpers)
import endpoints  # noqa: E402  (eval/parity/endpoints.py, put on sys.path by capture)
import run  # noqa: E402  (eval/run.py: the pinned image)

C.NAME = "bloodpipe-001c-shs"


def _start(logdir):
    """goldens/capture.py's start, on the host's own platform (the pinned
    image is a multi-platform index): linux/arm64 on Apple Silicon, linux/amd64
    on the scheduled Linux runner."""
    import platform
    plat = "linux/arm64" if platform.machine() in ("arm64", "aarch64") else "linux/amd64"
    C.docker("rm", "-f", C.NAME)
    run.wait_for_quiet()
    cmd = ["run", "-d", "--name", C.NAME, "--platform", plat, "--network", "none",
           "--hostname", "spark-fixture", "--add-host", "spark-fixture:127.0.0.1",
           "-e", "SPARK_LOCAL_IP=127.0.0.1", "-e", "SPARK_LOCAL_HOSTNAME=spark-fixture",
           "--memory", C.MEMORY, "--memory-swap", C.MEMORY, "--cpus", "2",
           "-e", "SPARK_HISTORY_OPTS=" + C.SHS_OPTS, "-e", "SPARK_DAEMON_MEMORY=" + C.DAEMON_MEMORY,
           "-e", "SPARK_NO_DAEMONIZE=1", "-e", "TZ=UTC",
           "-v", "%s:/logs:ro" % logdir, "--entrypoint", "/opt/spark/bin/spark-class",
           run.SHS_IMAGE, "org.apache.spark.deploy.history.HistoryServer"]
    subprocess.run(["nice", "-n", "10", run.DOCKER, *cmd], check=True, capture_output=True)


C.start = _start
FX1 = os.path.join(ROOT, "fixtures", "spark", "4.1.4")
APP = "local-1798569272368"
BAD = "local-1798569500442"
ENV_IDS = {8192: "local-1798569900001", 8193: "local-1798569900002"}
CALIBRATE_ID = "local-1798569900000"
PAD_KEY = "spark.bloodpipe.padding"


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def fx1_lines():
    with open(os.path.join(FX1, "plain", "events", APP), encoding="utf-8") as f:
        return f.read().splitlines()


def env_log(app_id, pad):
    """A minimal log: FX1's log start, resource profile, a trimmed environment
    with one padding property of `pad` bytes, application start and end."""
    keep = {}
    for l in fx1_lines():
        ev = json.loads(l)
        if ev["Event"] in ("SparkListenerLogStart", "SparkListenerResourceProfileAdded",
                           "SparkListenerEnvironmentUpdate", "SparkListenerApplicationStart",
                           "SparkListenerApplicationEnd"):
            keep[ev["Event"]] = ev
    env = keep["SparkListenerEnvironmentUpdate"]
    env["Spark Properties"] = {"spark.app.name": "bloodpipe-serve-padding", PAD_KEY: "x" * pad}
    for k in ("Hadoop Properties", "System Properties", "Metrics Properties", "Classpath Entries"):
        env[k] = {}
    start = keep["SparkListenerApplicationStart"]
    start["App ID"] = app_id
    start["App Name"] = "bloodpipe-serve-padding"
    order = ["SparkListenerLogStart", "SparkListenerResourceProfileAdded", "SparkListenerEnvironmentUpdate",
             "SparkListenerApplicationStart", "SparkListenerApplicationEnd"]
    return "".join(json.dumps(keep[e], separators=(",", ":")) + "\n" for e in order)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def shs_exec(script, args, stdin_text, timeout=3600):
    p = subprocess.run([run.DOCKER, "exec", "-i", C.NAME, "python3", "-c", script, *args],
                       input=stdin_text, capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0:
        sys.exit("in-container script failed: %s" % p.stderr[-2000:])
    return p.stdout


def raw_cases(cases):
    """Runs tests/serve/rawclient.py inside the container on `cases`."""
    src = open(os.path.join(HERE, "rawclient.py"), encoding="utf-8").read()
    return shs_exec(src, ["127.0.0.1", "18080"], json.dumps(cases))


def wait_for(app_ids, timeout=300):
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        st, body = C.fetch(["/applications"])["/applications"][:2]
        if st == 200 and all(a.encode() in body for a in app_ids):
            return
        time.sleep(1)
    sys.exit("the History Server did not list %s" % app_ids)


def environment_size(app_id):
    st, body = C.fetch(["/applications/%s/environment" % app_id])["/applications/%s/environment" % app_id][:2]
    if st != 200:
        sys.exit("environment of %s: status %s" % (app_id, st))
    return len(body)


def b64(b):
    import base64
    return "b64:" + base64.b64encode(b).decode("ascii")


def req(line, headers=(), body=b"", host="127.0.0.1:18080", eol=b"\r\n"):
    """Raw request bytes: request line, Host (unless None), headers, blank line, body."""
    out = line.encode("latin-1") + eol
    if host is not None:
        out += b"Host: " + host.encode() + eol
    for h in headers:
        out += h.encode("latin-1") + eol
    return out + eol + body


def one(label, raw, method="GET", observe=1.0, **kw):
    r = {"raw": b64(raw), "method": method}
    r.update(kw)
    return {"label": label, "conn": [r], "observe": observe}


def wire_cases():
    A = "/api/v1/applications/" + APP
    B = "/api/v1/applications/" + BAD
    E0, E1 = ("/api/v1/applications/%s/environment" % ENV_IDS[n] for n in (8192, 8193))
    big_body = b"x" * (1 << 20)
    cases = [
        {"label": "head-size boundary", "kind": "bisect", "make": "head", "path": "/api/v1/version",
         "host": "127.0.0.1:18080", "lo": 4000, "hi": 20000, "measure": "whole head, blank line included"},
        {"label": "request-line boundary", "kind": "bisect", "make": "request-line", "path": "/api/v1/version",
         "host": "127.0.0.1:18080", "lo": 100, "hi": 20000, "measure": "request line without CRLF"},
    ]
    for n in (8191, 8192, 8193, 8194):
        base = "GET /api/v1/version HTTP/1.1\r\nHost: 127.0.0.1:18080\r\nX-Pad: "
        raw = (base + "a" * (n - len(base) - 4) + "\r\n\r\n").encode()
        cases.append(one("head of %d bytes" % n, raw))
    cases += [
        one("oversized header block (16 KiB)", req("GET /api/v1/version HTTP/1.1", ["X-Pad: " + "a" * 16384])),
        one("oversized request line (16 KiB)", req("GET /api/v1/version?p=" + "a" * 16384 + " HTTP/1.1")),
        one("unknown version HTTP/1.2", req("GET /api/v1/version HTTP/1.2")),
        one("unknown version HTTP/2.0", req("GET /api/v1/version HTTP/2.0")),
        one("unknown version FOO/1.1", req("GET /api/v1/version FOO/1.1")),
        one("HTTP/0.9 request line", b"GET /api/v1/version\r\n\r\n"),
        one("header line without a colon", req("GET /api/v1/version HTTP/1.1", ["X-No-Colon"])),
        one("header line with an empty name", req("GET /api/v1/version HTTP/1.1", [": v"])),
        one("space before the colon", req("GET /api/v1/version HTTP/1.1", ["X-Sp : v"])),
        one("obsolete line folding", req("GET /api/v1/version HTTP/1.1", ["X-Fold: a", " b"])),
        one("no Host on HTTP/1.1", req("GET /api/v1/version HTTP/1.1", host=None)),
        one("no Host on HTTP/1.0", req("GET /api/v1/version HTTP/1.0", host=None)),
        one("two Host headers", req("GET /api/v1/version HTTP/1.1", ["Host: other"])),
        one("bare LF line endings", req("GET /api/v1/version HTTP/1.1", eol=b"\n")),
        one("lower-case method", req("get /api/v1/version HTTP/1.1")),
        one("absolute-form target", req("GET http://127.0.0.1:18080/api/v1/version HTTP/1.1")),
        one("asterisk target", req("OPTIONS * HTTP/1.1"), method="OPTIONS"),
        one("raw control byte 0x01 in the target", req("GET /api/v1/ver\x01sion HTTP/1.1")),
        one("raw DEL in the target", req("GET /api/v1/ver\x7fsion HTTP/1.1")),
        one("raw UTF-8 bytes in the target", req("GET /api/v1/ver\xc3\xa9sion HTTP/1.1")),
        one("raw space-separated extra word", req("GET /api/v1/ver sion HTTP/1.1")),
        one("invalid Content-Length", req("GET /api/v1/version HTTP/1.1", ["Content-Length: abc"])),
        one("two Content-Length values", req("GET /api/v1/version HTTP/1.1", ["Content-Length: 0", "Content-Length: 1"]) + b"x"),
        one("Content-Length 0", req("GET /api/v1/version HTTP/1.1", ["Content-Length: 0"])),
        one("POST to an unmatched path", req("POST /api/v1/no-such-resource HTTP/1.1", ["Content-Length: 0"]), method="POST"),
        one("DELETE on a matched resource", req("DELETE /api/v1/version HTTP/1.1"), method="DELETE"),
        one("DELETE on an unmatched path", req("DELETE /api/v1/no-such-resource HTTP/1.1"), method="DELETE"),
        one("OPTIONS on an unmatched path", req("OPTIONS /api/v1/no-such-resource HTTP/1.1"), method="OPTIONS"),
        one("PUT on a matched resource", req("PUT /api/v1/version HTTP/1.1", ["Content-Length: 0"]), method="PUT"),
        one("unknown method on a matched resource", req("FROB /api/v1/version HTTP/1.1"), method="FROB"),
        one("GET / outside /api/v1", req("GET / HTTP/1.1")),
        one("GET /jobs/ outside /api/v1", req("GET /jobs/ HTTP/1.1")),
        one("GET /api outside /api/v1", req("GET /api HTTP/1.1")),
        one("GET /api/v1 itself", req("GET /api/v1 HTTP/1.1")),
        one("GET /api/v1/ itself", req("GET /api/v1/ HTTP/1.1")),
        one("GET /api/v2/version", req("GET /api/v2/version HTTP/1.1")),
        one("500 on HTTP/1.1", req("GET %s/jobs HTTP/1.1" % B)),
        one("500 on HTTP/1.1 with Connection: close", req("GET %s/jobs HTTP/1.1" % B, ["Connection: close"])),
        one("500 on HTTP/1.0", req("GET %s/jobs HTTP/1.0" % B)),
        one("500 on HTTP/1.0 with Connection: keep-alive", req("GET %s/jobs HTTP/1.0" % B, ["Connection: keep-alive"])),
        one("HEAD 500", req("HEAD %s/jobs HTTP/1.1" % B), method="HEAD"),
        one("HTTP/1.0 large body", req("GET %s/jobs HTTP/1.0" % A)),
        one("HTTP/1.0 large body with keep-alive", req("GET %s/jobs HTTP/1.0" % A, ["Connection: keep-alive"])),
        one("HTTP/1.0 small body with keep-alive and close", req("GET /api/v1/version HTTP/1.0", ["Connection: keep-alive, close"])),
        one("HTTP/1.1 Connection: keep-alive", req("GET /api/v1/version HTTP/1.1", ["Connection: keep-alive"])),
        one("HTTP/1.1 Connection: Close in capitals", req("GET /api/v1/version HTTP/1.1", ["Connection: CLOSE"])),
        one("HTTP/1.1 Connection: upgrade, close", req("GET /api/v1/version HTTP/1.1", ["Connection: upgrade, close"])),
        one("HEAD large body with Connection: close", req("HEAD %s/jobs HTTP/1.1" % A, ["Connection: close"]), method="HEAD"),
        one("HEAD large body on HTTP/1.0", req("HEAD %s/jobs HTTP/1.0" % A), method="HEAD"),
        one("Jersey 404 on HTTP/1.0", req("GET /api/v1/no-such-resource HTTP/1.0")),
        one("Spark 404 with Connection: close", req("GET %s/jobs/987654 HTTP/1.1" % A, ["Connection: close"])),
        one("Jersey 404 with Connection: close", req("GET /api/v1/no-such-resource HTTP/1.1", ["Connection: close"])),
        one("405 with Connection: close", req("POST /api/v1/version HTTP/1.1", ["Content-Length: 0", "Connection: close"]), method="POST"),
        one("bad message with Connection: close", req("GET /api/v1//applications HTTP/1.1", ["Connection: close"])),
        {"label": "10-byte body then a second request", "conn": [
            {"raw": b64(req("GET /api/v1/version HTTP/1.1", ["Content-Length: 10"], b"0123456789")), "method": "GET"},
            {"raw": b64(req("GET /api/v1/version HTTP/1.1")), "method": "GET"}]},
        one("1 MiB body", req("GET /api/v1/version HTTP/1.1", ["Content-Length: %d" % len(big_body)], big_body)),
        one("1 MiB POST body", req("POST /api/v1/version HTTP/1.1", ["Content-Length: %d" % len(big_body)], big_body), method="POST"),
        {"label": "chunked request body then a second request", "conn": [
            {"raw": b64(req("GET /api/v1/version HTTP/1.1", ["Transfer-Encoding: chunked"], b"5\r\nhello\r\n0\r\n\r\n")), "method": "GET"},
            {"raw": b64(req("GET /api/v1/version HTTP/1.1")), "method": "GET"}]},
        one("Expect: 100-continue with no body sent", req("GET /api/v1/version HTTP/1.1", ["Expect: 100-continue", "Content-Length: 5"]), observe=3.0),
        {"label": "two requests in one write (pipelined)", "conn": [
            {"raw": b64(req("GET /api/v1/version HTTP/1.1")), "method": "GET", "pipeline": True},
            {"raw": b64(req("GET /api/v1/applications?limit=1 HTTP/1.1")), "method": "GET"}]},
        {"label": "pipelined request after a chunked answer", "conn": [
            {"raw": b64(req("GET %s/jobs HTTP/1.1" % A)), "method": "GET", "pipeline": True},
            {"raw": b64(req("GET /api/v1/version HTTP/1.1")), "method": "GET"}]},
        one("body of 8,192 bytes", req("GET %s HTTP/1.1" % E0)),
        one("body of 8,193 bytes", req("GET %s HTTP/1.1" % E1)),
        one("body of 8,192 bytes, Connection: close", req("GET %s HTTP/1.1" % E0, ["Connection: close"])),
        one("body of 8,193 bytes, Connection: close", req("GET %s HTTP/1.1" % E1, ["Connection: close"])),
        one("body of 8,192 bytes, HTTP/1.0", req("GET %s HTTP/1.0" % E0)),
        one("body of 8,193 bytes, HTTP/1.0", req("GET %s HTTP/1.0" % E1)),
        one("body of 8,193 bytes, HTTP/1.0 keep-alive", req("GET %s HTTP/1.0" % E1, ["Connection: keep-alive"])),
        one("HEAD body of 8,192 bytes", req("HEAD %s HTTP/1.1" % E0), method="HEAD"),
        one("HEAD body of 8,193 bytes", req("HEAD %s HTTP/1.1" % E1), method="HEAD"),
        one("HEAD body of 8,193 bytes, HTTP/1.0", req("HEAD %s HTTP/1.0" % E1), method="HEAD"),
        one("escaped markup and controls in an unmatched target",
            req("GET /api/v1/no%3Cscript%3E%22%27%26%1B%5B31mSECRET-CANARY HTTP/1.1")),
        one("escaped markup and controls in an application ID",
            req("GET /api/v1/applications/%3Cscript%3E%22%27%26%1B%5B31mSECRET-CANARY/jobs HTTP/1.1")),
        one("raw quote and ampersand in an unmatched target", req("GET /api/v1/a\"b&c<d>'e HTTP/1.1")),
        one("query with markup on an unmatched target", req("GET /api/v1/nothing?x=%3Cb%3E HTTP/1.1")),
        {"label": "idle connection", "kind": "idle", "raw": "", "limit": 20},
        {"label": "slow head: request line only", "kind": "idle", "raw": b64(b"GET /api/v1/version HTTP/1.1\r\n"), "limit": 20},
        {"label": "idle after an answer (keep-alive)", "kind": "idle",
         "raw": b64(req("GET /api/v1/version HTTP/1.1")), "limit": 20},
    ]
    return cases


def limit_cases():
    """Bisections that fit Jetty's head-size counting (research R4): which
    bytes count against its 8,192-byte limit, and when it answers 414 rather
    than 431."""
    h = {"path": "/api/v1/version", "host": "127.0.0.1:18080", "lo": 4000, "hi": 20000}
    out = []
    for label, extra in [
        ("head, GET, CRLF", {}),
        ("head, GET, CRLF, ten more headers", {"extra": ["X-A%d: b" % i for i in range(10)]}),
        ("head, GET, bare LF", {"eol": "\n"}),
        ("head, HEAD, CRLF", {"method": "HEAD"}),
        ("head, FROB, CRLF", {"method": "FROB"}),
        ("head, get, CRLF", {"method": "get"}),
        ("head, GET, HTTP/1.0, CRLF", {"version": "HTTP/1.0"}),
        ("head, GET, long path", {"path": "/api/v1/applications/" + "x" * 40}),
    ]:
        c = dict(h, label=label, kind="bisect", make="head", measure="whole head, blank line included")
        c.update(extra)
        out.append(c)
    for label, extra in [("request line, GET, CRLF", {}), ("request line, GET, bare LF", {"eol": "\n"}),
                         ("request line, FROB, CRLF", {"method": "FROB"})]:
        c = dict(h, label=label + " (414 only)", kind="bisect", make="request-line", lo=100,
                 measure="request line without its line end", over=[414])
        c.update(extra)
        out.append(c)
    out += [
        one("HEAD on an unmatched path", req("HEAD /api/v1/no-such-resource HTTP/1.1"), method="HEAD"),
        one("HEAD with a body on a matched path", req("HEAD /api/v1/version HTTP/1.1", ["Content-Length: 3"], b"abc"), method="HEAD"),
        one("OPTIONS on a matched resource", req("OPTIONS /api/v1/version HTTP/1.1"), method="OPTIONS"),
        one("POST with Content-Length 0 on a matched resource, HTTP/1.0", req("POST /api/v1/version HTTP/1.0", ["Content-Length: 0"]), method="POST"),
        one("DELETE with Connection: close", req("DELETE /api/v1/version HTTP/1.1", ["Connection: close"]), method="DELETE"),
        one("tab before the colon", req("GET /api/v1/version HTTP/1.1", ["X-Tab\t: v"])),
        one("control byte in a header value", req("GET /api/v1/version HTTP/1.1", ["X-Ctl: a\x01b"])),
        one("non-ASCII byte in a header value", req("GET /api/v1/version HTTP/1.1", ["X-Lat: caf\xe9"])),
        one("empty request line before the request", b"\r\n" + req("GET /api/v1/version HTTP/1.1")),
        one("Transfer-Encoding gzip", req("GET /api/v1/version HTTP/1.1", ["Transfer-Encoding: gzip"])),
        one("Content-Length with a plus sign", req("GET /api/v1/version HTTP/1.1", ["Content-Length: +0"])),
    ]
    return out


def capture_limits():
    tmp = tempfile.mkdtemp(prefix="serve-capture-", dir=os.path.join(ROOT, "tests", ".out"))
    try:
        d = os.path.join(tmp, "logs")
        os.makedirs(d)
        shutil.copy2(os.path.join(FX1, "plain", "events", APP), os.path.join(d, APP))
        os.chmod(os.path.join(d, APP), 0o644)
        C.start(d)
        try:
            C.wait_listed(1, timeout=600)
            wait_for([APP])
            text = raw_cases(limit_cases())
        finally:
            C.docker("rm", "-f", C.NAME)
        out = os.path.join(SHS_DIR, "limits.shs.txt")
        with open(out, "w", encoding="utf-8") as f:
            f.write("# History Server 4.1.4 head limits and parser cases for serve (001c T004), captured %s\n"
                    % time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
            f.write("# image %s\n# app %s (fixtures/spark/4.1.4/plain)\n\n" % (run.SHS_IMAGE, APP))
            f.write(text)
        print("wrote", out)
    finally:
        shutil.rmtree(tmp)


def stage_wire(d):
    os.makedirs(d)
    shutil.copy2(os.path.join(FX1, "plain", "events", APP), os.path.join(d, APP))
    shutil.copy2(os.path.join(FX1, "abrupt-plain", "events", BAD + ".inprogress"), os.path.join(d, BAD))
    write(os.path.join(d, CALIBRATE_ID), env_log(CALIBRATE_ID, 1000))
    for f in os.listdir(d):
        os.chmod(os.path.join(d, f), 0o644)


def capture_wire():
    # Under the worktree: Docker Desktop shares /Users, not $TMPDIR.
    os.makedirs(os.path.join(ROOT, "tests", ".out"), exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="serve-capture-", dir=os.path.join(ROOT, "tests", ".out"))
    try:
        d = os.path.join(tmp, "logs")
        stage_wire(d)
        C.start(d)
        try:
            C.wait_listed(3, timeout=600)
            wait_for([APP, CALIBRATE_ID])
            base = environment_size(CALIBRATE_ID) - 1000
            for n, iid in ENV_IDS.items():
                write(os.path.join(d, iid), env_log(iid, n - base))
                os.chmod(os.path.join(d, iid), 0o644)
            wait_for(list(ENV_IDS.values()))
            for n, iid in ENV_IDS.items():
                got = environment_size(iid)
                if got != n:
                    sys.exit("padding for %d gave %d bytes" % (n, got))
            text = raw_cases(wire_cases())
        finally:
            C.docker("rm", "-f", C.NAME)
        for n, iid in ENV_IDS.items():
            dest = os.path.join(INPUTS, "environment-%d" % n, iid)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copy2(os.path.join(d, iid), dest)
        out = os.path.join(SHS_DIR, "extra.shs.txt")
        with open(out, "w", encoding="utf-8") as f:
            f.write("# History Server 4.1.4 wire cases for serve (001c T004), captured %s\n" %
                    time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
            f.write("# image %s\n" % run.SHS_IMAGE)
            f.write("# app %s (fixtures/spark/4.1.4/plain), broken %s (abrupt-plain, renamed), "
                    "environment bodies of 8192 and 8193 bytes: %s, %s (tests/serve/inputs/)\n\n"
                    % (APP, BAD, ENV_IDS[8192], ENV_IDS[8193]))
            f.write(text)
        print("wrote", out)
    finally:
        shutil.rmtree(tmp)


def attempt_files():
    """The pair: FX1's plain log with `App Attempt ID` 1 and 2, named <app>_<attempt>."""
    out = {}
    lines = fx1_lines()
    for att in ("1", "2"):
        buf = []
        for l in lines:
            if l.startswith('{"Event":"SparkListenerApplicationStart"'):
                ev = json.loads(l)
                assert "App Attempt ID" not in ev
                ev["App Attempt ID"] = att
                l = json.dumps(ev, separators=(",", ":"), ensure_ascii=False)
            buf.append(l)
        out["%s_%s" % (APP, att)] = "\n".join(buf) + "\n"
    return out


def item_for(iid, family, entries):
    """A goldens/capture.py input record for staged `entries` [(name, abs path)]."""
    ents, total = [], 0
    for name, path in entries:
        rel = os.path.relpath(path, ROOT)
        ents.append({"name": name, "kind": "file", "source": rel,
                     "files": [{"staged": name, "source": rel, "bytes": os.path.getsize(path), "sha256": sha(path)}]})
        total += os.path.getsize(path)
    joined = hashlib.sha256("".join(e["files"][0]["sha256"] for e in ents).encode()).hexdigest()
    return {"id": iid, "family": family, "refs": [iid], "origin": "derived from the FX1 4.1.4 plain capture",
            "input_sha256": joined, "input_sha256_scheme": "sha256 of the concatenated file SHA-256s, in staged order",
            "bytes": total, "committed_input": True, "entries": ents, "committable": True}


def capture_as_golden(it, dest):
    """goldens/capture.py's capture, stored in `dest` instead of goldens/."""
    logdir = C.stage(it)
    try:
        C.start(logdir)
        try:
            C.wait_listed(len(it["entries"]), timeout=1800)
            paths = endpoints.plan(C.fetch)
            got = C.fetch(paths)
        finally:
            C.docker("rm", "-f", C.NAME)
    finally:
        shutil.rmtree(logdir)
    apps = []
    if got["/applications"][0] == 200:
        apps = json.loads(got["/applications"][1])
    rec = {"golden_version": 1, "input_id": it["id"], "family": it["family"], "refs": it["refs"], "aliases": [],
           "origin": it["origin"], "input_sha256": it["input_sha256"],
           "input_sha256_scheme": it["input_sha256_scheme"], "input_bytes": it["bytes"],
           "committed_input": it["committed_input"],
           "staged_log_directory": [{"name": e["name"], "kind": e["kind"], "source": e["source"], "renamed": False,
                                     "files": e["files"]} for e in it["entries"]],
           "server": {"spark_version": C.SHS_VERSION, "image": run.SHS_IMAGE, "image_digest": C.image_digest(),
                      "settings": C.SHS_OPTS, "request_headers": C.REQUEST_HEADERS,
                      "volatile_headers": C.VOLATILE_HEADERS},
           "captured_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "load": {"listed": bool(apps), "loaded": bool(apps), "listed_app_ids": [a["id"] for a in apps]},
           "incomplete": any(not a["completed"] for app in apps for a in app["attempts"]),
           "location": "committed"}
    C.write_golden(dest, rec, got, paths)
    code, out = C.scan([dest])
    if code != 0:
        shutil.rmtree(dest)
        sys.exit("scan failed for %s: %s" % (dest, out))
    print("wrote %s: %d responses" % (dest, len(paths)))


def capture_attempts():
    d = os.path.join(INPUTS, "attempts")
    if os.path.exists(d):
        shutil.rmtree(d)
    os.makedirs(d)
    entries = []
    for name, text in attempt_files().items():
        write(os.path.join(d, name), text)
        entries.append((name, os.path.join(d, name)))
    capture_as_golden(item_for("serve-attempts-pair", "serve", entries), os.path.join(SHS_DIR, "attempts"))


def write_manifest():
    rows = []
    for sub in sorted(os.listdir(INPUTS)):
        p = os.path.join(INPUTS, sub)
        if not os.path.isdir(p):
            continue
        for name in sorted(os.listdir(p)):
            f = os.path.join(p, name)
            how = ("FX1 4.1.4 plain capture (`fixtures/spark/4.1.4/plain/events/%s`, fixtures/spark/MANIFEST.json): "
                   "application start's `App Attempt ID` set to %s, nothing else changed" % (APP, name.rsplit("_", 1)[1])
                   if sub == "attempts" else
                   "FX1 4.1.4 plain capture: its log start, resource profile, environment (Spark properties reduced to "
                   "the application name and one `%s` property padded with `x` so that the History Server's "
                   "`/environment` body is %s bytes, other property maps emptied), application start (App ID `%s`) "
                   "and application end" % (PAD_KEY, sub.split("-")[1], name))
            rows.append("| `%s/%s` | %s. | %d | `%s` |" % (sub, name, how, os.path.getsize(f), sha(f)))
    text = ("# Derived inputs for `serve`'s History Server captures\n\n"
            "Written by `tests/serve/capture_extra.py` (001c task T004) from the committed FX1 4.1.4 plain capture, "
            "whose source, licence and SHA-256 are in `fixtures/spark/MANIFEST.json`. Synthetic content only; each "
            "file is the input of a capture under `tests/serve/shs/`.\n\n"
            "| File | Source and transformation | Bytes | SHA-256 |\n| --- | --- | --- | --- |\n" + "\n".join(rows) + "\n")
    write(os.path.join(INPUTS, "MANIFEST.md"), text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wire", action="store_true")
    ap.add_argument("--attempts", action="store_true")
    ap.add_argument("--limits", action="store_true")
    ap.add_argument("--goldens", nargs="+", metavar="ID",
                    help="capture these golden inputs (goldens/golden_inputs.py) with goldens/capture.py's own "
                         "capture, under this script's container name; local goldens stay in goldens/.local/")
    ap.add_argument("--input")
    ap.add_argument("--out")
    a = ap.parse_args()
    if a.goldens:
        import golden_inputs as GI
        items, _ = GI.all_inputs()
        want = [i for i in items if i["id"] in a.goldens]
        missing = set(a.goldens) - {i["id"] for i in want}
        if missing:
            sys.exit("not golden inputs: %s" % sorted(missing))
        for it in want:
            C.capture(it)
        return
    if a.input:
        if not a.out:
            sys.exit("--input needs --out")
        p = os.path.abspath(a.input)
        capture_as_golden(item_for(os.path.basename(p), "generated", [(os.path.basename(p), p)]), os.path.abspath(a.out))
        return
    both = not a.wire and not a.attempts and not a.limits
    run.wait_for_quiet()
    if a.limits or both:
        capture_limits()
    if a.wire or both:
        capture_wire()
    if a.attempts or both:
        capture_attempts()
    write_manifest()
    code, out = C.scan([SHS_DIR, INPUTS])
    if code != 0:
        sys.exit("scan failed: %s" % out)


if __name__ == "__main__":
    main()
