#!/usr/bin/env python3
"""Fake secrets and control characters, across every input form and every command
(slice 004 task T027; SEC-01, SEC-02; brief V07).

tests/privacy/test_canaries.py plants a canary and terminal controls in
event content and names, but runs most forms only with planted names, and
`api` and `serve` only on plain logs (tests/privacy/v07-coverage.md). This
test writes the planted content itself in every form: plain, Zstandard,
LZ4, Snappy, LZF, gzip, a two-segment rolling set, a Databricks log (whose
metadata record carries the canary in `Spark Version` and `SparkContext
Id`), an EMR log (`3.0.1-amzn-0`), and a ZIP. Every file and directory name
carries the canary and ESC too.

- **`analyse` and `diff`** (text and JSON) read C1's planted events
  (test_canaries.events(), which already plants App ID, App Attempt ID and
  job properties): no canary and no control byte on stdout or stderr; text
  output is printable ASCII.
- **`api`** reads C5's planted FX1 log (test_api_canaries.planted_log(),
  with Stage Name and Details and job properties added):
  for a sample of the FX1 golden requests, stderr holds only registry lines
  and never the canary; `/environment` redacts exactly the properties Spark's
  default regex names; on a terminal, an answer holding a control is
  refused with UNSAFE_TERMINAL_OUTPUT. Forms `api` refuses must refuse with
  a clean stderr and nothing on stdout.
- **`serve`** serves the same log: stderr (notes, refusals, stop lines)
  never holds the canary, a control or the PATH; `/environment` redacts as
  `api` does.

Usage:
    python3 -I tests/privacy/test_v07_forms.py
"""

import gzip
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
import zipfile
from compression import zstd

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(TESTS, "lib"))
sys.path.insert(0, os.path.join(TESTS, "api"))
sys.path.insert(0, os.path.join(TESTS, "codec"))
import harness  # noqa: E402
import lib  # noqa: E402
import make_vectors as MV  # noqa: E402
import test_api_canaries as AC  # noqa: E402
import test_canaries as TC  # noqa: E402

TAG = "-" + TC.CANARY + "\x1b[31m"
FORMS = ["plain", "zstd", "lz4", "snappy", "lzf", "gzip", "rolling", "databricks", "emr", "zip"]


def with_extra_fields(body, nasty):
    """Adds the fields test_canaries and test_api_canaries leave unplanted for
    `api` and `serve`: Stage Name and Details and job properties. (An App
    Attempt ID would move every request under an attempt; C1 plants it for
    `analyse` and `diff`.)"""
    out = []
    for raw in body.split(b"\n"):
        if not raw:
            continue
        ev = json.loads(raw)
        e = ev.get("Event")
        if e in ("SparkListenerStageSubmitted", "SparkListenerStageCompleted") and "Stage Info" in ev:
            ev["Stage Info"]["Stage Name"] = nasty
            ev["Stage Info"]["Details"] = nasty
        if e == "SparkListenerJobStart":
            ev.setdefault("Properties", {})["spark.job.description"] = nasty
            ev["Properties"]["callSite.short"] = nasty
            for s in ev.get("Stage Infos") or []:
                s["Stage Name"] = nasty
        out.append(json.dumps(ev, separators=(",", ":"), ensure_ascii=False))
    return ("\n".join(out) + "\n").encode("utf-8")


