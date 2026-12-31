# Data model: findings and comparison (slice 003)

**Feature**: [spec.md](./spec.md) · **Plan**: [plan.md](./plan.md) · **Date**: 2026-12-31

This model extends slice 001a's (`specs/001-analyse-plain-log/data-model.md`), which stays canonical for every entity and field it defines and this file does not redefine. Tasks cite fields as `data-model.md` `Entity.field`, meaning this file for the entities below and 001a's file where the task says so. JSON shapes are fixed by [contracts/schema-1.1.md](./contracts/schema-1.1.md); codes by [contracts/registry.md](./contracts/registry.md).

Types follow 001a: `u64`, `U128` (`uint.U128`), `Opt<T>`, and "exact string". New here: `Signed` is a sign and a `U128` magnitude, written as an exact string with a leading `-` when negative; "half string" is an exact string that may end in `.5`; "ratio string" is a decimal string with exactly two places, rounded half away from zero (brief section 6).

## CommandLine (extends 001a)

| Field | Type | Constraint |
| --- | --- | --- |
| `command` | enum `Analyse`, `Help`, `AnalyseHelp`, `Version`, `Diff`, `DiffHelp` | `check` and `tui` remain unavailable (exit 2, 001a CLI-04). |
| `paths` | 1 or 2 byte strings | Exactly one for `Analyse`; exactly two for `Diff`, baseline first; taken literally; `-` and `scheme://` refused at open as in 001a. |
| `json`, `strict` | bool | At most once each; `json` recognised for errors when `command` is `Analyse` or `Diff` and it precedes `--`. |
| `top` | u64 | `Analyse` only; any `--top` with `Diff` is a usage error, because each side's rows are fixed at `Limits.diff_rows`. |
| `view` | enum `Full`, `Summary`, `Fields` | As 001a for both commands: `--summary` excludes `--fields`; `--fields` requires `--json`. |
| `fields` | list of result keys | For `Analyse`, keys of 001a `Result` plus `AnalyseAdditions`; for `Diff`, the six keys of `DiffResult`; no repeats, no unknown name, emitted in result order. |

**Validation**: the whole line is validated before any file is opened (spec CLI-11); any failure gives `USAGE`, exit 2.

## Limits (additions)

| Field | Default | On reaching it |
| --- | --- | --- |
| `spill_buffer_tail_bytes` | 33,554,432 (32 MiB) | The identity-end sort buffer is sorted and written, as on reaching `spill_buffer_records` (research R21). |
| `diff_rows` | 5 | Stage rows per side in `DiffResult.baseline` and `DiffResult.candidate` (brief section 6). |
| `summary_rows` | 3 | As 001a's summary: longest stage attempts per side in `SideSummary.longest_stages`. |
| `shuffle_tail_min_readers` | 10 | `SHUFFLE_READ_TAIL` needs at least this many winners. |
| `shuffle_tail_factor` | 5 | Spark's `spark.sql.adaptive.skewJoin.skewedPartitionFactor` default. |
| `shuffle_tail_threshold_bytes` | 268,435,456 | Spark's `skewedPartitionThresholdInBytes` default `256MB`, binary units. |

Every 001a ceiling applies to each side of a `diff` separately (spec LIM-06). The binary uses only these defaults; tests construct smaller values.

## Approved keys (addition)

| Event | Parent | Key | Type | Req |
| --- | --- | --- | --- | --- |
| TaskEnd | `Task Info` | `Getting Result Time` | u64 | opt |

A task start's `Getting Result Time` stays unread. The 27 further counters keep 001a's approved-key rows; what changes is that their values are kept (`TaskRecord.counters`).

## Counters

The 27 further `Task Metrics` counters, in this order, which is the order of `result.counters` and `result.counter_samples` (spec CNT-02); each `Counters.<key>` is emitted as `result.counters.<key>` (exact string or null) and `result.counter_samples.<key>` (integer). "Max" counters take the largest value over measured attempts; all others are sums.

