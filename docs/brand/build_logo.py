"""Build the Bloodpipe logo mark and lockups as text-free SVGs.

The mark is the wordmark's blood drop, enlarged, with a heartbeat cut through
it: one beat, then a flatline, as the banner's pulse flatlines while the stage
waits on its straggler. It is drawn on a 32-unit grid, so the flatline's edges
land on whole pixels at 32 and 64 px, and its stroke is two units wide, the
thinnest that survives a 32 px favicon. The pulse is a mask, so it shows
whatever lies behind the mark. The lockups set the mark beside the wordmark,
whose text is converted to paths in the same way as the banner.

Usage:
    python3 -P -s build_logo.py /path/to/Inter-VariableFont_opsz,wght.ttf

Needs fonttools and uharfbuzz, and reuses build_banner.py from this
directory. The output is deterministic, and nothing is fetched from the
network. Render the PNGs with rsvg-convert (see README.md in this directory).
"""

import sys
from pathlib import Path

# `python -P` leaves this directory off the path, so add it for build_banner.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_banner import CRIMSON, THEMES, WORDMARK, Face, drop, num, wordmark, write  # noqa: E402

GRID = 32
# The drop: the same shape as the wordmark's (stretch 2.3), body centred on
# x = 16. Its tip and foot sit inside a circle inscribed in the square, so a
# circular avatar crop leaves it whole.
DROP_CX, DROP_CY, DROP_R, STRETCH = 16, 20.5, 8, 2.3
# The pulse, in grid units: flat, one beat, then a long flatline that runs out
# past the drop's right side. The flat runs lie on y = 21, so the 2-unit
# stroke fills rows 20 to 22 exactly. The beat sits on the drop's centre line,
# with crimson on both sides of each stroke, and is wide enough that its up
# and down strokes stay apart at 32 px.
PULSE = [(4, 21), (12, 21), (14.5, 12), (17.5, 26), (19.5, 21), (28, 21)]
STROKE = 2
TOP = DROP_CY - STRETCH * DROP_R
BOTTOM = DROP_CY + DROP_R


def mark(k, dx=0.0, dy=0.0, mid="pulse"):
    """The mark at k pixels per grid unit, offset by (dx, dy) pixels."""
    d = "M" + "L".join(f"{num(x * k)} {num(y * k)}" for x, y in PULSE)
    return "\n".join([
        f'<g transform="translate({num(dx)} {num(dy)})">',
        f'<mask id="{mid}" maskUnits="userSpaceOnUse" x="0" y="0" width="{num(GRID * k)}" height="{num(GRID * k)}">',
        f'<rect width="{num(GRID * k)}" height="{num(GRID * k)}" fill="#fff"/>',
        f'<path d="{d}" fill="none" stroke="#000" stroke-width="{num(STROKE * k)}" '
        'stroke-linejoin="round" stroke-linecap="round"/>',
        "</mask>",
        f'<path fill="{CRIMSON}" mask="url(#{mid})" d="{drop(DROP_CX * k, DROP_CY * k, DROP_R * k, STRETCH)}"/>',
        "</g>",
    ])


def svg(w, h, body, desc):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {num(w)} {num(h)}" width="{num(w)}" height="{num(h)}" role="img" aria-labelledby="t d">
<title id="t">Bloodpipe</title>
<desc id="d">{desc}</desc>
{body}
</svg>
"""


MARK_DESC = ("A crimson blood drop with a heartbeat trace cut through it: one beat, then a "
             "flatline.")


def build(sans_path):
    size = 512
    k = size / GRID

    write("bloodpipe-logo.svg", svg(size, size, mark(k), MARK_DESC))
    for name, c in THEMES.items():
        body = f'<rect width="{size}" height="{size}" fill="{c["ground"]}"/>\n' + mark(k)
        write(f"bloodpipe-logo-{name}.svg", svg(size, size, body, MARK_DESC))

    # Lockups: the drop is a quarter taller than the wordmark's b, and centred
    # on it, so it holds its own beside the heavy letters.
    bold = Face(sans_path, {"wght": 800, "opsz": 32})
    word_size = 160
    asc = bold.bounds("b")[3] * word_size / bold.upem
    descent = -bold.bounds("p")[1] * word_size / bold.upem
    mk = 1.25 * asc / (BOTTOM - TOP)
    pad = 48
    gap = 0.45 * asc
    mark_w = 2 * DROP_R * mk
    word_w = bold.width(WORDMARK, word_size, -0.035)
    width = round(pad + mark_w + gap + word_w + pad)
    height = round(pad + asc + descent + pad)
    base = pad + asc
    word_d, drop_d = wordmark(bold, word_size, pad + mark_w + gap, base)
    desc = ("The Bloodpipe mark, a blood drop with a heartbeat that flatlines, beside the "
            "bloodpipe wordmark, whose i is dotted with a blood drop.")
    for name, c in THEMES.items():
        body = "\n".join([
            f'<rect width="{width}" height="{height}" fill="{c["ground"]}"/>',
            mark(mk, pad - (DROP_CX - DROP_R) * mk, base - asc / 2 - (TOP + BOTTOM) / 2 * mk),
            f'<path fill="{c["ink"]}" d="{word_d}"/>',
            f'<path fill="{CRIMSON}" d="{drop_d}"/>',
        ])
        write(f"bloodpipe-lockup-{name}.svg", svg(width, height, body, desc))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    build(sys.argv[1])
