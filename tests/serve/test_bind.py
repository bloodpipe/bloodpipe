#!/usr/bin/env python3
"""Loopback only (001c task T022; SRV-02, SRV-07; constitution I Check).

Refused `--bind` addresses exit 2 before any PATH is opened and with nothing
listening; the default pair refuses a non-loopback address of the host;
`--bind 127.0.0.1` listens on IPv4 only; a port in use on either loopback
address gives PORT_UNAVAILABLE, exit 3; through the hook program, a host
without an IPv6 loopback serves on 127.0.0.1 with the note, unless `::1` was
named with `--bind`.

Usage:
    python3 -I tests/serve/test_bind.py
"""

import os
import signal
import socket
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import harness as H  # noqa: E402

PORT_UNAVAILABLE = b"bloodpipe: PORT_UNAVAILABLE: The port cannot be used on a loopback address.\n"
NOTE = b"bloodpipe: note: no IPv6 loopback; serving on 127.0.0.1 only.\n"


def host_address():
    """A non-loopback address of this host, if it has one: a UDP connect sends
    nothing, it only picks the route's source address."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))
        a = s.getsockname()[0]
        return None if a.startswith("127.") or a == "0.0.0.0" else a
    except OSError:
        return None
    finally:
        s.close()


def main():
    suite = H.Suite("test_bind")
    missing = os.path.join(H.OUT, "serve-no-such-input")
    for addr, code_name in [("0.0.0.0", b"NON_LOOPBACK_BIND"), ("::", b"NON_LOOPBACK_BIND"),
                            ("192.168.1.10", b"NON_LOOPBACK_BIND"), ("::ffff:127.0.0.1", b"NON_LOOPBACK_BIND"),
                            ("localhost", b"USAGE")]:
        port = H.free_port()
        code, out, err = H.run(["serve", "--port", str(port), "--bind", addr, missing])
        suite.equal("--bind %s exits 2" % addr, code, 2)
        suite.check("--bind %s gives %s before any PATH is opened" % (addr, code_name.decode()),
                    err.startswith(b"bloodpipe: " + code_name + b": ") and b"INPUT_NOT_FOUND" not in err, err)
        suite.check("--bind %s: nothing listens" % addr, H.refused(port) and H.refused(port, "::1"))

    srv = H.Serve([H.FX1_PLAIN])
    suite.equal("the default pair serves on both loopback addresses", srv.serving(),
                ["bloodpipe: serving http://127.0.0.1:%d/api/v1\n" % srv.port,
                 "bloodpipe: serving http://[::1]:%d/api/v1\n" % srv.port])
    for host in ("127.0.0.1", "::1"):
        head, _ = srv.get("/api/v1/version", host=host)
        suite.check("answers on %s" % host, head["head"] and head["head"].startswith(b"HTTP/1.1 200"))
    addr = host_address()
    if addr:
        suite.check("a non-loopback address of the host (%s) is refused" % addr, H.refused(srv.port, addr))
    else:
        print("note: this host has no non-loopback IPv4 address; the refusal holds vacuously")
    suite.equal("stdout is empty", srv.stop(), 143)
    suite.equal("no stdout", srv.out, b"")

    one = H.Serve([H.FX1_PLAIN], extra_args=["--bind", "127.0.0.1"], listeners=1)
    suite.equal("--bind 127.0.0.1 serves on IPv4 only", one.serving(), ["bloodpipe: serving http://127.0.0.1:%d/api/v1\n" % one.port])
    suite.check("--bind 127.0.0.1: ::1 is refused", H.refused(one.port, "::1"))
    one.stop()
    # macOS configures only 127.0.0.1 on lo0; Linux routes all of 127.0.0.0/8.
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        probe.bind(("127.1.2.3", 0))
        usable = True
    except OSError:
        usable = False
    probe.close()
    if usable:
        alt = H.Serve([H.FX1_PLAIN], extra_args=["--bind", "127.1.2.3"], listeners=1)
        suite.equal("--bind 127.1.2.3 serves there", alt.serving(), ["bloodpipe: serving http://127.1.2.3:%d/api/v1\n" % alt.port])
        alt.stop()
    else:
        code, out, err = H.run(["serve", "--port", str(H.free_port()), "--bind", "127.1.2.3", H.FX1_PLAIN])
        suite.check("--bind 127.1.2.3 on a host without it: PORT_UNAVAILABLE, exit 3", code == 3 and err.endswith(PORT_UNAVAILABLE), err)

    for host, fam in (("127.0.0.1", socket.AF_INET), ("::1", socket.AF_INET6)):
        port = H.free_port()
        blocker = socket.socket(fam, socket.SOCK_STREAM)
        if fam == socket.AF_INET6:
            blocker.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        blocker.bind((host, port))
        blocker.listen(1)
        code, out, err = H.run(["serve", "--port", str(port), H.FX1_PLAIN])
        suite.equal("a port in use on %s: exit 3" % host, code, 3)
        suite.check("a port in use on %s: PORT_UNAVAILABLE and nothing served" % host,
                    err.endswith(PORT_UNAVAILABLE) and b"serving" not in err, err)
        blocker.close()
    suite.check("no scratch left after PORT_UNAVAILABLE", not H.scratch_dirs(), H.scratch_dirs())

    hooks = H.hooks()
    no6 = H.Serve([H.FX1_PLAIN], program=hooks, prefix=["--no-ipv6"], listeners=1)
    suite.check("without an IPv6 loopback: the note, then 127.0.0.1", NOTE in no6.err
                and no6.serving() == ["bloodpipe: serving http://127.0.0.1:%d/api/v1\n" % no6.port], no6.err)
    suite.equal("without an IPv6 loopback: stops with 130", no6.stop(signal.SIGINT), 130)
    port = H.free_port()
    code, out, err = H.run(["--no-ipv6", "serve", "--port", str(port), "--bind", "::1", H.FX1_PLAIN], program=hooks)
    suite.check("an explicit ::1 that cannot bind: PORT_UNAVAILABLE, exit 3", code == 3 and err.endswith(PORT_UNAVAILABLE), err)
    H.cleanup_tmp()
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