| Field | Spark field (parent) | Unit | Aggregate |
| --- | --- | --- | --- |
| `Counters.executor_deserialize_ms` | `Executor Deserialize Time` | ms | Sum |
| `Counters.executor_deserialize_cpu_ns` | `Executor Deserialize CPU Time` | ns | Sum |
| `Counters.executor_cpu_ns` | `Executor CPU Time` | ns | Sum |
| `Counters.result_size_bytes` | `Result Size` | bytes | Sum |
| `Counters.result_serialization_ms` | `Result Serialization Time` | ms | Sum |
| `Counters.max_task_peak_on_heap_execution_bytes` | `Peak On Heap Execution Memory` | bytes | Max |
| `Counters.max_task_peak_off_heap_execution_bytes` | `Peak Off Heap Execution Memory` | bytes | Max |
| `Counters.shuffle_remote_blocks_fetched` | `Remote Blocks Fetched` (`Shuffle Read Metrics`) | count | Sum |
| `Counters.shuffle_local_blocks_fetched` | `Local Blocks Fetched` (`Shuffle Read Metrics`) | count | Sum |
| `Counters.shuffle_fetch_wait_ms` | `Fetch Wait Time` (`Shuffle Read Metrics`) | ms | Sum |
| `Counters.shuffle_remote_bytes_read_to_disk` | `Remote Bytes Read To Disk` (`Shuffle Read Metrics`) | bytes | Sum |
| `Counters.shuffle_records_read` | `Total Records Read` (`Shuffle Read Metrics`) | count | Sum |
| `Counters.shuffle_remote_requests_ms` | `Remote Requests Duration` (`Shuffle Read Metrics`) | ms | Sum |
| `Counters.push_corrupt_merged_block_chunks` | `Corrupt Merged Block Chunks` (`Push Based Shuffle`) | count | Sum |
| `Counters.push_merged_fetch_fallback_count` | `Merged Fetch Fallback Count` (`Push Based Shuffle`) | count | Sum |
| `Counters.push_merged_remote_blocks_fetched` | `Merged Remote Blocks Fetched` (`Push Based Shuffle`) | count | Sum |
| `Counters.push_merged_local_blocks_fetched` | `Merged Local Blocks Fetched` (`Push Based Shuffle`) | count | Sum |
| `Counters.push_merged_remote_chunks_fetched` | `Merged Remote Chunks Fetched` (`Push Based Shuffle`) | count | Sum |
| `Counters.push_merged_local_chunks_fetched` | `Merged Local Chunks Fetched` (`Push Based Shuffle`) | count | Sum |
| `Counters.push_merged_remote_bytes_read` | `Merged Remote Bytes Read` (`Push Based Shuffle`) | bytes | Sum |
| `Counters.push_merged_local_bytes_read` | `Merged Local Bytes Read` (`Push Based Shuffle`) | bytes | Sum |
| `Counters.push_merged_remote_requests_ms` | `Merged Remote Requests Duration` (`Push Based Shuffle`) | ms | Sum |
| `Counters.shuffle_write_time_ns` | `Shuffle Write Time` (`Shuffle Write Metrics`) | ns | Sum |
| `Counters.shuffle_records_written` | `Shuffle Records Written` (`Shuffle Write Metrics`) | count | Sum |
| `Counters.input_records_read` | `Records Read` (`Input Metrics`) | count | Sum |
| `Counters.output_bytes_written` | `Bytes Written` (`Output Metrics`) | bytes | Sum |
| `Counters.output_records_written` | `Records Written` (`Output Metrics`) | count | Sum |

**Null rule** (brief section 11, as 001a `MetricAggregate`): a counter's value is its total as an exact string when its sample count equals the measured attempts in scope and is above 0; otherwise null. Spark 3.5.10 writes neither peak on-heap nor off-heap, so both are null with 0 samples for its logs.

## TaskRecord (extends 001a)

| Field | Type | Constraint |
| --- | --- | --- |
| `getting_result` | Opt u64 | `Task Info.Getting Result Time`; end records only. |
| `counters` | 27 × Opt u64 | In `Counters` order; end records with `metrics_present` only. |

**Encoding** (research R21): the 144-byte identity-end record is unchanged; `getting_result` and `counters` go into the run's companion tail file as a 32-bit presence mask (bit 0 `getting_result`, bits 1 to 27 the counters) and the present values as unsigned LEB128, in the run's order. Later orders do not carry the tail. The winner-order encoding (research R22) carries `Bytes Read`, `Local Bytes Read` and `Remote Bytes Read` with presence bits at bits 32 to 34 of the trailing word, 88 bytes in all, so the winner pass can build the shuffle-read and read-bytes keys; the duration order keeps 001a's 64 bytes.

**Identity rule** (extends 001a): "every projected field equal" now includes `getting_result` and `counters`; a repeat differing in any of them is `CONFLICTING_EVENT`.

## StageAgg additions

Per stage attempt, built in the identity, winner and duration passes. Internal; never emitted whole.

