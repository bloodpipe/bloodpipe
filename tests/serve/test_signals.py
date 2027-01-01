#!/usr/bin/env python3
"""Stopping `serve` (001c task T027; SRV-06; data-model.md ServerState).

SIGINT exits 130 and SIGTERM 143, idle or not; the first signal closes the
listeners at once, lets an open answer finish byte-complete, cuts a stalled
client at the 5-second drain deadline (no last chunk), and is not shortened
by a second signal; a request waiting for a `Large` slot is closed at once;
a signal during the load, or between the load and listening, stops `serve`
before any socket exists. Every case leaves no scratch directory and ends
stderr with INTERRUPTED or TERMINATED.

Usage:
    python3 -I tests/serve/test_signals.py
"""

import hashlib
import os
import signal
import socket
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import harness as H  # noqa: E402
sys.path.append(os.path.join(H.TESTS, "api"))
import loadphase  # noqa: E402
import rawclient  # noqa: E402

INT = b"bloodpipe: INTERRUPTED: Interrupted; the server stopped.\n"
TERM = b"bloodpipe: TERMINATED: Terminated; the server stopped.\n"
WIDE_APP = "local-large-tasks-wide"


def wide_log():
    sys.path.insert(0, os.path.join(H.TESTS, "api"))
    import gen_large  # noqa: E402
    p = os.path.join(gen_large.OUT, "local-large-tasks-100k-wide")
    if not os.path.exists(p):
        gen_large.generate("tasks-100k-wide")
    return p


def stop_line(err):
    return err.splitlines(True)[-1] if err else b""


