#!/usr/bin/env python3
"""End-to-end checks of the SP1 spike server against the History Server's captured answers.

Usage: python3 -I e2e.py [--quick]

Builds nothing: run `blood build` first. Starts ./spike_serve on 127.0.0.1 and
::1 (port 18181, or $SPIKE_PORT), never on 3456, and checks:
  refusal   non-loopback --bind exits 2 before any socket exists
  startup   time to first response and idle RSS, ten cold starts
  heads     status lines and header sets against shs/heads.shs.txt
  stream    a ~200 MB taskList streamed with bounded memory, byte-exact to oracle/tasklist.py
  zip       /logs members against the fixture and the History Server's ZIP (N5)
  signals   SIGINT 130, SIGTERM 143, drain of an open stream, the drain deadline
  sockets   lsof: only loopback listeners and loopback peers
Writes .out/e2e.txt and prints a summary. Standard library only.
"""

import hashlib
import os
import signal
import socket
import statistics
import subprocess
import sys
import threading
import time
import zipfile
import io

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(HERE, "shs"))
sys.path.insert(0, os.path.join(HERE, "oracle"))
import rawget  # noqa: E402
import tasklist  # noqa: E402

BIN = os.path.join(HERE, "spike_serve")
PORT = int(os.environ.get("SPIKE_PORT", "18181"))
assert PORT != 3456
APP = "local-1798569272368"
LOG = os.path.join(REPO, "fixtures", "spark", "4.1.4", "plain", "events", APP)
OUT = os.path.join(HERE, ".out")
A = "/api/v1/applications/" + APP
BIG_TASKS = 510000  # about 200 MB

report = []
failures = []


def note(line=""):
    report.append(line)
    print(line, flush=True)


def check(name, ok, detail=""):
    note("%s %s%s" % ("PASS" if ok else "FAIL", name, (": " + detail) if detail else ""))
    if not ok:
        failures.append(name)


def rss_kb(pid):
    out = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return int(out) if out else 0


def first_response(host="127.0.0.1", deadline=10.0):
    end = time.monotonic() + deadline
    while time.monotonic() < end:
        try:
            with socket.create_connection((host, PORT), timeout=1) as s:
                s.sendall(b"GET /api/v1/version HTTP/1.1\r\nHost: x\r\n\r\n")
                if s.recv(64).startswith(b"HTTP/1.1 200 "):
                    return time.monotonic()
        except OSError:
            time.sleep(0.001)
    raise SystemExit("server did not answer")


def start(timed=False):
    cmd = [BIN, "--port", str(PORT), "--app", APP, "--log", LOG]
    if timed:
        cmd = ["/usr/bin/time", "-l"] + cmd
    t0 = time.monotonic()
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    t1 = first_response()
    pid = p.pid
    if timed:
        for _ in range(100):
            kids = subprocess.run(["pgrep", "-P", str(p.pid)], capture_output=True, text=True).stdout.split()
            if kids:
                pid = int(kids[0])
                break
            time.sleep(0.01)
    return p, pid, (t1 - t0) * 1000


def stop(p, pid, sig, timeout=15):
    os.kill(pid, sig)
    rc = p.wait(timeout)
    err = p.stderr.read().decode("utf-8", "replace")
    return rc, err


def refused_connect(host="127.0.0.1"):
    try:
        socket.create_connection((host, PORT), timeout=0.5).close()
        return False
    except OSError:
        return True


# ---------------------------------------------------------------- refusal

def test_refusal():
    note("## refusal")
    for addr in ["0.0.0.0", "::", "192.168.1.10", "::ffff:127.0.0.1", "localhost"]:
        p = subprocess.run([BIN, "--port", str(PORT), "--bind", addr], capture_output=True, text=True, timeout=10)
        check("--bind %s exits 2" % addr, p.returncode == 2, p.stderr.strip().splitlines()[0])
    check("nothing is listening afterwards", refused_connect())


# ---------------------------------------------------------------- startup

def test_startup(runs):
    note("## startup and idle memory")
    times, idle = [], []
    for _ in range(runs):
        p, pid, ms = start()
        times.append(ms)
        time.sleep(0.5)
        idle.append(rss_kb(pid))
        rc, _ = stop(p, pid, signal.SIGINT)
        if rc != 130:
            check("SIGINT exit status", False, str(rc))
    note("time to first response: median %.1f ms, range %.1f to %.1f ms over %d cold starts"
         % (statistics.median(times), min(times), max(times), runs))
    note("idle RSS after one request: median %d KiB, range %d to %d KiB" % (statistics.median(idle), min(idle), max(idle)))


# ---------------------------------------------------------------- heads

