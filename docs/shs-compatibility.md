# Spark History Server REST API compatibility

This file is the compatibility contract that the accepted change of 30 December 2026 at the top of `docs/brief.md` requires for `bloodpipe api` and `bloodpipe serve`. It lists every `/api/v1` read endpoint of the Spark History Server 4.1.4, says which ones Bloodpipe answers, how each field is derived during replay, which fields are not reproducible and the normalisation each needs, and what event-log-only replay cannot reproduce. Parity criterion 1 in `docs/utility-gate-2.md` allows only the normalisations listed under "Normalisations" below.

## Sources

The survey was made from Apache Spark at tag `v4.1.4`, not from History Server output:

- `docs/monitoring.md`, the documented endpoint list and query parameters.
- `core/src/main/scala/org/apache/spark/status/api/v1/`: `ApiRootResource`, `ApplicationListResource`, `OneApplicationResource`, `StagesResource`, `JacksonMessageWriter`, `SimpleDateParam` and the data classes in `api.scala`.
- `sql/core/src/main/scala/org/apache/spark/status/api/v1/sql/` (`SqlResource`, `ApiSqlRootResource`) and `streaming/src/main/scala/org/apache/spark/status/api/v1/streaming/`.
- `core/src/main/scala/org/apache/spark/status/`: `AppStatusListener`, `LiveEntity`, `AppStatusStore`, `AppStatusUtils`, `storeTypes`, `KVUtils`, `ElementTrackingStore`.
- `sql/core/.../execution/ui/`: `SQLAppStatusListener`, `SQLAppStatusStore`, `SparkPlanGraph`; and `core/.../util/MetricUtils.scala`.
- `core/.../deploy/history/`: `FsHistoryProvider` (listing, replay and `/logs`), `EventLogFileReaders`.
- `core/.../scheduler/ReplayListenerBus.scala` and `core/.../util/JsonProtocol.scala` (event decoding and which faults stop a replay).
- `common/kvstore/.../InMemoryStore.java` (iteration order of every list), and the Scala 2.13 collection hashing that orders `Map` and `Set` output.
- The `HistoryServerExpectations` golden files and Spark's own test event logs, fetched by FX1 into `fixtures/fetched/`, used as extra coverage.

The pinned server is the FX1 image `apache/spark:4.1.4-scala2.13-java21-python3-ubuntu@sha256:847f91f8bb2f28d632064dfe632d423020f8fd60b27c7704c0e5bf5b0c6432c7`, run with default History Server settings (in-memory store, `spark.ui.retainedJobs` and `spark.ui.retainedStages` 1000, `spark.ui.retainedTasks` 100000, default `spark.redaction.regex`).

## Endpoints

Every read endpoint mounted under `/api/v1` in Spark 4.1.4 is listed below. Each `/applications/[app-id]/...` endpoint also exists as `/applications/[app-id]/[attempt-id]/...` for applications that have attempt IDs:

