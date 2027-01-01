# 0013: A header-declared memory allowance for high-window Zstandard, and the 10M scratch check

- **Status:** accepted on 1 January 2027, implementing the owner's decision (brief, "Accepted changes, 1 January 2027 (owner decisions on memory)", option C).
- **Date:** 2027-01-01.
- **Constitution:** 1.4.1, principle V (a ceiling or budget changes only by a recorded decision with measurements) and principle X.
- **Brief:** section 13 (the 64 MiB codec window, the 4 GiB scratch budget), section 14 (the memory budgets).
- **Feature:** `specs/004-captures-scale-evaluation/` task T038 (spec REF-05, SCL-08; research R47).
- **Number:** 0012 is the replay pipeline (branch `api-perf`), so this record is 0013.

## Context

[ADR 0003](0003-zstandard.md) kept a 64 MiB Zstandard window ceiling and noted that at that ceiling the decoder alone can hold about 152 MiB, a large share of section 14's 192 MiB budget for 100,000 task attempts, for logs Spark writes at levels 20 and 21. Slice 004 was to measure it (R47).

## Measurements

All of these ran on the macOS reference host during slice 004's rehearsal, with a release build of branch `004-evaluation` (main at `e272107`).
- **Load:** the host was loaded, but peak memory and scratch do not depend on load.
- **Repetitions:** one first run and two warm repetitions per cell, one cell at a time.
- **Memory measures:** "Footprint" is macOS's peak memory footprint from `/usr/bin/time -l`, and `api`'s figure is the largest of its ten query processes.

### Level 1 against level 21, the same stream

The 100,000-task generated log, written by `bench/gen/generate.py` with the same 171 frames at level 1 (`zstd`) and level 21 (`zstd21`):

| Arm | Level 1: peak RSS, footprint | Level 21: peak RSS, footprint | Difference |
| --- | --- | --- | --- |
| `analyse` | 78.6 to 82.2 MiB, 77.5 to 80.3 MiB | 225.8 MiB, 223.9 MiB (all three runs) | About +146 MiB |
| `api` | 51.1 to 53.0 MiB, 50.9 to 52.5 MiB | 189.0 to 191.0 MiB, 186.9 to 188.9 MiB | About +138 MiB |

The frame headers, read by `bench/zstd_window.py`, declare a 512 KiB window at level 1 and a 64 MiB window at level 21. The standard library decoder holds up to `2 × window + 128 KiB`, about 1 MiB at level 1 and 128.1 MiB at level 21, which accounts for about 127 MiB of the 138 to 146 MiB difference; the rest is allocator overhead around the large buffers. ADR 0003's spike measured 152 MiB for a 64 MiB window on its own.

### The 10 million ceiling and the 4 GiB scratch budget

These are untimed ceiling checks, not performance figures: `analyse` on each generated 10M shape, first run plus two warm repetitions.

| Case | Outcome | Peak scratch | Peak RSS |
| --- | --- | --- | --- |
| `n10m`, Zstandard (10,000,000 task attempts, 1,000 stages) | Complete, validated. | 3,427 to 3,435 MiB | 252 to 269 MiB |
| `hot10m`, Zstandard (10,000,000 in one stage) | Complete, validated. | 3,360 to 3,382 MiB | 244 to 273 MiB |
| `hot10m-over`, plain (one task attempt over the ceiling) | `RESOURCE_LIMIT`, exit 6, no scratch left, on every run. | 2,416 MiB | 145 MiB |

Every scratch high-water mark is under the 4 GiB budget (4,096 MiB). The largest, 3,435 MiB, leaves about 660 MiB. It is twice ADR 0004's spike figure of 1.7 GB at 10M task ends: the product stores more per attempt than the spike did. No ceiling changes. ADR 0004 is not superseded, but the margin is recorded here, and a change that adds stored bytes per task attempt should recheck it.

## Decision

1. **Allowance:** section 14's memory budgets gain an allowance, for a log whose Zstandard frames declare a window above 8 MiB, of `2 × window + 128 KiB`, at most 128.1 MiB at the 64 MiB ceiling.
2. **Where the window comes from:** the largest window any frame declares, read from the frame headers and never inferred from a case or file name. `bench/run.py` records it with every result as `log.zstd_max_window_bytes`, using `bench/zstd_window.py`, which reads only frame and block headers.
3. **How reports apply it:**
   - `bench/report.py` adds the allowance to a cell's peak budget and names it in the budget's text.
   - The stopping rule's peak threshold includes it too.
   - The README block states the allowance.
4. **Unchanged:**
   - Logs are read, not refused.
   - ADR 0003's 64 MiB window ceiling stands, and level 22 (128 MiB) is still refused before allocation, with `RESOURCE_LIMIT`, exit 6 (the decoder's `WindowTooLarge`).
   - Logs at level 19 or below (windows of 8 MiB or less) get no allowance.

## Consequences

- **The level-21 cells pass:** the 100,000-task level-21 cell measured above (225.8 MiB) is within 192 MiB + 128.1 MiB. A 1M level-21 log (estimated about 350 MiB for `analyse`) would be judged against 256 MiB + 128.1 MiB.
- **The allowance is visible:** every published budget that includes it says so, and `docs/limitations.md` and the README explain it. A reader sees the exception instead of an unexplained miss.
- **Alternatives:** the owner weighed three others.

  | Option | Effect | Why it was not chosen |
  | --- | --- | --- |
  | A window limit of 8 MiB or 32 MiB, with a named refusal. | Keeps the budgets exactly as written. | It refuses valid Spark logs. |
  | A single-window decoder. | Narrows the cost to about 64 MiB. | It needs new decoder code and still misses at 1M. |
  | Publishing the cells as misses. | No change at all. | It leaves a known, header-determined cost unexplained. |
