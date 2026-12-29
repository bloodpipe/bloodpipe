# Brand assets

This directory holds the README banner for Bloodpipe, in a light and a dark
variant, and the repository's social preview:

| File | Use |
| --- | --- |
| `bloodpipe-light.svg` | README banner for light themes, and the default (1280 × 400). |
| `bloodpipe-dark.svg` | README banner for dark themes, through `prefers-color-scheme: dark` (1280 × 400). |
| `social-preview.svg` | Source of the social preview (1280 × 640, dark). |
| `social-preview.png` | Social preview for the GitHub repository settings, rendered from the SVG. |
| `build_banner.py` | Script that generates all three SVGs. |

## Concept

The artwork is original geometry. On the left is the wordmark, set in lowercase
like the command, with a blood drop in place of the dot on the `i`. Under it are
the tagline, "Where your Spark run spent its time.", and the command
`bloodpipe analyse ./run`.

On the right is a stage timeline. Each row is an executor lane of task bars, and
every lane finishes near the median (`p50`) except one, whose crimson long tail
keeps the stage open until `max`. Above the lanes, a heartbeat trace beats while
tasks finish, flatlines while the stage waits on the straggler, and beats once
more when it ends. That gap is what Bloodpipe exists to find.

The bar layout comes from a fixed random seed, so it is not measured data. No
Spark logo or other trademark appears.

## Colours

The variants share one accent and differ only in ground and ink:

| Role | Light | Dark |
| --- | --- | --- |
| Accent: drop, pulse, straggler, prompt, `max` | `#d0142c` | `#d0142c` |
| Ground | `#f7f3ef` | `#0f0b0c` |
| Ink: wordmark | `#1a1416` | `#f1ebe6` |
| Soft: tagline, command, `p50` | `#5e5552` | `#a89e99` |
| Line: axis and ticks | `#cbbfba` | `#3d3436` |
| Task bars | `#ddd2cd` and `#cfc2bc` | `#3a2e30` and `#4a3a3c` |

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

The committed files were built on 29 December 2026 with Python 3.15.3,
fontTools 4.69.1, uharfbuzz 0.57.0, and rsvg-convert 2.61.3, from these font
files:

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
