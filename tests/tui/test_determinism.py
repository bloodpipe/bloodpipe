#!/usr/bin/env python3
"""The explorer's screens do not depend on locale or time zone (specs/006-tui
task T026; TUI-15; SC-03; constitution VI).

Section 12's baseline B and the generated 300-stage log are opened under
LC_ALL=C with TZ=UTC and under LC_ALL=de_DE.UTF-8 with TZ=Asia/Kolkata; the
screen of every view, as tests/tui/vt.py reads it, and every cell's reverse
attribute must be the same.

Usage:
    python3 -I tests/tui/test_determinism.py
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import tuilib  # noqa: E402
from tuilib import harness  # noqa: E402

STEPS = [[], ["enter"], ["end"], ["esc", "w"], ["esc", "?"], ["esc", "s"], ["s"], ["f"], ["pgdn"]]


def screens(path, environment):
    s = tuilib.session(path, environment=environment)
    tuilib.drawn(s)
    shots = []
    for keys in STEPS:
        for k in keys:
            s.press(k)
            # A key within the decoder's Esc timeout would be read as Alt+key.
            if k == "esc":
                s.settle(0.2)
        s.settle(0.2)
        shots.append([(s.screen.row(y), s.screen.reverse_at(y)) for y in range(s.screen.rows)])
    s.press("q")
    s.finish()
    return shots


def main():
    suite = harness.Suite("tui/test_determinism")
    os.makedirs(tuilib.OUT, exist_ok=True)
    log = os.path.join(tuilib.OUT, "stages-300-determinism.jsonl")
    tuilib.write_stages_log(log)
    for label, path in (("B", tuilib.B), ("300 stages", log)):
        a = screens(path, tuilib.env(LC_ALL="C", TZ="UTC"))
        b = screens(path, tuilib.env(LC_ALL="de_DE.UTF-8", TZ="Asia/Kolkata", LANG="de_DE.UTF-8"))
        suite.check("%s: screens drawn" % label, all(any(r for r, _ in shot) for shot in a), "")
        for i, (x, y) in enumerate(zip(a, b)):
            suite.equal("%s: view after %r is the same" % (label, STEPS[i]), x, y)
    os.remove(log)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
