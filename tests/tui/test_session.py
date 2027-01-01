#!/usr/bin/env python3
"""`bloodpipe tui` sessions under a real PTY (specs/006-tui tasks T023, T025;
AC-08, V12; TUI-03 to TUI-11, TRM-02, TRM-04 to TRM-09; TSO-01, TSO-02,
TSO-06).

The screen is read by tests/tui/vt.py, which also rejects any sequence
outside its allowlist. Expected values: section 12's baseline B and a
partial vector (oracle/vectors, hand-checked), and a generated 300-stage log
whose orderings tuilib.expected computes in Python from the log's events.

- AC-08 on B: overview, Enter, the detail with its slowest tasks, Esc with
  the selection kept, q with exit 0 and the terminal restored.
- Keys on the 300-stage log: the first screen and the sort, filter, Page
  Down, End and Home against the Python orders; w and ? views.
- q on a partial report exits 4; the Ctrl-C key exits 130.
- SIGINT, SIGTERM, SIGHUP and SIGQUIT on screen: restored, then death by
  that signal; SIGINT while reading: INTERRUPTED, exit 130, no screen, no
  scratch left.
- Resize below 80 x 24 and back, with the open view and selection kept;
  SIGTSTP then SIGCONT; Ctrl-Z ignored.

Usage:
    python3 -I tests/tui/test_session.py
"""

import os
import shutil
import signal
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import tuilib  # noqa: E402
from tuilib import harness  # noqa: E402

MAIN_FOOTER = "Enter open  s sort  f filter  w warnings  ? help  q quit"
TEXT_FOOTER = "Up/Down scroll  Esc back  q quit"


def quit_ok(suite, label, s, want_exit=0):
    s.press("q")
    r = s.finish()
    suite.equal("%s: exit" % label, r.get("exit"), want_exit)
    tuilib.check_restored(suite, label, s, r)


def ac08(suite):
    s = tuilib.session(tuilib.B)
    suite.check("B: drawn", tuilib.drawn(s), s.screen.text())
    sc = s.screen
    suite.equal("B: header 0", sc.row(0), "Coverage: complete, 22 records, 0 ignored, 0 invalid, 0 unknown")
    suite.equal("B: header 1", sc.row(1), "Wall time: 12.00 s   Jobs: 1 succeeded, 0 failed, 0 unresolved")
    suite.equal("B: header 2", sc.row(2), "Warnings: 0 occurrences of 0 codes (w)   Spark version n/a")
    suite.equal("B: header 3", sc.row(3), "Sort: duration (s)   Filter: all stage attempts (f)   Row 1 of 1")
    suite.equal("B: row", sc.row(6), ">     7   0  succeeded     9.00 s   8      0         800 B    4.00 KiB  DS LTT")
    suite.check("B: the row is selected in reverse video", sc.reverse_at(6), "")
    suite.equal("B: footer", sc.row(23), MAIN_FOOTER)
    suite.check("B: the reading notice came before the screen",
                s.raw.startswith(b"bloodpipe: reading the input...\r\n\x1b["), s.raw[:80])
    s.press("enter")
    suite.check("B: detail", s.wait_text("Stage 7 attempt 0: succeeded, 9.00 s"), s.screen.text())
    s.press("end")
    suite.check("B: slowest tasks, task 7 first", s.wait_for(lambda x: x.find("     7      7        0    8.00 s           no") is not None
                                                             and x.find("     3      3        0    1.00 s           no") is not None), s.screen.text())
    suite.equal("B: detail footer", s.screen.row(23), TEXT_FOOTER)
    s.press("esc")
    suite.check("B: back with the row selected", s.wait_for(lambda x: x.row(6).startswith(">     7") and x.reverse_at(6)), s.screen.text())
    quit_ok(suite, "B, q", s)


