# Data model: analyse one plain Spark event log

**Feature**: [spec.md](./spec.md) · **Plan**: [plan.md](./plan.md) · **Date**: 2026-12-30

This model is the canonical source for field names, types, constraints and orderings in slice 001. Tasks cite fields as `data-model.md` `Entity.field`. JSON shapes are fixed by [contracts/report.schema.json](./contracts/report.schema.json); codes by [contracts/registry.md](./contracts/registry.md).

Types: `u64` is an unsigned 64-bit integer parsed exactly; `U128` is `uint.U128`; `Opt<T>` is a value that may be absent. "Exact string" means a base-10 string with no sign, no leading zero (except `"0"`) and no fraction.

## CommandLine

The parsed arguments for one invocation (brief section 5; spec CLI-01 to CLI-06).

| Field | Type | Constraint |
| --- | --- | --- |
| `command` | enum `Analyse`, `Help`, `AnalyseHelp`, `Version`. | `diff`, `check` and `tui` are not values: they exit 2 (CLI-04). |
| `path` | bytes | Exactly one for `Analyse`; taken literally, never glob-expanded; `-` and `scheme://` prefixes are refused at open with `UNSUPPORTED_INPUT`. |
| `json` | bool | At most one `--json`; recognised for errors only when `command` is `Analyse` and it precedes `--`. |
| `top` | u64 | 1 to 100, default 5; decimal digits, first digit 1 to 9; at most one `--top`. |
| `strict` | bool | At most one `--strict`. |

**Validation**: the whole line is validated before any file is opened (CLI-03); any failure gives `USAGE`, exit 2.

## Limits

The ceilings of brief section 13 (spec LIM-01). The binary always uses the defaults; only tests construct smaller values.

| Field | Default | On reaching it |
| --- | --- | --- |
| `max_line_bytes` | 16,777,216 | `OVERSIZED_RECORD`; the line is invalid. |
| `max_depth` | 128 | `INVALID_RECORD`. |
| `max_input_bytes` | 68,719,476,736 (64 GiB) | `RESOURCE_LIMIT`, exit 6, checked against `InputSnapshot.size` at open. |
| `max_jobs` | 100,000 | `RESOURCE_LIMIT`, exit 6, checked before inserting a new job ID. |
| `max_stage_attempts` | 100,000 | `RESOURCE_LIMIT`, exit 6, checked before inserting a new stage attempt. |
| `max_task_ends` | 10,000,000 | `RESOURCE_LIMIT`, exit 6, checked before storing a task-end record. |
| `max_task_starts` | 10,000,000 | `RESOURCE_LIMIT`, exit 6, checked before storing a task-start record. |
| `max_scratch_bytes` | 4,294,967,296 (4 GiB) | `RESOURCE_LIMIT`, exit 6, checked before writing each run. |
| `spill_buffer_records` | 262,144 | Sort and write a run (ADR 0004). |
| `max_findings` | 50 | Further findings counted in `findings_omitted`. |
| `max_warning_groups` | 50 | Further groups counted in `warnings_omitted`. |
| `max_slow_tasks` | 5 | Per stage attempt. |
| `max_version_bytes` | 64 | Version invalid (`INVALID_VERSION`). |
| `max_identity_bytes` | 1,024 | Record invalid (`INVALID_RECORD`). |

## InputSnapshot

What Bloodpipe records about the input at open (spec IN-03).

| Field | Type | Constraint |
| --- | --- | --- |
| `size` | u64 | From `fstat` on the open descriptor; reading stops here. |
| `mtime` | `std.time.Timestamp` | `std.sys.Stat.modified`, compared exactly. |
| `device`, `inode` | u64 | Identity. |
| `in_progress` | bool | The final path component ends in `.inprogress`. |

**Transitions**: at end of input, any difference in `size`, `mtime`, `device` or `inode` between open and a fresh check gives `INPUT_CHANGED` (partial). `in_progress` gives `IN_PROGRESS_INPUT` (partial).

## Location

Where a record was found (brief section 6, warning object).

| Field | Type | Constraint |
| --- | --- | --- |
| `segment` | u64 or null | Always 1 for a located record in this slice; null for conditions found only at end of input. |
| `line` | u64 or null | One-based physical line in the file, counting blank lines; null with a null segment. |

## RecordClass

Every nonblank physical line is exactly one of these (brief section 6, coverage; spec IN-04, RP-02):

