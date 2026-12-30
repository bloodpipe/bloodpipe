#!/bin/sh
# One measured run of the store spike. Usage:
#   bench.sh LABEL ARGS...      (ARGS are store_spike key=value words)
# Appends one line to .out/results.txt: label, load averages, the program's
# measurement line, peak RSS and the sampled scratch high-water mark.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out="$here/.out"
label=$1
shift
base="$out/scratch"
mkdir -p "$base"
load=$(uptime | sed 's/.*load averages*: //')
# Sample the scratch base every 0.2 s for the high-water mark (KiB).
hw="$out/hw.$$"
echo 0 > "$hw"
(
  while :; do
    k=$(du -sk "$base" 2>/dev/null | cut -f1)
    [ "$k" -gt "$(cat "$hw")" ] && echo "$k" > "$hw"
    sleep 0.2
  done
) &
sampler=$!
tm="$out/time.$$"
set +e
line=$(nice /usr/bin/time -l "$out/store_spike" dir="$base" "$@" 2> "$tm")
set -e
kill "$sampler" 2>/dev/null || true
wait "$sampler" 2>/dev/null || true
rss=$(awk '/maximum resident set size/ {print $1}' "$tm")
real=$(awk '/ real / {print $1}' "$tm")
printf '%s\tload=%s\t%s\trss_bytes=%s\treal_s=%s\tscratch_sampled_kib=%s\n' \
  "$label" "$load" "$line" "$rss" "$real" "$(cat "$hw")" | tee -a "$out/results.txt"
rm -f "$hw" "$tm"
