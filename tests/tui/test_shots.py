#!/usr/bin/env python3
"""The README's stills of `bloodpipe tui` are current and safe
(docs/brand/tui-shots.py; specs/006-tui task T038).

- Staleness: docs/brand/tui-shots.py, run on the built binary into a scratch
  directory, writes exactly the six committed SVGs, byte for byte, and no
  others.
- Every committed still is well-formed XML, holds only printable ASCII, has a
  title, and names no path, host or user.
- Escaping: a screen whose cells hold every XML-special character renders to
  a document that parses, with each character back in its text; the logo's
  three block characters become solid rectangles, not text; and any other
  character beyond printable ASCII is refused.

Usage:
    python3 -I tests/tui/test_shots.py
"""

import importlib.util
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import tuilib  # noqa: E402
from tuilib import harness  # noqa: E402

BRAND = os.path.join(harness.ROOT, "docs", "brand")
TOOL = os.path.join(BRAND, "tui-shots.py")
NAMES = ["tui-%s-%s.svg" % (n, m) for n in ("stage-list", "stage-detail", "failures") for m in ("light", "dark")]
SVG = "{http://www.w3.org/2000/svg}"
REGEN = "python3 -I docs/brand/tui-shots.py"


def load_tool():
    spec = importlib.util.spec_from_file_location("tui_shots", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeScreen:
    def __init__(self, tool, text):
        blank = (" ", False, False, None, None, False)
        self.grid = [[blank] * tool.COLS for _ in range(tool.ROWS)]
        for x, ch in enumerate(text):
            self.grid[0][x] = (ch, False, False, ("rgb", 232, 22, 49), None, False)


def main():
    suite = harness.Suite("tui/test_shots")
    out = os.path.join(tuilib.OUT, "shots")
    shutil.rmtree(out, ignore_errors=True)
    r = subprocess.run([sys.executable, "-I", TOOL, "--out", out, "--binary", harness.binary()],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300)
    suite.equal("tui-shots.py exits 0", r.returncode, 0)
    if r.returncode:
        print(r.stderr.decode("utf-8", "replace")[-2000:], file=sys.stderr)
    suite.equal("tui-shots.py writes the six stills", sorted(os.listdir(out)) if os.path.isdir(out) else [], sorted(NAMES))
    for name in NAMES:
        committed = os.path.join(BRAND, name)
        suite.check("%s: committed" % name, os.path.isfile(committed), "")
        if not os.path.isfile(committed):
            continue
        with open(committed, "rb") as f:
            body = f.read()
        fresh = os.path.join(out, name)
        same = os.path.isfile(fresh) and open(fresh, "rb").read() == body
        suite.check("%s: current (regenerate with `%s`)" % (name, REGEN), same, "")
        suite.check("%s: printable ASCII only" % name, all(b == 0x0A or 0x20 <= b < 0x7F for b in body), "")
        text = body.decode("ascii", "replace")
        suite.check("%s: no path, host or user" % name,
                    not re.search(r"/Users/|/home/|/private/|/tmp/|localhost|\.local\b", text), "")
        try:
            root = ET.fromstring(body)
            suite.check("%s: titled" % name, (root.findtext(SVG + "title") or "").startswith("bloodpipe tui: "), "")
        except ET.ParseError as e:
            suite.check("%s: well-formed XML" % name, False, e)

    tool = load_tool()
    special = "<a href=\"x\">&amp;'b'</a>"
    doc = tool.svg(FakeScreen(tool, special), "dark", "t <&> \"'")
    root = ET.fromstring(doc)
    texts = [t.text for t in root.iter(SVG + "text")]
    suite.equal("escaping: the special characters survive as text", [t.rstrip() for t in texts], [special])
    suite.equal("escaping: the title survives", root.findtext(SVG + "title"), "t <&> \"'")
    doc = tool.svg(FakeScreen(tool, "\u2588\u2580\u2584"), "light", "t")
    root = ET.fromstring(doc)
    suite.equal("blocks: no text for the logo's characters", list(root.iter(SVG + "text")), [])
    heights = sorted(float(e.get("height")) for e in root.iter(SVG + "rect")
                     if e.get("fill") == "#e81631")
    suite.equal("blocks: a full, an upper and a lower rectangle",
                [round(h / tool.CH, 2) for h in heights], [0.52, 0.52, 1.02])
    for ch in ("\u00e9", "\u2590", "\u4e2d"):
        try:
            tool.svg(FakeScreen(tool, ch), "light", "t")
            refused = False
        except SystemExit:
            refused = True
        suite.check("refused: U+%04X" % ord(ch), refused, "")
    shutil.rmtree(out, ignore_errors=True)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
