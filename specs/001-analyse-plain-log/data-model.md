# Data model: analyse one plain Spark event log

**Feature**: [spec.md](./spec.md) · **Plan**: [plan.md](./plan.md) · **Date**: 2026-12-30

This model is the canonical source for field names, types, constraints and orderings in slice 001. Tasks cite fields as `data-model.md` `Entity.field`. JSON shapes are fixed by [contracts/report.schema.json](./contracts/report.schema.json); codes by [contracts/registry.md](./contracts/registry.md).

Types: `u64` is an unsigned 64-bit integer parsed exactly; `U128` is `uint.U128`; `Opt<T>` is a value that may be absent. "Exact string" means a base-10 string with no sign, no leading zero (except `"0"`) and no fraction.

## CommandLine

The parsed arguments for one invocation (brief section 5; spec CLI-01 to CLI-06).

| Field | Type | Constraint |
| --- | --- | --- |
| `command` | enum `Analyse`, `Help`, `AnalyseHelp`, `Version`. | `api` and `serve` (until 001b and 001c land), `diff`, `check` and `tui` are not values: they exit 2 (CLI-04). |
| `path` | bytes | Exactly one for `Analyse`; taken literally, never glob-expanded; `-` and `scheme://` prefixes are refused at open with `UNSUPPORTED_INPUT`. |
| `json` | bool | At most one `--json`; recognised for errors only when `command` is `Analyse` and it precedes `--`. |
| `top` | u64 | 1 to 100, default 5; decimal digits, first digit 1 to 9; at most one `--top`; not with `--summary`, whose stage list is fixed at 3. |
| `strict` | bool | At most one `--strict`. |
| `view` | enum `Full`, `Summary`, `Fields` | `Summary` from `--summary`; `Fields` from `--fields`; `Full` otherwise. `--summary` excludes `--top` and `--fields`; `--fields` requires `--json` (contracts/cli.md). |
| `fields` | list of result keys | For `Fields` only: one or more names from `data-model.md` Report entities `Result`, comma-separated, no repeats, no unknown name; emitted in `Result` order. |

**Validation**: the whole line is validated before any file is opened (CLI-03); any failure gives `USAGE`, exit 2.

## Limits

The ceilings of brief section 13 (spec LIM-01). The binary always uses the defaults; only tests construct smaller values.

| Field | Default | On reaching it |
| --- | --- | --- |
| `max_line_bytes` | 16,777,216 | `OVERSIZED_RECORD`; the line is invalid. |
| `max_depth` | 128 | `INVALID_RECORD`. |
| `max_input_bytes` | 68,719,476,736 (64 GiB) | `RESOURCE_LIMIT`, exit 6, checked against `InputSnapshot.size` (the plain file or the ZIP archive on disk) at open. |
| `max_decoded_bytes` | 68,719,476,736 (64 GiB) | Decoded bytes per application (brief section 13). For a ZIP, `ArchiveMember.uncompressed_size` above it gives `RESOURCE_LIMIT` before decoding, and decoding stops with `RESOURCE_LIMIT` on reaching it; exit 6. A plain file's decoded bytes are its bytes, already bounded by `max_input_bytes`. |
| `max_archive_entries` | 10,000 | `RESOURCE_LIMIT`, exit 6, checked against the end record's entry count before the central directory is read. |
| `max_central_directory_bytes` | 16,777,216 (16 MiB) | `RESOURCE_LIMIT`, exit 6, checked against the end record before the central directory is read. |
| `max_member_name_bytes` | 1,024 | `UNSAFE_ARCHIVE_MEMBER`, exit 3. |
| `inflate_stage_high_bytes` | 262,144 | Staged compressed input the Deflate decoder may hold before it is drained (research R16). |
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
| `in_progress` | bool | The final path component, or for a ZIP the event member's final name component, ends in `.inprogress`. |

**Transitions**: at end of input, any difference in `size`, `mtime`, `device` or `inode` between open and a fresh check gives `INPUT_CHANGED` (partial), as does, for a ZIP, a replay CRC that differs from the verification pass's (`ArchiveMember`). `in_progress` gives `IN_PROGRESS_INPUT` (partial).

