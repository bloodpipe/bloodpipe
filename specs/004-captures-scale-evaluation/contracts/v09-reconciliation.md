# Contract: V09 reconciliation

This contract extends slice 002's `tests/golden/test_v09.py` (on branch `002-rolling`, method in its `eval/results/002-v09.md`) to "captured Spark versus History Server on matching version" (brief section 15, V09; spec REF-02, REF-03; research R45).

## Inputs and their History Server

| Inputs | History Server | Goldens |
| --- | --- | --- |
| FX1 captures of Spark 4.1.4 (every case), `fixtures/generated/4.1.4/zstd-l21` (its golden captured by task T022 into `.local/`), the 4.1.4 eval cases. | 4.1.4. | `goldens/shs-4.1.4/` (committed) and `.local/` for local inputs. |
| FX1 captures of Spark 3.5.10 (every case), `fixtures/generated/3.5.10/plain-rolling`, `eval-3.5.10-base-35`. | 3.5.10. | `goldens/shs-3.5.10/` (new; per attempt `/jobs` and bare `/stages`, the paths `test_v09.py` matches). |
| Recaptures from REF-01. | Their version. | Captured into `goldens/.local/` with the same tools; never committed. |

## Fields compared

The fields are slice 002's, unchanged: job outcomes; stage attempts and their outcomes; task counts per stage attempt (complete, failed, killed); per-stage-attempt executor run time, JVM GC time, input bytes, shuffle read (local plus remote), shuffle write, disk and memory spill. `analyse` runs with `--json --top 100`; rows beyond the hundredth are compared by count.

## Outcome

Each difference is listed in `eval/results/004-v09.md` with its capture, field, History Server version and a semantic reason, or marked `blocked`. A `blocked` input lapses its compatibility rows to untested. A difference that comes from a Bloodpipe defect is fixed under REF-07 instead of being listed.