| Endpoint | Query parameters | Bloodpipe | Notes |
| --- | --- | --- | --- |
| `/version` | None. | Yes. | Always `{"spark" : "4.1.4"}`, the version of the History Server being matched, not of the log. |
| `/applications` | `status` (`completed`, `running`, repeatable), `minDate`, `maxDate`, `minEndDate`, `maxEndDate` (`yyyy-MM-dd` or `yyyy-MM-dd'T'HH:mm:ss.SSS'GMT'`), `limit`. | Yes. | Lists the logs at `PATH`, newest end time first. |
| `/applications/[app-id]` | None. | Yes. | |
| `/applications/[app-id]/[attempt-id]` | None. | Yes. | |
| `.../jobs` | `status` (`running`, `succeeded`, `failed`, `unknown`, repeatable). | Yes. | Job ID descending. |
| `.../jobs/[job-id]` | None. | Yes. | |
| `.../stages` | `status` (`active`, `complete`, `pending`, `failed`, `skipped`), `details`, `taskStatus` (with `details=true`), `withSummaries`, `quantiles`. | Yes. | Stage ID, then attempt, descending. |
| `.../stages/[stage-id]` | `details` (default true), `taskStatus`, `withSummaries`, `quantiles`. | Yes. | All attempts, ascending. |
| `.../stages/[stage-id]/[attempt-id]` | As above. | Yes. | |
| `.../stages/[stage-id]/[attempt-id]/taskSummary` | `quantiles` (default `0.05,0.25,0.5,0.75,0.95`). | Yes. | |
| `.../stages/[stage-id]/[attempt-id]/taskList` | `offset`, `length` (default 20), `sortBy` (`ID`, `runtime`, `-runtime`, or the enum names), `status`. | Yes. | |
| `.../stages/[stage-id]/[attempt-id]/taskTable` | DataTables parameters. | No. | Internal to the stages web page ("needs to stay formatted exactly as it is below, since it is being used by the datatables"); not in `docs/monitoring.md`. Out of scope with the UI pages. |
| `.../executors` | None. | Yes. | Active executors, ID descending. |
| `.../allexecutors` | None. | Yes. | All executors, ID ascending. |
| `.../executors/[executor-id]/threads` | None. | Yes, as the same error. | The History Server answers 503 "Thread dumps not available through the history server." (400 for an invalid ID); Bloodpipe gives the same answer. |
| `.../threads` | `taskId`, `executorId`. | Yes, as the same error. | As above. |
| `.../allmiscellaneousprocess` | None. | Yes. | |
| `.../storage/rdd` | None. | Yes. | Cached RDDs only. |
| `.../storage/rdd/[rdd-id]` | None. | Yes. | |
| `.../environment` | None. | Yes. | Properties sorted by key and redacted with the default `spark.redaction.regex`. |
| `.../sql` | `details` (default true), `planDescription` (default true), `offset`, `length` (default 20). | Yes. | |
| `.../sql/[execution-id]` | `details`, `planDescription`. | Yes. | |
| `/applications/[base-app-id]/logs`, `.../[attempt-id]/logs` | None. | Yes. | A ZIP of the event log files, as the History Server writes it. |
| `.../streaming/statistics`, `receivers`, `receivers/[stream-id]`, `batches`, `batches/[batch-id]`, `.../operations`, `.../operations/[op-id]` | `status` on `batches`. | Yes, as the same error. | DStream data exists only in a live application: the History Server loads the application, finds no streaming listener and answers 404 "no streaming listener attached to [app name]". Bloodpipe gives the same answer. |
| `/applications/[app-id]/executors/prometheus` under `/metrics` | None. | No. | Not under `/api/v1`, and in the History Server it reports nothing useful. |

Error answers are part of the contract. Spark's own errors are `text/plain` with the exact message, for example `unknown job: 7`, `unknown stage: 7`, `unknown attempt for stage 3.  Found attempts: [0]`, `No tasks reported metrics for 3 / 0 yet.`, `no rdd found w/ id 9`, `unknown query execution id: 9`, `unknown app X, attempt Y` and `no such app: X`. Bloodpipe returns the same status and text. A path that no resource matches, or a query parameter that does not convert (for example `status=done`), gets Jersey's own 404, decided before the application is loaded.

## How replay builds each answer

The History Server answers every application endpoint from a store built by replaying the log once, with the listener in history mode (`live=false`). Three rules follow and Bloodpipe applies them exactly:

- **Write points.** During replay, `liveUpdate` and `maybeUpdate` do nothing. An entity reaches the store only through `update` (on job end, stage completion, the last task of an executor in a stage, speculation changes, executor removal, peak-metric changes) and through the final flush of everything still live when the log ends. A value read later is the value at the last write, not the final in-memory value. For example, a stage removed from the live set on completion ignores task ends that arrive afterwards.
- **Values stored by reference.** Peak executor metrics (`peakMemoryMetrics`, `peakExecutorMetrics`) and cached-RDD partitions are stored as references to live objects, so later updates do show.
- **Order.** Every list comes from the in-memory store, sorted by its index value and then by the natural key, reversed where the resource asks for `reverse()`. Maps (`tasks`, `executorSummary`, `killedTasksSummary`, `executorLogs`, `attributes`, resource requests) are Scala 2.13 maps: up to four entries keep insertion order, larger ones follow the CHAMP hash-trie order; maps decoded from a JSON object pass through a `mutable.HashSet` of pairs first. Bloodpipe reproduces these orders, including MurmurHash3, so the bytes match.