| Field | Type | Constraint |
| --- | --- | --- |
| `measured` | u64 | Kept terminal attempts with `metrics_present`; equals 001a `MetricAggregate.measured_attempts`. |
| `task_time` | `TaskTimeAggregate` | Below. |
| `disk_spill_nonzero`, `memory_spill_nonzero` | u64 | Measured attempts whose spill counter is present and above 0. |
| `failed_cost`, `killed_cost` | `AttemptCost` | Below. |
| `winners` | u64 | 001a `DurationStats.winners`. |
| `shuffle_readers`, `read_readers` | u64 | Winners measuring both shuffle-read counters; winners measuring input and both shuffle-read counters. |

## TaskTimeAggregate

One at application scope and one per stage attempt (spec TT-01 to TT-03). Each field is a `U128` total with a completeness flag that is true when every measured attempt in scope carried the inputs and at least one did.

| Field | Source | Emitted as |
| --- | --- | --- |
| `gc_total` | `JVM GC Time` (001a's `jvm_gc_ms` total) | `TaskTime.gc_ratio` numerator. |
| `fetch_wait_total` | `Fetch Wait Time` | `TaskTime.fetch_wait_ratio` numerator. |
| `shuffle_write_ns_total` | `Shuffle Write Time` | `TaskTime.shuffle_write_ratio` numerator, divided by 10^6 inside the quotient. |
| `cpu_ns_total` | `Executor CPU Time` | `TaskTime.cpu_ratio` numerator, divided by 10^6 inside the quotient. |
| `scheduler_delay_total` | Per attempt: if `finish - launch` is 0, 0; else `max(0, d - run - deser - ser - g)` with `g = finish - getting_result` when `getting_result > 0`, else 0, in `Signed` | `TaskTime.scheduler_delay_ms`; complete only when every measured attempt is timed and carries `Executor Run Time`, `Executor Deserialize Time`, `Result Serialization Time` and `getting_result`. |

The common denominator is 001a's `executor_run_ms` total for the same scope.

## TaskTime (emitted)

| Field | Type | Constraint |
| --- | --- | --- |
| `gc_ratio`, `fetch_wait_ratio`, `shuffle_write_ratio`, `cpu_ratio` | ratio string or null | Numerator over `executor_run_ms`, each null unless numerator and denominator are complete and the denominator is above 0 (spec TT-02). |
| `scheduler_delay_ms` | exact string or null | `TaskTimeAggregate.scheduler_delay_total` when complete. |

## AttemptCost

For the failed and for the killed distinct terminal attempts of one stage attempt (spec FND-03).

| Field | Type | Constraint |
| --- | --- | --- |
| `count` | u64 | Attempts in the set. |
| `duration_total` | Opt U128 | Sum of `finish - launch`; absent when `count` is 0 or any attempt in the set is untimed. |
| `run_total` | Opt U128 | Sum of `Executor Run Time` over measured attempts in the set; absent when none is measured or a measured one lacks the counter. |

## WallTime

At application scope (spec WT-01 to WT-04). Let W be [`ApplicationState.start`, `ApplicationState.end`] (001a). Every interval is clipped to W; an empty clipped interval contributes nothing. |X| is the total length of the union of the intervals in X, computed by sorting starts and merging overlaps.

| Field | Type | Constraint |
| --- | --- | --- |
| `stage_covered_ms` | exact string or null | \|S\|, S the timed stage attempts' [`submitted`, `completed`] (001a's definition). |
| `outside_stages_ms` | exact string or null | `runtime_ms - stage_covered_ms`. |
| `busy_ms` | exact string or null | \|T\|, T the timed distinct terminal task attempts' [`launch`, `finish`], every outcome. |
| `idle_ms` | exact string or null | `runtime_ms - busy_ms`. |
| `job_without_task_ms` | exact string or null | \|J ∪ T\| - \|T\|, J the timed jobs' [`Submission Time`, `Completion Time`]. |
| `no_job_ms` | exact string or null | `runtime_ms - |J ∪ T|`. |
| `untimed_stage_attempts` | integer | Stage attempts with null `duration_ms`. |
| `untimed_task_attempts` | integer | Distinct terminal task attempts that are not timed (001a `TaskRecord` "Timed"). |
| `untimed_jobs` | integer | Jobs seen without both times, or with completion before submission. |

All six millisecond fields are null when `runtime_ms` is null; the counts are always integers. A job is timed when its start carried `Submission Time`, its end carried `Completion Time`, and completion is not earlier than submission.

## Order statistics

