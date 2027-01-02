"""Build the Bloodpipe README banners and social preview as text-free SVGs.

Shapes the wordmark and tagline with HarfBuzz, converts every glyph to an SVG
path with fontTools, and writes a light and a dark banner plus the social
preview SVG next to this file. Render the social preview to PNG with
rsvg-convert (see README.md in this directory).

Usage:
    python3 -P -s build_banner.py /path/to/Inter-VariableFont_opsz,wght.ttf \\
        /path/to/IBMPlexMono-Regular.ttf

Needs fonttools and uharfbuzz. The output is deterministic: the task layout
comes from a fixed seed, and nothing is fetched from the network.
"""

import io
import random
import sys
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

OUT = Path(__file__).resolve().parent

CRIMSON = "#d0142c"

THEMES = {
    "dark": {
        "ground": "#0f0b0c",
        "ink": "#f1ebe6",
        "soft": "#a89e99",
        "line": "#3d3436",
        "bar": "#3a2e30",
        "bar_hi": "#4a3a3c",
        "glow": 0.65,
    },
    "light": {
        "ground": "#f7f3ef",
        "ink": "#1a1416",
        "soft": "#5e5552",
        "line": "#cbbfba",
        "bar": "#ddd2cd",
        "bar_hi": "#cfc2bc",
        "glow": 0.35,
    },
}

WORDMARK = "bloodpipe"
TAGLINE = "Debug Spark jobs without standing up a History Server."
COMMAND = "bloodpipe analyse ./run"
SEED = 1729


def num(x):
    s = f"{x:.1f}"
    if s.endswith(".0"):
        s = s[:-2]
    return "0" if s == "-0" else s


class Face:
    def __init__(self, path, axes=None):
        font = TTFont(path)
        self.tt = instancer.instantiateVariableFont(font, axes) if axes else font
        buf = io.BytesIO()
        self.tt.save(buf)
        self.hb_font = hb.Font(hb.Face(buf.getvalue()))
        self.upem = self.tt["head"].unitsPerEm
        self.glyphs = self.tt.getGlyphSet()
        self.order = self.tt.getGlyphOrder()

    def shape(self, text):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(self.hb_font, buf, {"kern": True, "liga": True})
        return [
            (self.order[i.codepoint], p.x_advance, p.x_offset, p.y_offset)
            for i, p in zip(buf.glyph_infos, buf.glyph_positions)
        ]

    def width(self, text, size, tracking=0.0):
        run = self.shape(text)
        units = sum(a for _, a, _, _ in run) + tracking * self.upem * (len(run) - 1)
        return units * size / self.upem

    def bounds(self, name):
        pen = BoundsPen(self.glyphs)
        self.glyphs[name].draw(pen)
        return pen.bounds

    def path(self, text, size, x, baseline, tracking=0.0, swap=None):
        """Return (svg path, placed glyphs). `swap` maps glyph names to replacements."""
        scale = size / self.upem
        pen = SVGPathPen(self.glyphs, ntos=num)
        placed = []
        pen_x = 0.0
        for name, adv, xo, yo in self.shape(text):
            ox = x + (pen_x + xo) * scale
            placed.append((name, ox, scale))
            drawn = (swap or {}).get(name, name)
            t = (scale, 0, 0, -scale, ox, baseline - yo * scale)
            self.glyphs[drawn].draw(TransformPen(pen, t))
            pen_x += adv + tracking * self.upem
        return pen.getCommands(), placed


def fit_size(face, text, width, tracking=0.0):
    return width / face.width(text, 1000, tracking) * 1000


def drop(cx, cy, r, stretch=2.3):
    """A blood drop: a circle of radius r at (cx, cy) drawn to a point above it."""
    tip = cy - stretch * r
    d = stretch * r
    sin = r / d
    cos = (1 - sin * sin) ** 0.5
    tx, ty = r * cos, -r * sin
    # Tangent points from the tip to the circle, joined by gently bowed sides.
    rx, ry = cx + tx, cy + ty
    lx, ly = cx - tx, cy + ty
    return (
        f"M{num(cx)} {num(tip)}"
        f"Q{num(cx + 0.55 * r)} {num(cy - 1.15 * r)} {num(rx)} {num(ry)}"
        f"A{num(r)} {num(r)} 0 1 1 {num(lx)} {num(ly)}"
        f"Q{num(cx - 0.55 * r)} {num(cy - 1.15 * r)} {num(cx)} {num(tip)}Z"
    )


