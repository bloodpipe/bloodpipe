#!/usr/bin/env python3
"""`serve`'s command line (001c task T021; SRV-01; contracts/cli.md).

`serve --help` prints exactly the Help text of contracts/cli.md with exit 0;
the root help lists `serve`; every usage error gives its fixed stderr line and
exit 2, with nothing listening on the port it named.

Usage:
    python3 -I tests/serve/test_cli.py
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import harness as H  # noqa: E402

CLI_MD = os.path.join(H.ROOT, "specs", "001c-serve", "contracts", "cli.md")
USAGE = b"bloodpipe: USAGE: The command line is not valid. Run 'bloodpipe serve --help' for usage.\n"
NON_LOOPBACK = b"bloodpipe: NON_LOOPBACK_BIND: serve listens on loopback addresses only (127.0.0.0 to 127.255.255.255, and ::1).\n"


def contract_help():
    text = open(CLI_MD, encoding="utf-8").read()
    section = text.split("## Help", 1)[1]
    m = re.search(r"```text\n(.*?)```", section, re.S)
    return m.group(1).encode("utf-8")


def main():
    suite = H.Suite("test_cli")
    code, out, err = H.run(["serve", "--help"])
    suite.equal("serve --help exits 0", code, 0)
    suite.equal("serve --help prints contracts/cli.md's Help", out, contract_help())
    suite.equal("serve --help writes no stderr", err, b"")
    code, out, _ = H.run(["--help"])
    suite.check("the root help lists serve as available",
                b"  bloodpipe serve [--port N] [--bind ADDR]... [--] PATH...\n" in out
                and b"serve  (not available" not in out, out[-600:])
    port = H.free_port()
    p = str(port)
    usage_cases = [
        [], ["--port", "0", "x"], ["--port", "65536", "x"], ["--port", "08x", "x"], ["--port", "-1", "x"],
        ["--port", p, "--port", p, "x"], ["x", "--port"], ["--port=%s" % p, "x"], ["--bind", "localhost", "--port", p, "x"],
        ["--bind", "127.0.0.1", "--bind", "127.0.0.1", "--port", p, "x"], ["--bind", "", "--port", p, "x"],
        ["--frob", "--port", p, "x"], ["-x", "--port", p], ["--port", p],
        ["--bind", "0.0.0.0", "--frob", "--port", p, "x"],
    ]
    for args in usage_cases:
        code, out, err = H.run(["serve"] + args)
        label = "serve %s" % " ".join(args)
        suite.equal("%s: exit 2" % label, code, 2)
        suite.equal("%s: the USAGE line" % label, err, USAGE)
        suite.equal("%s: no stdout" % label, out, b"")
        suite.check("%s: nothing listens" % label, H.refused(port) and H.refused(port, "::1"))
    code, out, err = H.run(["serve", "--bind", "0.0.0.0", "--port", p, "x"])
    suite.equal("NON_LOOPBACK_BIND exits 2", code, 2)
    suite.equal("NON_LOOPBACK_BIND line", err, NON_LOOPBACK)
    H.cleanup_tmp()
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
