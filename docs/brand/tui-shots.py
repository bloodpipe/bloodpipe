#!/usr/bin/env python3
"""Render the README's stills of `bloodpipe tui` as SVG.

Runs the built explorer under a PTY at 100 x 30 on the committed Spark 4.1.4
capture (fixtures/spark/4.1.4/plain), in true colour with a fixed
environment, reads each screen through tests/tui/vt.py, and writes each still
on the brand's light and dark grounds:

- `tui-stage-list-{light,dark}.svg`: the stage attempts, as the explorer opens.
- `tui-stage-detail-{light,dark}.svg`: the stage with the long task tail.
- `tui-failures-{light,dark}.svg`: only the stage attempts with a failure.

With `--all`, it also writes the help and loading screens, for design
review; the README does not use them.

Every cell is XML-escaped, and the logo's block characters (U+2580, U+2584
and U+2588) are drawn as solid rectangles, so no font can leave a gap or a
stripe between cells. Any other character beyond printable ASCII is refused.
The output depends only on the binary's screens, so it is byte-identical on
every host; tests/tui/test_shots.py regenerates it and fails when the
committed files are stale.

Usage:
    python3 -I docs/brand/tui-shots.py [--out DIR] [--binary PATH] [--all]

The output directory defaults to docs/brand. Build the binary first with
`blood --frozen build`.
"""

import argparse
import os
import sys
from xml.sax.saxutils import escape

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tests", "tui"))

import ptysession  # noqa: E402
import vt  # noqa: E402

COLS, ROWS = 100, 30
CW, CH, FS, PAD = 9.0, 19.0, 15, 12
# docs/brand/README.md "Colours": ground and ink for each background.
GROUND = {"light": ("#f7f3ef", "#1a1416"), "dark": ("#0f0b0c", "#f1ebe6")}
# Block characters as rectangles: (top, height) as fractions of a cell.
BLOCKS = {"\u2588": (0.0, 1.0), "\u2580": (0.0, 0.5), "\u2584": (0.5, 0.5)}
FONT = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'DejaVu Sans Mono', monospace"
ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "TZ": "UTC", "TERM": "xterm-256color", "COLORTERM": "truecolor"}
CAPTURE = os.path.join(ROOT, "fixtures", "spark", "4.1.4", "plain", "events")

TITLES = {
    "stage-list": "bloodpipe tui: the stage attempts of a Spark 4.1.4 run",
    "stage-detail": "bloodpipe tui: one stage attempt's metrics, findings and slowest tasks",
    "failures": "bloodpipe tui: only the stage attempts with a failure",
    "help": "bloodpipe tui: the keys",
    "loading": "bloodpipe tui: the loading screen",
}


def colour(c, default):
    """A vt.py colour as hex. The stills are true colour, so only RGB occurs."""
    if c is None:
        return default
    if c[0] != "rgb":
        raise SystemExit("tui-shots: colour %r is not true colour" % (c,))
    return "#%02x%02x%02x" % c[1:]


def attr(text):
    return escape(text, {"\"": "&quot;", "'": "&apos;"})


def svg(screen, mode, title):
    """One screen on the `mode` ground, as a deterministic SVG document."""
    ground, ink = GROUND[mode]
    w, h = COLS * CW + 2 * PAD, ROWS * CH + 2 * PAD
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
           'font-family="%s" font-size="%d" role="img">' % (w, h, w, h, attr(FONT), FS),
           "<title>%s</title>" % attr(title),
           '<rect width="100%%" height="100%%" rx="10" fill="%s"/>' % ground]
    for y in range(ROWS):
        row = screen.grid[y]
        for x in range(COLS):
            ch, bold, rev, fg, bg, dim = row[x]
            f, b = colour(fg, ink), colour(bg, None)
            if rev:
                f, b = (b or ground), f
            if b:
                out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s"/>'
                           % (PAD + x * CW, PAD + y * CH, CW + 0.4, CH, b))
            # Overlapping by a hair, so neighbouring blocks join.
            if ch in BLOCKS:
                top, height = BLOCKS[ch]
                out.append('<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" fill="%s"/>'
                           % (PAD + x * CW, PAD + y * CH + top * CH, CW + 0.3, height * CH + 0.3, f))
        x = 0
        while x < COLS:
            style = row[x][1:]
            x0, run = x, []
            while x < COLS and row[x][1:] == style:
                c = " " if row[x][0] in BLOCKS else row[x][0]
                if not 0x20 <= ord(c) < 0x7F:
                    raise SystemExit("tui-shots: character U+%04X at row %d, column %d" % (ord(c), y, x))
                run.append(c)
                x += 1
            text = "".join(run)
            if not text.strip():
                continue
            bold, rev, fg, bg, dim = style
            f = ground if rev else colour(fg, ink)
            extra = ' font-weight="bold"' if bold else ""
            extra += ' fill-opacity="0.6"' if dim else ""
            out.append('<text x="%.1f" y="%.1f" fill="%s"%s textLength="%.1f" lengthAdjust="spacingAndGlyphs" '
                       'xml:space="preserve">%s</text>'
                       % (PAD + x0 * CW, PAD + y * CH + CH * 0.75, f, extra, len(text) * CW, attr(text)))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def write(out, name, screen):
    for mode in ("light", "dark"):
        with open(os.path.join(out, "tui-%s-%s.svg" % (name, mode)), "w", encoding="utf-8", newline="\n") as f:
            f.write(svg(screen, mode, TITLES[name]))


def step(s, keys, want):
    for k in keys:
        s.press(k)
        s.settle(0.25)
    if not s.wait_text(want, 30):
        raise SystemExit("tui-shots: %r never appeared after %r:\n%s" % (want, keys, s.screen.text()))
    s.settle(0.4)


def main():
    p = argparse.ArgumentParser(description="Render the README's stills of bloodpipe tui.")
    p.add_argument("--out", default=HERE)
    p.add_argument("--binary", default=os.path.join(ROOT, "bloodpipe"))
    p.add_argument("--all", action="store_true", help="also write the help and loading screens")
    a = p.parse_args()
    os.makedirs(a.out, exist_ok=True)
    logs = sorted(os.listdir(CAPTURE))
    if len(logs) != 1:
        raise SystemExit("tui-shots: expected one log in %s" % CAPTURE)
    s = ptysession.Session([a.binary, "tui", "--", os.path.join(CAPTURE, logs[0])], COLS, ROWS, env=dict(ENV))
    step(s, [], "Coverage: ")
    write(a.out, "stage-list", s.screen)
    rows = [s.screen.row(y) for y in range(ROWS)]
    first = next(y for y in range(1, ROWS) if s.screen.reverse_at(y))
    target = next(y for y, r in enumerate(rows) if "LTT" in r)
    step(s, ["down"] * (target - first) + ["enter"], "Findings")
    write(a.out, "stage-detail", s.screen)
    step(s, ["esc", "f"], "Filter: with failures")
    write(a.out, "failures", s.screen)
    if a.all:
        step(s, ["f", "?"], "Keys")
        write(a.out, "help", s.screen)
        # The loading screen: the stream up to the explorer's own switch to
        # the alternate screen, the second one.
        one = s.raw.find(b"\x1b[?1049h")
        two = s.raw.find(b"\x1b[?1049h", one + 1)
        load = vt.Screen(COLS, ROWS)
        load.feed(s.raw[:two])
        write(a.out, "loading", load)
    s.press("q")
    r = s.finish()
    if r.get("exit") != 0 or s.rejected is not None:
        raise SystemExit("tui-shots: exit %r, rejected %r" % (r.get("exit"), s.rejected))


if __name__ == "__main__":
    main()