## ArchiveMember

One central-directory entry of a ZIP input (spec IN-08 to IN-13; research R16). Held only while the central directory is scanned; only the event member's record is kept, and no name is ever emitted.

| Field | Type | Constraint |
| --- | --- | --- |
| `name` | bytes ≤ `Limits.max_member_name_bytes` | Valid UTF-8; no NUL or control character, no backslash, no leading `/`, no drive letter, no empty or `..` component; otherwise `UNSAFE_ARCHIVE_MEMBER`. Internal only. |
| `is_directory` | bool | The name ends in `/`. |
| `is_symlink` | bool | Unix creator and `S_IFLNK` in the external attributes: `UNSAFE_ARCHIVE_MEMBER`. |
| `method` | enum `Stored`, `Deflate` | Any other method: `UNSUPPORTED_ARCHIVE`. |
| `flags` | u16 | Bit 0 (encrypted) or bit 6 (strong encryption): `UNSUPPORTED_ARCHIVE`. Bit 3 (data descriptor) is accepted; the central directory's sizes and CRC are authoritative. |
| `crc32` | u32 | Checked against the decoded bytes. |
| `compressed_size`, `uncompressed_size` | u64 | From the central directory, or its ZIP64 extra field when a 32-bit field is `0xFFFFFFFF`. |
| `local_header_offset` | u64 | ZIP64-aware; the local header MUST carry the same name, method and encryption flag, and the data range MUST end before the central directory; otherwise `CORRUPT_ARCHIVE`. |
| `role` | enum `Ignored`, `Candidate` | `Ignored`: a directory entry, a name under `__MACOSX/`, a final component starting with `.`, or one starting with `appstatus_`. Every other member is a `Candidate`. |

**Archive rules**: the end-of-central-directory record is searched for in the last 65,557 bytes; a ZIP64 locator is followed when present; a disk number other than 0 gives `UNSUPPORTED_ARCHIVE`; entry counts and central-directory size are checked against `Limits.max_archive_entries` and `Limits.max_central_directory_bytes` before reading. Exactly one `Candidate` is required: none gives `NO_USABLE_EVENTS`; two or more give `AMBIGUOUS_ARCHIVE`; a candidate whose name has more than one folder component, or a rolling name (`eventlog_v2_` folder or `events_<n>_` file), gives `UNSUPPORTED_LAYOUT`; a candidate named `.zip`, `.jar`, `.tar`, `.tgz`, `.7z` or `.rar`, or whose decoded bytes start with a ZIP signature, gives `NESTED_ARCHIVE`. Otherwise the candidate's name and decoded leading bytes go through exactly the sniffing rules of research R4 for a plain file: a codec signature gives `UNSUPPORTED_CODEC`, a codec suffix on plain content gives `CODEC_CONFLICT`, and an array or pretty-printed document gives `UNSUPPORTED_FORMAT`.

**Verification pass** (spec IN-12; research R16): before replay, the event member is decoded once with the output discarded, stopping one byte past `uncompressed_size`. Clean data with a matching CRC and size proceeds to replay. A CRC or size mismatch on cleanly decoded data is `CORRUPT_ARCHIVE`. Structural Deflate damage or truncation detected after the decoder has emitted D bytes limits replay to the complete lines ending at or before the last LF within those D bytes; the incomplete text after that LF is dropped, uncounted and without `TRUNCATED_RECORD`. The result is `CORRUPT_ARCHIVE_DATA` (partial) if those lines hold a useful event (a valid used event other than the metadata events of spec RP-07), `CORRUPT_ARCHIVE` if not. The reading layer only reports the boundary; `analyse` makes this decision after replaying the lines (`contracts/reading-layer.md`). During replay the CRC is recomputed over the bytes read; if it differs from the verification pass's value for the same span, the archive changed between passes and the report is partial with `INPUT_CHANGED`.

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

