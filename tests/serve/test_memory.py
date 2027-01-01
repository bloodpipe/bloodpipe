#!/usr/bin/env python3
"""Memory while answering (001c task T029; SO-09, SRV-08, SRV-09; ADR 0007).

Resident memory is sampled every 20 ms from the level after startup:
- one stream of T003's task list above 200 MB grows it by less than 16 MiB;
- 128 concurrent slow-reading ID-ordered task lists (Small answers) grow it
  by less than 128 x 408 KiB plus 8 MiB;
- 16 slow-reading runtime-ordered task lists (Large) beside 112 Small ones
  grow it by less than 128 x 408 KiB plus 16 x 4,268,032 bytes plus 8 MiB.
The per-connection figure is printed for ADR 0007.

Usage:
    python3 -I tests/serve/test_memory.py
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
SMALL = "/api/v1/applications/%s/stages/0/0/taskList?length=100000" % WIDE_APP
LARGE = SMALL + "&sortBy=runtime"
KIB = 1024
MIB = 1024 * 1024


def wide_log():
    sys.path.insert(0, os.path.join(H.TESTS, "api"))
    import gen_large  # noqa: E402
    p = os.path.join(gen_large.OUT, "local-large-tasks-100k-wide")
    if not os.path.exists(p):
        gen_large.generate("tasks-100k-wide")
    return p


def settle(srv):
    time.sleep(1.0)
    samples = [H.rss_kib(srv.proc.pid) for _ in range(10)]
    return max(samples)


def slow_clients(port, paths, seconds):
    stop = threading.Event()
    socks = []
    for p in paths:
        s = socket.create_connection(("127.0.0.1", port))
        s.sendall(H.rawclient_request("GET", p, port=port))
        socks.append(s)

    def read(s):
        while not stop.is_set():
            try:
                s.settimeout(5)
                s.recv(65536)
            except OSError:
                return
            time.sleep(1)
    ts = [threading.Thread(target=read, args=(s,), daemon=True) for s in socks]
    for t in ts:
        t.start()
    time.sleep(seconds)
    stop.set()
    for s in socks:
        s.close()


def main():
    suite = H.Suite("test_memory")
    srv = H.Serve([wide_log()])
    base = settle(srv)
    srv.sample_rss()
    rawclient.exchange("127.0.0.1", srv.port, [{"raw": H.rawclient_request("GET", SMALL, port=srv.port)}],
                       observe=0, sink=lambda b: None, keep_prefix=0)
    srv.stop_sampling()
    peak = max(srv.rss)
    grow = (peak - base) * KIB
    print("one stream: base %d KiB, peak %d KiB, growth %.2f MiB" % (base, peak, grow / MIB))
    suite.check("one 350 MB stream grows resident memory by less than 16 MiB (%.2f MiB)" % (grow / MIB), grow < 16 * MIB)

    base = settle(srv)
    srv.rss = []
    srv.sample_rss()
    slow_clients(srv.port, [SMALL] * 128, 12)
    srv.stop_sampling()
    peak = max(srv.rss)
    grow = (peak - base) * KIB
    bound = 128 * 408 * KIB + 8 * MIB
    print("128 Small: growth %.2f MiB, %.1f KiB per connection (bound %.2f MiB)" % (grow / MIB, grow / 128 / KIB, bound / MIB))
    suite.check("128 Small answers stay within 128 x 408 KiB + 8 MiB (%.2f MiB)" % (grow / MIB), grow < bound)

    base = settle(srv)
    srv.rss = []
    srv.sample_rss()
    slow_clients(srv.port, [LARGE] * 16 + [SMALL] * 112, 15)
    srv.stop_sampling()
    peak = max(srv.rss)
    grow = (peak - base) * KIB
    bound = 128 * 408 * KIB + 16 * 4_268_032 + 8 * MIB
    print("16 Large + 112 Small: growth %.2f MiB (bound %.2f MiB)" % (grow / MIB, bound / MIB))
    suite.check("16 Large and 112 Small answers stay within about 115 MiB (%.2f MiB)" % (grow / MIB), grow < bound)
    suite.equal("the server stops with 143", srv.stop(), 143)
    H.cleanup_tmp()
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