def keys(suite, log):
    want = tuilib.expected(log)
    orders = want["orders"]
    s = tuilib.session(log)
    suite.check("300: drawn", tuilib.drawn(s), s.screen.text())
    ids, sel = tuilib.listed(s.screen)
    suite.equal("300: first screen in duration order", ids, orders[0][:17])
    suite.equal("300: first row selected", sel, orders[0][0])
    s.press("pgdn")
    s.settle()
    ids, sel = tuilib.listed(s.screen)
    suite.equal("300: Page Down selects row 18", sel, orders[0][17])
    suite.equal("300: and scrolls by one", ids, orders[0][1:18])
    suite.check("300: position in the header", s.screen.row(3).endswith("Row 18 of 300"), s.screen.row(3))
    s.press("s")
    s.settle()
    suite.check("300: sort named", s.screen.row(3).startswith("Sort: shuffle read (s)   Filter: all stage attempts (f)"), s.screen.row(3))
    ids, sel = tuilib.listed(s.screen)
    suite.equal("300: the selection is kept across the sort", sel, orders[0][17])
    start = orders[1].index(ids[0]) if ids else 0
    suite.check("300: the rows are a run of the shuffle read order holding the selection",
                ids == orders[1][start:start + len(ids)] and sel in ids, (ids, sel))
    s.press("home")
    s.settle()
    ids, sel = tuilib.listed(s.screen)
    suite.equal("300: Home, shuffle read order", ids, orders[1][:17])
    s.press("s")
    s.press("end")
    s.settle()
    ids, sel = tuilib.listed(s.screen)
    suite.equal("300: End, disk spill order, nulls last", ids, orders[2][-17:])
    suite.equal("300: End selects the last", sel, orders[2][-1])
    s.press("s", "home", "f")
    s.settle()
    failing = [x for x in orders[0] if x in want["failing"]]
    ids, sel = tuilib.listed(s.screen)
    suite.check("300: filter named", "Filter: with failures (f)" in s.screen.row(3) and s.screen.row(3).endswith("of %d" % len(failing)), s.screen.row(3))
    suite.equal("300: only stage attempts with failures, in duration order", ids, failing[:17])
    s.press("f")
    s.settle()
    suite.check("300: every row again", s.screen.row(3).endswith("of 300"), s.screen.row(3))
    s.press("w")
    suite.check("300: warnings view", s.wait_text("Warnings: none"), s.screen.text())
    s.press("?")
    suite.check("300: help view", s.wait_text("  Ctrl-C         quit (exit 130)"), s.screen.text())
    s.press("esc")
    suite.check("300: back to the list", s.wait_text(MAIN_FOOTER), s.screen.text())
    quit_ok(suite, "300, q", s)


def exits(suite):
    s = tuilib.session(os.path.join(harness.VECTORS, "malformed-middle", "events.jsonl"))
    suite.check("partial: drawn", tuilib.drawn(s), "")
    suite.equal("partial: header", s.screen.row(0), "Coverage: partial, 23 records, 0 ignored, 1 invalid, 0 unknown")
    quit_ok(suite, "partial, q", s, 4)
    s = tuilib.session(tuilib.B)
    tuilib.drawn(s)
    s.press("ctrl-c")
    r = s.finish()
    suite.equal("Ctrl-C key: exit", r.get("exit"), 130)
    tuilib.check_restored(suite, "Ctrl-C key", s, r)
    s = tuilib.session(tuilib.B)
    tuilib.drawn(s)
    s.press("ctrl-z", "x", "Q")
    s.settle()
    suite.check("Ctrl-Z and other keys are ignored", s.screen.row(23) == MAIN_FOOTER and not s.events, s.events)
    quit_ok(suite, "after Ctrl-Z, q", s)


def signals(suite):
    for name in ("SIGINT", "SIGTERM", "SIGHUP", "SIGQUIT"):
        sig = getattr(signal, name)
        s = tuilib.session(tuilib.B)
        tuilib.drawn(s)
        s.press("enter")
        s.settle()
        s.signal(sig)
        r = s.finish()
        suite.equal("%s on screen: ends by the signal" % name, r.get("signal"), int(sig))
        tuilib.check_restored(suite, "%s on screen" % name, s, r)