def parse_capture(path):
    blocks, cur = {}, None
    for line in open(path, encoding="latin-1"):
        line = line.rstrip("\n")
        if line.startswith("=== "):
            # A label asked twice (on two connections) keeps its first answer.
            cur = line[4:] if line[4:] not in blocks else None
            if cur is not None:
                blocks[cur] = []
        elif cur is not None and line.endswith("\\r\\n") and not line.startswith("---") and line != "\\r\\n":
            blocks[cur].append(line[:-4])
    return blocks


def head_lines(head):
    return [l for l in head.decode("latin-1").split("\r\n") if l]


# (History Server request label, spike spec, what may differ by design)
PAIRS = [
    ("GET /api/v1/version HTTP/1.1", "GET:/api/v1/version", ""),
    ("HEAD /api/v1/version HTTP/1.1", "HEAD:/api/v1/version", ""),
    ("GET /api/v1/version HTTP/1.0", "GET:/api/v1/version@HTTP/1.0", ""),
    ("GET /api/v1/version HTTP/1.0 [Connection: keep-alive]", "GET:/api/v1/version@HTTP/1.0#Connection: keep-alive", ""),
    ("GET /api/v1/version HTTP/1.1 [Connection: close]", "GET:/api/v1/version#Connection: close", ""),
    ("GET %s/stages/0/0/taskList?length=100000 HTTP/1.1" % A, "GET:%s/stages/0/0/taskList?length=100" % A, "length"),
    ("HEAD %s/stages/0/0/taskList?length=100000 HTTP/1.1" % A, "HEAD:%s/stages/0/0/taskList?length=100" % A, ""),
    ("GET %s/stages/0/0/taskList?length=100000 HTTP/1.0" % A, "GET:%s/stages/0/0/taskList?length=100@HTTP/1.0" % A, "length"),
    ("GET /api/v1/applications/no-such-app/jobs HTTP/1.1", "GET:/api/v1/applications/no-such-app/jobs", ""),
    ("GET %s/executors/driver/threads HTTP/1.1" % A, "GET:%s/executors/driver/threads" % A, ""),
    ("GET /api/v1/no-such-resource HTTP/1.1", "GET:/api/v1/no-such-resource", ""),
    ("GET /api/v1//applications HTTP/1.1", "GET:/api/v1//applications", ""),
    ("GET %s/jobs/0%% HTTP/1.1" % A, "GET:%s/jobs/0%%" % A, ""),
    ("GET /api/v1/applications/local-1798569500442/jobs HTTP/1.1", "GET:%s/fail" % A, "length"),
    ("GET %s/logs HTTP/1.1" % A, "GET:%s/logs" % A, ""),
    ("HEAD %s/logs HTTP/1.1" % A, "HEAD:%s/logs" % A, ""),
    ("POST /api/v1/version HTTP/1.1", "POST:/api/v1/version", "length"),
    ("OPTIONS /api/v1/version HTTP/1.1", "OPTIONS:/api/v1/version", "all"),
    ("GET %s/environment HTTP/1.1 [Accept-Encoding: gzip]" % A, "GET:%s/stages/0/0/taskList?length=100#Accept-Encoding: gzip" % A, "all"),
]


def test_heads():
    note("## heads against the History Server (shs/heads.shs.txt)")
    shs = parse_capture(os.path.join(HERE, "shs", "heads.shs.txt"))
    p, pid, _ = start()
    rows = []
    try:
        for label, spec, allowed in PAIRS:
            want = [l for l in shs.get(label, []) if not l.startswith("Date: ")]
            results, after = rawget.exchange("127.0.0.1", PORT, [spec])
            got = [l for l in head_lines(results[0]["head"]) if not l.startswith("Date: ")]
            has_date = any(l.startswith("Date: ") for l in head_lines(results[0]["head"]))
            want_date = any(l.startswith("Date: ") for l in shs.get(label, []))
            if allowed == "length":
                strip = lambda ls: [l for l in ls if not l.startswith("Content-Length: ")]
                same = strip(got) == strip(want)
            else:
                same = got == want
            same = same and has_date == want_date
            verdict = "same" if same else ("differs (expected)" if allowed == "all" else "DIFFERS")
            rows.append((label, verdict, got, want))
            note("%-14s %s" % (verdict, label))
            if not same:
                note("    History Server: %s" % " | ".join(want))
                note("    spike:          %s" % " | ".join(got))
            if allowed != "all":
                check("head of " + label, same)
    finally:
        stop(p, pid, signal.SIGTERM)
    return rows


# ---------------------------------------------------------------- stream

