#!/usr/bin/env python3
"""`bloodpipe tui` before the screen (specs/006-tui task T022;
contracts/cli.md; TUI-01, TRM-01 to TRM-03; TSO-04; research R10).

Expected texts are contracts/cli.md's and the registry's
(specs/006-tui/contracts/registry.md, specs/001-analyse-plain-log/
contracts/registry.md).

- `--help` and usage errors, with no terminal needed.
- NOT_A_TERMINAL, exit 2, nothing on stdout and the input never read (a
  missing PATH would otherwise give INPUT_NOT_FOUND): stdout to a pipe,
  stdin from /dev/null, stdin only on a terminal, stdout only on a
  terminal, and on a PTY with TERM unset, empty or dumb.
- On a terminal: the loading screen, left again before analyse's error line
  and exit for a missing input, a nested archive and two applications, and
  RESOURCE_LIMIT at 100,001 stage attempts with no scratch left; the
  explorer never opens and only the error line is left on the terminal.
- An input marked in progress opens partial, lists IN_PROGRESS_INPUT in the
  warning view, and q exits 4.

Usage:
    python3 -I tests/tui/test_cli.py
"""

import io
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import tuilib  # noqa: E402
from tuilib import harness  # noqa: E402

NOT_A_TERMINAL = (b"bloodpipe: NOT_A_TERMINAL: tui needs an interactive terminal; "
                  b"use 'bloodpipe analyse PATH' for text or JSON.\n")
USAGE = b"bloodpipe: USAGE: The command line is not valid. Run 'bloodpipe tui --help' for usage.\n"
READING = b"Reading the input..."
ALT = b"\x1b[?1049h"


def contract_help():
    with open(os.path.join(harness.ROOT, "specs", "006-tui", "contracts", "cli.md"), encoding="utf-8") as f:
        text = f.read()
    return re.search(r"## Usage text \(`tui --help`\)\n\n```text\n(.*?)```", text, re.S).group(1).encode()


def split_streams(args, stdin_tty, stdout_tty):
    """Runs tui with stdin and stdout each on a PTY or not; stderr to a pipe."""
    fds = []
    stdin = subprocess.DEVNULL
    stdout = subprocess.PIPE
    if stdin_tty:
        m, sl = os.openpty()
        fds += [m, sl]
        stdin = sl
    if stdout_tty:
        m2, sl2 = os.openpty()
        fds += [m2, sl2]
        stdout = sl2
    p = subprocess.run([harness.binary(), "tui"] + args, stdin=stdin, stdout=stdout, stderr=subprocess.PIPE,
                       env=tuilib.env(), timeout=60)
    out = p.stdout if not stdout_tty else b""
    if stdout_tty:
        os.set_blocking(fds[-2], False)
        try:
            out = os.read(fds[-2], 65536)
        except OSError:
            out = b""
    for fd in fds:
        os.close(fd)
    return p.returncode, out, p.stderr


def on_pty(suite, label, path, environment, want_exit, want_line, loading=True):
    """A run that ends before the explorer: `loading` says whether the
    loading screen was shown (only once the terminal check passed)."""
    s = tuilib.session(path, environment=environment)
    r = s.finish(120)
    suite.equal("%s: exit" % label, r.get("exit"), want_exit)
    suite.check("%s: stderr line" % label, want_line in s.raw, s.raw[-300:])
    suite.equal("%s: the loading screen %s" % (label, "shown once" if loading else "never shown"), s.raw.count(ALT), 1 if loading else 0)
    suite.check("%s: back on the primary screen" % label, not s.screen.on_alt, s.raw[-300:])
    left = "".join(l for l in s.screen.text().split("\n") if l.strip())
    suite.check("%s: only the error line left on the terminal" % label,
                left.startswith(want_line.split(b"\r")[0].decode()) and left.count("bloodpipe:") == 1, left)
    suite.check("%s: termios untouched" % label, r.get("restored") is True, r)
    suite.check("%s: every byte within the allowlist" % label, s.rejected is None, s.rejected)
    return s