**Used events**: `SparkListenerLogStart`, `SparkListenerApplicationStart`, `SparkListenerApplicationEnd`, `SparkListenerJobStart`, `SparkListenerJobEnd`, `SparkListenerStageSubmitted`, `SparkListenerStageCompleted`, `SparkListenerTaskStart`, `SparkListenerTaskEnd`, and `SparkListenerEnvironmentUpdate` (for `Settings` only; accepted change of 30 December 2026, after U0). `SparkListenerLogStart` and `SparkListenerEnvironmentUpdate` are metadata: a file whose used records are all metadata has no usable events.

**Ignored events**: `SparkListenerBlockManagerAdded`, `SparkListenerBlockManagerRemoved`, `SparkListenerUnpersistRDD`, `SparkListenerExecutorAdded`, `SparkListenerExecutorRemoved`, `SparkListenerExecutorMetricsUpdate`, `SparkListenerStageExecutorMetrics`, `SparkListenerBlockUpdated`, `SparkListenerResourceProfileAdded`, `SparkListenerTaskGettingResult`, `SparkListenerExecutorBlacklisted`, `SparkListenerExecutorExcluded`, `SparkListenerExecutorUnexcluded`, `SparkListenerNodeExcluded`, `SparkListenerNodeUnexcluded`, `SparkListenerSpeculativeTaskSubmitted`, `SparkListenerUnschedulableTaskSetAdded`, `SparkListenerUnschedulableTaskSetRemoved`, `SparkListenerMiscellaneousProcessAdded`, and the SQL events `org.apache.spark.sql.execution.ui.SparkListenerSQLExecutionStart`, `…SparkListenerSQLExecutionEnd`, `…SparkListenerSQLAdaptiveExecutionUpdate`, `…SparkListenerSQLAdaptiveSQLMetricUpdates` and `…SparkListenerDriverAccumUpdates`. This is the list in `oracle/reduce.py` less `SparkListenerEnvironmentUpdate`, which is now used. A standard Spark event missing from it counts as unknown, which changes only the coverage category, never a total or the status; widening the list is an oracle and data-model change together.

## Approved keys

Only these keys are decoded, and only inside the parent shown (brief section 10; spec RP-01). Every other key, at any depth, is skipped unread. "Req" means a missing key makes the record invalid; "opt" means absence is allowed. A present key with the wrong type, `null` for a number, a negative, a fraction, an exponent, a leading zero or a value above 2^64 - 1 makes the record invalid. A repeated approved key in one object makes the record invalid.