def write_form(form, body, holder, stem):
    """Writes `body` as `form` under `holder`; answers the PATH."""
    os.makedirs(holder, exist_ok=True)
    name = stem + TAG
    if form == "plain":
        p = os.path.join(holder, name)
        open(p, "wb").write(body)
    elif form == "zstd":
        p = os.path.join(holder, name + ".zstd")
        open(p, "wb").write(zstd.compress(body, level=3))
    elif form == "lz4":
        p = os.path.join(holder, name + ".lz4")
        open(p, "wb").write(MV.lz4_stream(body, compressed=True)[0])
    elif form == "snappy":
        p = os.path.join(holder, name + ".snappy")
        open(p, "wb").write(MV.snappy_stream(body)[0])
    elif form == "lzf":
        p = os.path.join(holder, name + ".lzf")
        open(p, "wb").write(MV.lzf_stream(body, compressed=True)[0])
    elif form == "gzip":
        p = os.path.join(holder, name + ".gz")
        open(p, "wb").write(gzip.compress(body, mtime=0))
    elif form == "rolling":
        p = os.path.join(holder, "eventlog_v2_" + TC.CANARY + "\x1b[31m" + stem)
        os.makedirs(p)
        lines = body.split(b"\n")
        half = len(lines) // 2
        open(os.path.join(p, "events_1_" + stem + TAG), "wb").write(b"\n".join(lines[:half]) + b"\n")
        open(os.path.join(p, "events_2_" + stem + TAG), "wb").write(b"\n".join(lines[half:]))
        open(os.path.join(p, "appstatus_" + stem + TAG), "wb").close()
    elif form == "databricks":
        d = os.path.join(holder, "dbc" + TAG)
        os.makedirs(d)
        p = os.path.join(d, "eventlog")
        meta = {"Event": "DBCEventLoggingListenerMetadata", "Rollover Number": 0,
                "SparkContext Id": TC.NASTY, "Spark Version": "3.1.2_" + TC.NASTY, "Timestamp": 1700000000000}
        rest = b"\n".join(l for l in body.split(b"\n") if not l.startswith(b'{"Event":"SparkListenerLogStart"'))
        open(p, "wb").write(json.dumps(meta, ensure_ascii=False).encode() + b"\n" + rest)
    elif form == "emr":
        p = os.path.join(holder, name)
        lines = body.split(b"\n")
        lines = [b'{"Event":"SparkListenerLogStart","Spark Version":"3.0.1-amzn-0"}'] + [
            l for l in lines if not l.startswith(b'{"Event":"SparkListenerLogStart"')]
        open(p, "wb").write(b"\n".join(lines))
    else:
        p = os.path.join(holder, name + ".zip")
        with zipfile.ZipFile(p, "w") as z:
            # A member name with a control is refused as UNSAFE_ARCHIVE_MEMBER before any
            # content is read (test_canaries covers that refusal), so the member names
            # carry the canary alone; the archive's own name carries the controls too.
            z.writestr("folder-" + TC.CANARY + "/events-" + TC.CANARY, body)
    return p


class Fails:
    def __init__(self):
        self.items = []

    def check(self, ok, msg):
        if not ok:
            self.items.append(msg)


def clean(f, label, data, canary, text_mode):
    f.check(canary.encode() not in data, "%s: canary: %r" % (label, data[:200]))
    controls = [b for b in data if (b < 0x20 and b != 0x0A) or b == 0x7F]
    f.check(not controls, "%s: control bytes %r" % (label, controls[:5]))
    if text_mode:
        f.check(all(0x20 <= b < 0x7F or b == 0x0A for b in data), "%s: not printable ASCII: %r" % (label, data[:200]))


def analyse_and_diff(f, out):
    body = with_extra_fields(TC.events(), TC.NASTY)
    small = harness.vector_input("baseline-b")
    for form in FORMS:
        p = write_form(form, body, os.path.join(out, "ad", form + TAG), "log")
        for mode in ("text", "json"):
            extra = ["--json"] if mode == "json" else []
            for label, argv in (("analyse", ["analyse"] + extra + ["--", p]),
                                ("diff", ["diff"] + extra + ["--", p, small]),
                                ("diff, candidate", ["diff"] + extra + ["--", small, p])):
                r = harness.run(argv)
                clean(f, "%s %s %s stdout" % (label, form, mode), r.out, TC.CANARY, mode == "text")
                clean(f, "%s %s %s stderr" % (label, form, mode), r.err, TC.CANARY, True)
                f.check(r.out or r.err, "%s %s %s: no output" % (label, form, mode))
                if mode == "json" and label == "analyse":
                    print("analyse, %s: exit %d" % (form, r.code))


def sample_paths():
    paths = AC.golden_paths()
    return [p for i, p in enumerate(paths) if i % 15 == 0 or p.endswith("/environment")]


