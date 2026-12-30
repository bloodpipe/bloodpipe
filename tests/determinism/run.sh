#!/bin/sh
# Byte-stable output (FR-08.4, SC-03; V08). Runs every oracle vector with
# --json and in text mode under LC_ALL=C, LC_ALL=C.UTF-8 and the first
# available of de_DE.UTF-8 and en_US.UTF-8; TZ=UTC and TZ=Asia/Kolkata;
# COLUMNS=40 and COLUMNS=200; redirected and under a pseudo-terminal;
# and fails unless every output for one vector and mode is byte-identical.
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
  [ -f "$input" ] || continue
  for mode in json text; do
    flag=""
    [ "$mode" = json ] && flag="--json"
    ref="$out/$name.$mode.ref"
    first=1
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
              echo "determinism: $name $mode differs under LC_ALL=$loc TZ=$tz COLUMNS=$cols tty=$tty" >&2
              fail=1
            fi
          done
        done
      done
    done
  done
done
rm -rf "$out"
echo "determinism: $runs runs under locales [$locales], 2 time zones, 2 widths, redirected and under a pty"
exit $fail
