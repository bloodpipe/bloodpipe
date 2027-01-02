#!/bin/sh
# Records docs/brand/demo.mp4 and docs/brand/demo.gif from docs/brand/demo.tape.
# Needs vhs and ffmpeg on PATH and a built ./bloodpipe at the repository root.
set -eu
cd "$(dirname "$0")/../.."
PATH="$PWD:$PATH"
export PATH
vhs docs/brand/demo.tape
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
ffmpeg -y -loglevel error -i docs/brand/demo.mp4 \
  -vf "fps=10,scale=1200:-1:flags=lanczos,palettegen" "$tmp/palette.png"
ffmpeg -y -loglevel error -i docs/brand/demo.mp4 -i "$tmp/palette.png" \
  -filter_complex "[0:v]fps=10,scale=1200:-1:flags=lanczos[x];[x][1:v]paletteuse" \
  docs/brand/demo.gif