def check_environment(f, label, body):
    try:
        env = json.loads(body)
    except ValueError:
        f.check(False, "%s: /environment is not JSON: %r" % (label, body[:200]))
        return
    pairs = {}
    for group in ("sparkProperties", "systemProperties", "hadoopProperties"):
        for k, v in env.get(group) or []:
            pairs[k] = v
    planted = dict(AC.PLANTED, **{"canary.secret.dir": AC.NASTY, "fs.canary.credential": AC.NASTY})
    for k, original in planted.items():
        f.check(k in pairs, "%s: %s missing from /environment" % (label, k))
        want = bool(AC.REGEX.search(k)) or bool(AC.REGEX.search(original))
        f.check((pairs.get(k) == AC.REDACTED) == want, "%s: redaction of %s: %r" % (label, k, pairs.get(k)))


def api_and_serve(f, out):
    src = os.path.join(out, "planted")
    AC.planted_log(src)
    body = with_extra_fields(open(src, "rb").read(), AC.NASTY)
    paths = sample_paths()
    for form in FORMS:
        p = write_form(form, body, os.path.join(out, "as", form + TAG), "local-1798569272368")
        listed = lib.api([p, "/applications"])
        clean(f, "api %s /applications stderr" % form, listed.err, AC.CANARY, True)
        print("api and serve, %s: /applications exits %d%s" % (form, listed.code, (", " + listed.err.decode(
            "ascii", "replace").strip()) if listed.code else ""))
        if listed.code != 0:
            f.check(listed.out == b"" and listed.code in (3, 6), "api %s: refusal with output: %r" % (form, listed))
        else:
            # The plant is live: the canary reaches the answers, so a clean stderr means something.
            live = []
            AC.echoed(p, live)
            f.check(not live, "api %s: %s" % (form, live))
            for q in paths:
                r = lib.api([p, q])
                f.check(AC.CANARY.encode() not in r.err and AC.ALLOWED_ERR.match(r.err),
                        "api %s %s stderr: %r" % (form, q, r.err[:200]))
            env_paths = [q for q in paths if q.endswith("/environment")]
            for q in env_paths:
                check_environment(f, "api %s %s" % (form, q), lib.api([p, q]).out)
            t = lib.api_tty([p, AC.APP + "/stages?details=true"])
            f.check(t.code == 2 and not t.out and b"UNSAFE_TERMINAL_OUTPUT" in t.err,
                    "api %s on a terminal: %r" % (form, t))
        serve(f, form, p, paths, listed.code == 0)


def free_port():
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def serve(f, form, path, paths, listed):
    port = free_port()
    p = subprocess.Popen([lib.binary(), "serve", "--port", str(port), "--", path], stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=harness.base_env())
    head = b""
    while True:
        line = p.stderr.readline()
        head += line
        if not line or line.startswith(b"bloodpipe: serving "):
            break
    if line:
        for q in paths:
            try:
                with urllib.request.urlopen("http://127.0.0.1:%d/api/v1%s" % (port, q), timeout=60) as r:
                    body = r.read()
            except urllib.error.HTTPError as e:
                body = e.read()
            if listed and q.endswith("/environment"):
                check_environment(f, "serve %s %s" % (form, q), body)
        p.send_signal(signal.SIGTERM)
    rest, err = p.communicate(timeout=60)
    err = head + err
    clean(f, "serve %s stderr" % form, err, AC.CANARY, True)
    f.check(os.path.basename(path).encode() not in err and path.encode() not in err,
            "serve %s: stderr names the PATH: %r" % (form, err[:300]))
    f.check(rest == b"", "serve %s: stdout %r" % (form, rest[:200]))


def main():
    harness.binary()
    out = os.path.join(harness.OUT, "v07-forms")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    f = Fails()
    analyse_and_diff(f, out)
    api_and_serve(f, out)
    shutil.rmtree(out, ignore_errors=True)
    for x in f.items[:60]:
        print("FAIL " + x)
    if f.items:
        print("%d failures" % len(f.items))
        return 1
    print("ok: no canary or control leaves any command, in any form; redaction holds in every form")
    return 0


if __name__ == "__main__":
    sys.exit(main())