Event decoding follows `JsonProtocol`: a missing optional field takes Spark's default (for example `Stage Attempt ID` 0, `Attempt` 1, `Partition ID` -1, a task end without `Task Metrics` gets an all-zero metrics object), and a missing required field stops the replay at that line, keeping everything replayed so far. An unknown event class is skipped. A string holding a lone UTF-16 surrogate escape such as `\uD800`, which Spark accepts, is kept and written back as `\uD800`, so such a log is answered as the History Server answers it and never refused (001b spec API-11; ADR 0006 decision 9). A line that is not JSON is skipped only when it is the last line of a log whose name marks it as in progress; otherwise the History Server cannot build the application at all.

The fields are derived as follows:

- **Application list (`ApplicationInfo`):** from a separate listing pass (`AppListingListener`) over only the lines that begin with `{"Event":"SparkListenerApplicationStart"`, `...ApplicationEnd"`, `...LogStart"` or `...EnvironmentUpdate"`, byte for byte. `name`, `id`, `attemptId`, `sparkUser` and `startTime` come from the application start, `appSparkVersion` from the log start (empty if absent), `endTime` and `duration` from the application end (-1 and 0 if absent), `completed` is true only when an application end was seen. `lastUpdated` is the last log file's modification time for a completed application, and the server's clock at listing time otherwise. The `*Epoch` fields are the same dates in milliseconds.
- **Jobs (`JobData`):** from job start (name of the highest-numbered stage, `spark.job.description`, `spark.jobGroup.id`, sorted `spark.job.tags`, `numTasks` over the stages without a completion time) and job end (status, completion time). Task counters, completed indices and the killed-task summary accumulate from task ends of the job's live stages; pending stages are counted skipped when the job ends.
- **Stages (`StageData`):** status ACTIVE on submission, then COMPLETE, FAILED (failure reason present) or SKIPPED (no submission time) on completion, or SKIPPED when the job ends first. Metric totals add each task end's metrics delta; `firstTaskLaunchedTime` is the minimum task launch time; `accumulatorUpdates` are the stage's non-internal, non-SQL accumulables. With `details=true` it adds `tasks`, `executorSummary` and `speculationSummary`; with `withSummaries=true` it adds `taskMetricsDistributions` and `executorMetricsDistributions`.
- **Tasks (`TaskData`):** from task start and end. `duration` is finish minus launch time; for a task with no end it is the listing's `lastUpdated` minus launch time. Metrics of a task that did not succeed are stored negated and read back as `abs(v + 1)`. `schedulerDelay` and `gettingResultTime` are computed on read; `executorLogs` come from the executor.
- **Task summaries:** quantiles are picked, not interpolated: index `min(floor(q × n), n − 1)` over tasks sorted by each metric, where `n` counts tasks with a non-negative run time, so only successful tasks with metrics count, except that `duration`, `schedulerDelay` and `gettingResultTime` also include unsuccessful tasks.
- **Executors (`ExecutorSummary`):** created by executor-added or block-manager-added events. For the driver, `totalDuration` is the application's run time (end minus start, or now minus start if it has no end) and `totalGCTime` is the peak `TotalGCTime` when peak metrics exist.
- **Storage:** from `SparkListenerBlockUpdated` events for cached RDDs, which Spark logs only when `spark.eventLog.logBlockUpdates.enabled` is true. Without them, `storage/rdd` is empty, as it is in the History Server.
- **Environment:** the last environment update, properties sorted by key, values redacted when the key or value matches `(?i)secret|password|token|access[.]?key|credential`; resource profiles in ID order.
- **SQL (`ExecutionData`):** from the SQL execution start, adaptive plan updates, metric updates, driver accumulator updates and execution end, with task accumulator values gathered per stage attempt. The plan graph is rebuilt with `SparkPlanGraph`'s node numbering; node metric strings use `MetricUtils.stringValue` (`total (min, med, max (stageId: taskId))`, byte and duration formats with Java's half-up rounding); nodes are listed in descending node ID. `duration` is completion minus submission, or now minus submission while running. An execution known only from a job's `spark.sql.execution.id`, because its start event is missing, has no plan graph: the History Server then answers `no such app: KEY` (404) for that execution and for any SQL list whose `offset` and `length` include it, and Bloodpipe does the same.
- **Retention:** the default limits apply as in Spark (1,000 jobs, 1,000 stages, 100,000 tasks per stage, 100 dead executors, 1,000 SQL executions), each removing `max(limit / 10, count - limit)` entries in Spark's order when a write passes it. No eval input reaches them; the `synthetic-retain-*` goldens do, and `bloodpipe api` matches them: 1,001 jobs and stages leave 901, 100,001 tasks in one stage leave 90,001, and 101 dead executors are all kept, because the History Server's final flush runs after its tracking store stops firing retention.

