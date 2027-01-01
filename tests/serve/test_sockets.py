#!/usr/bin/env python3
"""Only loopback sockets (001c task T030; SRV-02; constitution I Check).

While `serve` runs with the default pair and a client is connected, the
operating system's socket list for its process (`lsof -nP -a -p PID -i` on
macOS, `ss -tanp` on Linux) shows only 127.0.0.1 and ::1 listeners and
loopback peers, and no UDP socket.

Usage:
    python3 -I tests/serve/test_sockets.py
"""

import os
import platform
import re
import socket
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import harness as H  # noqa: E402


def addresses(pid):
    """The local addresses of the process's sockets, and each connected
    socket's peer; a listener has no peer (`ss` writes `0.0.0.0:*` or `[::]:*`
    in its peer column, which is not an address the process uses). Also the
    listeners alone, as (address, port) pairs."""
    if platform.system() == "Darwin":
        out = subprocess.run(["lsof", "-nP", "-a", "-p", str(pid), "-i"], capture_output=True, text=True).stdout
        rows = [l for l in out.splitlines()[1:] if l.strip()]
        names = [l.split()[8] for l in rows if len(l.split()) >= 9]
        kinds = [l.split()[7] for l in rows if len(l.split()) >= 9]
        addrs, listeners = [], []
        for l, n in zip(rows, names):
            for part in n.split("->"):
                addrs.append(part.rsplit(":", 1)[0])
            if "(LISTEN)" in l:
                listeners.append(n.rsplit(":", 1)[0])
        return addrs, kinds, listeners
    out = subprocess.run(["ss", "-tuanp"], capture_output=True, text=True).stdout
    rows = [l for l in out.splitlines() if "pid=%d," % pid in l]
    addrs, kinds, listeners = [], [], []
    for l in rows:
        f = l.split()
        kinds.append(f[0].upper())
        addrs.append(f[4].rsplit(":", 1)[0])
        if f[1] == "LISTEN":
            listeners.append(f[4].rsplit(":", 1)[0])
        else:
            addrs.append(f[5].rsplit(":", 1)[0])
    return addrs, kinds, listeners


SS_SAMPLE = """tcp   LISTEN    0      128        127.0.0.1:18111      0.0.0.0:*    users:(("bloodpipe",pid=4015,fd=6))
tcp   LISTEN    0      128            [::1]:18111         [::]:*    users:(("bloodpipe",pid=4015,fd=7))
tcp   ESTAB     0      0          127.0.0.1:18111      127.0.0.1:40000    users:(("bloodpipe",pid=4015,fd=8))
tcp   LISTEN    0      128          0.0.0.0:22         0.0.0.0:*    users:(("sshd",pid=1,fd=3))"""


def main():
    suite = H.Suite("test_sockets")
    # The Linux parser on `ss` lines captured in PR #4's first Linux run: a
    # listener's `*` peer and another process's wildcard are not ours.
    real_run = subprocess.run
    subprocess.run = lambda *a, **k: type("P", (), {"stdout": SS_SAMPLE})()
    real_system = platform.system
    platform.system = lambda: "Linux"
    try:
        a, k, l = addresses(4015)
    finally:
        subprocess.run = real_run
        platform.system = real_system
    suite.equal("ss parsing: listeners", l, ["127.0.0.1", "[::1]"])
    suite.equal("ss parsing: addresses", a, ["127.0.0.1", "[::1]", "127.0.0.1", "127.0.0.1"])
    srv = H.Serve([H.FX1_PLAIN])
    c4 = socket.create_connection(("127.0.0.1", srv.port))
    c6 = socket.create_connection(("::1", srv.port))
    addrs, kinds, listeners = addresses(srv.proc.pid)
    suite.equal("the listeners are 127.0.0.1 and ::1 exactly", sorted(listeners), ["127.0.0.1", "[::1]"])
    suite.check("sockets were listed", len(addrs) >= 4, addrs)
    loop = {"127.0.0.1", "[::1]", "::1"}
    bad = [a for a in addrs if a not in loop]
    suite.equal("every address is loopback", bad, [])
    suite.check("no wildcard listener", "*" not in addrs and "0.0.0.0" not in addrs and "[::]" not in addrs, addrs)
    suite.check("TCP only", all(k in ("TCP", "TCP6", "TCP4") for k in kinds), kinds)
    c4.close()
    c6.close()
    suite.equal("the server stops with 143", srv.stop(), 143)
    H.cleanup_tmp()
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