For a population of n values in ascending order v[1..n] (one-based):

- **Median** (brief section 11): `median_twice = v[⌈n/2⌉] + v[⌊n/2⌋ + 1]`, printed with 001a's half-millisecond form (`"1000.5"`); null when n is 0.
- **p95** (spec Clarifications): `v[k]` with `k = (95n + 99) / 100` in integer division, the nearest rank ⌈0.95n⌉; null when n is 0.
- **Spill populations with zeros left out of the run** (research R22): with z zeros and m sorted non-zero values, `v[i]` is 0 for i ≤ z and the (i - z)-th non-zero value otherwise.

## Finding evidence (extends 001a `Finding`)

Evidence keys in emitted order. The first keys of the three existing findings are 001a's, unchanged (001a `data-model.md` Report entities, `Finding`); the rows below are this slice's.

**Read bytes** of a winner are `Bytes Read` plus `Local Bytes Read` plus `Remote Bytes Read`, held as `U128`.

### LongTaskTailEvidence (after 001a's `slowest_task_id`)

| Field | Type | Constraint |
| --- | --- | --- |
| `LongTaskTailEvidence.drag_ms` | half string | `max - median` of the winner durations, exact. |
| `LongTaskTailEvidence.p95_ms` | exact string | Nearest-rank p95 of the winner durations (Order statistics). |
| `LongTaskTailEvidence.slowest_read_bytes` | exact string or null | Read bytes of the slowest winner (001a `slowest_task_id`); null unless `StageAgg.read_readers` equals `StageAgg.winners`. |
| `LongTaskTailEvidence.median_read_bytes` | half string or null | Median read bytes over the winners; same null rule. |
| `LongTaskTailEvidence.read_ratio` | ratio string or null | `slowest_read_bytes / median_read_bytes`; null under the same rule or when the median is 0. |

### DiskSpillEvidence (after 001a's `measured_attempts`)

| Field | Type | Constraint |
| --- | --- | --- |
| `DiskSpillEvidence.memory_spill_bytes` | exact string or null | The stage attempt's 001a `memory_spill_bytes` total. |
| `DiskSpillEvidence.max_task_disk_spill_bytes` | exact string | Largest `Disk Bytes Spilled` over the measured attempts. |
| `DiskSpillEvidence.median_task_disk_spill_bytes` | half string | Median of the same population (zeros included, Order statistics). |
| `DiskSpillEvidence.max_task_memory_spill_bytes` | exact string or null | Largest `Memory Bytes Spilled` over the measured attempts; null when `memory_spill_bytes` is null. |
| `DiskSpillEvidence.median_task_memory_spill_bytes` | half string or null | Median of the same population; same null rule. |

### FailedAttemptsEvidence (after 001a's `total_attempts`)

| Field | Type | Constraint |
| --- | --- | --- |
| `FailedAttemptsEvidence.killed_count` | integer | `AttemptCost.count` of the killed set. |
| `FailedAttemptsEvidence.failed_duration_ms` | exact string or null | `AttemptCost.duration_total` of the failed set. |
| `FailedAttemptsEvidence.failed_executor_run_ms` | exact string or null | `AttemptCost.run_total` of the failed set. |
| `FailedAttemptsEvidence.killed_duration_ms` | exact string or null | `AttemptCost.duration_total` of the killed set. |
| `FailedAttemptsEvidence.killed_executor_run_ms` | exact string or null | `AttemptCost.run_total` of the killed set. |

### ShuffleReadTailEvidence (new finding `SHUFFLE_READ_TAIL`)

| Field | Type | Constraint |
| --- | --- | --- |
| `ShuffleReadTailEvidence.readers` | integer | `StageAgg.winners`; at least `Limits.shuffle_tail_min_readers`. |
| `ShuffleReadTailEvidence.median_shuffle_read_bytes` | half string | Median of the winners' shuffle read (local plus remote). |
| `ShuffleReadTailEvidence.max_shuffle_read_bytes` | exact string | Largest winner shuffle read. |
| `ShuffleReadTailEvidence.ratio` | ratio string or null | `max / median`; null when the median is 0. |
| `ShuffleReadTailEvidence.largest_task_id` | exact string | Task ID of the largest reader; ties to the lowest task ID. |

**Trigger**: the stage attempt has no untimed success, `StageAgg.winners >= Limits.shuffle_tail_min_readers`, `StageAgg.shuffle_readers == StageAgg.winners`, `max > Limits.shuffle_tail_factor × median` and `max > Limits.shuffle_tail_threshold_bytes`, in exact arithmetic (`2 × max > 5 × median_twice`).