## Normalisations

Parity compares bodies byte for byte. Where a byte difference is caused by something other than the log, the harness (`eval/parity/diff.py`) applies only these normalisations:

| ID | Field | Cause | Normalisation |
| --- | --- | --- | --- |
| N1 | `lastUpdated` and `lastUpdatedEpoch` in application and attempt objects. | For a completed log, the log file's modification time as the server's filesystem reports it; the pinned container sees the host share through the Colima VM with whole-second precision, while the prototype reads millisecond precision on the host. For an incomplete log, the History Server's clock when it first listed the file. | Both values replaced by a marker before comparison. |
| N2 | For incomplete logs only: `duration` of a task still running, the `duration` quantiles of a task summary that include running tasks, `gettingResultTime` and `schedulerDelay` of a running task, the driver's `totalDuration`, and `duration` of a running SQL execution. | Each is "now" minus a start time. The History Server's "now" is its clock at listing (tasks) or at the request (driver, SQL). Bloodpipe uses the log's modification time instead, so its answers are repeatable. | Replaced by a marker, only on logs whose listing says `completed: false`. |
| N3 | Body of a 404 produced by Jersey itself (no resource matched). | Jersey's HTML page. | Status compared, body ignored. |
| N4 | Body of a 500 error page. | Jetty's HTML page, which names the servlet instance by a per-process hash. Bloodpipe returns the same status with a plain explanation. | Status compared, body ignored. |
| N5 | `/logs` ZIP bodies. | ZIP entry timestamps and the server's directory-listing order are not log content. | Compared by member names and member bytes. |
| N6 | Application attempt objects (`/applications`, `/applications/{id}`). | The History Server writes `startTimeEpoch`, `endTimeEpoch` and `lastUpdatedEpoch` in an order that depends on JVM reflection and changes between launches; SP2 saw three orders across U3's runs and two across 30 fresh JVMs (ADR 0006). | These three members are compared as a set within their object; every other member keeps its position. Bloodpipe writes them in one fixed order. |

JSON object member order is otherwise never normalised: it must match, and the
parity harness compares members in order (ADR 0006).

## What event-log-only replay cannot reproduce

These limits are inherent or deliberate:

- **Wall-clock and filesystem values:** N1 and N2 above. Bloodpipe's answers do not depend on when they are asked.
- **A growing `.inprogress` log:** the History Server rescans its directory, so its answers and its `/logs` ZIP follow the file as Spark appends to it. Bloodpipe answers from the snapshot it took when it loaded the log (brief section 10: appended data is never consumed). Its answers stay those of the loaded bytes, and a `/logs` stream that finds the file grown or changed since the load stops with `INPUT_CHANGED` (exit 3 for `api`; for `serve`, the stream ends without its last chunk) rather than sending bytes it did not load. To see newer data, run `api` again or restart `serve`.
- **Thread dumps and live executors:** no History Server can give them; Bloodpipe returns the same 503.
- **DStream streaming endpoints:** the History Server has no data for them either and answers 404, which Bloodpipe reproduces.
- **Server configuration:** Bloodpipe assumes the History Server defaults listed under "Sources". A server with a different `spark.redaction.regex`, retention limits or ACLs gives different answers. View ACLs are not enforced, because `serve` binds to loopback only.
- **Codecs:** the prototype reads plain and Zstandard logs (single file or rolling). LZ4, Snappy and LZF logs get a clear error. The Blood product follows brief sections 5 and 13.
- **Compacted rolling logs:** reading starts at the last `.compact` file as Spark does, but no eval input is compacted, so this path is untested.
- **Merging attempts:** several attempt logs of one application in one directory are merged as the History Server does, newest start first; only Spark's own test logs exercise this.
- **Logs the History Server cannot list:** a log whose application start event lacks a required field (for example `User`), or whose lines do not begin with exactly `{"Event":"SparkListener...`, is never listed by the History Server. Bloodpipe refuses such a log with an error that names the missing field, rather than guessing. Bloodpipe also reads logs named `*.json`, which the History Server misreads as a compression codec called `json`; the harness renames them, as U0 did.

## Differences from Bloodpipe's resource ceilings

Brief section 13 sets ceilings that the History Server does not have, such as
16 MiB per decoded line, nesting depth 128, and the job, stage-attempt and
task-attempt counts. A log within the History Server's own limits but beyond
one of these is answered by the History Server and refused by Bloodpipe with
exit 6 and the ceiling's code, never with a partial or different answer
(for the routes it applies to, see "Which requests a load-time refusal
applies to").
These refusals are not parity differences: the parity harness records them
separately, by input and ceiling, and they count neither as matches nor as
mismatches. Raising a ceiling needs a recorded decision, as constitution
principle V requires. The engine's own ceilings (executors, store entities,
resident text, PATHs per catalogue and record size) are in
`docs/decisions/0009-api-ceilings.md`.

**Example: SQL plan depth.** The nesting-depth ceiling of 128 counts every
JSON object and array a line opens. A SQL execution start nests each plan
operator inside its parent's `children` array, so each operator costs two
levels, and a plan deeper than about 63 operators in one chain exceeds the
ceiling. A long chain of joins can produce such a plan, and the History
Server loads it (the synthetic golden `synthetic-sql-plan-deep` holds a chain
of 70 operators); Bloodpipe refuses the log with `RESOURCE_LIMIT`, exit 6.

## Differences in arithmetic

The History Server computes with JVM `Int` and `Long`, which wrap silently on
overflow, and `JsonProtocol` narrows input numbers with Jackson's `asInt` and
`asLong`, which truncate. Constitution principle III requires checked
arithmetic and refuses lossy conversion, so Bloodpipe:

- computes every value derived from input with checked arithmetic at load
  (sums of task metrics, durations, `abs(v + 1)`, scheduler delay, getting-result
  time and SQL metric aggregates);
- refuses a log with `ARITHMETIC_OVERFLOW`, exit 6, where the JVM would wrap or
  an input number would be narrowed with loss, for example a metric total above
  2^63 - 1, a value above 2^63 - 1, or a fraction where Spark reads an integer;
- reproduces exactly the three conversions that belong to the History Server's
  documents rather than to its arithmetic: a task resource request's `Amount`
  read with Java's `Double.parseDouble`; a `Long` written as a `Double` in
  `taskSummary`, `taskMetricsDistributions` and `executorMetricsDistributions`,
  with Java's `(double)` cast (2^53 + 1 becomes `9.007199254740992E15`); and
  SQL metric text formatted as Spark's `MetricUtils` and `Utils` format it.