def main():
    suite = harness.Suite("tui/test_cli")
    out = os.path.join(tuilib.OUT, "cli")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    missing = os.path.join(out, "does-not-exist.jsonl")

    r = harness.run(["tui", "--help"])
    suite.equal("--help: exit 0 and the contract's text", (r.code, r.out, r.err), (0, contract_help(), b""))
    r = harness.run(["tui", "-h"])
    suite.equal("-h: the same", (r.code, r.out), (0, contract_help()))
    for args in ([], ["--json", tuilib.B], ["a", "b"], ["--help", tuilib.B], ["--"]):
        r = harness.run(["tui"] + args)
        suite.equal("usage %r" % args, (r.code, r.out, r.err), (2, b"", USAGE))
    r = harness.run(["--help"])
    suite.check("root help names tui", b"  bloodpipe tui [--no-color] [--] PATH\n" in r.out and b"tui  (not available" not in r.out, r.out)

    r = harness.run(["tui", missing])
    suite.equal("stdout to a pipe, stdin from /dev/null", (r.code, r.out, r.err), (2, b"", NOT_A_TERMINAL))
    for stdin_tty, stdout_tty in ((True, False), (False, True)):
        code, o, e = split_streams([missing], stdin_tty, stdout_tty)
        label = "stdin %s, stdout %s" % ("a terminal" if stdin_tty else "/dev/null", "a terminal" if stdout_tty else "a pipe")
        suite.equal("%s: NOT_A_TERMINAL" % label, (code, e), (2, NOT_A_TERMINAL))
        suite.equal("%s: nothing on stdout" % label, o, b"")
    for label, value in (("TERM unset", None), ("TERM empty", ""), ("TERM=dumb", "dumb")):
        s = on_pty(suite, label, missing, tuilib.env(TERM=value), 2, NOT_A_TERMINAL.replace(b"\n", b"\r\n"), loading=False)
        suite.check("%s: not read" % label, b"INPUT_NOT_FOUND" not in s.raw and READING not in s.raw, s.raw)

    s = on_pty(suite, "missing input", missing, None, 3, b"bloodpipe: INPUT_NOT_FOUND: ")
    suite.check("missing input: the loading screen first", s.raw.startswith(ALT) and READING in s.raw, s.raw[:100])
    nested = os.path.join(out, "nested.zip")
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as z:
        with open(tuilib.B, "rb") as f:
            z.writestr("events", f.read())
    with zipfile.ZipFile(nested, "w") as z:
        z.writestr("inner.zip", inner.getvalue())
    on_pty(suite, "nested archive", nested, None, 3, b"bloodpipe: NESTED_ARCHIVE: ")
    on_pty(suite, "two applications", os.path.join(harness.VECTORS, "two-applications", "events.jsonl"), None, 3,
           b"bloodpipe: MULTIPLE_APPLICATIONS: ")

    tmp = os.path.join(out, "tmp")
    os.makedirs(tmp)
    over = os.path.join(out, "stages-over.jsonl")
    with open(over, "w", encoding="utf-8") as f:
        f.write(json.dumps({"Event": "SparkListenerApplicationStart", "App ID": "app-ceiling", "Timestamp": 1000}) + "\n")
        for st in range(100_001):
            info = '"Stage Info":{"Stage ID":%d,"Stage Attempt ID":0,"Submission Time":1001' % st
            f.write('{"Event":"SparkListenerStageSubmitted",%s}}\n' % info)
            f.write('{"Event":"SparkListenerStageCompleted",%s,"Completion Time":1002}}\n' % info)
        f.write(json.dumps({"Event": "SparkListenerApplicationEnd", "Timestamp": 2000}) + "\n")
    on_pty(suite, "100,001 stage attempts", over, tuilib.env(TMPDIR=tmp), 6, b"bloodpipe: RESOURCE_LIMIT: ")
    suite.equal("100,001 stage attempts: no scratch left", [n for n in os.listdir(tmp) if n.startswith("bloodpipe-")], [])

    marked = os.path.join(out, "events.inprogress")
    shutil.copy(tuilib.B, marked)
    s = tuilib.session(marked)
    suite.check("in progress: drawn", tuilib.drawn(s), s.raw[-200:])
    suite.equal("in progress: partial", s.screen.row(1), "Coverage: partial, 22 records, 0 ignored, 0 invalid, 0 unknown")
    s.press("w")
    suite.check("in progress: the warning", s.wait_text("  IN_PROGRESS_INPUT: 1 occurrence"), s.screen.text())
    s.press("q")
    r = s.finish()
    suite.equal("in progress: q exits 4", r.get("exit"), 4)
    tuilib.check_restored(suite, "in progress", s, r)
    shutil.rmtree(out, ignore_errors=True)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