| Event | Parent | Key | Type | Req |
| --- | --- | --- | --- | --- |
| All | record | `Event` | string | req |
| LogStart | record | `Spark Version` | string; a value over 64 bytes or outside the grammar leaves the record valid and gives `INVALID_VERSION` | req |
| EnvironmentUpdate | record | `Spark Properties` | object of strings; only the 11 keys of `Settings` are decoded, each a string; a non-string value, or a non-object `Spark Properties`, gives null for the affected settings and leaves the record valid | opt |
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
| StageSubmitted, StageCompleted | `Stage Info` | `Stage Attempt ID` | u64 | opt; see Legacy attempt IDs |
| StageSubmitted, StageCompleted | `Stage Info` | `Submission Time` | u64 | opt |
| StageCompleted | `Stage Info` | `Completion Time` | u64 | opt |
| StageCompleted | `Stage Info` | `Failure Reason` | string, presence only | opt |
| TaskStart, TaskEnd | record | `Stage ID` | u64 | req |
| TaskStart, TaskEnd | record | `Stage Attempt ID` | u64 | opt; see Legacy attempt IDs |
| TaskStart, TaskEnd | record | `Task Info` | object | req |
| TaskStart, TaskEnd | `Task Info` | `Task ID` | u64 | req |
| TaskStart, TaskEnd | `Task Info` | `Index` | u64 | opt |
| TaskStart, TaskEnd | `Task Info` | `Attempt` | u64 | opt |
| TaskStart, TaskEnd | `Task Info` | `Launch Time` | u64 | opt |
| TaskEnd | `Task Info` | `Finish Time` | u64 | opt |
| TaskEnd | `Task Info` | `Speculative` | bool | opt |
| TaskEnd | record | `Task End Reason` | object | req |
| TaskEnd | `Task End Reason` | `Reason` | string, mapped to `TaskReason` | req |
| TaskEnd | record | `Task Metrics` | object; absent or `null` makes the attempt unmeasured (`TaskRecord.metrics_present` false) | opt |
| TaskEnd | `Task Metrics` | `Executor Run Time`, `JVM GC Time`, `Peak Execution Memory`, `Memory Bytes Spilled`, `Disk Bytes Spilled` | u64 | opt |
| TaskEnd | `Task Metrics` | `Executor Deserialize Time`, `Executor Deserialize CPU Time` (ns), `Executor CPU Time` (ns), `Peak On Heap Execution Memory` and `Peak Off Heap Execution Memory` (both Spark 4.1 only), `Result Size`, `Result Serialization Time` | u64; decoded and validated, not stored (CNT-01) | opt |
| TaskEnd | `Task Metrics`.`Shuffle Read Metrics` | `Remote Blocks Fetched`, `Local Blocks Fetched`, `Fetch Wait Time`, `Remote Bytes Read To Disk`, `Total Records Read`, `Remote Requests Duration` | u64; decoded and validated, not stored (CNT-01) | opt |
| TaskEnd | `Task Metrics`.`Shuffle Read Metrics`.`Push Based Shuffle` | `Corrupt Merged Block Chunks`, `Merged Fetch Fallback Count`, `Merged Remote Blocks Fetched`, `Merged Local Blocks Fetched`, `Merged Remote Chunks Fetched`, `Merged Local Chunks Fetched`, `Merged Remote Bytes Read`, `Merged Local Bytes Read`, `Merged Remote Requests Duration` | u64; decoded and validated, not stored (CNT-01) | opt |
| TaskEnd | `Task Metrics`.`Shuffle Write Metrics` | `Shuffle Write Time` (ns), `Shuffle Records Written` | u64; decoded and validated, not stored (CNT-01) | opt |
| TaskEnd | `Task Metrics`.`Input Metrics` | `Records Read` | u64; decoded and validated, not stored (CNT-01) | opt |
| TaskEnd | `Task Metrics`.`Output Metrics` | `Bytes Written`, `Records Written` | u64; decoded and validated, not stored (CNT-01) | opt |
| TaskEnd | `Task Metrics`.`Input Metrics` | `Bytes Read` | u64 | opt |
| TaskEnd | `Task Metrics`.`Shuffle Read Metrics` | `Local Bytes Read`, `Remote Bytes Read` | u64 | opt |
| TaskEnd | `Task Metrics`.`Shuffle Write Metrics` | `Shuffle Bytes Written` | u64 | opt |

With the rows above, these are the 36 counters Spark 4.1.4 writes in `Task Metrics` (34 in 3.5.10, without the on-heap and off-heap peaks), read from the FX1 plain captures on 2026-12-30. `Updated Blocks`, `Accumulables`, `Task Executor Metrics`, `App Name`, `User`, `Kill Reason`, stack traces and every SQL or environment field are never decoded (brief sections 10, 11 and 13).

## Legacy attempt IDs

The accepted change of 30 December 2026 (after U0) replaces this slice's earlier rule that refused every record without the field (spec IN-07):

- A stage or task record that lacks `Stage Attempt ID` is held provisionally, with a `legacy` mark, as attempt 0: stage records in `StageAttemptState` under a separate provisional key, task records in the store with `TaskRecord.legacy` set.
- At end of input, if **no** record in the log carried `Stage Attempt ID`, every provisional record becomes attempt 0 and one informational `LEGACY_ATTEMPT_ID` warning counts them, located at the first.
- If **any** record carried `Stage Attempt ID`, every provisional record is quarantined: it moves from used to `invalid` in coverage, adds nothing to any total, and raises `INVALID_RECORD` at its own line (partial).
- The provisional state shares the ordinary ceilings and their counts: a provisional stage key counts towards `Limits.max_stage_attempts` exactly like an ordinary key, and provisional task records towards `Limits.max_task_ends` and `Limits.max_task_starts`. A provisional key and an ordinary key for the same stage ID count separately, so the check stays conservative.

