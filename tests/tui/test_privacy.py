#!/usr/bin/env python3
"""No log can drive the terminal through `bloodpipe tui` (specs/006-tui task
T024; V07; TSF-01 to TSF-04; TSO-03; constitution II; research R10).

Uses tests/privacy/test_canaries.py's planted log, which carries a canary
with ESC, BEL, a CSI and an OSC sequence in every untrusted text field
(application name and ID, user, settings, environment, Spark version,
stage name and details, job properties, failure and kill reasons, stack
traces, SQL text, hosts and executor IDs). It is opened, under canary
file and directory names, as a plain file, a Zstandard file, a rolling set
and a ZIP, every view is visited, and then the whole terminal stream
(stdout and stderr share the PTY) must pass tests/tui/vt.py's allowlist
and hold no canary, and every colour drawn must be the palette's. A refused
input with a canary name gives a clean stderr line too.

Styling: the planted log is also run with every planted string replaced by
plain letters, through the same views; every cell's character, colours,
bold, dim and reverse must be the same in both runs (the Spark version's
own cells aside, as the planted version is refused and the plain one may
not be). So no text in a log can inject a style or change one.

Usage:
    python3 -I tests/tui/test_privacy.py
"""

import json
import os
import shutil
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "privacy"))

import tuilib  # noqa: E402
from tuilib import harness  # noqa: E402
import test_canaries as tc  # noqa: E402

try:
    from compression import zstd
except ImportError:  # Python before 3.14
    zstd = None


STEPS = (["enter"], ["end"], ["esc"], ["w"], ["end"], ["esc"], ["?"], ["end"], ["esc"], ["s"], ["s"], ["f"], ["f"], ["pgdn"], ["end"])


def visit(suite, label, path, want_exit, shots=None):
    s = tuilib.session(path)
    suite.check("%s: drawn" % label, tuilib.drawn(s), s.raw[-300:])
    for keys in STEPS:
        s.press(*keys)
        s.settle(0.2)
        if shots is not None:
            shots.append([list(row) for row in s.screen.grid])
    s.press("q")
    r = s.finish()
    suite.equal("%s: exit" % label, r.get("exit"), want_exit)
    suite.check("%s: no canary on the terminal" % label, tc.CANARY.encode() not in s.raw, s.raw[:200])
    tuilib.check_restored(suite, label, s, r)
    return s


def main():
    suite = harness.Suite("tui/test_privacy")
    out = os.path.join(tuilib.OUT, "privacy")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    body = tc.events()
    tag = "-" + tc.CANARY + "\x1b[31m"
    plain = os.path.join(out, "log" + tag + ".jsonl")
    with open(plain, "wb") as f:
        f.write(body)
    planted_shots, clean_shots = [], []
    visit(suite, "plain", plain, 0, planted_shots)
    clean = os.path.join(out, "clean.jsonl")
    with open(clean, "wb") as f:
        f.write(body.replace(json.dumps(tc.NASTY, ensure_ascii=False)[1:-1].encode(), b"plaintext"))
    visit(suite, "plain, planted text replaced", clean, 0, clean_shots)
    version_row = 3
    for k, (a, b) in enumerate(zip(planted_shots, clean_shots)):
        rows = [y for y in range(len(a)) if y != version_row]
        same = all(a[y] == b[y] for y in rows)
        cut = "".join(c[0] for c in a[version_row]).find("Spark version")
        same = same and a[version_row][:max(cut, 0)] == b[version_row][:max(cut, 0)]
        suite.check("styling: view after %r is the same, text and style, with or without planted text" % (STEPS[k],), same, k)
    suite.equal("styling: every view compared", len(planted_shots), len(STEPS))

    suite.check("Zstandard is available to build the input", zstd is not None, "python3 >= 3.14 needed")
    if zstd is not None:
        packed = os.path.join(out, "log" + tag + ".zstd")
        with open(packed, "wb") as f:
            f.write(zstd.compress(body))
        visit(suite, "Zstandard", packed, 0)

    lines = body.split(b"\n")
    half = len(lines) // 2
    rolling = os.path.join(out, "eventlog_v2_" + tc.CANARY)
    os.makedirs(rolling)
    for fname, data in (("events_1_" + tag, b"\n".join(lines[:half]) + b"\n"),
                        ("events_2_" + tag, b"\n".join(lines[half:])), ("appstatus_" + tag, b"")):
        with open(os.path.join(rolling, fname), "wb") as f:
            f.write(data)
    visit(suite, "rolling set", rolling, 0)

    archive = os.path.join(out, "zip" + tag + ".zip")
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("folder-" + tc.CANARY + "/events-" + tc.CANARY, body)
    visit(suite, "ZIP", archive, 0)

    two = os.path.join(out, "two" + tag + ".jsonl")
    with open(two, "wb") as f:
        f.write(tc.events(second_app=True))
    s = tuilib.session(two)
    r = s.finish(60)
    suite.equal("refused: exit 3", r.get("exit"), 3)
    suite.check("refused: no canary", tc.CANARY.encode() not in s.raw, s.raw)
    suite.check("refused: every byte within the allowlist", s.rejected is None, s.rejected)
    shutil.rmtree(out, ignore_errors=True)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
