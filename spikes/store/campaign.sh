#!/bin/sh
# Full benchmark campaign, one run at a time. Each size and shape: write the
# arrival CSV, compute the oracle report in Python, run each option, compare
# its report byte for byte, then delete the CSV. Usage: campaign.sh SIZES...
set -u
here=$(cd "$(dirname "$0")" && pwd)
out="$here/.out"
seed=20261229
for n in "$@"; do
  for hot in 0 1; do
    tag="n$n-hot$hot"
    csv="$out/$tag.csv"
    "$out/store_spike" mode=csv n="$n" hot="$hot" seed="$seed" out="$csv" > /dev/null
    echo "$tag csv_bytes=$(stat -f %z "$csv")" | tee -a "$out/results.txt"
    nice /usr/bin/time -l python3 -I "$here/oracle.py" "$csv" "$out/$tag.oracle" 2> "$out/oracle.time"
    echo "$tag oracle_rss=$(awk '/maximum resident/ {print $1}' "$out/oracle.time") oracle_real=$(awk '/ real / {print $1}' "$out/oracle.time")" | tee -a "$out/results.txt"
    rm -f "$csv"
    reps=1
    [ "$n" -le 1000000 ] && reps=3
    "$here/bench.sh" "gen-$tag" mode=gen n="$n" hot="$hot" seed="$seed"
    for opt in "mem cap=1600000" "ext cap=262144" "sql journal=delete cache_kib=65536 batch=10000 rowid=1"; do
      set -- $opt
      mode=$1
      shift
      i=1
      while [ "$i" -le "$reps" ]; do
        rep="$out/$tag.$mode.report"
        rm -f "$rep"
        "$here/bench.sh" "$mode-$tag-r$i" mode="$mode" n="$n" hot="$hot" seed="$seed" out="$rep" "$@"
        if [ -f "$rep" ]; then
          if cmp -s "$rep" "$out/$tag.oracle"; then v=MATCH; else v=MISMATCH; fi
        else
          v=NO_REPORT
        fi
        echo "$mode-$tag-r$i oracle=$v" | tee -a "$out/results.txt"
        i=$((i + 1))
      done
    done
  done
done
