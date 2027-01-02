#!/usr/bin/env python3
"""Self-test of tests/tui/vt.py on hand-written byte strings (specs/006-tui task T009).

The interpreter is the oracle of the PTY suites, so it is checked first:
cursor addressing, erase, SGR bold and reverse, the alternate screen, the
scroll region, autowrap, split input, private modes, and the rejection of
BEL, OSC, DCS, C1 controls and unknown sequences.

Usage:
    python3 -I tests/tui/vt_selftest.py
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
sys.path.insert(0, HERE)

import harness  # noqa: E402
import vt  # noqa: E402


def rejects(data):
    s = vt.Screen(20, 5)
    try:
        s.feed(data)
    except vt.Rejected:
        return True
    return False


def main():
    suite = harness.Suite("vt_selftest")
    s = vt.Screen(20, 5)
    s.feed(b"\x1b[?1049h\x1b[?25l\x1b[2J\x1b[1;1Hhello\x1b[3;5H\x1b[7mSEL\x1b[27m x")
    suite.equal("row 0", s.row(0), "hello")
    suite.equal("row 2", s.row(2), "    SEL x")
    suite.check("alternate screen on", s.on_alt)
    suite.check("reverse cells", [c[2] for c in s.grid[2][4:7]] == [True] * 3 and not s.grid[2][8][2])
    s.feed(b"\x1b[3;1H\x1b[K")
    suite.equal("erase line", s.row(2), "")
    s.feed(b"\x1b[1;4H\x1b[1K")
    suite.equal("erase to start", s.row(0), "    o")
    s.feed(b"\x1b[5;19Habc")
    suite.equal("autowrap scrolls at the bottom", (s.row(3), s.row(4)), ("                  ab", "c"))
    s.feed(b"\x1b[?1049l\x1b[?25h")
    suite.check("alternate screen left, primary blank", not s.on_alt and s.text().strip() == "")
    suite.equal("open private modes", s.open_private_modes(), [])
    s2 = vt.Screen(10, 4)
    s2.feed(b"\x1b[1;1Ha\x1b[2;1Hb\x1b[3;1Hc\x1b[4;1Hd\x1b[2;3r\x1b[2;1H\x1b[S")
    suite.equal("scroll region", [s2.row(y) for y in range(4)], ["a", "c", "", "d"])
    s3 = vt.Screen(10, 2)
    s3.feed(b"\x1b[1;1H\x1b")
    s3.feed(b"[1mB\x1b[")
    s3.feed(b"0m")
    suite.check("split sequences", s3.row(0) == "B" and s3.grid[0][0][1] and not s3.bold)
    s4 = vt.Screen(10, 2)
    s4.feed(b"\x1b[>1u\x1b[?1000h\x1b[?1000l\x1b[<u\x1b[6n\x1b[c\x1b[?u")
    suite.check("kitty push and pop", s4.kitty_depth == 0 and s4.kitty_pushes == 1)
    suite.equal("queries counted", s4.queries, 3)
    suite.equal("mode log", s4.mode_log, [(1000, True), (1000, False)])
    s10 = vt.Screen(10, 3)
    s10.feed(b"ab\x1b[?1049h\x1b[3;7Hzz\x1b[?1049lc")
    suite.equal("1049 restores the cursor it saved", s10.row(0), "abc")
    s9 = vt.Screen(4, 1)
    s9.feed("\u2588\u2580\u2584x".encode())
    suite.equal("the logo's three characters, one cell each", s9.row(0), "\u2588\u2580\u2584x")
    s6 = vt.Screen(10, 2)
    s6.feed(b"\x1b]8;")
    s6.feed(b";\x1b\\x")
    suite.check("the empty OSC 8 hyperlink reset is accepted, split or whole", s6.link_resets == 1 and s6.row(0) == "x")
    suite.check("an OSC 8 that opens a link is rejected", rejects(b"\x1b]8;;http://x\x1b\\"))
    s5 = vt.Screen(10, 2)
    s5.feed(b"\x1b[31mx\x1b[0m")
    suite.check("colour noticed", s5.colour)
    s7 = vt.Screen(12, 2)
    s7.feed(b"\x1b[1;38;2;255;255;255;48;2;208;20;44mA\x1b[0;2mB\x1b[38;5;160;48;5;233mC\x1b[0;97;41mD\x1b[39;49mE\x1b[0m")
    suite.equal("24-bit foreground and background", (s7.fg_at(0, 0), s7.bg_at(0, 0), s7.grid[0][0][1]), (("rgb", 255, 255, 255), ("rgb", 208, 20, 44), True))
    suite.equal("dim, and reset by 0", (s7.dim_at(0, 1), s7.fg_at(0, 1), s7.grid[0][1][1]), (True, None, False))
    suite.equal("256 colours", (s7.fg_at(0, 2), s7.bg_at(0, 2)), (("256", 160), ("256", 233)))
    suite.equal("bright 16 colours", (s7.fg_at(0, 3), s7.bg_at(0, 3)), (("16", 15), ("16", 1)))
    suite.equal("default colours", (s7.fg_at(0, 4), s7.bg_at(0, 4)), (None, None))
    suite.check("colours used collected", ("rgb", 208, 20, 44) in s7.colours_used and ("16", 1) in s7.colours_used, s7.colours_used)
    s8 = vt.Screen(6, 1)
    s8.feed(b"\x1b[48;2;1;2;3m\x1b[K")
    suite.equal("an erase takes the current background", s8.bg_at(0, 5), ("rgb", 1, 2, 3))
    for label, data in [("BEL", b"a\x07"), ("OSC title", b"\x1b]0;x\x07"), ("OSC with ST", b"\x1b]2;x\x1b\\"),
                        ("DCS", b"\x1bPq\x1b\\"), ("C1 CSI", "\u009b31m".encode()), ("C1 OSC", "\u009d".encode()),
                        ("raw 0x9b", b"\x9b"), ("ESC c", b"\x1bc"), ("window op", b"\x1b[8;1;1t"),
                        ("APC", b"\x1b_x\x1b\\"), ("NUL", b"\x00"), ("DEL", b"\x7f"), ("SO", b"\x0e"),
                        ("unknown final", b"\x1b[1z"), ("italic", b"\x1b[3m"), ("underline", b"\x1b[4m"),
                        ("blink", b"\x1b[5m"), ("strike", b"\x1b[9m"), ("underline colour", b"\x1b[58;2;1;2;3m"),
                        ("a colon SGR", b"\x1b[38:2:1:2:3m"), ("a short 24-bit colour", b"\x1b[38;2;1;2m"),
                        ("a colour above 255", b"\x1b[38;5;256m"), ("e acute", "\u00e9".encode()),
                        ("a right half block", "\u2590".encode()), ("a box-drawing arc", "\u256d".encode()),
                        ("a wide character", "\u4e2d".encode())]:
        suite.check("rejects %s" % label, rejects(data), data)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
