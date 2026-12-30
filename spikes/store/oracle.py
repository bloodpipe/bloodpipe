#!/usr/bin/env python3
"""Independent oracle for the task-store spike.

Reads the arrival-ordered CSV written by `store_spike mode=csv` and computes
the canonical per-stage-attempt report from scratch, without any code shared
with the Blood implementation. Rules (brief sections 10 and 11):

* A repeated (stage, stage attempt, task ID) counts once; the first arrival is
  kept. A repeat with an identical projection is a duplicate, otherwise a
  conflict.
* Winner per (stage attempt, task index): successful timed attempts only,
  earliest finish, then lowest task ID.
* Median of winner durations; an even count averages the two middle values.
* Slowest five: duration descending, then task ID ascending.

Usage: oracle.py ATTEMPTS.csv REPORT.csv
"""

import sys
from fractions import Fraction

HEADER = ("stage,stage_attempt,attempts,success,failed,killed,other,duplicates,"
          "conflicts,untimed_success,duration_samples,median_ms,max_ms,slowest,"
          "executor_run_ms,n,jvm_gc_ms,n,input_bytes,n,shuffle_read_bytes,n,"
          "shuffle_write_bytes,n,disk_spill_bytes,n,memory_spill_bytes,n,"
          "max_peak_execution_bytes,n\n")

F_HAS_INDEX, F_HAS_LAUNCH, F_HAS_FINISH = 2, 4, 8


def main(src, dst):
    first = {}      # (stage, sattempt, task) -> projection text (without seq)
    stages = {}     # (stage, sattempt) -> dict of counters
    winners = {}    # (stage, sattempt, index) -> (finish, task, duration)

    def stage_of(key):
        s = stages.get(key)
        if s is None:
            s = {"attempts": 0, "success": 0, "failed": 0, "killed": 0,
                 "other": 0, "dups": 0, "conflicts": 0, "untimed": 0,
                 "sums": [0] * 7, "n": [0] * 7, "peak": None, "peak_n": 0}
            stages[key] = s
        return s

    with open(src) as f:
        for line in f:
            seq, rest = line.rstrip("\n").split(",", 1)
            v = [int(x) for x in rest.split(",")]
            stage, sattempt, task, index, attempt, flags, outcome, launch, finish, present = v[:10]
            m = v[10:]
            key = (stage, sattempt, task)
            st = stage_of((stage, sattempt))
            prev = first.get(key)
            if prev is not None:
                if prev == rest:
                    st["dups"] += 1
                else:
                    st["conflicts"] += 1
                continue
            first[key] = rest
            st["attempts"] += 1
            timed = (outcome == 0 and flags & F_HAS_INDEX and flags & F_HAS_LAUNCH
                     and flags & F_HAS_FINISH and finish >= launch)
            if outcome == 0:
                st["success"] += 1
                if not timed:
                    st["untimed"] += 1
            elif outcome == 1:
                st["failed"] += 1
            elif outcome == 2:
                st["killed"] += 1
            else:
                st["other"] += 1
            has = lambda i: (present >> i) & 1 == 1
            vals = [
                m[0] if has(0) else None,
                m[1] if has(1) else None,
                m[2] if has(2) else None,
                m[3] + m[4] if has(3) and has(4) else None,
                m[5] if has(5) else None,
                m[6] if has(6) else None,
                m[7] if has(7) else None,
            ]
            for i, x in enumerate(vals):
                if x is not None:
                    st["sums"][i] += x
                    st["n"][i] += 1
            if has(8):
                st["peak"] = m[8] if st["peak"] is None else max(st["peak"], m[8])
                st["peak_n"] += 1
            if timed:
                wk = (stage, sattempt, index)
                cand = (finish, task, finish - launch)
                cur = winners.get(wk)
                if cur is None or cand[:2] < cur[:2]:
                    winners[wk] = cand

    durs = {}
    for (stage, sattempt, _), (_, task, dur) in winners.items():
        durs.setdefault((stage, sattempt), []).append((dur, task))

    out = [HEADER]
    for key in sorted(stages):
        s = stages[key]
        w = durs.get(key, [])
        w.sort(key=lambda p: (-p[0], p[1]))
        asc = sorted(d for d, _ in w)
        n = len(asc)
        if n:
            med = Fraction(asc[(n - 1) // 2] + asc[n // 2], 2)
            median = str(med.numerator) if med.denominator == 1 else f"{med.numerator // 2}.5"
            mx = str(asc[-1])
        else:
            median = mx = ""
        slow = ";".join(f"{t}:{d}" for d, t in w[:5])
        cols = [key[0], key[1], s["attempts"], s["success"], s["failed"], s["killed"],
                s["other"], s["dups"], s["conflicts"], s["untimed"], n, median, mx, slow]
        for i in range(7):
            cols += ["" if s["n"][i] == 0 else s["sums"][i], s["n"][i]]
        cols += ["" if s["peak"] is None else s["peak"], s["peak_n"]]
        out.append(",".join(str(c) for c in cols) + "\n")
    with open(dst, "w") as f:
        f.writelines(out)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
