# Brand assets

This directory holds the README banner for Bloodpipe, in a light and a dark
variant, the repository's social preview, and the logo:

| File | Use |
| --- | --- |
| `bloodpipe-light.svg` | README banner for light themes, and the default (1280 × 400). |
| `bloodpipe-dark.svg` | README banner for dark themes, through `prefers-color-scheme: dark` (1280 × 400). |
| `social-preview.svg` | Source of the social preview (1280 × 640, dark). |
| `social-preview.png` | Social preview for the GitHub repository settings, rendered from the SVG. |
| `bloodpipe-logo.svg` | The logo mark alone, on a transparent ground (512 × 512). |
| `bloodpipe-logo-dark.svg` | The mark on the dark ground; the source of the PNGs (512 × 512). |
| `bloodpipe-logo-light.svg` | The mark on the light ground (512 × 512). |
| `bloodpipe-logo-512.png` | Avatar for the GitHub repository or organisation. |
| `bloodpipe-logo-64.png` | Favicon and small avatar (64 × 64). |
| `bloodpipe-logo-32.png` | Favicon (32 × 32). |
| `bloodpipe-lockup-dark.svg` | The mark beside the wordmark, on the dark ground. |
| `bloodpipe-lockup-light.svg` | The mark beside the wordmark, on the light ground. |
| `build_banner.py` | Script that generates the banners and the social preview. |
| `build_logo.py` | Script that generates the logo and lockup SVGs. |
| `tui-stage-list-light.svg`, `tui-stage-list-dark.svg` | README still of `bloodpipe tui`: the stage attempts (100 × 30 cells). |
| `tui-stage-detail-light.svg`, `tui-stage-detail-dark.svg` | README still: one stage attempt's evidence. |
| `tui-failures-light.svg`, `tui-failures-dark.svg` | README still: only the stage attempts with a failure. |
| `tui-shots.py` | Script that renders the `tui` stills from the built binary. |
| `demo.gif`, `demo.mp4` | README clip: `bloodpipe diff --summary` on the two tracked test logs, then `bloodpipe tui` inspecting stage 7 (17 s). |
| `demo.tape` | VHS script that records the clip. |
| `record-demo.sh` | Script that renders the clip to GIF and MP4 with VHS and ffmpeg. |

## Concept

The artwork is original geometry. On the left is the wordmark, set in lowercase
like the command, with a blood drop in place of the dot on the `i`. Under it are
the tagline, "Debug Spark jobs without standing up a History Server.", and
the command `bloodpipe analyse ./run`. On the banners the tagline wraps to two
lines within the text column; on the social preview it fits on one.

On the right is a stage timeline. Each row is an executor lane of task bars, and
every lane finishes near the median (`p50`) except one, whose crimson long tail
keeps the stage open until `max`. Above the lanes, a heartbeat trace beats while
tasks finish, flatlines while the stage waits on the straggler, and beats once
more when it ends. That gap is what Bloodpipe exists to find.

The bar layout comes from a fixed random seed, so it is not measured data. No
Spark logo or other trademark appears.

## Logo

The logo mark is the wordmark's blood drop, enlarged, with a heartbeat cut
through it. The trace gives one beat, then flatlines out past the drop's right
side, as the banner's pulse flatlines while the stage waits on its straggler.
The drop has the same shape as the dot of the `i`: a circle drawn up to a point
2.3 times its radius above the centre.

The mark is drawn on a 32-unit grid, so it stays sharp at small sizes:

- The flatline is 2 units thick and lies on whole pixel rows at 32 and 64 px.
  Two pixels is the thinnest stroke that survives a 32 px favicon.
- The beat sits on the drop's centre line, so each stroke has crimson on both
  sides, and it is wide enough that its up and down strokes stay apart at
  32 px.
- The drop fills 26 of the 32 units in height, and its tip and foot sit inside
  a circle inscribed in the square, so a circular avatar crop leaves it whole.

The trace is a mask rather than a painted line, so it shows whatever lies
behind the mark: the dark or light ground in the themed files, and the page
itself in the transparent one. The mark is crimson only, so one file works on
any ground.

Use the files as follows:

- **GitHub avatar**: upload `bloodpipe-logo-512.png` (512 × 512, about 11 KB).
  It is full-bleed on the dark ground; GitHub rounds the corners itself.
- **Favicon**: use `bloodpipe-logo-32.png` and `bloodpipe-logo-64.png`, or the
  dark SVG where SVG favicons are supported.
- **On a ground you do not control**: use `bloodpipe-logo.svg`.
- **With the name**: use a lockup, in which the drop is a quarter taller than
  the wordmark's `b` and centred on it.

In the terminal explorer (`bloodpipe tui`), the logo is the wordmark drawn in
half-block characters, six rows of 54 columns with the drop as the dot of the
`i`, in the text crimson `#e81631`, on the loading and help screens; in
Chinese, Japanese and Korean locales it is the one-line wordmark. See
`specs/006-tui/contracts/screens.md` ("Logo" and "Colour").