## AnalyseAdditions

Keys appended to 001a's `Result`, in this order, after `findings`: `wall_time` (`WallTime`), `task_time` (`TaskTime`), `counters` (`Counters`, exact strings or null), `counter_samples` (`Counters` keys, integers). `StageRow` gains `task_time` (`TaskTime`) after `slowest_tasks`. `--summary` is unchanged except for `schema_version`.

## Delta

One compared figure (spec CMP-02 to CMP-04).

| Field | Type | Constraint |
| --- | --- | --- |
| `before`, `after` | exact string or null | The baseline's and candidate's values, kept in every case. |
| `absolute` | `Signed` exact string or null | `after - before`; null under `PARTIAL_INPUT` or `MISSING_METRIC`. |
| `percent` | signed ratio string or null | `100 × absolute / before`, rounded half away from zero, `-` only when the rounded value is not zero; null when `absolute` is null or `before` is 0. |
| `reason` | `DeltaReason` or null | The first of `PARTIAL_INPUT`, `MISSING_METRIC`, `UNTIMED_INTERVALS`, `ZERO_BASELINE` that applies. |

**Keys**, in order: `runtime_ms`; 001a's eight metric keys; `stage_covered_ms`, `outside_stages_ms`, `busy_ms`, `idle_ms`, `job_without_task_ms`, `no_job_ms`. `UNTIMED_INTERVALS` applies only to the six wall-time keys, when either side's `untimed_stage_attempts` (for the two stage keys), `untimed_task_attempts` (for `busy_ms`, `idle_ms`, `job_without_task_ms`, `no_job_ms`) or `untimed_jobs` (for `job_without_task_ms`, `no_job_ms`) is above 0.

## Comparability

| Field | Type | Constraint |
| --- | --- | --- |
| `comparability` | enum `unverified`, `changed` | `changed` when `reasons` holds `INPUT_BYTES_CHANGED`, `VERSION_CHANGED`, `SOURCE_CHANGED` or `SETTINGS_CHANGED`. |
| `reasons` | sorted unique `ComparisonReason` codes | Byte order (spec CMP-06). |

**Inputs**: from each `FrozenSide`: `metrics.input_bytes`, `source.spark_version`, `source.family`, the eleven `settings` values, and the status.

## SettingValue and SettingChange

How two allowlisted settings are compared (spec CMP-07; brief accepted change of 31 December 2026, E1). Every non-null value has passed 001a's plain-value grammar (001a `data-model.md` Settings), so it parses as exactly one kind:

