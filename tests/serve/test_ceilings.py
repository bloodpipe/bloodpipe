#!/usr/bin/env python3
"""`serve`'s client-driven ceilings (001c task T026; SRV-10, SRV-11; ADR 0007).

At their real values: 128 connections (the 129th waits in the kernel's queue
and is answered once one closes); 16 `Large` answers (slow readers hold every
slot while `/version` and an ID-ordered task list are answered at once; a
17th `Large` request waits, unclosed by the idle timer, and is answered when
a slot frees; another, with no slot freeing, is closed unanswered after 30
seconds); the 8-second idle timeout between requests, during a slow head and
for a client that stops reading a chunked answer (which then lacks its last
chunk); the head limit; and the lingering close after an oversized head and
a chunked request body. None of these ends the process.

Usage:
    python3 -I tests/serve/test_ceilings.py
"""

import os
import socket
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import harness as H  # noqa: E402
import rawclient  # noqa: E402

WIDE_APP = "local-large-tasks-wide"
LARGE = "/api/v1/applications/%s/stages/0/0/taskList?length=100000&sortBy=runtime" % WIDE_APP
SMALL = "/api/v1/applications/%s/stages/0/0/taskList?length=100000" % WIDE_APP


def wide_log():
    sys.path.insert(0, os.path.join(H.TESTS, "api"))
    import gen_large  # noqa: E402
    p = os.path.join(gen_large.OUT, "local-large-tasks-100k-wide")
    if not os.path.exists(p):
        gen_large.generate("tasks-100k-wide")
    return p


def req(path, port, extra=""):
    return ("GET %s HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n%s\r\n" % (path, port, extra)).encode()


def connect(port):
    s = socket.create_connection(("127.0.0.1", port), timeout=60)
    return s


def first_line_within(s, seconds):
    """The first response line read within `seconds`, or None."""
    s.settimeout(seconds)
    buf = b""
    try:
        while b"\r\n" not in buf:
            b = s.recv(4096)
            if not b:
                return None
            buf += b
    except socket.timeout:
        return None
    return buf.split(b"\r\n", 1)[0]


def closed_after(s, limit):
    """Seconds until the server closes `s` (reading and dropping), or None."""
    t0 = time.monotonic()
    s.settimeout(limit)
    try:
        while True:
            b = s.recv(65536)
            if not b:
                return time.monotonic() - t0
    except socket.timeout:
        return None
    except ConnectionResetError:
        return time.monotonic() - t0


class SlowReader(threading.Thread):
    """Reads up to 64 KiB every second, so its connection is never idle for 8 seconds."""

    def __init__(self, port, path):
        super().__init__(daemon=True)
        self.s = connect(port)
        self.s.sendall(req(path, port))
        self.status = None
        self.stop = False

    def run(self):
        self.status = first_line_within(self.s, 60)
        while not self.stop:
            try:
                self.s.settimeout(5)
                self.s.recv(65536)
            except OSError:
                return
            time.sleep(1)

    def close(self):
        self.stop = True
        try:
            self.s.close()
        except OSError:
            pass


def idle_cases(suite, port):
    results = {}

    def idle_between():
        s = connect(port)
        s.sendall(req("/api/v1/version", port))
        first_line_within(s, 5)
        time.sleep(0.2)
        results["between requests"] = closed_after(s, 15)

    def slow_head():
        s = connect(port)
        s.sendall(b"G")
        t = closed_after(s, 15)
        results["slow head"] = t

    def unread():
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        s.settimeout(60)
        s.connect(("127.0.0.1", port))
        s.sendall(req(SMALL, port))
        # Long enough for 8 idle seconds even if the kernel takes a few more
        # bytes once its window opens (a byte moved restarts the timer).
        time.sleep(20)
        got = []
        res = rawclient.read_body
        head, rest = rawclient.read_head(s, b"")
        s.settimeout(10)
        if head is None:
            results["unread answer"] = ("no head", None)
            return
        t0 = time.monotonic()
        _, framing = res(s, head, rest, "GET", got.append)
        results["unread answer"] = ("head", framing)
        print("unread answer: %d bytes read in %.2f s after the pause" % (sum(len(x) for x in got), time.monotonic() - t0), flush=True)

    ts = [threading.Thread(target=f) for f in (idle_between, slow_head, unread)]
    for t in ts:
        t.start()
    return ts, results