| Class | Meaning | Counted in |
| --- | --- | --- |
| `used` | A valid record of a used event (list below). | `coverage.records` only. |
| `ignored` | A valid record whose `Event` is in the ignored list. | `records`, `ignored`. |
| `unknown` | A valid JSON object with a string `Event` not in either list. | `records`, `unknown`. |
| `invalid` | Malformed, oversized, truncated, or structurally rejected. | `records`, `invalid`. |

A record of a used event type that fails projection (a missing required key, a wrong type, a bad number, a duplicate approved key, a too-long identity string) is `invalid`, not `used`.

**Used events**: `SparkListenerLogStart`, `SparkListenerApplicationStart`, `SparkListenerApplicationEnd`, `SparkListenerJobStart`, `SparkListenerJobEnd`, `SparkListenerStageSubmitted`, `SparkListenerStageCompleted`, `SparkListenerTaskStart`, `SparkListenerTaskEnd`. `SparkListenerLogStart` is metadata: a file whose used records are all log starts has no usable events.

**Ignored events**: `SparkListenerEnvironmentUpdate`, `SparkListenerBlockManagerAdded`, `SparkListenerBlockManagerRemoved`, `SparkListenerUnpersistRDD`, `SparkListenerExecutorAdded`, `SparkListenerExecutorRemoved`, `SparkListenerExecutorMetricsUpdate`, `SparkListenerStageExecutorMetrics`, `SparkListenerBlockUpdated`, `SparkListenerResourceProfileAdded`, `SparkListenerTaskGettingResult`, `SparkListenerExecutorBlacklisted`, `SparkListenerExecutorExcluded`, `SparkListenerExecutorUnexcluded`, `SparkListenerNodeExcluded`, `SparkListenerNodeUnexcluded`, `SparkListenerSpeculativeTaskSubmitted`, `SparkListenerUnschedulableTaskSetAdded`, `SparkListenerUnschedulableTaskSetRemoved`, `SparkListenerMiscellaneousProcessAdded`, and the SQL events `org.apache.spark.sql.execution.ui.SparkListenerSQLExecutionStart`, `…SparkListenerSQLExecutionEnd`, `…SparkListenerSQLAdaptiveExecutionUpdate`, `…SparkListenerSQLAdaptiveSQLMetricUpdates` and `…SparkListenerDriverAccumUpdates`. This is exactly the list in `oracle/reduce.py`. A standard Spark event missing from it counts as unknown, which changes only the coverage category, never a total or the status; widening the list is an oracle and data-model change together.

## Approved keys

Only these keys are decoded, and only inside the parent shown (brief section 10; spec RP-01). Every other key, at any depth, is skipped unread. "Req" means a missing key makes the record invalid; "opt" means absence is allowed. A present key with the wrong type, `null` for a number, a negative, a fraction, an exponent, a leading zero or a value above 2^64 - 1 makes the record invalid. A repeated approved key in one object makes the record invalid.

| Event | Parent | Key | Type | Req |
| --- | --- | --- | --- | --- |
| All | record | `Event` | string | req |
| LogStart | record | `Spark Version` | string; a value over 64 bytes or outside the grammar leaves the record valid and gives `INVALID_VERSION` | req |
| ApplicationStart | record | `Timestamp` | u64 | req |
| ApplicationStart | record | `App ID` | string, at most 1,024 bytes | opt |
| ApplicationStart | record | `App Attempt ID` | string, at most 1,024 bytes | opt |
| ApplicationEnd | record | `Timestamp` | u64 | req |
| JobStart | record | `Job ID` | u64 | req |
| JobStart | record | `Submission Time` | u64 | opt |
| JobStart | record | `Stage IDs` | array of u64, validated and dropped | req |
| JobEnd | record | `Job ID` | u64 | req |
| JobEnd | record | `Completion Time` | u64 | opt |
| JobEnd | `Job Result` | `Result` | string, mapped to `JobResult` | req |
| StageSubmitted, StageCompleted | record | `Stage Info` | object | req |
| StageSubmitted, StageCompleted | `Stage Info` | `Stage ID` | u64 | req |
| StageSubmitted, StageCompleted | `Stage Info` | `Stage Attempt ID` | u64 | req (no legacy default) |
| StageSubmitted, StageCompleted | `Stage Info` | `Submission Time` | u64 | opt |
| StageCompleted | `Stage Info` | `Completion Time` | u64 | opt |
| StageCompleted | `Stage Info` | `Failure Reason` | string, presence only | opt |
| TaskStart, TaskEnd | record | `Stage ID` | u64 | req |
| TaskStart, TaskEnd | record | `Stage Attempt ID` | u64 | req |
| TaskStart, TaskEnd | record | `Task Info` | object | req |
| TaskStart, TaskEnd | `Task Info` | `Task ID` | u64 | req |
| TaskStart, TaskEnd | `Task Info` | `Index` | u64 | opt |
| TaskStart, TaskEnd | `Task Info` | `Attempt` | u64 | opt |
| TaskStart, TaskEnd | `Task Info` | `Launch Time` | u64 | opt |
| TaskEnd | `Task Info` | `Finish Time` | u64 | opt |
| TaskEnd | `Task Info` | `Speculative` | bool | opt |
| TaskEnd | record | `Task End Reason` | object | req |
| TaskEnd | `Task End Reason` | `Reason` | string, mapped to `TaskReason` | req |
| TaskEnd | record | `Task Metrics` | object; `null` means absent | opt |
| TaskEnd | `Task Metrics` | `Executor Run Time`, `JVM GC Time`, `Peak Execution Memory`, `Memory Bytes Spilled`, `Disk Bytes Spilled` | u64 | opt |
| TaskEnd | `Task Metrics`.`Input Metrics` | `Bytes Read` | u64 | opt |
| TaskEnd | `Task Metrics`.`Shuffle Read Metrics` | `Local Bytes Read`, `Remote Bytes Read` | u64 | opt |
| TaskEnd | `Task Metrics`.`Shuffle Write Metrics` | `Shuffle Bytes Written` | u64 | opt |