def wordmark(bold, size, x, baseline):
    """The wordmark with the tittle of the i replaced by a blood drop."""
    d, placed = bold.path(WORDMARK, size, x, baseline, -0.035, swap={"i": "dotlessi"})
    _, oy0, _, oy1 = bold.bounds("i")
    sx0, sy0, sx1, sy1 = bold.bounds("dotlessi")
    name, ox, scale = next(p for p in placed if p[0] == "i")
    cx = ox + (sx0 + sx1) / 2 * scale
    dot_h = (oy1 - sy1) * scale  # gap plus dot, above the x-height
    r = (sx1 - sx0) / 2 * scale * 1.12
    cy = baseline - sy1 * scale - dot_h + r * 1.05
    return d, drop(cx, cy, r)


def beat(x, y, s):
    """One heartbeat starting at x on baseline y, scaled by s; spike at x + 23s."""
    pts = [(0, 0), (6, -4), (12, 0), (17, 0), (20, 6), (23, -36), (27, 13), (30, 0),
           (39, 0), (47, -8), (55, 0)]
    return [(x + px * s, y + py * s) for px, py in pts]


def panel(c, x0, x1, ecg_y, lane_top, lanes, lane_h, gap, s, mono):
    """The forensic graphic: a stage's task bars under its pulse.

    Every lane finishes near the median except one, whose long tail keeps the
    stage open. The pulse above beats while tasks finish and flatlines while
    the stage waits on the straggler, then beats once when it ends.
    """
    rng = random.Random(SEED)
    w = x1 - x0
    strag = lanes // 2
    out = []

    # Task bars.
    pack_ends = []
    for lane in range(lanes):
        y = lane_top + lane * (lane_h + gap)
        t = rng.uniform(0.0, 0.03)
        end = rng.uniform(0.47, 0.57) if lane != strag else 0.11
        while t < end - 0.04:
            dur = min(rng.uniform(0.07, 0.17), end - t)
            fill = c["bar_hi"] if rng.random() < 0.3 else c["bar"]
            out.append(
                f'<rect x="{num(x0 + t * w)}" y="{num(y)}" width="{num(dur * w - 3 * s)}" '
                f'height="{num(lane_h)}" rx="{num(lane_h / 2)}" fill="{fill}"/>'
            )
            t += dur
        if lane != strag:
            pack_ends.append(t)
    p50 = sorted(pack_ends)[len(pack_ends) // 2]
    pack_end = max(pack_ends)

    # The straggler, with a soft glow.
    sy = lane_top + strag * (lane_h + gap)
    xe = x1 - 34 * s  # the straggler ends here, so its closing beat fits
    sx = x0 + 0.115 * w
    sw = xe - sx
    bar = f'x="{num(sx)}" y="{num(sy)}" width="{num(sw)}" height="{num(lane_h)}" rx="{num(lane_h / 2)}"'
    out.insert(0, f'<rect {bar} fill="{CRIMSON}" opacity="{c["glow"]}" filter="url(#glow)"/>')
    out.append(f'<rect {bar} fill="url(#tail)"/>')

    # Axis and markers.
    lanes_bottom = lane_top + lanes * (lane_h + gap) - gap
    axis_y = lanes_bottom + 16 * s
    out.append(f'<line x1="{num(x0)}" y1="{num(axis_y)}" x2="{num(x1)}" y2="{num(axis_y)}" '
               f'stroke="{c["line"]}" stroke-width="{num(1.5 * s)}"/>')
    for i in range(11):
        tx = x0 + i * w / 10
        out.append(f'<line x1="{num(tx)}" y1="{num(axis_y)}" x2="{num(tx)}" y2="{num(axis_y + 5 * s)}" '
                   f'stroke="{c["line"]}" stroke-width="{num(1.5 * s)}"/>')
    label_y = axis_y + 22 * s
    for mx, text, colour in ((x0 + p50 * w, "p50", c["soft"]), (xe, "max", CRIMSON)):
        out.append(f'<line x1="{num(mx)}" y1="{num(ecg_y + 14 * s)}" x2="{num(mx)}" y2="{num(axis_y)}" '
                   f'stroke="{colour}" stroke-width="{num(1.2 * s)}" stroke-dasharray="{num(3 * s)} {num(4 * s)}"/>')
        lw = mono.width(text, 13 * s)
        d, _ = mono.path(text, 13 * s, mx - lw / 2, label_y)
        out.append(f'<path fill="{colour}" d="{d}"/>')

    # The pulse.
    pts = [(x0, ecg_y)]
    bx = x0 + 6 * s
    while bx + 55 * s < x0 + pack_end * w:
        pts += beat(bx, ecg_y, s)
        bx += 68 * s
    pts += beat(xe - 23 * s, ecg_y, s) + [(x1, ecg_y)]
    d = "M" + "L".join(f"{num(px)} {num(py)}" for px, py in pts)
    out.append(f'<path d="{d}" fill="none" stroke="{CRIMSON}" stroke-width="{num(2.2 * s)}" '
               f'stroke-linejoin="round" stroke-linecap="round"/>')
    return "\n".join(out)


def defs(c, s):
    return f"""<defs>
<linearGradient id="tail" x1="0" x2="1" y1="0" y2="0">
<stop offset="0" stop-color="{CRIMSON}" stop-opacity="0.55"/>
<stop offset="0.35" stop-color="{CRIMSON}"/>
<stop offset="1" stop-color="{CRIMSON}"/>
</linearGradient>
<filter id="glow" x="-10%" y="-200%" width="120%" height="500%"><feGaussianBlur stdDeviation="{num(5 * s)}"/></filter>
</defs>"""


def svg(c, w, h, body):
    desc = ("The bloodpipe wordmark, with a blood drop for the dot of the i, above the tagline "
            f"'{TAGLINE}' and the command '{COMMAND}'. Beside it, a stage timeline of task bars: "
            "all finish near the median except one long crimson bar, and a heartbeat trace "
            "above them flatlines while the stage waits for that last task.")
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-labelledby="t d">
<title id="t">Bloodpipe</title>
<desc id="d">{desc}</desc>
{body}
</svg>
"""


def wrap(face, text, size, max_width):
    """Words of `text` in lines no wider than `max_width` at `size`, greedily."""
    lines = []
    for word in text.split():
        if lines and face.width(lines[-1] + " " + word, size) <= max_width:
            lines[-1] += " " + word
        else:
            lines.append(word)
    return lines


def text_block(c, bold, mono, x, width, base, tag_size, cmd_size, tag_gap, cmd_gap, tag_max):
    """The wordmark, the tagline (wrapped to `tag_max` pixels at its own size,
    so it never shrinks below the command), and the command under it."""
    word_size = fit_size(bold, WORDMARK, width, -0.035)
    word_d, drop_d = wordmark(bold, word_size, x, base)
    lines = wrap(mono, TAGLINE, tag_size, tag_max)
    step = round(tag_size * 1.35)
    tag_ds = [mono.path(line, tag_size, x + 4, base + tag_gap + k * step)[0] for k, line in enumerate(lines)]
    widest = max(mono.width(line, tag_size) for line in lines)
    extra = (len(lines) - 1) * step
    prompt_d, _ = mono.path("$", cmd_size, x + 4, base + tag_gap + extra + cmd_gap)
    cmd_d, _ = mono.path(COMMAND, cmd_size, x + 4 + mono.width("$ ", cmd_size), base + tag_gap + extra + cmd_gap)
    print(f"wordmark {word_size:.1f}px; tagline {len(lines)} line(s) at {tag_size}px, widest {widest:.1f}px of {tag_max}px",
          file=sys.stderr)
    return "\n".join([
        f'<path fill="{c["ink"]}" d="{word_d}"/>',
        f'<path fill="{CRIMSON}" d="{drop_d}"/>',
        *[f'<path fill="{c["soft"]}" d="{d}"/>' for d in tag_ds],
        f'<path fill="{CRIMSON}" d="{prompt_d}"/>',
        f'<path fill="{c["soft"]}" d="{cmd_d}"/>',
    ])


def write(name, text):
    out = OUT / name
    out.write_text(text)
    print(f"{name}: {len(text.encode())} bytes", file=sys.stderr)


def build(sans_path, mono_path):
    bold = Face(sans_path, {"wght": 800, "opsz": 32})
    mono = Face(mono_path)

    # README banners, 1280 x 400.
    for name, c in THEMES.items():
        body = "\n".join([
            defs(c, 1),
            f'<rect width="1280" height="400" fill="{c["ground"]}"/>',
            # The tagline wraps within the text column, clear of the panel at 700.
            text_block(c, bold, mono, 84, 520, 214, 23, 17, 50, 46, 520),
            panel(c, 700, 1196, 92, 140, 9, 12, 8, 1, mono),
        ])
        write(f"bloodpipe-{name}.svg", svg(c, 1280, 400, body))

    # Social preview, 1280 x 640, dark only.
    c = THEMES["dark"]
    body = "\n".join([
        defs(c, 1.4),
        f'<rect width="1280" height="640" fill="{c["ground"]}"/>',
        # The panel sits below the text here, so the tagline may run to its right edge.
        text_block(c, bold, mono, 92, 600, 196, 30, 22, 58, 50, 1184 - 96),
        panel(c, 96, 1184, 384, 424, 6, 14, 9, 1.25, mono),
    ])
    write("social-preview.svg", svg(c, 1280, 640, body))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    build(sys.argv[1], sys.argv[2])