## Settings

The allowlisted performance settings (accepted change of 30 December 2026, after U0), read only from the first valid `SparkListenerEnvironmentUpdate` record's `Spark Properties`:

| Field | Type | Constraint |
| --- | --- | --- |
| `spark.memory.fraction`, `spark.memory.storageFraction`, `spark.sql.shuffle.partitions`, `spark.default.parallelism`, `spark.executor.memory`, `spark.executor.cores`, `spark.executor.instances`, `spark.driver.memory`, `spark.speculation`, `spark.sql.adaptive.enabled`, `spark.dynamicAllocation.enabled` | string or null, in this order | The value exactly as written when it is at most 32 bytes and matches `^((0|[1-9][0-9]{0,17})(\.[0-9]{1,9})?|[1-9][0-9]{0,17}([bB]|[kKmMgGtTpP][bB]?)|[tT][rR][uU][eE]|[fF][aA][lL][sS][eE])$`, the same pattern as `contracts/report.schema.json` `setting_value`: a plain number of at most 18 integer and 9 fraction digits without a leading zero (`0`, `16`, `0.6`), a positive size (`4g`, `2048M`, `512mb`), or a boolean in any case; otherwise null. `016`, `0g` and a 19-digit number are null. Absent keys are null. No other property is read, and no value is converted. |

**Transitions**: a later `SparkListenerEnvironmentUpdate` whose eleven projected values equal the first's is used without a warning (Spark posts one when jars or files are added); one that differs in any of them is `CONFLICTING_EVENT` (partial), first kept. `SETTINGS_CHANGED` belongs to `diff` (slice 003): it is raised when a setting differs between two runs and sets comparability to changed.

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

**Tested matrix** (spec RP-10): `TESTED_SPARK_VERSIONS` is exactly `3.5.10` and `4.1.4`, compared byte for byte. A valid version outside it raises `UNTESTED_VERSION` (informational, located at the record that set the version); a null version raises nothing.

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
| `speculative` | Opt bool | Counted in `tasks.speculative` when true. |
| `legacy` | bool | The record lacked `Stage Attempt ID` and was read provisionally as attempt 0 (Legacy attempt IDs). |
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
| `measured_attempts` | u64 | Distinct terminal attempts in scope with `TaskRecord.metrics_present` true. |
| `unmeasured_attempts` | u64 | Distinct terminal attempts in scope with `TaskRecord.metrics_present` false; emitted as `unmeasured_attempts` (spec FR-01.4a). |