def main():
    suite = H.Suite("test_signals")
    wide = wide_log()

    # Idle stops.
    for i in range(10):
        srv = H.Serve([H.FX1_PLAIN])
        code = srv.stop(signal.SIGINT)
        suite.check("idle SIGINT %d: exit 130 and INTERRUPTED" % i, code == 130 and stop_line(srv.err) == INT, (code, srv.err[-200:]))
    srv = H.Serve([H.FX1_PLAIN])
    code = srv.stop(signal.SIGTERM)
    suite.check("idle SIGTERM: exit 143 and TERMINATED", code == 143 and stop_line(srv.err) == TERM, (code, srv.err[-200:]))

    # SIGTERM during a large chunked answer.
    srv = H.Serve([wide, H.FX1_PLAIN])
    path = "/api/v1/applications/%s/stages/0/0/taskList?length=8000" % WIDE_APP
    reference = []
    rawclient.exchange("127.0.0.1", srv.port, [{"raw": H.rawclient_request("GET", path, port=srv.port)}],
                       observe=0, sink=reference.append, keep_prefix=0)
    want = hashlib.sha256(b"".join(reference)).hexdigest()
    # The answer is in flight because the client reads nothing more until
    # after the signal (28 MB cannot fit in the socket buffers), not because
    # of a shrunken receive window: Linux honours a window set after
    # connect, which caps loopback at a few hundred KB/s, so a throttled
    # client cannot finish within the drain and is cut, as designed (PR #4's
    # first Linux run).
    s = socket.create_connection(("127.0.0.1", srv.port))
    s.sendall(H.rawclient_request("GET", path, port=srv.port))
    head, rest = rawclient.read_head(s, b"")
    time.sleep(0.5)
    t0 = time.monotonic()
    srv.send(signal.SIGTERM)
    time.sleep(0.2)
    suite.check("the listeners close within 0.2 s of the signal", H.refused(srv.port) and H.refused(srv.port, "::1"))
    got = []
    s.settimeout(10)
    _, framing = rawclient.read_body(s, head, rest, "GET", got.append)
    suite.check("the open answer finishes byte-complete (%s)" % framing,
                framing.startswith("chunked (") and hashlib.sha256(b"".join(got)).hexdigest() == want, framing)
    code = srv.wait_exit(30)
    suite.check("then exit 143 with TERMINATED", code == 143 and stop_line(srv.err) == TERM, (code, srv.err[-200:]))
    s.close()

    # A stalled client is cut at the drain deadline; a second signal does not shorten it.
    srv = H.Serve([wide])
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    s.connect(("127.0.0.1", srv.port))
    s.sendall(H.rawclient_request("GET", "/api/v1/applications/%s/stages/0/0/taskList?length=100000" % WIDE_APP, port=srv.port))
    time.sleep(1)
    t0 = time.monotonic()
    srv.send(signal.SIGINT)
    time.sleep(1)
    srv.send(signal.SIGTERM)
    code = srv.wait_exit(30)
    took = time.monotonic() - t0
    suite.check("a stalled client is cut at 5 s, not sooner after a second signal (%.2f s)" % took, 4.8 <= took <= 6.5, took)
    suite.check("the first signal decides: exit 130", code == 130 and stop_line(srv.err) == INT, (code, srv.err[-200:]))
    head, rest = rawclient.read_head(s, b"")
    got = []
    s.settimeout(10)
    _, framing = rawclient.read_body(s, head, rest, "GET", got.append) if head else (b"", "no head")
    suite.check("the cut answer has no last chunk (%s)" % framing, "cut short" in framing, framing)
    s.close()

    # A request waiting for a Large slot is closed at once.
    srv = H.Serve([wide], program=H.hooks(), prefix=["--max-large", "1"])
    large = "/api/v1/applications/%s/stages/0/0/taskList?length=100000&sortBy=runtime" % WIDE_APP
    holder = socket.create_connection(("127.0.0.1", srv.port))
    holder.sendall(H.rawclient_request("GET", large, port=srv.port))
    holder.recv(100)
    waiter = socket.create_connection(("127.0.0.1", srv.port))
    waiter.sendall(H.rawclient_request("GET", large, port=srv.port))
    time.sleep(0.5)
    srv.send(signal.SIGTERM)
    waiter.settimeout(2)
    t0 = time.monotonic()
    try:
        data = waiter.recv(100)
    except (socket.timeout, ConnectionResetError):
        data = None
    suite.check("a waiting Large request is closed at once, unanswered", data == b"" and time.monotonic() - t0 < 1, data)
    holder.close()
    code = srv.wait_exit(30)
    suite.equal("and the server exits 143", code, 143)
    waiter.close()

    # Signals during the load, and between the load and listening.
    for sig, want_code, line in ((signal.SIGINT, 130, INT), (signal.SIGTERM, 143, TERM)):
        port = H.free_port()
        p = subprocess.Popen([H.binary(), "serve", "--port", str(port), wide], stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=H.base_env(), cwd=H.ROOT)
        # The signal is sent while the process is stopped at a moment it is
        # provably loading (tests/api/loadphase.py): since slice 014 the load
        # is too short for a fixed sleep to prove it.
        caught = loadphase.stop_while_loading(p, wide, H.private_tmp())
        suite.check("%s during the load: caught loading" % sig.name, caught)
        p.send_signal(sig)
        if caught:
            p.send_signal(signal.SIGCONT)
        out, err = p.communicate(timeout=60)
        suite.check("%s during the load: exit %d before any socket" % (sig.name, want_code),
                    p.returncode == want_code and b"serving" not in err and err.endswith(line), (p.returncode, err[-300:]))
        suite.check("%s during the load: nothing listens" % sig.name, H.refused(port) and H.refused(port, "::1"))
        suite.check("%s during the load: no scratch left" % sig.name, not H.scratch_dirs(), H.scratch_dirs())
        p = subprocess.Popen([H.hooks(), "--pause-after-load", "3000", "serve", "--port", str(port), H.FX1_PLAIN],
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=H.base_env(), cwd=H.ROOT)
        time.sleep(1.5)
        p.send_signal(sig)
        out, err = p.communicate(timeout=60)
        suite.check("%s between load and listen: exit %d before any socket" % (sig.name, want_code),
                    p.returncode == want_code and b"serving" not in err and err.endswith(line), (p.returncode, err[-300:]))
        suite.check("%s between load and listen: no scratch left" % sig.name, not H.scratch_dirs(), H.scratch_dirs())
    suite.check("no scratch left at the end", not H.scratch_dirs(), H.scratch_dirs())
    H.cleanup_tmp()
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
