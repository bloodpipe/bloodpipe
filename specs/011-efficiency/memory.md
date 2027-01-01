# Memory: work per unit of input (slice 011)

EFF-15 (research R11): at slice 003's memory workload, the median peak physical footprint of `analyse --json` and `diff --json` on macOS arm64 is at most 1 MiB (1,048,576 bytes) above `main` at this slice's merge base, and slice 003's `diff` allowance still holds. This is an internal engineering measurement, not a published performance figure.

## Set-up

| Item | Value |
| --- | --- |
| Date | 1 January 2027. |
| Host | Apple M2, 8 cores, 24 GiB, macOS 27.2.1 (Darwin 27.2.0), arm64. |
| Load | Slice 004's rehearsal ran heavy replays throughout; the one-minute load average was 7.62 to 8.54 across the recorded runs. Every run is listed with the load read just before it. |
| `main` build | `965b237` (this slice's merge base, equal to `origin/main` at the time), from `git archive`, `blood --frozen build`. |
| Branch build | `56a3290` (the slice's implementation commit), `blood --frozen build`. The final commit differs from it in code only by four `.clone()` calls removed from `diff`'s JSON and text rendering of the ratio deltas (lint advice), which allocate less, not more. |
| Toolchain | Blood 0.0.26. |
| Workload | `tests/limits/test_diff_memory.py`'s `write_log`, seeds 1 and 2: 100,000 terminal attempts each, 111,331,918 and 111,332,571 bytes. |
| Method | `specs/011-efficiency/measure_footprint.py`, under `nice -n 10`, one process at a time, `/usr/bin/time -l`. Nine rounds; in each round every command runs on `main` then on the branch, so load drift falls on both builds alike. |

An earlier three-round run with the same method gave the same verdict (analyse +65,536 and +32,768 bytes; `diff` -1,245,208); it showed that a single `diff` sample can move by about 1.3 MiB between rounds at this load, which is why the recorded run uses nine rounds.

## Result

| Command | `main` median footprint (bytes) | Branch median footprint (bytes) | Difference (bytes) | Budget |
| --- | --- | --- | --- | --- |
| `analyse a` | 86,311,416 | 86,327,800 | +16,384 | Within. |
| `analyse b` | 86,573,560 | 86,606,328 | +32,768 | Within. |
| `diff a b` | 90,079,736 | 90,079,736 | 0 | Within. |

The analyse difference is one or two 16 KiB pages: the section's output text (404 bytes more JSON per report) and the code. `diff`'s spread on the branch (87,933,432 to 92,275,192 bytes) is wider than `main`'s, in both directions, and its median is equal; with no structure that grows with the input (data-model.md, "Growing structures"), this reads as load noise rather than a cost of the slice.

`tests/limits/test_diff_memory.py` on the branch build, run straight after at a one-minute load of 8.04: 9 of 9 checks passed; `diff` median peak footprint 90,882,552 bytes against its limit of 94,978,552 (the larger `analyse` median plus 8 MiB).

## Raw samples

| Round | Command | Build | Load (1, 5, 15 min) | Peak footprint (bytes) | Peak RSS (bytes) | Exit |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `analyse a` | main | 8.54, 10.36, 10.72 | 86311416 | 88539136 | 0 |
| 1 | `analyse a` | branch | 8.54, 10.36, 10.72 | 86327800 | 88670208 | 0 |
| 1 | `analyse b` | main | 8.26, 10.27, 10.69 | 86573560 | 88801280 | 0 |
| 1 | `analyse b` | branch | 8.26, 10.27, 10.69 | 86606328 | 88948736 | 0 |
| 1 | `diff a b` | main | 8.26, 10.27, 10.69 | 90096120 | 92307456 | 0 |
| 1 | `diff a b` | branch | 8.26, 10.27, 10.69 | 90079736 | 92422144 | 0 |
| 2 | `analyse a` | main | 8.26, 10.27, 10.69 | 86311416 | 88539136 | 0 |
| 2 | `analyse a` | branch | 8.26, 10.27, 10.69 | 86327800 | 88670208 | 0 |
| 2 | `analyse b` | main | 8.26, 10.27, 10.69 | 86573560 | 88801280 | 0 |
| 2 | `analyse b` | branch | 8.26, 10.27, 10.69 | 86622712 | 88965120 | 0 |
| 2 | `diff a b` | main | 8.26, 10.27, 10.69 | 90079736 | 92291072 | 0 |
| 2 | `diff a b` | branch | 8.26, 10.27, 10.69 | 90079736 | 92422144 | 0 |
| 3 | `analyse a` | main | 8.26, 10.27, 10.69 | 86295032 | 88522752 | 0 |
| 3 | `analyse a` | branch | 7.83, 10.15, 10.64 | 86327800 | 88670208 | 0 |
| 3 | `analyse b` | main | 7.83, 10.15, 10.64 | 86573560 | 88801280 | 0 |
| 3 | `analyse b` | branch | 7.83, 10.15, 10.64 | 86589944 | 88932352 | 0 |
| 3 | `diff a b` | main | 7.83, 10.15, 10.64 | 90079736 | 92291072 | 0 |
| 3 | `diff a b` | branch | 7.83, 10.15, 10.64 | 92275192 | 94617600 | 0 |
| 4 | `analyse a` | main | 7.83, 10.15, 10.64 | 86295032 | 88522752 | 0 |
| 4 | `analyse a` | branch | 7.83, 10.15, 10.64 | 86327800 | 88670208 | 0 |
| 4 | `analyse b` | main | 7.83, 10.15, 10.64 | 86606328 | 88834048 | 0 |
| 4 | `analyse b` | branch | 7.83, 10.15, 10.64 | 86606328 | 88948736 | 0 |
| 4 | `diff a b` | main | 7.83, 10.15, 10.64 | 90079736 | 92291072 | 0 |
| 4 | `diff a b` | branch | 7.83, 10.15, 10.64 | 87933432 | 90275840 | 0 |
| 5 | `analyse a` | main | 7.85, 10.11, 10.62 | 86327800 | 88555520 | 0 |
| 5 | `analyse a` | branch | 7.85, 10.11, 10.62 | 86327800 | 88670208 | 0 |
| 5 | `analyse b` | main | 7.85, 10.11, 10.62 | 87392760 | 89620480 | 0 |
| 5 | `analyse b` | branch | 7.85, 10.11, 10.62 | 86606328 | 88948736 | 0 |
| 5 | `diff a b` | main | 7.85, 10.11, 10.62 | 90079736 | 92291072 | 0 |
| 5 | `diff a b` | branch | 7.85, 10.11, 10.62 | 90898936 | 93241344 | 0 |
| 6 | `analyse a` | main | 7.85, 10.11, 10.62 | 86311416 | 88539136 | 0 |
| 6 | `analyse a` | branch | 7.85, 10.11, 10.62 | 86311416 | 88653824 | 0 |
| 6 | `analyse b` | main | 7.85, 10.11, 10.62 | 86573560 | 88801280 | 0 |
| 6 | `analyse b` | branch | 7.62, 10.02, 10.59 | 86606328 | 88948736 | 0 |
| 6 | `diff a b` | main | 7.62, 10.02, 10.59 | 90079736 | 92291072 | 0 |
| 6 | `diff a b` | branch | 7.62, 10.02, 10.59 | 90079736 | 92422144 | 0 |
| 7 | `analyse a` | main | 7.62, 10.02, 10.59 | 86295032 | 88522752 | 0 |
| 7 | `analyse a` | branch | 7.62, 10.02, 10.59 | 86344184 | 88686592 | 0 |
| 7 | `analyse b` | main | 7.62, 10.02, 10.59 | 86606328 | 88834048 | 0 |
| 7 | `analyse b` | branch | 7.62, 10.02, 10.59 | 86606328 | 88948736 | 0 |
| 7 | `diff a b` | main | 7.62, 10.02, 10.59 | 90079736 | 92291072 | 0 |
| 7 | `diff a b` | branch | 7.62, 10.02, 10.59 | 90079736 | 92422144 | 0 |
| 8 | `analyse a` | main | 7.62, 10.02, 10.59 | 86311416 | 88539136 | 0 |
| 8 | `analyse a` | branch | 7.65, 9.99, 10.58 | 86344184 | 88686592 | 0 |
| 8 | `analyse b` | main | 7.65, 9.99, 10.58 | 86573560 | 88801280 | 0 |
| 8 | `analyse b` | branch | 7.65, 9.99, 10.58 | 86737400 | 89079808 | 0 |
| 8 | `diff a b` | main | 7.65, 9.99, 10.58 | 90079736 | 92291072 | 0 |
| 8 | `diff a b` | branch | 7.65, 9.99, 10.58 | 90112504 | 92454912 | 0 |
| 9 | `analyse a` | main | 7.65, 9.99, 10.58 | 86295032 | 88522752 | 0 |
| 9 | `analyse a` | branch | 7.65, 9.99, 10.58 | 86327800 | 88670208 | 0 |
| 9 | `analyse b` | main | 7.65, 9.99, 10.58 | 86573560 | 88801280 | 0 |
| 9 | `analyse b` | branch | 7.65, 9.99, 10.58 | 86606328 | 88948736 | 0 |
| 9 | `diff a b` | main | 7.65, 9.99, 10.58 | 90079736 | 92291072 | 0 |
| 9 | `diff a b` | branch | 7.65, 9.99, 10.58 | 91570704 | 93896704 | 0 |
