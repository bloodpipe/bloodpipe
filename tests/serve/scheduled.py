#!/usr/bin/env python3
"""The scheduled `serve` suite (001c task T041; SO-09, SRV-09; research R7;
engine need N8). Too large for every pull request:

1. `/logs` of tests/api/gen_large.py's log above 4 GiB, streamed through
   `serve` to a file: Python's zipfile opens it, finds the ZIP64 end record
   and locator, and the member's SHA-256 equals the input's; resident memory
   grows by less than 16 MiB during the stream.
2. With `--golden DIR` (a History Server capture of the wide task-list log
   made by `tests/serve/capture_extra.py --input ... --out DIR`), every
   answer of that capture is compared through `serve`, byte for byte for the
   task list above 200 MB.
3. tests/serve/fuzz_wire.py with the scheduled budget (600 s).

Usage:
    python3 -I tests/serve/scheduled.py [--golden DIR] [--fuzz-seconds S]
"""

import argparse
import hashlib
import os
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import harness as H  # noqa: E402
import rawclient  # noqa: E402

MIB = 1024 * 1024


def gen(shape):
    sys.path.insert(0, os.path.join(H.TESTS, "api"))
    import gen_large  # noqa: E402
    name = {"over-4gib": "local-large-over-4gib", "tasks-100k-wide": "local-large-tasks-100k-wide"}[shape]
    p = os.path.join(gen_large.OUT, name)
    if not os.path.exists(p):
        gen_large.generate(shape)
    return p


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def zip64(suite):
    log = gen("over-4gib")
    want = sha_file(log)
    srv = H.Serve([log], timeout=3600)
    app = "local-large-over-4gib"
    out = os.path.join(H.OUT, "serve-logs-over-4gib.zip")
    import time
    time.sleep(1)
    base = max(H.rss_kib(srv.proc.pid) for _ in range(10))
    srv.sample_rss()
    with open(out, "wb") as f:
        res, _ = rawclient.exchange("127.0.0.1", srv.port,
                                    [{"raw": H.rawclient_request("GET", "/api/v1/applications/%s/logs" % app, port=srv.port)}],
                                    observe=0, sink=f.write, keep_prefix=0, timeout=3600)
    srv.stop_sampling()
    grow = (max(srv.rss) - base) * 1024
    suite.check("the /logs stream is complete (%s)" % res[0]["framing"], res[0]["framing"].startswith("chunked ("), res[0])
    suite.check("the ZIP is above 4 GiB", os.path.getsize(out) > (4 << 30), os.path.getsize(out))
    with open(out, "rb") as f:
        f.seek(-22 - 20 - 56, 2)
        tail = f.read()
    suite.check("a ZIP64 end record and locator precede the end record",
                tail[:4] == b"PK\x06\x06" and tail[56:60] == b"PK\x06\x07" and tail[76:80] == b"PK\x05\x06", tail[:8])
    z = zipfile.ZipFile(out)
    names = z.namelist()
    suite.equal("one member named as the input", names, [app])
    h = hashlib.sha256()
    with z.open(names[0]) as m:
        for b in iter(lambda: m.read(1 << 20), b""):
            h.update(b)
    suite.equal("the member's SHA-256 is the input's", h.hexdigest(), want)
    suite.check("resident memory grows by less than 16 MiB (%.2f MiB)" % (grow / MIB), grow < 16 * MIB)
    suite.equal("serve stops with 143", srv.stop(), 143)
    os.remove(out)


def golden(suite, d):
    gen("tasks-100k-wide")
    counts, problems = H.parity(os.path.basename(d), root=os.path.dirname(d))
    print("wide golden: %d responses, exact %d, normalised %d, problems %d" % (
        counts["responses"], counts["exact"], counts["normalised"], len(problems)))
    for path, probs in problems[:5]:
        print("    %s\n        %s" % (path, "; ".join(probs)[:400]))
    suite.check("the wide log's capture answers as the History Server did", not problems and counts["responses"] > 0, len(problems))


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden")
    ap.add_argument("--fuzz-seconds", type=float, default=600)
    ap.add_argument("--skip-zip64", action="store_true")
    a = ap.parse_args(argv)
    suite = H.Suite("scheduled")
    if not a.skip_zip64:
        zip64(suite)
    if a.golden:
        golden(suite, os.path.abspath(a.golden))
    if a.fuzz_seconds > 0:
        p = subprocess.run([sys.executable, "-I", os.path.join(HERE, "fuzz_wire.py"), "--seconds", str(a.fuzz_seconds),
                            "--seed", "2"], capture_output=True, text=True)
        print(p.stdout.strip())
        suite.equal("fuzz_wire with the scheduled budget", p.returncode, 0)
    H.cleanup_tmp()
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
