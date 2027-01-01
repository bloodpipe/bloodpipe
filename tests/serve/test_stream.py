#!/usr/bin/env python3
"""Streaming (001c task T028; SRV-09; engine need N7).

With T003's wide log (100,000 tasks, a task list above 200 MB): the task list
arrives chunked on keep-alive with valid chunk syntax, holds exactly the
generator's 100,000 tasks, and the connection then answers `/version`; with
`Connection: close` it arrives close-delimited. Through the hook program: a
slow reader never leaves more than 256 KiB plus one step queued; a producer
failing after 1 MiB ends the stream with no last chunk; a producer failing
before its first byte gets no head and a closed connection.

Usage:
    python3 -I tests/serve/test_stream.py
"""

import os
import socket
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import harness as H  # noqa: E402
import rawclient  # noqa: E402

WIDE_APP = "local-large-tasks-wide"
TASKS = 100_000
LIST = "/api/v1/applications/%s/stages/0/0/taskList?length=100000" % WIDE_APP
QUEUE_BOUND = 262_144 + 65_536 + 8_192 + 16


def wide_log():
    sys.path.insert(0, os.path.join(H.TESTS, "api"))
    import gen_large  # noqa: E402
    p = os.path.join(gen_large.OUT, "local-large-tasks-100k-wide")
    if not os.path.exists(p):
        gen_large.generate("tasks-100k-wide")
    return p


class Counter:
    """Counts top-level task objects in a streamed task list without holding it."""

    def __init__(self):
        self.n = 0
        self.bytes = 0
        self.tail = b""
        self.first = b""
        self.last = b""

    def __call__(self, b):
        if not self.first:
            self.first = b[:8]
        self.bytes += len(b)
        data = self.tail + b
        pat = b'\n  "taskId" : '
        at = data.find(pat)
        while at >= 0:
            # A match wholly inside the carried tail was counted already.
            if at + len(pat) > len(self.tail):
                self.n += 1
            at = data.find(pat, at + 1)
        self.tail = data[-32:]
        self.last = (self.last + b)[-64:]


def main():
    suite = H.Suite("test_stream")
    wide = wide_log()
    srv = H.Serve([wide])
    c = Counter()
    conn = [{"raw": H.rawclient_request("GET", LIST, port=srv.port)},
            {"raw": H.rawclient_request("GET", "/api/v1/version", port=srv.port)}]
    res, after = rawclient.exchange("127.0.0.1", srv.port, conn, observe=0.5, sink=c, keep_prefix=0)
    suite.check("the task list arrives chunked with valid chunk syntax", res[0]["framing"].startswith("chunked ("), res[0]["framing"])
    suite.check("it is above 200 MB (%d bytes)" % res[0]["length"], res[0]["length"] > 200_000_000)
    suite.equal("it holds the generator's task count", c.n, TASKS)
    # The sink saw the task list, then /version's 23 bytes.
    suite.check("it is one JSON array", c.first.startswith(b"[ {") and c.last.endswith(b'} ]{\n  "spark" : "4.1.4"\n}'),
                (c.first, c.last))
    suite.check("the connection then answers /version", len(res) == 2 and res[1]["head"].startswith(b"HTTP/1.1 200")
                and res[1]["length"] == 23, res[-1])
    suite.check("and stays open", after.startswith("still open"), after)
    res, after = rawclient.exchange("127.0.0.1", srv.port, [{"raw": H.rawclient_request("GET", LIST, ["Connection: close"], port=srv.port)}],
                                    observe=0.5, sink=lambda b: None, keep_prefix=0)
    suite.check("with Connection: close it is close-delimited", res[0]["framing"] == "close-delimited"
                and res[0]["length"] > 200_000_000, res[0]["framing"])
    suite.equal("the server stops with 143", srv.stop(), 143)

    hooks = H.hooks()
    srv = H.Serve([wide], program=hooks, prefix=["--report-queue"])
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 16384)
    s.connect(("127.0.0.1", srv.port))
    s.sendall(H.rawclient_request("GET", LIST, port=srv.port))
    for _ in range(6):
        s.recv(16384)
        time.sleep(0.5)
    s.close()
    srv.stop()
    line = [l for l in srv.lines if l.startswith(b"bloodpipe-hooks: largest send queue ")]
    q = int(line[0].split()[-1]) if line else -1
    suite.check("a slow reader never leaves more than 256 KiB plus one step queued (%d)" % q, 0 < q <= QUEUE_BOUND, q)

    srv = H.Serve([wide], program=hooks, prefix=["--fail-after", str(1 << 20)])
    res, _ = rawclient.exchange("127.0.0.1", srv.port, [{"raw": H.rawclient_request("GET", LIST, port=srv.port)}],
                                observe=0, sink=lambda b: None, keep_prefix=0)
    suite.check("a producer failing after 1 MiB ends with no last chunk (%s)" % res[0].get("framing"),
                "cut short" in res[0].get("framing", ""), res[0])
    head, _ = srv.get("/api/v1/version")
    suite.check("a small answer after it is unaffected", head["head"] is not None)
    srv.stop()
    srv = H.Serve([wide], program=hooks, prefix=["--fail-after", "1"])
    res, after = rawclient.exchange("127.0.0.1", srv.port, [{"raw": H.rawclient_request("GET", LIST, port=srv.port)}],
                                    observe=1.0, sink=lambda b: None, keep_prefix=0)
    suite.check("a producer failing before its first byte gets no head", res[0]["head"] is None, res[0])
    suite.equal("and the server keeps running", srv.proc.poll(), None)
    suite.equal("the server stops with 143", srv.stop(), 143)
    H.cleanup_tmp()
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
