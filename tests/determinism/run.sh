#!/bin/sh
# Byte-stable output (FR-08.4, SC-03; V08). Runs every oracle vector with
# --json and in text mode under LC_ALL=C, LC_ALL=C.UTF-8 and the first
# available of de_DE.UTF-8 and en_US.UTF-8; TZ=UTC and TZ=Asia/Kolkata;
# COLUMNS=40 and COLUMNS=200; redirected and under a pseudo-terminal;
# and fails unless every output for one vector and mode is byte-identical.
# Slice 003 adds every oracle diff pair in JSON, text and summary views.
# Slice 002 (T069) adds every directory vector (rolling and Databricks sets),
# each in two copies whose files were created in name order and in reverse
# name order; both copies must give the one reference output.
set -u
root=$(cd "$(dirname "$0")/../.." && pwd)
bin="$root/bloodpipe"
out="$root/tests/.out/determinism"
rm -rf "$out"
mkdir -p "$out"
[ -x "$bin" ] || { echo "determinism: ./bloodpipe is missing" >&2; exit 1; }

third=""
for loc in de_DE.UTF-8 en_US.UTF-8; do
  if locale -a 2>/dev/null | grep -qi "^$(echo "$loc" | sed 's/UTF-8/utf-\\{0,1\\}8/')\$"; then third="$loc"; break; fi
done
locales="C C.UTF-8 ${third}"

under_pty() {
  # A pseudo-terminal from Python's pty module, the same on macOS and Linux.
  python3 -I -c 'import pty, sys; pty.spawn(sys.argv[1:])' "$@" < /dev/null
}

fail=0
runs=0
for dir in "$root"/oracle/vectors/*/; do
  name=$(basename "$dir")
  input=$(python3 -I -c "import json,sys,os; s=json.load(open(sys.argv[1])); print(os.path.join(sys.argv[2], s.get('events','events.jsonl')))" "$dir/expected.json" "$dir" 2>/dev/null) || continue
  if [ -d "$input" ]; then
    copies="$out/orders/$name"
    python3 -I - "$input" "$copies" <<'PY' || continue
import os, shutil, sys
src, dst = sys.argv[1], sys.argv[2]
names = sorted(os.listdir(src))
for order, seq in (("forward", names), ("reverse", list(reversed(names)))):
    target = os.path.join(dst, order, os.path.basename(src))
    os.makedirs(target)
    for n in seq:
        p = os.path.join(src, n)
        if os.path.isdir(p):
            shutil.copytree(p, os.path.join(target, n))
        else:
            shutil.copy2(p, os.path.join(target, n))
PY
    inputs="$copies/forward/$(basename "$input") $copies/reverse/$(basename "$input")"
  elif [ -f "$input" ]; then
    inputs="$input"
  else
    continue
  fi
  for mode in json text; do
    flag=""
    [ "$mode" = json ] && flag="--json"
    ref="$out/$name.$mode.ref"
    first=1
    for input in $inputs; do
    for loc in $locales; do
      for tz in UTC Asia/Kolkata; do
        for cols in 40 200; do
          for tty in no yes; do
            got="$out/$name.$mode.got"
            if [ "$tty" = no ]; then
              env -i PATH=/usr/bin:/bin LC_ALL="$loc" TZ="$tz" COLUMNS="$cols" "$bin" analyse $flag -- "$input" > "$got" 2>/dev/null
            else
              # Inside the pty stdout and stderr share one terminal: keep stderr out.
              under_pty env -i PATH=/usr/bin:/bin LC_ALL="$loc" TZ="$tz" COLUMNS="$cols" TERM=xterm \
                sh -c 'exec "$0" analyse $1 -- "$2" 2>/dev/null' "$bin" "$flag" "$input" \
                | tr -d '\r' > "$got"
            fi
            runs=$((runs + 1))
            if [ "$first" = 1 ]; then
              mv "$got" "$ref"
              first=0
            elif ! cmp -s "$ref" "$got"; then
              echo "determinism: $name $mode differs under LC_ALL=$loc TZ=$tz COLUMNS=$cols tty=$tty ($input)" >&2
              fail=1
            fi
          done
        done
      done
    done
    done
  done
done

# Slice 003 (T063; FR-08.10, SC-03): every pair of oracle/diffs/ in JSON, text
# and summary views under the same matrix. The pairs' arguments come from
# oracle/check.py's loader; error-only pairs are included as their errors.
pairs="$out/pairs"
python3 -I - "$root" > "$pairs" <<'PY'
import sys, os
root = sys.argv[1]
sys.path.insert(0, os.path.join(root, "oracle")); sys.path.insert(0, os.path.join(root, "oracle", "vectors"))
import check
for name in check.diff_names():
    args = check.diff_runs(name)[0]["args"]
    paths = args[args.index("--") + 1:]
    print(name, paths[0], paths[1])
PY
while read -r name base cand; do
  for mode in json text summary; do
    case "$mode" in json) flags="--json";; text) flags="";; summary) flags="--json --summary";; esac
    ref="$out/diff-$name.$mode.ref"
    first=1
    for loc in $locales; do
      for tz in UTC Asia/Kolkata; do
        for cols in 40 200; do
          for tty in no yes; do
            got="$out/diff-$name.$mode.got"
            if [ "$tty" = no ]; then
              env -i PATH=/usr/bin:/bin LC_ALL="$loc" TZ="$tz" COLUMNS="$cols" "$bin" diff $flags -- "$base" "$cand" > "$got" 2>/dev/null
            else
              under_pty env -i PATH=/usr/bin:/bin LC_ALL="$loc" TZ="$tz" COLUMNS="$cols" TERM=xterm \
                sh -c 'exec "$0" diff $1 -- "$2" "$3" 2>/dev/null' "$bin" "$flags" "$base" "$cand" \
                | tr -d '\r' > "$got"
            fi
            runs=$((runs + 1))
            if [ "$first" = 1 ]; then
              mv "$got" "$ref"
              first=0
            elif ! cmp -s "$ref" "$got"; then
              echo "determinism: diff $name $mode differs under LC_ALL=$loc TZ=$tz COLUMNS=$cols tty=$tty" >&2
              fail=1
            fi
          done
        done
      done
    done
  done
done < "$pairs"
rm -rf "$out"
echo "determinism: $runs runs (vectors and diff pairs) under locales [$locales], 2 time zones, 2 widths, redirected and under a pty"
exit $fail
