# Data model: answer the History Server API from a log

**Feature**: [spec.md](./spec.md) · **Plan**: [plan.md](./plan.md) · **Research**: [research.md](./research.md)

Tasks cite these entities as `Entity.field`. Entities 001a defines (`Limits`, `InputSnapshot`, `Location`, the code registry) are used as 001a's `data-model.md` defines them and are not repeated. The History Server's own v1 classes (`ApplicationInfo`, `JobData`, `StageData`, `TaskData`, `ExecutorSummary`, `ExecutionData` and the rest) are not restated either: their member sets and declared orders are Spark 4.1.4's `api.scala` and `sql/.../api/v1/sql/api.scala`, and their derivations are in `docs/shs-compatibility.md`.

## ShsLimits

The ceilings only the engine has (spec API-09, research R9). The binary uses the defaults; tests construct smaller values through `LoadOptions.limits`, so no switch or environment variable changes a limit. Every count ceiling, 001a's included, counts over the whole catalogue (all PATHs together); 001a's per-input ceilings (input size, decoded size, line, depth, archive) stay per input.

| Field | Default | On reaching it |
| --- | --- | --- |
| `base` | 001a's `Limits` defaults. | As 001a defines each. |
| `max_executors` | 100,000 | `RESOURCE_LIMIT`, exit 6, before a new executor ID is created. |
| `max_entities` | 10,000,000 | `RESOURCE_LIMIT`, exit 6, before a new non-task index entry. |
| `max_resident_text_bytes` | 1,073,741,824 (1 GiB) | `RESOURCE_LIMIT`, exit 6, before text is kept by a live entity or index. |
| `max_paths` | 10,000 | `RESOURCE_LIMIT`, exit 6, before any file is read, when `load` is given more PATHs (section 13's segment ceiling, read per input). |
| `max_loaded_files` | 1,000,000 | `RESOURCE_LIMIT`, exit 6, before the file that would pass it is kept: the files the catalogue keeps for `/logs` (every input's `LoadedLog.files`), counted over the whole catalogue. The owner's decision O3 of 1 January 2027 (brief, accepted change; added by 001c; ADR 0009, ADR 0011). |
| `max_record_bytes` | 67,108,864 (64 MiB) | `RESOURCE_LIMIT`, exit 6, before writing one store record larger than this (an RDD's partition list, a stage's `killedTasksSummary`, an executor's log map). |
| `max_producer_working_bytes` | 4,194,304 (4 MiB) | A derived constant, not a load ceiling: a producer's ordering buffers never exceed it, because retention caps a stage at 100,000 tasks and `max_executors` caps executor summaries, at most 32 bytes each. Exceeding it is an internal defect (`INTERNAL_ERROR`). |
| `step_budget_bytes` | 65,536 | Producer step size used by `api`; `serve` passes its own. Not a ceiling. |
| `retained_jobs`, `retained_stages`, `retained_tasks_per_stage`, `retained_dead_executors`, `retained_sql_executions` | 1,000; 1,000; 100,000; 100; 1,000 | Output semantics, never errors: the History Server's defaults, applied as Spark's cleanup applies them. |

## JText

A string as a JVM `String` holds it, which a Blood `str` cannot (spec API-11, research R4).

| Field | Type | Constraint |
| --- | --- | --- |
| `bytes` | `[u8]` | WTF-8: UTF-8, except that a lone surrogate U+D800 to U+DFFF is its three-byte generalised UTF-8 form. A surrogate pair is never stored as two such forms. Built only by `JText.from_raw` (from `Pull.read_str_raw`) or from Bloodpipe's own ASCII text. |

Operations: `utf16_units()`, `java_hash()` (`String.hashCode`), `compare_java(other)` (`String.compareTo`), `contains_ascii_ci(needle)`, `push_jackson(writer)`, `push_text_plain(out)` (UTF-8, lone surrogate as `?`, as `String.getBytes(UTF_8)` writes it).

## Request

A decoded request target (spec API-12, research R11; module `shs/target.blood`).

| Field | Type | Constraint |
| --- | --- | --- |
| `segments` | `Vec<str>` | Percent-decoded per segment; `%2F` stays inside its segment; a trailing `/` adds no segment; after the prefix, if any. |
| `params` | `Vec<Param>` | `Param { name: str, value: str }`, in request order, repeats kept; `+` is a space. |
| `api_prefixed` | `bool` | The raw target began with the segments `api`, `v1`; they are removed from `segments`. |
| `raw_path` | `str` | The raw path as received, for `serve`'s Jetty pages; never printed by `api`. |

`TargetOutcome` is `Ok(Request)` or `Bad(BadTarget { reason })`, where `reason` is `Ambiguous URI empty segment` or `Bad Request`.

## Route

The resource a request names after Jersey's matching and parameter conversion (module `shs/route.blood`). A variant per v1 resource, each with its converted parameters: `Version`; `Applications { status, min_date, max_date, min_end_date, max_end_date, limit }`; `Application { app }`; `Attempt { app, attempt }`; and, under `AppScope { app, attempt: Option }`, `Jobs { status }`, `Job { id }`, `Stages { status, details, task_status, with_summaries, quantiles }`, `Stage { id, details, task_status, with_summaries, quantiles }`, `StageAttempt { id, attempt, ... }`, `TaskSummary { id, attempt, quantiles }`, `TaskList { id, attempt, offset, length, sort_by, status }`, `Executors`, `AllExecutors`, `Threads { executor_id }`, `ThreadsQuery { task_id, executor_id }`, `MiscProcesses`, `Rdds`, `Rdd { id }`, `Environment`, `Sqls { details, plan_description, offset, length }`, `Sql { id, details, plan_description }`, `Logs`, `Streaming { sub }`. Matching failure or a parameter that does not convert gives `JerseyNotFound`. Integer path and query parameters are Java `Int` or `Long` as Spark declares them.

## LoadOptions and Catalogue

| Entity.field | Type | Constraint |
| --- | --- | --- |
| `LoadOptions.limits` | `ShsLimits` | Defaults in the binary. |
| `LoadOptions.watcher` | `Option<SignalWatcher>` | Taken and closed by `load`, which polls it between PATHs. During replay the engine instead gives the reading layer a SIGINT-only watcher of its own and polls a SIGTERM-only one itself, both every 8 MiB of decoded line bytes, so each signal has one reader and its kind survives on Linux (001c). Producers never poll a watcher. |
| `PathOutcome` | enum | `Loaded { log: LoadedLog }` or `Unlisted { input_index: u64, field: MissingField }`. A refused PATH ends the load (`LoadError`), so there is no refused outcome. |
| `LoadResult` | struct | `{ catalogue: Catalogue, outcomes: Vec<PathOutcome> }`, one outcome per PATH in argument order. |
| `LoadError.code`, `.input_index`, `.signal` | `Code`, `Option<u64>`, `Option<Signal>` | `signal` is `Some(Sigint)` or `Some(Sigterm)` exactly when `code` is `INTERRUPTED`; `input_index` names the PATH by position, never by path. |
| `Catalogue.listed()` | u64 | The number of loaded attempts. |
| `LoadedLog.name` | `str` | `LogSource.name()`: the file's or ZIP member's final name component (API-10). Internal: printed only as a `/logs` member name inside the body. |
| `LoadedLog.mtime_ms` | `i64` | `LogSource.mtime_ms()`; N1 for completed logs and "now" for N2 (API-05). |
| `LoadedLog.in_progress` | `bool` | The name ends in `.inprogress`; decides last-line tolerance. |
| `LoadedLog.path` | `str` | The PATH as given, kept to reopen the input for `/logs`; never printed. |
| `LoadedLog.snapshot` | `InputSnapshot` | 001a's snapshot at load; a `/logs` reopen must match it (research R13, needed change N3). |
| `LoadedLog.size` | u64 | The log's decoded size: the file length, or the ZIP member's verified size; `ZipPlan.size`. |
| `LoadedLog.member_crc32` | `Option<u32>` | For a ZIP member, the CRC-32 the load verified; the `/logs` stream compares it at the end. |
| `Catalogue.applications` | `Vec<ApplicationEntry>` | One per application ID, at most `ShsLimits.max_paths`. |
| `ApplicationEntry.id`, `.name` | `JText` | From the listing (research R10). |
| `ApplicationEntry.attempts` | `Vec<AttemptEntry>` | Sorted by `start_time` descending. Two entries with the same `attempt_id` are refused at load (`DUPLICATE_ATTEMPT`); two with equal `LoadedLog.name` are refused (`AMBIGUOUS_LOG_NAME`). |
| `AttemptEntry.listing` | `ListingInfo` | Below. |
| `AttemptEntry.build` | enum | `Built { store: StoreHandle }` or `CannotBuild { explanation: Explanation }`. `CannotBuild` gives 500 (N4) on every application-scoped route except one application, one attempt and `/logs`, after Jersey's 404 checks; `/version` and `/applications` are unaffected (research R11, confirmed by the `eval-derived-cut-mid-line` golden). |
| `AttemptEntry.log` | `LoadedLog` | The attempt's input. |

`ListingInfo` holds what `AppListingListener` derives: `attempt_id: Option<JText>`, `start_time`, `end_time` (-1 if absent), `duration` (0 if absent), `last_updated` (= `mtime_ms`, N1), `spark_user: JText`, `completed: bool`, `app_spark_version: JText` (empty if absent).

`MissingField` is one of a fixed list, printed by name only: `App Name`, `App ID`, `Timestamp`, `User`, `Event`, `application start`.

## Decoded events

Every field the engine decodes, by event class (constitution II's Check; research R6). Fields marked (opt) take Spark's default when absent; every other field is required, and its absence stops the replay at that line. Text fields are `JText`; numbers follow `JsonProtocol`'s coercions.

| Event | Fields read |
| --- | --- |
| `SparkListenerLogStart` | `Spark Version`. |
| `SparkListenerApplicationStart` | `App Name`, `App ID` (opt), `Timestamp`, `User`, `App Attempt ID` (opt), `Driver Logs` (opt, object of strings), `Driver Attributes` (opt, object of strings). |
| `SparkListenerApplicationEnd` | `Timestamp`, `ExitCode` (opt). |
| `SparkListenerEnvironmentUpdate` | `JVM Information`, `Spark Properties`, `Hadoop Properties` (opt), `System Properties`, `Metrics Properties` (opt), `Classpath Entries`: each an object of strings. |
| `SparkListenerResourceProfileAdded` | `Resource Profile Id`; `Executor Resource Requests` entries (`Resource Name`, `Amount`, `Discovery Script`, `Vendor`); `Task Resource Requests` entries (`Resource Name`, `Amount` as a double). |
| `SparkListenerExecutorAdded` | `Timestamp`, `Executor ID`, `Executor Info`: `Host`, `Total Cores`, `Log Urls`, `Attributes` (opt), `Resources` (opt: `name`, `addresses`), `Resource Profile Id` (opt). |
| `SparkListenerExecutorRemoved` | `Timestamp`, `Executor ID`, `Removed Reason`. |
| `SparkListenerBlockManagerAdded` | `Block Manager ID` (`Executor ID`, `Host`, `Port`), `Maximum Memory`, `Timestamp` (opt), `Maximum Onheap Memory` (opt), `Maximum Offheap Memory` (opt). |
| `SparkListenerBlockManagerRemoved` | `Block Manager ID`. |
| `SparkListenerJobStart` | `Job ID`, `Submission Time` (opt), `Stage IDs`, `Stage Infos` (opt; placeholders from `Stage IDs` otherwise), `Properties` (opt, object of strings). |
| `SparkListenerJobEnd` | `Job ID`, `Completion Time` (opt), `Job Result`.`Result`; for `JobFailed`, `Exception`.`Message` (opt) and `Stack Trace` (validated). |
| `SparkListenerStageSubmitted`, `SparkListenerStageCompleted` | `Stage Info`: `Stage ID`, `Stage Attempt ID` (opt, 0), `Stage Name`, `Number of Tasks`, `RDD Info` (each `RDD ID`, `Name`, `Storage Level`, `Number of Partitions`, and validated counts), `Details` (opt), `Submission Time` (opt), `Completion Time` (opt), `Failure Reason` (opt), `Accumulables` (opt), `Shuffle Push Enabled` (opt), `Shuffle Push Mergers Count` (opt), `Resource Profile Id` (opt); `Properties` (opt) on submission. |
| `SparkListenerTaskStart`, `SparkListenerTaskGettingResult` | `Stage ID`, `Stage Attempt ID` (opt), `Task Info`: `Task ID`, `Index`, `Attempt` (opt, 1), `Partition ID` (opt, -1), `Launch Time`, `Executor ID`, `Host`, `Locality`, `Speculative` (opt), `Getting Result Time`, `Finish Time`, `Failed`, `Killed` (opt), `Accumulables` (opt). |
| `SparkListenerTaskEnd` | As task start, plus `Task Type`, `Task End Reason` (by `Reason`: `Kill Reason`, `Class Name`, `Description`, `Stack Trace`, `Full Stack Trace`, `Accumulator Updates`, `Block Manager Address`, `Shuffle ID`, `Map ID`, `Map Index`, `Reduce ID`, `Message`, `Job ID`, `Partition ID`, `Attempt Number`, `Exit Caused By App`, `Executor ID`, `Loss Reason`, each as Spark reads it), `Task Executor Metrics` (opt), `Task Metrics` (opt; the 36 counters of 001a's CNT-01 list, all zero when absent; `Updated Blocks` validated). |
| `SparkListenerExecutorMetricsUpdate` | `Executor ID`, `Metrics Updated` (`Task ID`, `Stage ID`, `Stage Attempt ID`, `Accumulator Updates`), `Executor Metrics Updated` (opt). |
| `SparkListenerStageExecutorMetrics` | `Executor ID`, `Stage ID`, `Stage Attempt ID`, `Executor Metrics`. |
| `SparkListenerBlockUpdated` | `Block Updated Info`: `Block Manager ID`, `Block ID`, `Storage Level`, `Memory Size`, `Disk Size`. |
| `SparkListenerUnpersistRDD` | `RDD ID`. |
| Accumulables, wherever they occur | `ID`, `Name` (opt), `Update` (opt), `Value` (opt), `Internal` (opt), `Count Failed Values` (opt), `Metadata` (opt). |
| SQL `SparkListenerSQLExecutionStart` | `executionId`, `rootExecutionId` (opt), `description`, `details`, `physicalPlanDescription`, `sparkPlanInfo` (recursive: `nodeName`, `simpleString`, `children`, `metadata`, `metrics` with `name`, `accumulatorId`, `metricType`), `time`. |
| SQL `SparkListenerSQLAdaptiveExecutionUpdate`, `SparkListenerSQLAdaptiveSQLMetricUpdates`, `SparkListenerSQLExecutionEnd`, `SparkListenerDriverAccumUpdates` | `executionId`; `physicalPlanDescription` and `sparkPlanInfo`; `sqlPlanMetrics`; `time` and `errorMessage` (opt); `accumUpdates` pairs. |
| Exclusion events (`...Excluded...`, `...Blacklisted...`) | `executorId`, `hostId`, `stageId`, `stageAttemptId`, `time` as each declares. |
| `SparkListenerMiscellaneousProcessAdded` | `time`, `processId`, `info` (`hostPort`, `cores`, `logUrlInfo` in JSON order). |
| Any other `Event` | Nothing; skipped. |

## Live entities and write points

The listener's live state, ported from `AppStatusListener`, `LiveEntity` and `SQLAppStatusListener` (`proto/shs_status.py`, `proto/shs_sql.py`). Each kind is written to the store only at the write points `docs/shs-compatibility.md` lists, and is bounded as [research.md](./research.md) R9 says:

| Live entity | Key | Bounded by |
| --- | --- | --- |
| `LiveApplication` | One per attempt. | 1. |
| `LiveJob` | Job ID. | `Limits.max_jobs`. |
| `LiveStage` (with `LiveExecutorStageSummary`, speculation summary) | Stage ID and attempt. | `Limits.max_stage_attempts`; summaries by `ShsLimits.max_entities`. |
| `LiveTask` | Task ID. | `Limits.max_task_starts`. |
| `LiveExecutor` | Executor ID text. | `ShsLimits.max_executors`. |
| `LiveRDD`, partitions and distributions | RDD ID, block name, executor. | `ShsLimits.max_entities`. |
| `LiveExecution` and `LiveStageMetrics` (SQL) | Execution ID; stage ID and attempt. | `ShsLimits.max_entities`; per-task metric values spill to scratch (R8). |
| `LiveMiscProcess`, resource profiles | Process ID, profile ID. | `ShsLimits.max_entities`. |

## StoreRecord

One written version of an entity (research R8; module `shs/store/kv.blood`).

| Field | Type | Constraint |
| --- | --- | --- |
| `kind` | u8 | One per stored v1 kind (application info, job, stage, task, executor, executor-stage summary, speculation summary, RDD, environment, resource profile, process, SQL execution, SQL graph). |
| `key` | 16 bytes | The kind's natural key: integers as big-endian `i64` pairs, text keys by a reference into the text area of the record. |
| `seq` | u64 | Global write sequence; the highest `seq` for a key is the stored value. |
| `length` | u32 | Payload bytes, at most `ShsLimits.max_record_bytes`, checked before the write; entities that grow across lines are why the line ceiling alone does not bound a record. |
| `payload` | bytes | The v1 view's fields in declared order as typed binary values; text as `JText` bytes with a length; absent members marked absent (ADR 0006 decision 5); Scala maps with their insertion order (ADR 0006 decision 6). |

A later write of a key whose record has the same length overwrites the current record in place; any other write appends. A task record's payload is a compact head (`TaskHeader`: status, flags and locality as bytes, then ZigZag varints for index, attempt, partition, launch, duration, fetch start, scheduler delay, getting-result time, the executor ID's and host's indices into the attempt's `TextDict`, and the 34 counters), then tokens for `accumulatorUpdates` and `errorMessage`; the renderer writes the other TaskData members' keys from the head (ADR 0009).

`RecordRef` is `(offset: u64, length: u32)` into the record log. `TaskIndexEntry` is `(task_id: i64, record: RecordRef packed into 12 bytes, completion_index: i64)`, 28 bytes, kept per stage attempt and sorted by `task_id` at end of input.

## Answer

The engine's answer to one request ([contracts/engine.md](./contracts/engine.md)).

| Entity.field | Type | Constraint |
| --- | --- | --- |
| `Answer.status` | u16 | 200, 400, 404, 500 or 503. |
| `Answer.kind` | `AnswerKind` | `Resource` (Jersey resource JSON), `Logs { file_name: JText }` (`eventLogs-<app>.zip` or `eventLogs-<app>-<attempt>.zip`, built from the application and attempt IDs, which are `JText`; `serve` renders it into the header as 001c's capture shows), `SparkText` (`text/plain` error with Spark's exact message), `JerseyNotFound`, `ServerError { explanation: Explanation }`. |
| `Answer.working_set` | `WorkingSet` | `Small` (at most 73,728 bytes: 8 KiB pending plus a 64 KiB read block; no ordering, no descriptor) or `Large` (a parameter-dependent ordering, at most 4,268,032 bytes, or `/logs`, at most 368,640 bytes and one descriptor); fixed when the answer is created ([contracts/engine.md](./contracts/engine.md), Answer kinds). |
| `Answer.body` | `Producer` | Always a producer, appending at most `budget` + 8,192 bytes per `fill`. For `JerseyNotFound` and `ServerError`, whose bodies each command renders, it is empty and complete at once. |
| `Producer` | object | `fill(out, budget) -> bool`, `failure() -> Option<Failure>`, `release()`; its own cursor and buffers; positioned reads only. Each `fill` appends at most `budget` + 8,192 bytes; pending output is at most 8,192 bytes, and the writer suspends inside long values. |
| `PathMatch` | enum | `Matched` or `Unmatched`, from `match_path`, path segments only. |
| `Failure.code` | `Code` | `INPUT_CHANGED` or `INPUT_UNREADABLE` (a `/logs` producer only) or `INTERNAL_ERROR`. No ceiling or arithmetic fault can arise in an answer: every derived value is computed at load (research R8). |
| `Explanation` | enum | The fixed texts of [contracts/registry.md](./contracts/registry.md), with a line number where the text has one. |

## ZipPlan

The `/logs` writer's per-member plan (spec API-15, research R13; module `shs/logs_zip.blood`).

| Field | Type | Constraint |
| --- | --- | --- |
| `name` | `str` | `LoadedLog.name`; flag bit 11 if not ASCII. |
| `size` | u64 | Known before the local header: the snapshot length, or the ZIP member's verified decoded size; at most `Limits.max_input_bytes`. |
| `zip64_member` | bool | `size >= 0xFFFFFFFF`: ZIP64 extra in the local and central headers, 8-byte sizes in the data descriptor. |
| `offset` | u64 | Local header offset; `>= 0xFFFFFFFF` adds the central ZIP64 extra. |
| `crc32` | u32 | Computed while streaming; written in the descriptor and the central record. |

The archive gets a ZIP64 end record and locator when the central directory's offset or size reaches `0xFFFFFFFF` or the entry count reaches `0xFFFF`.

## ApiOutcome and exit mapping

| Outcome | stdout | stderr | Exit |
| --- | --- | --- | --- |
| 2xx answer. | Body, then LF unless `Logs`. | Nothing. | 0 |
| 400 or 404 Spark text answer. | Body, then LF. | Nothing. | 2 |
| `JerseyNotFound`. | LF only. | The fixed Jersey note. | 2 |
| 500 (`ServerError`). | The explanation, then LF. | Nothing. | 3 |
| 503 Spark text answer. | Body, then LF. | Nothing. | 3 |
| `USAGE` (arguments or a bad target). | Nothing. | `bloodpipe: USAGE: ...`. | 2 |
| `UNSAFE_TERMINAL_OUTPUT`. | Nothing. | `bloodpipe: UNSAFE_TERMINAL_OUTPUT: ...`. | 2 |
| A reading-layer refusal, `HISTORY_SERVER_CANNOT_LOAD`, `INPUT_CHANGED` at load. | Nothing. | `bloodpipe: CODE: message`. | 3 |
| `RESOURCE_LIMIT` or `ARITHMETIC_OVERFLOW` at load. | Nothing. | `bloodpipe: CODE: message`. | 6 |
| A producer failure after the first byte. | A truncated body. | `bloodpipe: CODE: message`. | `INPUT_CHANGED` or `INPUT_UNREADABLE` 3, `INTERNAL_ERROR` 1. |
| `OUTPUT_FAILED`. | Whatever was written. | `bloodpipe: OUTPUT_FAILED: ...`. | 1 |
| `INTERRUPTED`. | Nothing, or a truncated body. | `bloodpipe: INTERRUPTED: ...`. | 130 |
| `INTERNAL_ERROR`. | Nothing, or a truncated body. | `bloodpipe: INTERNAL_ERROR: ...`. | 1 |
