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
    if platform.system() == "Darwin":
        out = subprocess.run(["lsof", "-nP", "-a", "-p", str(pid), "-i"], capture_output=True, text=True).stdout
        rows = [l for l in out.splitlines()[1:] if l.strip()]
        names = [l.split()[8] for l in rows if len(l.split()) >= 9]
        kinds = [l.split()[7] for l in rows if len(l.split()) >= 9]
        addrs = []
        for n in names:
            for part in n.split("->"):
                addrs.append(part.rsplit(":", 1)[0])
        return addrs, kinds
    out = subprocess.run(["ss", "-tuanp"], capture_output=True, text=True).stdout
    rows = [l for l in out.splitlines() if "pid=%d," % pid in l]
    addrs, kinds = [], []
    for l in rows:
        f = l.split()
        kinds.append(f[0].upper())
        for col in (f[4], f[5]):
            addrs.append(col.rsplit(":", 1)[0])
    return addrs, kinds


def main():
    suite = H.Suite("test_sockets")
    srv = H.Serve([H.FX1_PLAIN])
    c4 = socket.create_connection(("127.0.0.1", srv.port))
    c6 = socket.create_connection(("::1", srv.port))
    addrs, kinds = addresses(srv.proc.pid)
    suite.check("sockets were listed", len(addrs) >= 4, addrs)
    loop = {"127.0.0.1", "[::1]", "::1", "*"}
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