def test_stream():
    note("## streaming a large body")
    want_sha, want_len = tasklist.body_digest(BIG_TASKS)
    p, pid, _ = start(timed=True)
    peak = [0]
    samples = []
    stop_sampling = threading.Event()

    def sample():
        while not stop_sampling.is_set():
            r = rss_kb(pid)
            samples.append(r)
            peak[0] = max(peak[0], r)
            time.sleep(0.02)
    t = threading.Thread(target=sample)
    t.start()
    idle = rss_kb(pid)
    t0 = time.monotonic()
    results, after = rawget.exchange("127.0.0.1", PORT,
                                     ["GET:%s/stages/0/0/taskList?length=%d" % (A, BIG_TASKS), "GET:/api/v1/version"],
                                     keep_prefix=0)
    secs = time.monotonic() - t0
    stop_sampling.set()
    t.join()
    r = results[0]
    check("taskList body matches the oracle", (r["sha256"], r["length"]) == (want_sha, want_len),
          "%d bytes, %s, sha256 %s" % (r["length"], r["framing"], r["sha256"][:16]))
    check("the connection serves another request after the stream", len(results) == 2 and results[1]["head"] is not None
          and results[1]["head"].startswith(b"HTTP/1.1 200 ") and after.startswith("still open"), after)
    note("streamed %.1f MB in %.2f s (%.0f MB/s, client and server on one host)" % (want_len / 1e6, secs, want_len / 1e6 / secs))
    note("server RSS: idle %d KiB, peak while streaming %d KiB (sampled every 20 ms, %d samples)" % (idle, peak[0], len(samples)))
    rc, err = stop(p, pid, signal.SIGINT)
    for line in err.splitlines():
        if "maximum resident set size" in line or "peak memory footprint" in line:
            note("/usr/bin/time -l: " + line.strip())
    check("bounded memory: peak RSS under 32 MiB for a %d MB body" % (want_len // 1000000), peak[0] < 32 * 1024)
    check("SIGINT after streaming exits 130", rc == 130, str(rc))


# ---------------------------------------------------------------- zip

def test_zip():
    note("## /logs ZIP")
    p, pid, _ = start()
    body = bytearray()
    try:
        results, _ = rawget.exchange("127.0.0.1", PORT, ["GET:%s/logs" % A], sink=body.extend, keep_prefix=0)
    finally:
        stop(p, pid, signal.SIGTERM)
    z = zipfile.ZipFile(io.BytesIO(bytes(body)))
    fixture = open(LOG, "rb").read()
    check("ZIP is well formed (testzip)", z.testzip() is None)
    check("ZIP member names and bytes match the fixture",
          z.namelist() == [APP] and z.read(APP) == fixture, "%s, %d bytes" % (z.namelist(), len(z.read(APP))))
    shs_zip = os.path.join(OUT, "shs-logs.zip")
    if os.path.exists(shs_zip):
        s = zipfile.ZipFile(shs_zip)
        same = s.namelist() == z.namelist() and all(s.read(n) == z.read(n) for n in s.namelist())
        check("ZIP members equal the History Server's (N5: names and bytes)", same,
              "History Server deflates (method %d), spike stores (method %d)"
              % (s.infolist()[0].compress_type, z.infolist()[0].compress_type))
    else:
        note("skip: no .out/shs-logs.zip; run shs/capture.sh")


# ---------------------------------------------------------------- signals

def test_signals():
    note("## signals")
    p, pid, _ = start()
    rc, _ = stop(p, pid, signal.SIGTERM)
    check("SIGTERM when idle exits 143", rc == 143, str(rc))

    # Drain: a stream in flight finishes; the listener closes at once.
    want_sha, want_len = tasklist.body_digest(BIG_TASKS)
    p, pid, _ = start()
    sock = socket.create_connection(("127.0.0.1", PORT))
    sock.sendall(("GET %s/stages/0/0/taskList?length=%d HTTP/1.1\r\nHost: x\r\n\r\n" % (A, BIG_TASKS)).encode())
    buf = b""
    while len(buf) < 1 << 20:
        buf += sock.recv(1 << 20)
    os.kill(pid, signal.SIGTERM)
    time.sleep(0.2)
    check("after SIGTERM the IPv4 listener refuses new connections", refused_connect("127.0.0.1"))
    check("after SIGTERM the IPv6 listener refuses new connections", refused_connect("::1"))
    head, rest = rawget.read_head(sock, buf)
    h = hashlib.sha256()
    n = [0]

    def feed(b):
        h.update(b)
        n[0] += len(b)
    _, _, framing = rawget.read_body(sock, head, rest, "GET", sink=feed)
    sock.close()
    check("the in-flight stream completes during the drain", (h.hexdigest(), n[0]) == (want_sha, want_len) and framing.startswith("chunked ("), framing)
    rc = p.wait(15)
    check("then the server exits 143", rc == 143, str(rc))

    # Deadline: a client that stops reading is cut off after the drain period.
    p, pid, _ = start()
    sock = socket.create_connection(("127.0.0.1", PORT))
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 65536)
    sock.sendall(("GET %s/stages/0/0/taskList?length=%d HTTP/1.1\r\nHost: x\r\n\r\n" % (A, BIG_TASKS)).encode())
    sock.recv(65536)
    t0 = time.monotonic()
    os.kill(pid, signal.SIGINT)
    rc = p.wait(15)
    waited = time.monotonic() - t0
    check("a stalled client is cut off at the 5 s drain deadline, exit 130", rc == 130 and 4.5 < waited < 7.0,
          "exit %d after %.2f s" % (rc, waited))
    sock.settimeout(5)
    got = 0
    try:
        while True:
            b = sock.recv(1 << 20)
            if not b:
                break
            got += len(b)
    except OSError:
        pass
    sock.close()
    check("the cut stream is visibly incomplete (no last chunk)", got < want_len, "%d bytes after the cut" % got)


# ---------------------------------------------------------------- sockets

def test_sockets():
    note("## sockets (lsof)")
    p, pid, _ = start()
    held = socket.create_connection(("127.0.0.1", PORT))
    held.sendall(b"GET /api/v1/version HTTP/1.1\r\nHost: x\r\n\r\n")
    held.recv(4096)
    out = subprocess.run(["lsof", "-nP", "-a", "-p", str(pid), "-i"], capture_output=True, text=True).stdout
    held.close()
    stop(p, pid, signal.SIGTERM)
    lines = [l for l in out.splitlines()[1:]]
    for l in lines:
        note("    " + " ".join(l.split()[7:]))
    ok = bool(lines) and all(("127.0.0.1" in l or "[::1]" in l) and "*:" not in l for l in lines)
    check("every socket is on loopback; no outbound peers", ok)


# ---------------------------------------------------------------- pipelining and decoding

def test_wire():
    note("## pipelining, decoding, HEAD")
    p, pid, _ = start()
    try:
        s = socket.create_connection(("127.0.0.1", PORT))
        s.sendall(b"GET /api/v1/version HTTP/1.1\r\nHost: x\r\n\r\nGET /api/v1/echo?a=1&a=2 HTTP/1.1\r\nHost: x\r\n\r\n")
        time.sleep(0.3)
        data = s.recv(1 << 16)
        s.close()
        check("two pipelined requests get two answers in order", data.count(b"HTTP/1.1 200 OK") == 2 and data.index(b'"spark"') < data.index(b'"segments"'))
        results, _ = rawget.exchange("127.0.0.1", PORT, ["GET:/api/v1/echo?status=succeeded&status=failed&limit=+1&q=%2Fa%26b"])
        body = results[0]["prefix"]
        check("query: repeats kept in order, + is a space, %XX decoded",
              body == b'{"segments":["api","v1","echo"],"params":[["status","succeeded"],["status","failed"],["limit"," 1"],["q","/a&b"]]}', body.decode())
        results, _ = rawget.exchange("127.0.0.1", PORT, ["GET:/api/v1/applications/local%2D1798569272368%2Fx/logs"])
        check("path: %2D and %2F decoded inside one segment (unknown app answered as Spark does)",
              results[0]["prefix"] == b"no such app: local-1798569272368/x", results[0]["prefix"].decode())
        results, after = rawget.exchange("127.0.0.1", PORT, ["HEAD:%s/stages/0/0/taskList?length=%d" % (A, BIG_TASKS), "GET:/api/v1/version"])
        check("HEAD of a stream sends no body and keeps the connection", results[0]["length"] == 0 and len(results) == 2
              and results[1]["head"].startswith(b"HTTP/1.1 200") and after.startswith("still open"))
    finally:
        stop(p, pid, signal.SIGTERM)


def main():
    quick = "--quick" in sys.argv
    os.makedirs(OUT, exist_ok=True)
    if not os.path.exists(BIN):
        raise SystemExit("build first: blood build")
    if not refused_connect():
        raise SystemExit("port %d is busy" % PORT)
    note("# SP1 end-to-end run, %s" % time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    note("host: %s" % " ".join(os.uname()))
    test_refusal()
    test_startup(3 if quick else 10)
    test_wire()
    test_heads()
    test_zip()
    test_sockets()
    if not quick:
        test_stream()
        test_signals()
    note("")
    note("%d failure(s)%s" % (len(failures), (": " + ", ".join(failures)) if failures else ""))
    with open(os.path.join(OUT, "e2e.txt"), "w") as f:
        f.write("\n".join(report) + "\n")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