def main():
    suite = H.Suite("test_ceilings")
    srv = H.Serve([wide_log(), H.FX1_PLAIN])
    port = srv.port
    idle_threads, idle = idle_cases(suite, port)

    # The head limit, as Jetty counts it (limits.shs.txt).
    for n, want in ((8202, b"HTTP/1.1 200 OK"), (8203, b"HTTP/1.1 431 Request Header Fields Too Large")):
        base = "GET /api/v1/version HTTP/1.1\r\nHost: 127.0.0.1:18080\r\nX-Pad: "
        raw = (base + "a" * (n - len(base) - 4) + "\r\n\r\n").encode()
        res, _ = rawclient.exchange("127.0.0.1", port, [{"raw": raw}], observe=0)
        suite.equal("a head of %d bytes" % n, res[0]["head"].split(b"\r\n", 1)[0] if res[0]["head"] else None, want)

    # Lingering close: an oversized head followed by more input, and a
    # chunked body followed by 1 MiB, still let the client read the answer.
    big = b"GET /api/v1/version HTTP/1.1\r\nHost: x\r\nX-Pad: " + b"a" * 16384 + b"\r\n\r\n" + b"b" * 100000
    s = connect(port)
    s.sendall(big[:20000])
    line = first_line_within(s, 5)
    suite.equal("an oversized head is answered 431 and readable", line, b"HTTP/1.1 431 Request Header Fields Too Large")
    s.close()
    s = connect(port)
    s.sendall(b"GET /api/v1/version HTTP/1.1\r\nHost: x\r\nTransfer-Encoding: chunked\r\n\r\n")
    try:
        s.sendall(b"x" * (1 << 20))
    except OSError:
        pass
    suite.equal("a chunked body's answer is readable before the close", first_line_within(s, 5), b"HTTP/1.1 200 OK")
    s.close()

    # 16 Large slots.
    readers = [SlowReader(port, LARGE) for _ in range(16)]
    for r in readers:
        r.start()
    time.sleep(3)
    suite.check("16 Large answers are produced at once", all(r.status == b"HTTP/1.1 200 OK" for r in readers),
                [r.status for r in readers])
    t0 = time.monotonic()
    head, _ = srv.get("/api/v1/version")
    suite.check("/version is answered at once while every slot is held",
                head["head"].startswith(b"HTTP/1.1 200") and time.monotonic() - t0 < 2)
    s = connect(port)
    s.sendall(req(SMALL, port))
    suite.equal("an ID-ordered task list (Small) is answered at once", first_line_within(s, 3), b"HTTP/1.1 200 OK")
    s.close()
    waiter = connect(port)
    waiter.sendall(req(LARGE, port))
    suite.equal("a 17th Large request waits", first_line_within(waiter, 10), None)
    readers[0].close()
    suite.equal("and is answered when a slot frees, not idle-closed", first_line_within(waiter, 10), b"HTTP/1.1 200 OK")
    # Keep the 17th reading, so all 16 slots stay held.
    keep = SlowReader.__new__(SlowReader)
    threading.Thread.__init__(keep, daemon=True)
    keep.s, keep.status, keep.stop = waiter, b"HTTP/1.1 200 OK", False

    def drain():
        while not keep.stop:
            try:
                waiter.settimeout(5)
                waiter.recv(65536)
            except OSError:
                return
            time.sleep(1)
    keep.run = drain
    keep.start()
    readers.append(keep)
    late = connect(port)
    late.sendall(req(LARGE, port))
    t = closed_after(late, 45)
    suite.check("a Large request with no slot freeing is closed unanswered after 30 s (%s)" % t,
                t is not None and 28 <= t <= 33, t)
    for r in readers:
        r.close()

    # 128 connections.
    conns = [connect(port) for _ in range(128)]
    time.sleep(0.5)
    extra = connect(port)
    extra.sendall(req("/api/v1/version", port))
    suite.equal("the 129th connection is not answered while 128 are open", first_line_within(extra, 2), None)
    conns[0].close()
    suite.equal("and is answered once one closes", first_line_within(extra, 5), b"HTTP/1.1 200 OK")
    extra.close()
    for c in conns[1:]:
        c.close()

    # Out of descriptors: under a soft limit of 24, accepting pauses on
    # EMFILE, nothing is refused with an error answer, and the server recovers.
    port = H.free_port()
    p = __import__("subprocess").Popen(["/bin/sh", "-c", 'ulimit -n 24; exec "$0" "$@"', H.binary(), "serve", "--port", str(port),
                                        "--bind", "127.0.0.1", H.FX1_PLAIN],
                                       stdin=-3, stdout=-1, stderr=-1, env=H.base_env(), cwd=H.ROOT)
    t0 = time.monotonic()
    while H.refused(port) and time.monotonic() - t0 < 30:
        time.sleep(0.1)
    many = []
    for _ in range(40):
        try:
            c = connect(port)
            c.sendall(req("/api/v1/version", port))
            many.append(c)
        except OSError:
            break
    time.sleep(1.5)
    for c in many:
        c.close()
    time.sleep(1.5)
    s = connect(port)
    s.sendall(req("/api/v1/version", port))
    suite.equal("after EMFILE the server answers again", first_line_within(s, 5), b"HTTP/1.1 200 OK")
    s.close()
    suite.equal("and was still running", p.poll(), None)
    p.send_signal(__import__("signal").SIGTERM)
    suite.equal("and stops with 143", p.wait(30), 143)

    for t in idle_threads:
        t.join()
    for label in ("between requests", "slow head"):
        v = idle.get(label)
        suite.check("idle %s: closed after 8 s (%s)" % (label, v), v is not None and 7.5 <= v <= 9.5, v)
    kind, framing = idle.get("unread answer", (None, None))
    suite.check("a client that stops reading is closed with no last chunk (%s)" % framing,
                kind == "head" and framing is not None and "cut short" in framing, (kind, framing))
    suite.equal("the server is still running", srv.proc.poll(), None)
    suite.equal("and stops with 143", srv.stop(), 143)
    H.cleanup_tmp()
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
