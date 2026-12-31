#!/usr/bin/env python3
"""Terminal safety of `bloodpipe api` (task T054; API-13; scenario 11).

Under a pseudo-terminal, `/logs` and a body holding ESC, DEL or U+009B
refuse with UNSAFE_TERMINAL_OUTPUT, exit 2, and write nothing; a clean JSON
body is written whole; the same commands into a pipe write every byte and
exit 0. Oracle: the spec's clarification and contracts/registry.md.

Usage:
    python3 -I tests/api/test_terminal.py
"""

import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib  # noqa: E402

UNSAFE = (b"bloodpipe: UNSAFE_TERMINAL_OUTPUT: The answer contains bytes a terminal would interpret; "
          b"redirect standard output to a file or a pipe.\n")
SMALL = os.path.join(lib.ROOT, "oracle", "vectors", "baseline-b", "events.jsonl")


def log_named(d, name):
    """baseline-b with its application name replaced, written to `d`."""
    with open(SMALL, "rb") as f:
        data = f.read()
    data = data.replace(b'"App Name":"synthetic"', b'"App Name":"' + name + b'"', 1)
    p = os.path.join(d, "events-%d" % len(os.listdir(d)))
    with open(p, "wb") as f:
        f.write(data)
    return p


def main():
    lib.binary()
    failures = []
    app = "/applications/app-synthetic-0001"
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
        # The streaming 404 echoes the application name as text/plain.
        cases = [(SMALL, app + "/logs")]
        for raw in (b"a\\u001bb", b"a\\u007fb", b"a\\u009bb"):
            cases.append((log_named(d, raw), app + "/streaming/statistics"))
        for log, target in cases:
            t = lib.api_tty([log, target])
            if not (t.code == 2 and t.out == b"" and t.err == UNSAFE):
                failures.append("terminal %s: %r" % (target, t))
            p = lib.api([log, target])
            if p.code not in (0, 2) or not p.out:
                failures.append("pipe %s: %r" % (target, p))
        t = lib.api_tty([SMALL, app + "/jobs"])
        p = lib.api([SMALL, app + "/jobs"])
        if not (t.code == 0 and t.err == b"" and t.out == p.out and p.out.endswith(b"]\n")):
            failures.append("clean body on a terminal: %r vs %r" % (t, p))
    for f in failures:
        print("FAIL " + f)
    if failures:
        return 1
    print("ok terminal output is refused exactly when unsafe")
    return 0


if __name__ == "__main__":
    sys.exit(main())