A refused log is a documented difference of the same kind as a ceiling: the
parity harness records it apart, by input, never as a match or a mismatch
(001b research R20).

## Which requests a load-time refusal applies to

The History Server answers `/version`, `/applications`,
`/applications/[app-id]`, `/applications/[app-id]/[attempt-id]` and `/logs`
from its listing, which parses only a log's application start, application
end, log start and environment update lines. It lists a log whose other lines
it could not replay, and fails only that application's other endpoints.

Since 1 January 2027, `api` does the same. For these routes it reads every
line but parses and decodes only the listing's lines (specification API-16,
"Session 2027-01-01"). A refusal that only replaying the other lines finds
therefore applies to every route except these:

- a nesting depth above 128 on any other line;
- `ARITHMETIC_OVERFLOW` from any other line, or from totals over the log;
- the job, stage-attempt, task, executor, entity, resident-text and
  record-size ceilings, and the 4 GiB scratch budget.

Every refusal the listing pass can still find applies to every route: any
reading-layer refusal, including a line above 16 MiB and the decoded-size
ceiling; `INPUT_CHANGED`; every cause the History Server lists nothing for;
and a depth or arithmetic refusal on a listing line itself. For example,
`synthetic-sql-plan-deep` and the three arithmetic synthetic cases are
refused with exit 6 for their jobs, stages and SQL routes, and their listing
routes match the History Server's answers. `serve` replays every input in
full before its first answer, so in `serve` every refusal applies to every
route.

## HTTP-level differences in `serve`

These come from SP1 (ADR 0005) and concern framing, not JSON bodies. Slice 001c checked every other wire behaviour against the pinned History Server's captures in `tests/serve/shs/` (`heads.shs.txt`, `extra.shs.txt`, `limits.shs.txt`), and `tests/serve/test_wire.py` replays them; what differs is listed here:

- **No gzip:** `serve` answers uncompressed even when the client accepts gzip, which HTTP always allows. The History Server compresses some responses.
- **`OPTIONS`:** on a matched resource `serve` answers Jetty's page-less `405` with `Allow: GET,OPTIONS`; the History Server returns a generated WADL document. `OPTIONS *` and `OPTIONS` on an unmatched path are answered as the History Server answers them.
- **Error-page hash:** Jetty's HTML error pages carry a per-process hash; `serve` writes `org.glassfish.jersey.servlet.ServletContainer-00000000`, and normalisations N3 and N4 already ignore it.
- **Chunking threshold:** like the History Server, `serve` sends `Content-Length` up to 8 KiB and chunked transfer above it, so clients see the same framing.
- **`Date` header:** differs by definition.
- **Paths outside `/api/v1`:** `serve` answers them with Jersey's 404 page. The History Server serves its web UI there (`/` and `/jobs/` answer 200, `/api` redirects with 302); the UI pages are out of scope.
- **Chunked request bodies:** `serve` never parses a request body. A `Content-Length` body is discarded unread and the connection stays open, as the History Server's connector does. A chunked body is not read: `serve` answers with `Connection: close` as its last header, discards at most 64 KiB during a lingering close and closes the connection, where the History Server reads the body and keeps the connection.
- **`Content-Disposition` of `/logs`:** a character of the application ID outside printable ASCII is written as `?` (a control as a space); the History Server writes ISO-8859-1 bytes for U+0080 to U+00FF. No captured application ID holds one.
- **Waiting for a large answer:** at most 16 large answers (a task list ordered by run time, a stage's tasks filtered by status, a task summary, a stage with summaries, or `/logs`) are produced at once. A further one waits for a slot, and if none frees within 30 seconds its connection closes without an answer. The History Server's connector would queue the request instead (ADR 0007).
- **Client limits:** `serve` holds at most 128 connections, pausing accepting at the limit, and closes a connection idle for 8 seconds, as the History Server's connector does (ADR 0007).

## Parity status

The latest differential run is summarised in `eval/results/U3.md`; `eval/parity/README.md` says how to rerun it.
