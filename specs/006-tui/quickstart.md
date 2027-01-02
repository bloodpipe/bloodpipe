# Quickstart: explore section 12's baseline B

Build, then open the baseline vector in an 80 × 24 (or larger) terminal:

```sh
blood build
./bloodpipe tui oracle/vectors/baseline-b/events.jsonl
```

1. The header reads `Coverage: complete, 22 records, 0 ignored, 0 invalid, 0 unknown`, then `Wall time: 12.00 s   Jobs: 1 succeeded, 0 failed, 0 unresolved`, then `Warnings: 0 occurrences of 0 codes (w)   Spark version n/a`, then `Sort: duration (s)   Filter: all stage attempts (f)   Row 1 of 1`.
2. The one row, selected, shows stage 7 attempt 0, `succeeded`, `9.00 s`, 8 successful and 0 failed tasks, `800 B` of shuffle read, `4.00 KiB` of disk spill and the findings `DS LTT`.
3. Press Enter: the detail view shows the durations (median `1.00 s`, p95 `8.00 s`, max `8.00 s`, 8 samples), the eight metrics with 8 samples each, both findings in full and the five slowest tasks, task 7 first at `8.00 s`.
4. Press Esc: the list returns with the row selected. Press `s` twice and `f`: the header names the sort and filter.
5. Press `q`: the terminal is as before, and `echo $?` prints 0.

Refusal off a terminal:

```sh
./bloodpipe tui oracle/vectors/baseline-b/events.jsonl | cat; echo $?
```

prints `bloodpipe: NOT_A_TERMINAL: ...` on stderr and 2.