def interrupt_reading(suite):
    out = os.path.join(tuilib.OUT, "interrupt")
    shutil.rmtree(out, ignore_errors=True)
    tmp = os.path.join(out, "tmp")
    os.makedirs(tmp)
    big = os.path.join(out, "big.jsonl")
    with open(tuilib.B, encoding="utf-8") as f:
        lines = f.read().splitlines()
    head, ends, tail = lines[:2], [l for l in lines if "SparkListenerTaskEnd" in l][:1], lines[-3:]
    with open(big, "w", encoding="utf-8") as f:
        for l in head:
            f.write(l + "\n")
        f.write(lines[2] + "\n")
        base = ends[0]
        for i in range(400000):
            f.write(base.replace('"Task ID":0,', '"Task ID":%d,' % (1000 + i)) + "\n")
        for l in tail:
            f.write(l + "\n")
    s = tuilib.session(big, environment=tuilib.env(TMPDIR=tmp))
    suite.check("reading: notice", s.wait_for(lambda x: x.find("bloodpipe: reading the input...") is not None, 20), s.raw[:100])
    s.signal(signal.SIGINT)
    r = s.finish(120)
    suite.equal("SIGINT while reading: exit 130", r.get("exit"), 130)
    suite.check("SIGINT while reading: INTERRUPTED", b"bloodpipe: INTERRUPTED: " in s.raw, s.raw[-200:])
    suite.check("SIGINT while reading: the screen never opened", b"\x1b[?1049h" not in s.raw, s.raw[-200:])
    suite.check("SIGINT while reading: termios untouched", r.get("restored") is True, r)
    suite.equal("SIGINT while reading: no scratch left", [n for n in os.listdir(tmp) if n.startswith("bloodpipe-")], [])
    shutil.rmtree(out, ignore_errors=True)


def resize(suite):
    s = tuilib.session(tuilib.B, 100, 30)
    tuilib.drawn(s)
    s.press("enter")
    suite.check("resize: detail open", s.wait_text("Stage 7 attempt 0"), "")
    s.resize(60, 20)
    suite.check("resize: too small", s.wait_for(lambda x: x.row(0) == "Terminal too small: 60 x 20." and x.row(1) == "bloodpipe tui needs at least 80 x 24."
                                                and x.row(2) == "Enlarge the window, or press q to quit."), s.screen.text())
    s.press("esc", "j", "w")
    s.resize(100, 30)
    suite.check("resize: the detail view returns", s.wait_text("Stage 7 attempt 0: succeeded, 9.00 s"), s.screen.text())
    suite.equal("resize: footer at the new size", s.screen.row(29), TEXT_FOOTER)
    s.press("esc")
    suite.check("resize: selection kept", s.wait_for(lambda x: x.reverse_at(6) and x.row(6).startswith(">     7")), s.screen.text())
    s.resize(60, 20)
    s.wait_text("Terminal too small: 60 x 20.")
    quit_ok(suite, "resize, q while too small", s)


def stop_continue(suite):
    s = tuilib.session(tuilib.B)
    tuilib.drawn(s)
    s.signal(signal.SIGTSTP)
    e = s.next_event(10)
    suite.check("SIGTSTP: stopped", bool(e) and e.get("stopped"), e)
    suite.check("SIGTSTP: terminal restored while stopped", bool(e) and e.get("restored"), e)
    suite.check("SIGTSTP: alternate screen left while stopped", not s.screen.on_alt, s.raw[-120:])
    s.cont()
    suite.check("SIGCONT: redrawn", s.wait_for(lambda x: x.on_alt and x.find("Coverage: complete") is not None), s.screen.text())
    quit_ok(suite, "after SIGCONT, q", s)


def main():
    suite = harness.Suite("tui/test_session")
    os.makedirs(tuilib.OUT, exist_ok=True)
    log = os.path.join(tuilib.OUT, "stages-300.jsonl")
    tuilib.write_stages_log(log)
    ac08(suite)
    keys(suite, log)
    exits(suite)
    signals(suite)
    resize(suite)
    stop_continue(suite)
    interrupt_reading(suite)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