| Field | Type | Constraint |
| --- | --- | --- |
| `SettingValue.kind` | enum `Number`, `Size`, `Boolean` | `Boolean` for `true` or `false` in any case; `Size` for digits followed by a unit; `Number` otherwise. |
| `SettingValue.number` | exact decimal (integer part u64, up to 9 fraction digits) | `Number` only; trailing fraction zeros do not change the value (`0.5` equals `0.50`, `16` equals `16.0`). |
| `SettingValue.bytes` | U128 | `Size` only: the integer part times the unit, `b` 1, `k` or `kb` 2^10, `m` or `mb` 2^20, `g` or `gb` 2^30, `t` or `tb` 2^40, `p` or `pb` 2^50, case ignored (Spark's `JavaUtils.byteStringAs` table at tag `v4.1.0`). At most 10^18 × 2^50, below 2^110. |
| `SettingValue.boolean` | bool | `Boolean` only, case ignored. |
| `SettingChange.setting` | string | The allowlisted key. |
| `SettingChange.before`, `SettingChange.after` | string | The baseline's and candidate's values exactly as written. |

**Equality**: two non-null values are equal when they have the same kind and the same `number`, `bytes` or `boolean`. A null on either side is never compared. A setting whose non-null values are not equal is a `SettingChange`, and any `SettingChange` raises `SETTINGS_CHANGED`.

## Enumerations (additions)

- **ComparisonReason**: `INPUT_BYTES_CHANGED`, `INPUT_UNKNOWN`, `SETTINGS_CHANGED`, `SOURCE_CHANGED`, `VERSION_CHANGED`, `VERSION_UNKNOWN`, `WORKLOAD_UNVERIFIED`.
- **DeltaReason**: `PARTIAL_INPUT`, `MISSING_METRIC`, `UNTIMED_INTERVALS`, `ZERO_BASELINE`, in precedence order.
- **Side**: `baseline`, `candidate` (warnings and errors of `diff`); 001a's `input` for `analyse`.
- **Status**: adds `inconclusive` for `diff`.
- **FindingCode**: adds `SHUFFLE_READ_TAIL`.

## FrozenSide

What is kept of one input while the other is read (spec LIM-05; research R20). Bounded independently of the log.

| Field | Type | Constraint |
| --- | --- | --- |
| `status` | enum `complete`, `partial` | A fatal side never becomes a `FrozenSide`; it ends the run. |
| `result` | 001a `Result` plus `AnalyseAdditions`, with `stages` cut to `Limits.diff_rows` | The side's full result as `analyse --top 5` would print it. |
| `summary_rows` | up to `Limits.summary_rows` rows | Stage ID, attempt ID, outcome, duration and finding codes of the longest stage attempts, including codes beyond the 50-finding cap. |
| `finding_count` | u64 | All findings, capped or not. |
| `warnings` | 001a warning tally | One entry per code, with occurrence counts and first locations, side set to this side. |
| `untimed` | three u64 | `WallTime.untimed_stage_attempts`, `untimed_task_attempts`, `untimed_jobs`. |

## DiffResult

The full `diff` result, in this order:

| Field | Type | Constraint |
| --- | --- | --- |
| `DiffResult.baseline` | analyse result | `FrozenSide.result` of the baseline: at most `Limits.diff_rows` stage rows. |
| `DiffResult.candidate` | analyse result | `FrozenSide.result` of the candidate, likewise. |
| `DiffResult.comparability` | enum | `Comparability.comparability`. |
| `DiffResult.reasons` | array of codes | `Comparability.reasons`; never holds `PARTIAL_INPUT`. |
| `DiffResult.settings_changes` | array of `SettingChange` | One entry per setting that differs in meaning, in the allowlist order of 001a `data-model.md` Settings; empty when none does. |
| `DiffResult.deltas` | object of `Delta` | Exactly the 15 keys of `Delta`, in that order. |

## SideSummary and DiffSummaryResult

`--summary` for `diff` (spec CLI-13):

- **DiffSummaryResult**, in order: `comparability`, `reasons`, `runtime_ms`, `stage_covered_ms`, `outside_stages_ms` (each a `Delta`), `deltas` (only the eight metric deltas whose `absolute` is not `"0"` or whose `reason` is `MISSING_METRIC`, in key order; empty under `PARTIAL_INPUT`), `baseline` and `candidate` (each a `SideSummary`).
- **SideSummary**, in order: `status`, `longest_stages` (up to three rows of `stage_id`, `attempt_id`, `outcome`, `duration_ms`, `findings`, from `FrozenSide.summary_rows`), `finding_count` (integer), `warning_counts` (occurrences per code, codes present only, byte order).

The envelope's `warnings` is empty and `warnings_omitted` counts every group of both sides. The whole document is at most 6,144 bytes (research R27).

## Error (extends 001a)

`diff` errors add `side`: `baseline` or `candidate` for an input error, null for `USAGE` or an `INTERNAL_ERROR` outside either side (spec CMP-11). `analyse` errors are unchanged (no `side`).

## Orderings (additions)

- **Deltas**: the key order of `Delta` above.
- **Reasons**: byte order.
- **Warnings in `diff`**: grouped by side and code; sorted by side (`baseline` before `candidate`), then code; the first 50 across both sides are shown.
- **Findings within a stage attempt**: code byte order, so `SHUFFLE_READ_TAIL` sorts last.

## Outcome and exit mapping for `diff`

| Outcome | Status | Exit |
| --- | --- | --- |
| Both sides complete. | `complete` | 0 |
| Either side partial, neither fatal. | `inconclusive` | 4 |
| `--strict` and a partial-marking defect on either side (baseline checked first). | `error`, that defect's code and side | 3 |
| Either side refused, ambiguous or without usable events (the baseline's checked first). | `error` with side | 3 |
| Usage error. | `error` (`USAGE`, side null) in JSON mode; stderr text otherwise | 2 |
| `RESOURCE_LIMIT` or `ARITHMETIC_OVERFLOW` on either side. | `error` with side | 6 |
| `INTERNAL_ERROR`. | `error` with side, or null outside a side | 1 |
| Output write failed (`OUTPUT_FAILED`). | stderr only | 1 |
| SIGINT or SIGTERM (`INTERRUPTED`). | stderr only, no stdout document | 130 |

A fatal outcome on the candidate replaces a partial baseline (brief section 5).