## Colours

The variants share one accent and differ only in ground and ink:

| Role | Light | Dark |
| --- | --- | --- |
| Accent: drop, pulse, straggler, prompt, `max`, logo | `#d0142c` | `#d0142c` |
| Ground | `#f7f3ef` | `#0f0b0c` |
| Ink: wordmark | `#1a1416` | `#f1ebe6` |
| Soft: tagline, command, `p50` | `#5e5552` | `#a89e99` |
| Line: axis and ticks | `#cbbfba` | `#3d3436` |
| Task bars | `#ddd2cd` and `#cfc2bc` | `#3a2e30` and `#4a3a3c` |

The logo uses only the accent and the ground.

Each banner carries its own ground, so it reads the same on GitHub's light and
dark themes. The straggler has a soft blurred glow, stronger on the dark ground.

## Typefaces

Both typefaces are licensed under the
[SIL Open Font License 1.1](https://openfontlicense.org/), which allows
embedding outlines in artwork:

- **Inter** 4.001, by Rasmus Andersson, for the wordmark, at weight 800 and
  optical size 32 with -0.035 em letter-spacing.
- **IBM Plex Mono** 2.005 Regular, by IBM, for the tagline, command, and labels.

All text is converted to SVG paths, because GitHub serves SVGs through `<img>`,
where web fonts do not load. The files therefore contain no `<text>`, no
external references, no scripts, and no raster images. The fonts are not
committed.

## Rebuild the assets

The script shapes the text with HarfBuzz (`uharfbuzz`), instances Inter with
`fontTools`, and writes each glyph outline as a path with one decimal place of
precision. It makes no network calls, and the same inputs give byte-identical
output.

To regenerate the SVGs and the PNG, run the following from the repository root,
with the two font files in a directory of your choice:

```sh
T="$(mktemp -d)"
python3 -m venv "$T/venv"
"$T/venv/bin/pip" install fonttools uharfbuzz
"$T/venv/bin/python" -P -s docs/brand/build_banner.py \
  /path/to/Inter-VariableFont_opsz,wght.ttf /path/to/IBMPlexMono-Regular.ttf
rsvg-convert -w 1280 -h 640 docs/brand/social-preview.svg -o docs/brand/social-preview.png
```

To regenerate the `tui` stills after a change to the explorer's screens,
build the binary and run the script from the repository root; it needs only
Python's standard library:

```sh
blood --frozen build
python3 -I docs/brand/tui-shots.py
```

It runs the explorer under a PTY at 100 × 30 on the committed Spark 4.1.4
capture, in true colour, and draws each screen as SVG on the light and dark
grounds, with the logo's block characters as solid rectangles.
`tests/tui/test_shots.py` regenerates the stills in CI and fails when the
committed files differ. `--all` also writes the help and loading screens
for review.

To regenerate the demo clip after a change to `diff` or `tui`, build the
binary and run the script from the repository root; it needs `vhs` and
`ffmpeg` on PATH, and writes `demo.mp4` and a 10 fps, 1200 px wide `demo.gif`:

```sh
blood --frozen build
sh docs/brand/record-demo.sh
```

`demo.tape` copies the two tracked test logs to a temporary directory, so no
paths appear on screen, and records at 1760 × 990 with font size 22 in the
Catppuccin Mocha theme.

To regenerate the logo and lockups, run `build_logo.py` from the same
environment. It needs only Inter, imports its helpers and colours from
`build_banner.py`, and is equally deterministic. Then render the PNGs from the
dark SVG:

```sh
"$T/venv/bin/python" -P -s docs/brand/build_logo.py /path/to/Inter-VariableFont_opsz,wght.ttf
for s in 512 64 32; do
  rsvg-convert -w "$s" -h "$s" docs/brand/bloodpipe-logo-dark.svg \
    -o "docs/brand/bloodpipe-logo-$s.png"
done
```

The logo files were built on 31 December 2026 with the same tool versions and
Inter file as below.

The banner files were rebuilt for the new tagline on 2 January 2027 with
Python 3.15.3, fontTools 4.69.1, uharfbuzz 0.57.0, and rsvg-convert 2.61.3
(the same setup first reproduced the 29 December 2026 files byte for byte),
from these font files. The Plex Mono file is IBM's release tag
`@ibm/plex-mono@2.5.0`:

| Font | SHA-256 |
| --- | --- |
| `Inter-VariableFont_opsz,wght.ttf` (4.001) | `0be2399ea925f1f83ff974764761da9860ec50742ed29a5d4c1ffd0c5c7ac3a8` |
| `IBMPlexMono-Regular.ttf` (2.005) | `7c6fbddca4b700be918f5f6183d9bd4464fa427fe435f0b480d77fe2bb8c5a43` |

A different release of either font gives slightly different outlines. Layout
constants (text column, lane count, seed, colours) sit in `build_banner.py`.

To preview a banner, render it to PNG:

```sh
rsvg-convert -w 1280 docs/brand/bloodpipe-dark.svg -o dark.png
```