**Derived**: `value = total` as an exact string when `samples == measured_attempts` and `samples > 0`; otherwise null. Unmeasured attempts never change a value or a sample count (owner decision, 30 December 2026). `shuffle_read_bytes` is measured on an attempt only when both `Local Bytes Read` and `Remote Bytes Read` are present, and is their checked sum. An attempt with `metrics_present` false measures nothing and counts only in `unmeasured_attempts`.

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
- **Result**: `source`, `settings`, `coverage`, `runtime_ms`, `jobs`, `tasks`, `metrics`, `samples`, `unmeasured_attempts` (integer), `stage_count`, `stages_omitted`, `stages`, `findings_omitted`, `findings`.
- **TaskCounts** (`tasks` at application and stage scope): `success`, `failed`, `killed`, `other`, which partition distinct terminal attempts by outcome, then `speculative`, the distinct terminal attempts whose `Speculative` is true, whatever their outcome (accepted change of 30 December 2026, after U0).
- **Source**: `family` ("spark"), `spark_version` (string or null), `segments` (1), `compacted` (false).
- **Coverage**: `records`, `ignored`, `invalid`, `unknown`: integers; disjoint; `records` equals the nonblank physical lines.
- **StageRow**: `stage_id`, `attempt_id` (exact strings), `outcome`, `duration_ms` (exact string or null), `tasks`, `metrics`, `samples`, `unmeasured_attempts` (integer), `duration_samples` (integer), `median_ms` (exact string with optional `.5`, or null), `max_ms` (exact string or null), `slowest_tasks`.
- **SlowTask**: `task_id` (exact string), `index`, `attempt` (exact strings or null), `duration_ms` (exact string), `speculative` (bool or null).
- **Finding**: `code`, `stage_id`, `attempt_id`, `evidence`:
  - `LONG_TASK_TAIL`: `duration_samples` (integer), `median_ms`, `max_ms`, `ratio` (two-place decimal string, `max / median` rounded half away from zero), `slowest_task_id`. Triggered when the stage attempt has no untimed success, at least 8 winners, median > 0, `max >= 3 × median` and `max - median >= 1000`, all in exact arithmetic.
  - `DISK_SPILL`: `disk_spill_bytes` (exact string), `measured_attempts` (integer, the disk spill sample count). Triggered when the stage's disk spill value is non-null and above 0.
  - `FAILED_ATTEMPTS`: `failed_count` (failed distinct terminal attempts) and `total_attempts` (all distinct terminal attempts of the stage attempt), both integers. Triggered when `failed_count` is at least 1.
- **WarningGroup**: `code`, `side` ("input"), `segment`, `line`, `count` (integer ≥ 1).
- **Error**: `code` (registry), `message` (the registry's fixed text, printable ASCII).
- **SummaryResult** (`--summary`; contracts/fields.md): `coverage`, `runtime_ms`, `jobs`, `tasks`, `unmeasured_attempts`, `metrics`, `stage_count` with their full-view values; `longest_stages`, the first three rows of the stage ranking, each with `stage_id`, `attempt_id`, `outcome`, `duration_ms`, `standout` (only non-null, non-zero values, in the order `input_bytes`, `shuffle_read_bytes`, `shuffle_write_bytes`, `disk_spill_bytes`, `memory_spill_bytes`, `failed`, `killed`, `speculative`) and `findings` (that stage attempt's finding codes in byte order, including any beyond the 50-finding cap); `finding_counts` and `warning_counts` (occurrences per code, codes present only, in byte order). The envelope's `warnings` is empty and `warnings_omitted` counts every group. The whole document is at most 4,096 bytes.
- **SelectionResult** (`--fields`): the named `Result` keys only, with full-view values, in `Result` order.

## Orderings

- **Stage rows**: timed rows by `duration_ms` descending, then `stage_id` ascending, then `attempt_id` ascending (numeric); then untimed rows by `stage_id`, `attempt_id`. The first `top` rows are returned; `stage_count` is the total and `stages_omitted` the rest.
- **Slow tasks**: duration descending, then numeric task ID ascending.
- **Findings**: numeric `stage_id`, then numeric `attempt_id`, then `code` in byte order, across all stage attempts including those outside the top rows; the first 50 are returned.
- **Warnings**: grouped by `side` and `code`; `count` is the number of occurrences; the location is the smallest located (segment, line) among them, or null when none is located; sorted by side then code in byte order; the first 50 are returned.

## Stage-covered time (defined now for `diff --summary`, slice 003)

`stage_covered_ms` is the total length of the union of the intervals [`submitted`, `completed`] of every timed stage attempt, each clipped to [`ApplicationState.start`, `ApplicationState.end`], computed exactly by sorting interval starts and merging overlaps; it is never a sum of durations (brief section 4, AC-02). `outside_stages_ms` is `runtime_ms - stage_covered_ms`. Both are null when `runtime_ms` is null. Untimed stage attempts contribute nothing, and a report with any untimed stage attempt flags the figure as a lower bound in slice 003's diff. `diff --summary` reports the candidate minus baseline change of each (accepted change of 30 December 2026, after U0). This slice does not emit them.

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