`Remote Bytes Read To Disk`, merged shuffle subcounters, `Accumulables`, `Task Executor Metrics`, `App Name`, `User`, `Kill Reason`, stack traces and every SQL or environment field are never decoded (brief sections 10, 11 and 13).

## Enumerations

- **JobResult**: `JobSucceeded` → succeeded; `JobFailed` → failed; any other string → unclassified (`UNCLASSIFIED_JOB_RESULT`, partial; the job counts as unresolved).
- **TaskReason** (brief section 11; spec FR-01.3): `Success` → success; `TaskKilled` → killed; `ExceptionFailure`, `FetchFailed`, `ExecutorLostFailure`, `TaskResultLost` → failed; `TaskCommitDenied`, `Resubmitted`, `UnknownReason` → other; any other string → other with `UNKNOWN_TASK_END_REASON` (partial).
- **StageOutcome**: `succeeded` when a completion was seen without `Failure Reason`; `failed` when one was seen with it; `unresolved` otherwise.
- **Status**: `complete`, `partial`, `error` (this slice's subset of brief section 6).

## ApplicationState

| Field | Type | Constraint |
| --- | --- | --- |
| `identity` | (Opt bytes ≤ 1,024, Opt bytes ≤ 1,024) | `App ID`, `App Attempt ID`; internal only, never emitted (PRV-01). |
| `start` | Opt u64 | First valid `ApplicationStart.Timestamp`. |
| `end` | Opt u64 | First valid `ApplicationEnd.Timestamp`. |
| `spark_version` | Opt bytes ≤ 64 | Valid per the grammar below. |

**Version grammar** (spec RP-08): `^(0|[1-9][0-9]{0,8})(\.(0|[1-9][0-9]{0,8})){1,3}(-[A-Za-z0-9]+([.-][A-Za-z0-9]+)*)?$`, at most 64 bytes. Otherwise null with `INVALID_VERSION` (informational, located at the record).

**Transitions** (spec RP-04, RP-05, RP-06):
- A second start with the same identity and timestamp: `DUPLICATE_EVENT`.
- A second start with the same identity, both `App ID` present, and a different timestamp: `CONFLICTING_EVENT` (partial), first kept.
- A second start with a different identity and both `App ID` present: fatal `MULTIPLE_APPLICATIONS`.
- Any other non-identical second start: fatal `AMBIGUOUS_APPLICATION`.
- A second end with the same timestamp: `DUPLICATE_EVENT`; with a different one: `CONFLICTING_EVENT` (partial), first kept.
- A second valid version that differs: `CONTRADICTORY_VERSION` (partial), first kept.
- At end of input: no start gives `MISSING_APPLICATION_START`, no end gives `MISSING_APPLICATION_END`, an end before the start gives `CONTRADICTORY_ENDPOINTS`; each marks partial and leaves `runtime_ms` null.

## JobState

| Field | Type | Constraint |
| --- | --- | --- |
| `job_id` | u64 | Key; at most `Limits.max_jobs` distinct. |
| `start` | Opt (Opt u64) | The projected start (`Submission Time`), for duplicate detection. |
| `end` | Opt (Opt u64, JobResult) | The projected end (`Completion Time`, result). |

**Transitions**: a repeated identical start or end is `DUPLICATE_EVENT`; a differing one is `CONFLICTING_EVENT` (partial), first kept. A job with no classified end at end of input, including one whose result was unclassified, is unresolved (`UNRESOLVED_JOB`, one occurrence per such job, partial). An end without a start counts by its result.

## StageAttemptState

| Field | Type | Constraint |
| --- | --- | --- |
| `stage_id`, `attempt_id` | u64 | Key; at most `Limits.max_stage_attempts` distinct. A row is created by any stage or task record naming the key. |
| `submitted` | Opt u64 | From `StageSubmitted`, or from `StageCompleted` when still absent. |
| `completed` | Opt u64 | From `StageCompleted`. |
| `completion_seen` | bool | |
| `failure_reason_present` | bool | |
| `submitted_projection`, `completed_projection` | Opt tuples | For duplicate and conflict detection. |

**Derived** at end of input: `duration_ms = completed - submitted` when both exist and `completed >= submitted`; null otherwise, with `CONTRADICTORY_ENDPOINTS` when both exist and `completed < submitted`. `StageOutcome` as above; `unresolved` gives `UNRESOLVED_STAGE` (one occurrence per row, partial).

## TaskRecord

The fixed-width record in the spill store (ADR 0004; research R8). One per task-start or task-end line; never emitted whole. Every integer field keeps its full u64 width, as spec IN-04 accepts any value up to 2^64 - 1. A task-end record is 144 bytes; a task-start record holds only `kind` through `launch`, with presence bits for its optional fields, and is stored in its own 64-byte runs. The spike's 128-byte layout, which packed identifiers into u32, is not used.

| Field | Type | Constraint |
| --- | --- | --- |
| `kind` | enum `start`, `end` | |
| `stage_id`, `attempt_id`, `task_id` | u64 | Identity key. |
| `arrival` | u64 | Physical line number; orders repeats and gives warning locations. |
| `index`, `attempt` | Opt u64 | `Task Info.Index` is a position within the stage attempt, never an identity. |
| `launch`, `finish` | Opt u64 | |
| `speculative` | Opt bool | |
| `reason` | TaskReason | End records only. |
| `metrics_present` | bool | False when `Task Metrics` is absent or `null`. |
| `metric_values` | 9 × Opt u64 | Executor Run Time, JVM GC Time, Bytes Read, Local Bytes Read, Remote Bytes Read, Shuffle Bytes Written, Disk Bytes Spilled, Memory Bytes Spilled, Peak Execution Memory; a bitmask records presence. |

**Identity rule**: the first arrival of each (`kind`, `stage_id`, `attempt_id`, `task_id`) is kept. A later record of the same key with every projected field equal is `DUPLICATE_EVENT` (informational); otherwise `CONFLICTING_EVENT` (partial). A start key with no end key gives `UNMATCHED_TASK_START` (one occurrence per start, partial).

**Timed**: `launch` present, `finish` present and nonzero, `finish >= launch`; `duration = finish - launch`.

## MetricAggregate

One per metric key, at application scope and per stage attempt (brief section 11; spec FR-01.4).

| Field | Type | Constraint |
| --- | --- | --- |
| `key` | enum | `executor_run_ms`, `jvm_gc_ms`, `input_bytes`, `shuffle_read_bytes`, `shuffle_write_bytes`, `disk_spill_bytes`, `memory_spill_bytes`, `max_task_peak_execution_bytes`, in this order. |
| `total` | U128 | Sum, or maximum for `max_task_peak_execution_bytes`; checked. |
| `samples` | u64 | Attempts in scope that measured the counter. |
| `attempts` | u64 | Distinct terminal attempts in scope. |

**Derived**: `value = total` as an exact string when `samples == attempts` and `samples > 0`; otherwise null. `shuffle_read_bytes` is measured on an attempt only when both `Local Bytes Read` and `Remote Bytes Read` are present, and is their checked sum. An attempt with `metrics_present` false measures nothing.

## DurationStats

Per stage attempt, from the winner population (spec FR-05.1 to FR-05.4).

| Field | Type | Constraint |
| --- | --- | --- |
| `winners` | u64 | One per task index: the successful timed attempt with the earliest finish, then the lowest task ID. |
| `median_twice` | Opt U128 | Twice the median, exact; absent when `winners` is 0. |
| `max` | Opt u64 | Largest winner duration; absent when `winners` is 0. |
| `slowest` | up to 5 SlowTask | Duration descending, then task ID ascending. |
| `untimed_success` | bool | Some successful attempt lacks an index or is not timed: `UNTIMED_SUCCESS` (partial, one occurrence per stage attempt), `LONG_TASK_TAIL` withheld. |

## Report entities

These map one to one onto brief section 6 and [contracts/report.schema.json](./contracts/report.schema.json):

- **Envelope**: `schema_version` ("1.0"), `tool_version` (`bloodpipe --version`'s version), `command` ("analyse"), `status`, `result` (null on error), `warnings`, `warnings_omitted`, `error` (null unless error).
- **Result**: `source`, `coverage`, `runtime_ms`, `jobs`, `tasks`, `metrics`, `samples`, `stage_count`, `stages_omitted`, `stages`, `findings_omitted`, `findings`.
- **Source**: `family` ("spark"), `spark_version` (string or null), `segments` (1), `compacted` (false).
- **Coverage**: `records`, `ignored`, `invalid`, `unknown`: integers; disjoint; `records` equals the nonblank physical lines.
- **StageRow**: `stage_id`, `attempt_id` (exact strings), `outcome`, `duration_ms` (exact string or null), `tasks`, `metrics`, `samples`, `duration_samples` (integer), `median_ms` (exact string with optional `.5`, or null), `max_ms` (exact string or null), `slowest_tasks`.
- **SlowTask**: `task_id` (exact string), `index`, `attempt` (exact strings or null), `duration_ms` (exact string), `speculative` (bool or null).
- **Finding**: `code`, `stage_id`, `attempt_id`, `evidence`:
  - `LONG_TASK_TAIL`: `duration_samples` (integer), `median_ms`, `max_ms`, `ratio` (two-place decimal string, `max / median` rounded half away from zero), `slowest_task_id`. Triggered when the stage attempt has no untimed success, at least 8 winners, median > 0, `max >= 3 × median` and `max - median >= 1000`, all in exact arithmetic.
  - `DISK_SPILL`: `disk_spill_bytes` (exact string), `measured_attempts` (integer, the disk spill sample count). Triggered when the stage's disk spill value is non-null and above 0.
  - `FAILED_ATTEMPTS`: `failed_count` (failed distinct terminal attempts) and `total_attempts` (all distinct terminal attempts of the stage attempt), both integers. Triggered when `failed_count` is at least 1.
- **WarningGroup**: `code`, `side` ("input"), `segment`, `line`, `count` (integer ≥ 1).
- **Error**: `code` (registry), `message` (the registry's fixed text, printable ASCII).

## Orderings

- **Stage rows**: timed rows by `duration_ms` descending, then `stage_id` ascending, then `attempt_id` ascending (numeric); then untimed rows by `stage_id`, `attempt_id`. The first `top` rows are returned; `stage_count` is the total and `stages_omitted` the rest.
- **Slow tasks**: duration descending, then numeric task ID ascending.
- **Findings**: numeric `stage_id`, then numeric `attempt_id`, then `code` in byte order, across all stage attempts including those outside the top rows; the first 50 are returned.
- **Warnings**: grouped by `side` and `code`; `count` is the number of occurrences; the location is the smallest located (segment, line) among them, or null when none is located; sorted by side then code in byte order; the first 50 are returned.

## Outcome and exit mapping

The run ends in exactly one outcome (spec FR-02.1, FR-02.2, FR-08.5):

| Outcome | Status | Exit |
| --- | --- | --- |
| No partial-marking warning. | `complete` | 0 |
| At least one partial-marking warning. | `partial` | 4 |
| `--strict` and a partial-marking warning. | `error`, code of that warning | 3 |
| Input refused, ambiguous, or without usable events. | `error` | 3 |
| Usage error. | `error` (`USAGE`) in JSON mode; stderr text otherwise | 2 |
| `RESOURCE_LIMIT` or `ARITHMETIC_OVERFLOW`. | `error` | 6 |
| `INTERNAL_ERROR`. | `error` | 1 |
| Output write failed (`OUTPUT_FAILED`). | stderr only | 1 |
| SIGINT or SIGTERM (`INTERRUPTED`). | stderr only, no stdout document | 130 |

A fatal outcome replaces any partial condition seen before it (brief section 5).
