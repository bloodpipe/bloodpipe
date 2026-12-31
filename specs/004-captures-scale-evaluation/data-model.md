# Data model: slice 004

This slice adds no product data. The records below are what the harness writes and reads. Every record is JSON with stable key order, written by Python's `json.dump(..., sort_keys=False, indent=1)` and ending with LF. Times are seconds as decimals from a monotonic clock unless named `_utc`; memory is bytes; sizes are bytes.

## ReproductionRecord

One per recaptured case, collected in `fixtures/reproduction.json` (REF-01, research R46):

| Field | Type | Meaning |
| --- | --- | --- |
| `version`, `case` | string | For example `4.1.4`, `zstd-rolling`. |
| `image_digest` | string | The image the recapture ran on; must equal the case's `MANIFEST.json`. |
| `captured_utc` | string | Recapture time. |
| `checks` | object | `rows`, `job_status`, `event_types`, `segments`, `decoded_digest`, `scan`: each `pass`, `fail` or `not_applicable`, with a short reason on `fail`. |
| `timing_dependent_types` | list | Event types excluded from the multiset comparison, each with its reason. |
| `outcome` | string | `reproduced` when every applicable check passes, otherwise `not_reproduced`. |

Rule: `outcome` is never `reproduced` with a failed check. A `not_reproduced` case lapses its compatibility rows to untested.

## Reconciliation

One file per run, `eval/results/004-v09.md`, written from `tests/golden/test_v09.py`'s output (REF-03; [contracts/v09-reconciliation.md](./contracts/v09-reconciliation.md)): per input, the History Server version, the fields compared, equal or differing, and for each difference a reason or `blocked`.

## NativeShsLock

`bench/shs-native/lock.json` ([contracts/native-shs.md](./contracts/native-shs.md)):

| Field | Meaning |
| --- | --- |
| `spark` | `version`, `archive`, `url`, `sha512`, `signature_url`, `key_fingerprint`. |
| `jdk` | Per platform (`mac-aarch64`, `linux-x64`): `vendor`, `version`, `url`, `sha256`. |
| `command` | Per platform, the JVM argument vector Spark's launcher printed, with `SPARK_HOME` and `JAVA_HOME` as placeholders. |
| `config` | The pinned properties and environment (spec Clarifications). |
| `references` | The lightweight parser's repository, commit and wheel digests (R48). |

## HostRecord

`bench/hosts/macos-reference.json` for the pinned host; the same fields are captured per run in `results.json` `host` (HST-01, HST-06): model identifier, chip, performance and efficiency cores, memory, OS name, version and build, kernel, storage device type and file system, free space, power source, low-power mode, Blood version and the binary's build provenance (SCL-10). The pinned record has no free-space or load fields; a run's record must match the pinned record on every hardware and OS field; `bench/final.sh` checks this before every repetition and stops on a mismatch, and a mismatched repetition is `failed` with reason `host_mismatch` (see `BenchmarkRun.state`).

## IdleRecord

Per repetition, inside the run's `results.json` (HST-02 to HST-04; [contracts/idle-gate.md](./contracts/idle-gate.md)):

| Field | Meaning |
| --- | --- |
| `preflight` | `ok` or `refused`, with the denylisted command names found. |
| `load_1m` | The one-minute load read just before the repetition. |
| `rejections` | List of `{load_1m, at_utc}` for each rejected attempt before this one. |
| `accepted` | Boolean; false means the repetition did not run and the cell is incomplete. |

## BenchmarkRun

`bench/.out/runs/<stamp>-<arm>-<case>-<variant>[-<config>]/results.json`, extending the existing format ([contracts/bench-results.md](./contracts/bench-results.md)): arm (`shs-native`, `bloodpipe-api`, `bloodpipe-analyse`, `bloodpipe-diff`, `ref-parser`, `eval-scripted`, and the superseded `shs` container arm), case, variant, configuration, session (`final` or `rehearsal`), host, the native lock digest, the binary provenance, and per repetition: idle record, timings, memory, scratch, validation and exit status.

`BenchmarkRun.state`, per repetition, moves `planned` → `gated` (rejected and retried while the gate refuses) → `run` → one terminal value: `validated`, `failed_validation` (answers wrong), `failed` (server or process failure, timeout) or `incomplete` (the gate's retry bound reached, so it never ran). `results.json` stores the terminal value ([contracts/bench-results.md](./contracts/bench-results.md)). Only `validated` repetitions enter summaries. A repetition whose host record does not match is `failed` with reason `host_mismatch`.

## CellSummary

Produced by `bench/report.py` from runs: per host, arm, case, variant and configuration, the first run, the median and range of the warm repetitions (5 to 10, under the stopping rule), the warm repetitions used and why the cell stopped, counts of validated, failed and incomplete repetitions, and the verdicts:

| Verdict | Rule | Source |
| --- | --- | --- |
| `budget` | `pass` or `miss` against section 14's row for the case (time and peak RSS); `n100k`, `n1m`, `hot1m` and the small captures only. | SCL-07. |
| `criterion_6` | `pass` when Bloodpipe `api` Q04 median ≤ History Server first-answer median ÷ 10. | SHC-07. |
| `criterion_7` | `pass` when Bloodpipe `api` peak RSS median ≤ History Server JVM peak median ÷ 4. | SHC-07. |
| `full_protocol` | True when the first run and every one of its K warm repetitions validated, 5 ≤ K ≤ 10, and the stopping record agrees: K is 10, or the rule decided every verdict (a cell with no verdict always runs 10) ([contracts/stopping-rule.md](./contracts/stopping-rule.md)). Verdicts are printed only when true; otherwise `not_full_protocol`. | Section 14; brief, accepted changes of 31 December 2026 (later). |

## StoppingRecord

Per cell, `stopping` in `results.json` ([contracts/stopping-rule.md](./contracts/stopping-rule.md); research R53): `rule` (`R53 v1`), `min_warm` and `max_warm` (the bounds in force), `bootstrap_resamples`, `level`, `rss_margin`, `cell_key` (a pair's is `pair/<case>/<variant>`), `warm_used`, `reason`, `verdicts`, `last_evaluation` (each verdict's statistic, interval and decision), for a pair `paired_with` (the other cell's arm and run directory), and for an `api` cell run on its own with a History Server partner, `partner` (that cell's arm, configuration and start time). Each repetition also records `started_utc`, so the interleaved order can be checked from the raw files.

## CompatibilityRow

One row of `docs/compatibility.md` ([contracts/compatibility-matrix.md](./contracts/compatibility-matrix.md)): input kind (Spark version, layout, codec, vendor family, archive form), command, fixture ID and SHA-256, test ID, result (`supported`, `partial`, `refused`, `untested`), refusal or partial code where applicable, and the run that produced it.

## EvaluationRun

One per agent session, in `eval/results/T22-runs.json` and the tables of `eval/results/T22.md` ([contracts/evaluation.md](./contracts/evaluation.md)): run ID, arm, task, instance, repetition, the model, answer, correct, fabricated, tool calls, turns, tool output bytes, estimated tokens, billed input, session wall time, and compliance (every tool call within the arm's allowed list).
