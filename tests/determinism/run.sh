#!/bin/sh
# Byte-stable output (FR-08.4, SC-03; V08). Runs every oracle vector with
# --json and in text mode under LC_ALL=C, LC_ALL=C.UTF-8 and the first
# available of de_DE.UTF-8 and en_US.UTF-8; TZ=UTC and TZ=Asia/Kolkata;
# COLUMNS=40 and COLUMNS=200; redirected and under a pseudo-terminal;
# and fails unless every output for one vector and mode is byte-identical.
# Slice 003 adds every oracle diff pair in JSON, text and summary views;
# slice 005 adds three check pairs in the same views.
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
  # A pseudo-terminal on stdin and stdout, stderr to /dev/null, the same on
  # macOS and Linux. under_pty.py says why pty.spawn is not used.
  python3 -I "$root/tests/determinism/under_pty.py" "$@" < /dev/null
}

# Keeps both outputs of a difference under tests/.out/determinism/failed and
# reports where they first differ, so a failing CI log says what changed.
failures=0
differs() {
  failures=$((failures + 1))
  mkdir -p "$out/failed"
  cp "$2" "$out/failed/$failures.ref"
  cp "$3" "$out/failed/$failures.got"
  echo "determinism: $1" >&2
  echo "  ref $(wc -c < "$2" | tr -d ' ') bytes, got $(wc -c < "$3" | tr -d ' ') bytes: $(cmp "$2" "$3" 2>&1 | head -n 1)" >&2
  fail=1
}

fail=0
runs=0

# The pty runner itself must pass a large document through byte for byte.
python3 -I "$root/tests/determinism/check_under_pty.py" || {
  echo "determinism: under_pty.py altered a document; the pty results below are not evidence" >&2
  fail=1
}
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
              under_pty env -i PATH=/usr/bin:/bin LC_ALL="$loc" TZ="$tz" COLUMNS="$cols" TERM=xterm \
                "$bin" analyse $flag -- "$input" > "$got"
            fi
            runs=$((runs + 1))
            if [ "$first" = 1 ]; then
              mv "$got" "$ref"
              first=0
            elif ! cmp -s "$ref" "$got"; then
              differs "$name $mode differs under LC_ALL=$loc TZ=$tz COLUMNS=$cols tty=$tty ($input)" "$ref" "$got"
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
                "$bin" diff $flags -- "$base" "$cand" > "$got"
            fi
            runs=$((runs + 1))
            if [ "$first" = 1 ]; then
              mv "$got" "$ref"
              first=0
            elif ! cmp -s "$ref" "$got"; then
              differs "diff $name $mode differs under LC_ALL=$loc TZ=$tz COLUMNS=$cols tty=$tty" "$ref" "$got"
            fi
          done
        done
      done
    done
  done
done < "$pairs"

# Slice 005 (T026; CHK-10, SC-03): check pairs (a breach, an unasserted check
# and a partial side) in JSON, text and summary views under the same matrix.
checks="$out/checks"
python3 -I - "$root" > "$checks" <<'PY'
import sys, os
root = sys.argv[1]
sys.path.insert(0, os.path.join(root, "oracle")); sys.path.insert(0, os.path.join(root, "oracle", "vectors"))
import check
for name in ("b-vs-c-10", "b-vs-c-not-asserted", "b-vs-truncated"):
    args = check.check_runs(name)[0]["args"]
    cut = args.index("--")
    print(name, args[cut + 1], args[cut + 2], " ".join(args[1:cut]))
PY
while read -r name base cand policy; do
  for mode in json text summary; do
    case "$mode" in json) flags="--json";; text) flags="";; summary) flags="--json --summary";; esac
    ref="$out/check-$name.$mode.ref"
    first=1
    for loc in $locales; do
      for tz in UTC Asia/Kolkata; do
        for cols in 40 200; do
          for tty in no yes; do
            got="$out/check-$name.$mode.got"
            if [ "$tty" = no ]; then
              env -i PATH=/usr/bin:/bin LC_ALL="$loc" TZ="$tz" COLUMNS="$cols" "$bin" check $flags $policy -- "$base" "$cand" > "$got" 2>/dev/null
            else
              under_pty env -i PATH=/usr/bin:/bin LC_ALL="$loc" TZ="$tz" COLUMNS="$cols" TERM=xterm \
                "$bin" check $flags $policy -- "$base" "$cand" > "$got"
            fi
            runs=$((runs + 1))
            if [ "$first" = 1 ]; then
              mv "$got" "$ref"
              first=0
            elif ! cmp -s "$ref" "$got"; then
              differs "check $name $mode differs under LC_ALL=$loc TZ=$tz COLUMNS=$cols tty=$tty" "$ref" "$got"
            fi
          done
        done
      done
    done
  done
done < "$checks"
[ "$fail" = 0 ] && rm -rf "$out"
echo "determinism: $runs runs (vectors, diff pairs and check pairs) under locales [$locales], 2 time zones, 2 widths, redirected and under a pty"
exit $fail
