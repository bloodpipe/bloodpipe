# Contract: benchmark results and cell verdicts

This contract extends the `results.json` format of `bench/run.py` (see `bench/README.md`) for this slice (spec SCL-03 to SCL-10, SHC-04 to SHC-07, HST-01 to HST-08).

## Additions to every `results.json`

| Key | Contents |
| --- | --- |
| `format` | `2`; files without it are format 1 (the superseded container baseline). |
| `host` | The run's host record ([data-model.md](../data-model.md#hostrecord)), plus `host_record` (the pinned record's file name) and `host_match` (boolean). |
| `binary` | For Bloodpipe arms: path relative to the repository, SHA-256, `blood --version`, build command and flags, `otool -L` or `ldd` output reduced to library names and versions. |
| `native_lock` | For `shs-native`: the SHA-256 of `bench/shs-native/lock.json` and the configuration name (`memory` or `disk`). |
| `session` | The final session's ID and progress-file entry, or `rehearsal`. |
| `repetitions[].idle` | The repetition's idle record ([contracts/idle-gate.md](./idle-gate.md)). |
| `repetitions[].state` | The terminal value of `data-model.md` `BenchmarkRun.state`: `validated`, `failed_validation`, `failed` or `incomplete`. |

## Bloodpipe arms

`bloodpipe-api`: per repetition, ten processes, Q04 first; per process the wall time from launch to exit, peak RSS from `/usr/bin/time`, the scratch high-water mark of its private `TMPDIR`, leftovers, exit status and the validation result against the History Server's validated answer (`bench/.out/answers/<case>-<variant>.json`). The repetition's peak RSS is the largest over its ten processes.

`bloodpipe-analyse`: per repetition, one `analyse PATH --json` process with the same measurements, validated against `expected.json`'s counts. `hot10m-over` validates exit 6 with `RESOURCE_LIMIT` and an empty scratch directory instead.

`bloodpipe-diff`: one `diff BASELINE CANDIDATE --json` process per case pair, recording peak RSS, the two sides' `analyse` peaks and exit status, judged against slice 003's SO-23 rule; no timing verdict.

`ref-parser`: the probe's result (which validated totals its output exposes), and if measured, per repetition one process with wall time and peak RSS, validated on the exposed totals only; never a verdict.

`eval-scripted`: per recipe run of `eval/run.py`, the task, instance, tool, steps, wall time and output bytes, with its idle record; rehearsal runs go to `eval/.out/`, and only final-session runs are copied to `eval/results/raw/`.

## Summaries and verdicts

`bench/report.py` produces cell summaries ([data-model.md](../data-model.md#cellsummary)) only from `validated` repetitions with `host_match` true. Section 14's budgets are applied as follows:

| Case | Budget | Measured on |
| --- | --- | --- |
| Each committed real capture under 5 MiB decoded | Median ≤ 500 ms. | `bloodpipe-analyse`. |
| `n100k` | Median ≤ 5 s, peak RSS ≤ 192 MiB. | `bloodpipe-analyse`, each variant. |
| `n1m`, `hot1m` | Median ≤ 60 s, peak RSS ≤ 256 MiB. | `bloodpipe-analyse`, each variant. |
| `n5m`, `n10m`, `hot10m` | Complete or documented resource error, no crash; scratch disclosed. | `bloodpipe-analyse` and `bloodpipe-api`. |
| `hot10m-over` | Exit 6, `RESOURCE_LIMIT`, no scratch left. | `bloodpipe-analyse`. |

Gate 2's criteria 6 and 7 apply to every case and variant where `shs-native` (configuration `memory`) and `bloodpipe-api` both have full-protocol cells. A disk-store cell gets its figures printed and no ratio verdict.

## Generated files

`bench/report.py --final` writes `bench/results/native.md` and the README block, leaving out the README's Linux sub-section when `bench/results/linux.md` does not exist; `--linux` writes `bench/results/linux.md`; `--scripted` writes `eval/results/004-scripted.md` from the `eval-scripted` raw files. Each has `--check`. Every table cites the raw files it read, which are copied to `bench/results/raw/` with their `format` 2 names.
