# Existing Spark performance tools

**Survey of public source code and vendor documentation · Researched 30 December 2026**

This survey records what existing Spark performance tools compute, how they compute it, and which parts Bloodpipe should reimplement in Blood. It is input to slices 001 to 006 in `docs/plan.md` and proposes four new slices. The Spark History Server REST API itself is out of scope here, because task U3 covers it in `docs/shs-compatibility.md`.

Every repository was shallow-cloned into a temporary directory outside this repository and read at the commit pinned in the summary table. Line references are to that commit. Vendor advisors were read from their public documentation only. Citations are numbered under [Citations](#citations).

## Licence rule for this survey

Bloodpipe is MIT. Every tool below may be studied for behaviour, thresholds and field semantics, which are facts and ideas rather than expression. **No code is copied from any of them**, whatever its licence, because the brief (section 15) says "Do not ... copy a parser's implementation" and the owner's rule is to reimplement from behaviour. The licences still matter for what reading is safe:

* **Apache-2.0** (Sparklens, Dr. Elephant, Delight agent, DataFlint, sparkMeasure, Sync Computing, SparkDoctor, Sparklint, Spark Sentinel, spark-eventlog-insights, Apache Spark): compatible with MIT if code were ever copied with notices, but it is not.
* **MIT** (spark-skew-doctor, Ballast): compatible, same rule.
* **FSL-1.1-MIT** (SparkForensics): source-available with a non-compete clause until each release converts to MIT two years later. Bloodpipe is arguably a competing use. Read its public documentation only and do not copy code or prose [12].
* **No licence** (Kay Ousterhout's trace-analysis): all rights reserved by default. Read for ideas only [11].

## 1. Summary of tools

The table lists each tool with its status, licence, runtime, input and output. "Offline" means it can analyse an event log after the cluster has gone:

| Tool | Pinned commit (date) | Status | Licence | Language and runtime | Input | Offline from an event log? | Output |
|---|---|---|---|---|---|---|---|
| Sparklens (Qubole) [1] | `7f2ea4b` (2021-08-21) | Unmaintained: last commit 2021, last push 2024; not archived | Apache-2.0 | Scala 2.11 on a JVM, run through `spark-submit` | Live `SparkListener`, its own JSON dump, or a plain event log (`source=history`) | Yes, but needs a Spark install; README documents builds tested from Spark 2.0 with Scala 2.11 only | Text report to stdout or email |
| Dr. Elephant (LinkedIn) [2] | `916c25d` (2020-04-09) | Unmaintained since 2020 | Apache-2.0 | Java and Scala, Play web app with MySQL | History Server REST API plus event logs (`SparkFetcher`, `FSFetcher`) | Only through a History Server or log directory it polls | Web UI with heuristic severities |
| Delight (Data Mechanics) [3][4] | `de7d541` (2024-05-31) | **Archived**; hosted service shut down on 31 May 2024 | Apache-2.0 (agent only) | Scala listener agent; closed-source backend | Live listener streaming events to a hosted backend | No | Hosted dashboard (gone) |
| DataFlint OSS [5] | `1118624` (2026-05-25) | Maintained | Apache-2.0 | Scala Spark plugin plus a TypeScript UI tab | Live UI or History Server, through the REST API (stage quantiles, SQL) | Only inside a History Server with the plugin installed | Spark UI tab with alerts |
| sparkMeasure (CERN) [6] | `9359fce` (2026-12-30) | Maintained | Apache-2.0 | Scala listener for Spark 3 and 4 | Live listener only; flight-recorder mode writes metrics to files or sinks | No | Text report, DataFrames, metric sinks |
| Sync Computing `spark_log_parser` [7] | `798e2c2` (2023-11-09) | Dormant since 2023 | Apache-2.0 | Python 3 | Plain, gzip, ZIP and tar event logs, including Databricks rollover | Yes | Compact "parsed" JSON for Sync's hosted tuner |
| SparkDoctor [8] | `6705f29` (2026-08-20) | Maintained, created May 2026 | Apache-2.0 | Java 17 CLI | Plain, gzip, Zstandard, LZ4 and Snappy files; directories | Yes | `analysis.json`, Markdown, Graphviz |
| Sparklint (Groupon) [9][10] | Fork `superbobry/sparklint` `e86b747` (2017-03-10) | Abandoned; `groupon/sparklint` now returns 404, last release 1.0.12 in 2018 | Apache-2.0 | Scala listener or local server, SBT | Live listener, event log file or directory, or a History Server | Yes | Web UI on port 23763 |
| trace-analysis (Ousterhout) [11] | `a20a1ac` (2018-05-19) | Deprecated by its author | None | Python 2 scripts | Plain event log | Yes | Plots and text |
| SparkForensics [12] | `4526785` (2026-12-22) | New in 2026 | FSL-1.1-MIT | TypeScript, browser app plus `npx` CLI and MCP tools | Event log file or directory, or a History Server URL | Yes | Web report, JSON, CI exit code |
| Spark Sentinel [13] | `64befb3` (2026-11-25) | New in 2026 | Apache-2.0 | Python 3.11 with DuckDB-style SQL | Plain, Zstandard and gzip logs; no LZ4, LZF or Snappy | Yes | Terminal, Markdown, HTML; CI exit code |
| spark-eventlog-insights [14] | `31c2874` (2026-12-28) | New in 2026 | Apache-2.0 | Python 3 | Event logs, including from AWS locations | Yes | Text and JSON |
| spark-skew-doctor [15] | `8d8d0e1` (2026-08-19) | New in 2026 | MIT | Python 3 | Plain event log directories | Yes | Text, HTML; `--fail-on-skew` |
| Ballast [16] | `7d50c7f` (2026-07-08) | New in 2026 | MIT | Python 3 | Plain event log | Yes | Text; exit 1 on skew |
| Spark UI and History Server (Apache Spark 4.1.0) [17] | Tag `v4.1.0` (`e221b56`) | Maintained | Apache-2.0 | JVM service | Event logs | Yes (U3 covers its API) | Web UI and REST API |
| Azure Synapse and Fabric extended History Server, Fabric Spark Advisor [19][20][21] | Documentation | Maintained | Proprietary | Hosted | Platform's own event data | On-platform only | Diagnosis tab, advice API |
| Databricks query performance insights and Spark UI guide [22][23] | Documentation | Maintained | Proprietary | Hosted | Query profile and Spark UI | On-platform only | Insights in query history and profiles |
| AWS Apache Spark troubleshooting and optimisation agents [24][25] | Documentation | Maintained | Proprietary | Hosted LLM agent behind a remote MCP server | Persistent UI, History Server, Glue Studio Spark UI, logs in S3 or CloudWatch | No (reads cloud resources) | Root cause, recommended settings, code fixes |

Repository status, stars and push dates come from the GitHub API on 30 December 2026 [26]. Six of the fourteen open-source or source-available tools were created in 2026 and have between 0 and 14 stars; none of them existed when the brief was written.

## 2. Per-tool notes

These notes give, for each tool, what it computes, with the exact formula or threshold where the source shows one, and its known weaknesses. Paths are relative to each repository root at the pinned commit.

### Sparklens

Sparklens replays listener events into job, stage, executor and host "time spans", then runs a fixed set of analysers [1]:

* **Driver versus executor time.** Jobs are grouped by the job property `spark.sql.execution.id` (`QuboleJobListener.scala` L225 to L228), and groups are split where one job ends before the next starts (`helper/JobOverlapHelper.scala` L61 to L84). Job time is the sum over groups of `max(end) - min(start)` (L52 to L55). Driver time is `app duration - job time` (`analyzer/EfficiencyStatisticsAnalyzer.scala` L80).
* **Critical path.** For each job, the longest path from the highest stage ID back through `parentStageIDs`, weighting each stage by the **maximum task `executorRunTime`** in it (`timespan/JobTimeSpan.scala` L53 to L83). Summed over groups using the largest job per group (`JobOverlapHelper.scala` L57 to L59). "Minimum possible time" is `driver time + critical path` (`EfficiencyStatisticsAnalyzer.scala` L93).
* **Perfect parallelism.** `driver time + Σ executorRunTime / total cores` (L77, L94).
* **Core-hours.** Total cores is `max concurrent executors × cores of the last executor in a hash map` (`common/AppContext.scala` L72 to L111). Available core-ms is `cores × app duration`; used is `Σ executorRunTime` of completed jobs; wasted is the difference (`EfficiencyStatisticsAnalyzer.scala` L47 to L104).
* **Per-stage table.** `PRatio = tasks / total cores`; `TaskSkew = max task executorRunTime / median`, where the median is the element at index `n / 2` (upper middle); `TaskStageSkew = max task time / stage duration`; `OIRatio = (output + shuffle write) / (input + shuffle read)`; shuffle write %, fetch wait % and GC % of `executorRunTime`, converting shuffle write time from nanoseconds (`analyzer/StageSkewAnalyzer.scala` L149 to L186).
* **Executor-count simulation.** For 10, 20, 50, 80, 100, 110, 120, 150, 200, 300, 400 and 500% of the observed executor count, a priority-queue scheduler replays each stage's task `executorRunTime` values on `executors × cores` slots in DAG order and adds driver time (`analyzer/ExecutorWallclockAnalyzer.scala` L38 to L57; `scheduler/CompletionEstimator.scala` L234 to L246; `scheduler/PQParallelStageScheduler.scala` L66 to L71). It prints the model error against the real duration (L86 to L121).

Weaknesses:

* Stage state is keyed by stage ID only, so retried stage attempts merge (`QuboleJobListener.scala` L113).
* Failed, killed and speculative attempts all enter `taskExecutionTimes` and the totals, since only a null metrics object is skipped (L98).
* Task "duration" is `executorRunTime`, not wall time, so scheduling and deserialisation vanish from the model (`timespan/StageTimeSpan.scala` L51 to L61).
* Output is not deterministic: missing executor ends fall back to `System.currentTimeMillis()` (`AppContext.scala` L79), and the simulations run on a thread pool with 2-minute and 60-second timeouts that drop results under load (`ExecutorWallclockAnalyzer.scala` L45 to L74, L98).
* The simulation assumes homogeneous executors and ignores AQE, failures and locality. Its own report warns that "Model error could be large when auto-scaling is enabled" (L117).
* Arithmetic uses `Float` percentages and integer division.

### Dr. Elephant

Dr. Elephant's Spark support is five heuristics, each mapping a ratio onto five severities (NONE, LOW, MODERATE, SEVERE, CRITICAL) with `value >= threshold` comparisons (`app/com/linkedin/drelephant/analysis/Severity.java` L150 to L165) [2]:

* **Stage metrics.** Stage failure rate `failed / (completed + failed)` and per-stage task failure rate `failed / (complete + failed)`, both with thresholds 0.1, 0.3, 0.5 and 0.5. Average executor runtime per stage is `stage executorRunTime / spark.executor.instances`, with thresholds 15, 30, 45 and 60 minutes (`spark/heuristics/StagesHeuristic.scala` L103 to L116, L137 to L140, L186 to L196).
* **Job metrics.** Job failure rate and per-job task failure rate, thresholds 0.1, 0.3, 0.5 and 0.5 (`JobsHeuristic.scala` L86 to L91).
* **Executor metrics.** For storage memory, task time, input, shuffle read and shuffle write, the max-to-median ratio across executors is graded at 10^0.125 (about 1.334), 10^0.25 (about 1.778), 10^0.5 (about 3.162) and 10. Distributions with a maximum below 100 MB or 5 minutes are ignored (`ExecutorsHeuristic.scala` L131 to L141, L198 to L210).
* **Executor GC.** `Σ executor totalGCTime / Σ executor totalDuration`, graded ascending at 0.08, 0.1, 0.15 and 0.2 ("increase the executor memory") and descending at 0.05, 0.04, 0.03 and 0.01 ("asked for more executor memory than required") (`ExecutorGcHeuristic.scala` L80 to L86, L96 to L115).
* **Configuration.** Executor and driver memory graded from 10 GB, cores from 4, overhead from 2 GB; a serializer other than Kryo is MODERATE; dynamic allocation without the external shuffle service is SEVERE (`ConfigurationHeuristic.scala` L132 to L133, L154 to L156, L215 to L258).
* **Resource accounting.** Allocated MB-seconds is `instances × executor memory × app duration`; used is `executor memory × Σ executor task time`; wasted is `allocated - used × 1.5` when positive (`spark/SparkMetricsAggregator.scala` L59 to L98, L123).

Weaknesses: the thresholds encode one company's 2016 cluster policy, the GC "too low" rule infers over-provisioning from a ratio, the 50% buffer is arbitrary, and the whole system needs a web server, MySQL and a polled History Server.

### Delight

The open-source part is a listener that streams events to a hosted backend; all analysis was closed-source and has gone with the service [3]. The public design described a summary of "CPU uptime" against summed task time, executor core usage broken into categories over time, peak memory per executor split into JVM, Python and other processes, and recommendations such as raising `spark.sql.shuffle.partitions` when the default 200 is below the core count [4]. The memory breakdown came from `/proc` sampling in the agent (`common/.../metrics/memory/MemoryMetricsGetter.scala`), which no event log contains.

### DataFlint OSS

DataFlint computes alerts in its UI from History Server REST data, including stage quantiles requested as `withSummaries=true&quantiles=0.0,0.1,...,1.0` (`spark-ui/src/services/SparkApi.tsx` L107) [5]. Index 5 is the median and index 10 the maximum. The alerts, all in `spark-ui/src/reducers/`:

* **Partition skew.** `max executorRunTime > 5,000 ms`, `median ≠ 0` and `max / median > 10` (`MetricsReducer.ts` L28 to L29, L119 to L135).
* **Small tasks.** More than 5,000 tasks and median `executorRunTime` below 500 ms; suggests a tenth of the tasks (`Alerts/SmallTasksAlert.ts` L9 to L11, L39 to L42).
* **Wasted cores.** Idle core rate above 50%, where idle is `100 - 100 × Σ executor task time / Σ (executor lifetime × max tasks)` (`Alerts/WastedCoresAlertsReducer.ts` L3, L12; `StatusReducer.ts` L95 to L124; `ExecutorsReducer.ts` L30 to L33).
* **Executor memory.** Peak heap use above 95% suggests 20% more memory; below 70% suggests peak plus 20% and "save $$$" (`Alerts/MemoryAlertsReducer.ts` L5 to L11, L38, L59).
* **SQL input and output.** Average file read or written below 3 MiB with more than 100 files; ideal file size 128 MiB (`Alerts/MemorySQLInputOutputAlerts.ts` L4 to L12, L28 to L32, L71 to L75).
* **Joins and plans.** Broadcast above 1 GiB; sort-merge joins where the small side is below 10 MiB, or below 100 MiB against more than 10 GiB, and so on; cross joins scanning more than 10^10 rows; filter conditions longer than 1,000 characters; Delta scans without partition or clustering filters; maximum partition above 5 GiB; Iceberg rewrites (`Alerts/BroadcastTooLargeAlert.ts` L4, L14; `JoinToBroadcastAlert.ts` L36 to L43; `LargeCrossJoinScanAlert.ts` L7; `LongFilterConditions.ts` L3, L9; `FullScanAlert.ts` L53 to L99; `MaxPartitionToBigAlert.ts` L9, L61 to L80; `IcebergReplacesReducer.ts` L4 to L8).

Weaknesses: it inherits the History Server's quantile method (below), works in floating point, needs the plugin installed in both driver and History Server, and some alerts depend on DataFlint's own listener events (`spark-plugin/plugin/.../listener/model.scala`), which Bloodpipe would see as unknown events.

### sparkMeasure

sparkMeasure registers listeners and aggregates either stage or task metrics over a measured interval [6]:

* **Stage aggregation.** Over stages with `submissionTime >= begin` and `completionTime <= end`, it sums about 25 counters (run time, CPU time, deserialise time and CPU, result serialisation, GC, fetch wait, shuffle write time, spill, records and bytes for input, output, shuffle read local and remote, remote-to-disk, shuffle write) and takes `max(resultSize)`; `elapsedTime = max(completion) - min(submission)` (`StageMetrics.scala` L66 to L110, L241 to L256).
* **Average active tasks.** `Σ executorRunTime / elapsedTime`, rounded half up to one decimal (L145 to L154).
* **Source.** `StageInfo.taskMetrics` on stage completion, with CPU and shuffle write time converted from nanoseconds (`StageInfoRecorderListener.scala` L54 to L75).

Weaknesses: live only, so it needs code or configuration in the application; it sums `peakExecutionMemory` across stages (L88), which has no physical meaning; and stage attempts are not distinguished in the aggregate.

### Sync Computing `spark_log_parser`

The parser turns raw logs into a compact JSON for Sync's hosted tuner and computes no findings [7]. Two input behaviours are worth noting:

* **Databricks rollover.** It reads the first line of every file; a `DBCEventLoggingListenerMetadata` record supplies `Rollover Number` and `SparkContext Id`. Files are sorted by rollover number, must share one context ID, must start at 0, and a gap or duplicate is an error (`spark_log_parser/eventlog.py` L34 to L63, L82 to L100).
* **Archive limits.** At most 100 entries and 50 GB expanded (`loaders/__init__.py` L29 to L31).

It treats a missing application end, job end or stage completion as a validation exception (`parsing_models/validation_event_data.py` L20 to L70), so a damaged log yields nothing.

### SparkDoctor

SparkDoctor is the closest existing tool to Bloodpipe's `analyse`: a local CLI that reads event logs and emits evidence-backed findings [8]. Its documented rules (`docs/detections.md`):

* **Population.** Successful attempts only, deduplicated by task index within the **highest** stage attempt ID; failed attempts feed retry waste only; duration detectors stay silent when any selected task lacks a duration (L3 to L7, L54).
* **Task duration skew.** At least 10 tasks and `max ≥ 3 × mean` (L62 to L67; `TaskDurationSkewDetector.java` L12 to L13, L47).
* **Shuffle partition skew.** At least 10 shuffle-reading tasks, `max > 5 × median` and `max > 256 MiB` (L79 to L95; `ShufflePartitionSkewPolicy.java` L6 to L8). These match Spark AQE's `skewedPartitionFactor` of 5.0 and `skewedPartitionThresholdInBytes` of 256 MB [18].
* **Oversized partitions.** p95 shuffle read at least 256 MiB, or max at least 2 GiB (L97 to L123).
* **Low shuffle parallelism.** At least 1 GiB shuffle read over at most 7 tasks (L125 to L149).
* **Spill pressure.** Disk spill at least 256 MiB or memory spill at least 1 GiB per stage; "high" from 1 GiB disk or 512 MiB on one task (L151 to L177).
* **Spill skew.** Memory: `max > 5 × median > 0` and `max > 256 MiB`; disk: same with 128 MiB (L179 to L209).
* **Tiny tasks.** At least 100 tasks, mean at most 500 ms, p95 at most 1,000 ms (L211 to L229).
* **Retry waste.** At least 3 failed attempts totalling at least 30 s; "high" from 5 minutes (L231 to L251).
* **Heavy speculation.** At least 3 speculative successes and at least 20% of completed tasks (L253 to L274).
* **Executor or host imbalance.** One worker has at least 75% of successful task time and at least 50% of tasks (L276 to L294).
* **SQL plan rules.** At least 4 `Exchange` nodes; repeated normalised subtrees of at least 3 nodes; repeated `Exchange`-rooted subtrees as "possible missed reuse", labelled low confidence (L296 to L373).

Weaknesses: needs Java 17; uses the mean rather than the median for duration skew, so one huge task shifts its own baseline; selects only the highest stage attempt, so earlier attempts' successful work disappears from the metrics; rolling files are ordered by a filename regex (`parser/EventLogReader.java` L24, L93 to L94); reports print application names, IDs, SQL descriptions and hosts.

### Sparklint

Sparklint replays events into a core-usage time series [9]. Idle time is `time until first task + idle time since first task`, where the second term is the time spent at zero running tasks; core utilisation is `Σ utilised core time / Σ allocated core time` (`analyzer/SparklintStateAnalyzer.scala` L57 to L84). It also shows task locality distribution and per-pool usage. Its `CompressedState` buckets the series, so totals are approximate.

### trace-analysis

These 2015 scripts model "what if" speedups: replace stragglers with the median, assume perfect parallelism, or remove disk, network, GC or compute time from each task, then re-simulate stage completion (`job.py` L293 to L586) [11]. They also split task time into scheduler delay, shuffle read wait, compute and GC. The author deprecated them because the Spark UI's event timeline now shows the same breakdown.

### Spark UI and History Server

Two Spark behaviours matter for any reimplementation [17]:

* **Scheduler delay** is `max(0, duration - executorRunTime - executorDeserializeTime - resultSerializationTime - gettingResultTime)` (`core/.../status/AppStatusUtils.scala` L45 to L54).
* **Stage task quantiles** count only tasks with non-negative `executorRunTime`, which excludes failed and killed attempts, and pick the element at index `min(floor(q × count), count - 1)` with no interpolation (`AppStatusStore.scala` L265 to L281, L350). The History Server's median of an even sample is therefore the upper middle value, unlike Bloodpipe's mean of the two middle values (brief section 11). `analyse` should keep its exact definition; `api` must reproduce Spark's. U3 owns the second point.

### The 2026 event-log CLIs

Besides SparkDoctor, five small tools appeared in 2026 [12][13][14][15][16]. Their distinct ideas:

* **SparkForensics** pairs stages across two runs without stage IDs: SQL executions align by a longest-common-subsequence over call site, description and normalised plan structure (pairs need a score of at least 0.55, and at least half the smaller run must pair); stages pair inside each execution by an exact key and a structural key, with the mapping and its confidence reported. It also gates CI on budgets such as maximum runtime and skew [12].
* **Spark Sentinel** raises `SKEW001` when `max ≥ 5 × median` and `max - median ≥ 30 s`, labels it data skew when the slow task read at least 3 times the median bytes, and suppresses it when the slow task belongs to a uniformly slow first wave of `total cores` tasks, treating that as JVM warm-up (`src/spark_sentinel/rules/skew.py` L24 to L29, L56 to L57, L72 to L94) [13].
* **spark-eventlog-insights** splits wall time into time with at least one task running and "driver-only" time, which it further splits into no job running and a job running with no task (`spark_eventlog_insights/analysis/time.py` L28 to L38, L117 to L119); it flags a driver-bound run at 30% driver-only time (`analysis/findings.py` L25) [14].
* **spark-skew-doctor** classifies a slow stage as key skew, straggler, spill or too few tasks, using the slow task's time ratio and bytes ratio against the median [15].
* **Ballast** reports "drag", `slowest task - median task`, as a conservative lower bound on time lost, with `straggler` at `max ≥ 4 × median` over at least 8 tasks and `data_skew` when the slow task also read at least 4 times the median shuffle bytes [16].

### Vendor advisors

Platform advisors run on the vendor's own data and cannot be run offline:

* **Azure Synapse, HDInsight and Fabric extended History Server.** The graph tab marks data skew at `task read > 2 × stage mean` and `> 10 MB`, and time skew at `task time > 2 × mean` and `> 2 minutes`. The Diagnosis tab defaults to `> 3 × mean` and `> 10 MB` for data skew, and `> 3 × mean` and `> 30 s` for time skew. Its executor usage graph plots allocated, running, idle and maximum executors from executor add and remove events. It counts 1 MB as 1,000,000 bytes [19].
* **Fabric Spark Advisor.** Returns `DataSkew`, `TimeSkew` and `TaskError` objects with the share of skewed tasks, max and mean, and "Pearson's Second Coefficient of Skewness", which is `3 × (mean - median) / standard deviation` [20][21].
* **Databricks.** The Spark UI guide calls a stage possibly skewed when its maximum task duration exceeds the 75th percentile by 50% or more [23]. Query performance insights name `DATA_SKEW`, `DATA_SPILL`, `DATA_FILE_SIZE`, `EXPLODING_JOIN` and others, ranked by "estimated effect on total task duration", with Genie Code rewriting the query [22]. No thresholds are published.
* **AWS.** The troubleshooting agent (failed runs) and optimisation agent (successful runs on EMR Serverless and Glue) read the History Server or persistent UI, logs and configuration, apply "deterministic rules" plus an LLM and a knowledge base, and return a root cause or recommended settings. Glue Spark UI parsing is limited to 512 MB logs, or 1 GB rolling [24][25]. No rules or thresholds are published.

## 3. Capability catalogue

This section lists every distinct capability found, merged across tools. For each, "fields" names the event-log fields it needs (Spark `JsonProtocol` names), "offline" says whether an event log alone suffices, and "fit" checks it against the brief's four rules: **exact** counters, **no invented root cause**, **visible uncertainty**, and **privacy** (section 13).

The matrix summarises the catalogue; details follow it:

| ID | Capability | Tools | Offline | Fits the brief |
|---|---|---|---|---|
| C01 | Wall-time split: task-busy, job without tasks, no job | Sparklens, Sparklint, eventlog-insights, Delight | Yes | Yes, as an exact interval union |
| C02 | Aggregated counter dictionary and average active tasks | sparkMeasure, Sparklens, History Server | Yes | Yes, except summed peak memory |
| C03 | Task-time composition: GC, fetch wait, shuffle write, CPU, scheduler delay | Sparklens, trace-analysis, Delight, Spark UI, Dr. Elephant | Yes | Yes, as separate ratios, never stacked |
| C04 | Duration tail ratio per stage | Almost all | Yes | Already in the brief (`LONG_TASK_TAIL`) |
| C05 | Bytes ratio of the slowest task | Sentinel, skew-doctor, Ballast, Fabric | Yes | Evidence yes; cause label no |
| C06 | Shuffle partition size tail and oversized partitions | SparkDoctor, DataFlint | Yes | Yes |
| C07 | Spill totals, per-task tails and spill skew | SparkDoctor, Databricks, Sentinel, Ballast | Yes | Yes |
| C08 | Failure, retry and speculation waste | Dr. Elephant, SparkDoctor, Fabric | Yes | Counts and durations yes; severities no |
| C09 | Cores, idle core time, parallelism ratio, tiny tasks | Sparklens, DataFlint, Sparklint, SparkDoctor, Sentinel, Delight, Synapse | Yes | Yes, with lifetime caveats |
| C10 | Executor and host imbalance | SparkDoctor, Dr. Elephant | Yes | Executor ordinals only; no hosts |
| C11 | Critical-path lower bound | Sparklens | Yes | Only as a labelled model |
| C12 | Executor-count what-if simulation | Sparklens, trace-analysis | Yes | No |
| C13 | Perfect-parallelism and no-straggler bounds | Sparklens, trace-analysis, Ballast (drag) | Yes | Drag yes; the rest only as a labelled model |
| C14 | Resource-waste and cost accounting | Dr. Elephant, DataFlint, Sparklens | Partly | Core-ms yes; MB-seconds with buffers and cost no |
| C15 | Configuration audit with thresholds | Dr. Elephant, Sentinel, DataFlint | Yes | No |
| C16 | Executor memory utilisation | DataFlint, Delight, sparkMeasure | Only if `spark.eventLog.logStageExecutorMetrics` was on | Deferred |
| C17 | SQL-plan and SQL-metric findings | DataFlint, SparkDoctor, Sentinel, Databricks | Yes, with SQL events | Numbers only; no plan text in `analyse` |
| C18 | Cross-run stage mapping | SparkForensics | Yes | Later, with mapping and confidence exposed |
| C19 | Regression budgets for CI | SparkForensics, Sentinel, skew-doctor, Ballast | Yes | Extend `check` deliberately |
| C20 | Compressed, rolling and vendor input | Sync, SparkDoctor, Sentinel | Yes | Yes (slice 002) |
| C21 | Completeness validation | Sync, SparkDoctor | Yes | Bloodpipe's partial status is already stronger |
| C22 | Graded severities | Dr. Elephant, SparkDoctor, Sentinel | Yes | No |
| C23 | LLM root cause, code and configuration fixes | AWS, Databricks, Fabric, DataFlint commercial | No | No |
| C24 | Distribution summaries and skewness coefficients | History Server, SparkDoctor, Dr. Elephant, Fabric | Yes | Exact order statistics yes; Pearson no |
| C25 | Timelines and visual drill-down | Sparklint, Delight, Synapse, trace-analysis | Yes | Slice 006 only, as text |

### C01 · Wall-time split

* **Formula.** `busy_ms` is the length of the union of task intervals `[Launch Time, Finish Time]`; `driver_only_ms = runtime_ms - busy_ms`, split into `no_job_ms` (outside the union of job intervals) and `job_without_task_ms` (inside a job, no task running). Sparklens' variant groups jobs by SQL execution ID and can go wrong when jobs overlap; Sparklint's "idle time" is the same quantity as `driver_only_ms`.
* **Fields.** Application start and end `Timestamp`; job `Submission Time` and `Completion Time`; task `Task Info.Launch Time` and `Finish Time`.
* **Fit.** Exact integer interval arithmetic, no cause attached. Bloodpipe already has `stage_covered_ms` in `diff --summary`; this refines it from stage intervals to task intervals and answers "was the cluster doing anything?", which section 12's candidate C needs.

### C02 · Aggregated counter dictionary

* **Formula.** Sums over measured terminal attempts of every `Task Metrics` counter sparkMeasure lists, plus `Output Metrics.Bytes Written`, `Records Read`, `Shuffle Records Written`, `Executor CPU Time` (nanoseconds) and `Shuffle Write Time` (nanoseconds). Average active tasks is `Σ executor_run_ms / stage-covered ms`.
* **Fields.** `SparkListenerTaskEnd.Task Metrics`.
* **Fit.** Exact, with brief section 11's null and sample-count rules applied per counter. Do not copy sparkMeasure's summed `peakExecutionMemory`; Bloodpipe's maximum is correct. Use stage-covered time, not sparkMeasure's `max(completion) - min(submission)`, as the denominator, so idle gaps between stages do not dilute it.

### C03 · Task-time composition

* **Formula.** Per stage attempt: `jvm_gc_ms / executor_run_ms`, `fetch_wait_ms / executor_run_ms`, `shuffle_write_ns / 10^6 / executor_run_ms`, `executor_cpu_ns / 10^6 / executor_run_ms`, and summed scheduler delay using Spark's formula (section 2).
* **Fields.** `JVM GC Time`, `Shuffle Read Metrics.Fetch Wait Time`, `Shuffle Write Metrics.Shuffle Write Time`, `Executor CPU Time`, `Executor Deserialize Time`, `Result Serialization Time`, `Task Info.Getting Result Time`, task duration.
* **Fit.** Exact as ratios of sums, with nanosecond fields kept as exact integers until the final ratio. The parts overlap (GC happens inside run time, CPU time includes some fetch handling), so they must be shown as separate ratios with their denominators, never as a breakdown summing to 100%. Delight's stacked "CPU usage by category" breaks this rule.

### C04 · Duration tail ratio

The thresholds across tools differ widely, which is the strongest argument for publishing the ratio, sample size and baseline rather than a verdict:

| Tool | Statistic | Fires when |
|---|---|---|
| Bloodpipe (brief section 11) | Exact median, wall duration, one successful attempt per index | At least 8 samples, `max ≥ 3 × median` and `max - median ≥ 1,000 ms` |
| Sparklens | Upper-middle median of `executorRunTime`, all attempts | Reported, no threshold |
| DataFlint | History Server quantiles of `executorRunTime` | `max > 5 s` and `max / median > 10` |
| SparkDoctor | Mean of wall duration | At least 10 tasks and `max ≥ 3 × mean` |
| Spark Sentinel | Median | `max ≥ 5 × median` and `max - median ≥ 30 s`, unless a slow first wave |
| Ballast | Median | At least 8 tasks and `max ≥ 4 × median` |
| spark-eventlog-insights | Median | `max ≥ 5 × median` and stage at least 30 s |
| Synapse and Fabric Diagnosis | Mean | `task > 3 × mean` and `> 30 s` |
| Databricks Spark UI guide | 75th percentile | `max ≥ 1.5 × p75` |

Bloodpipe's rule is already the strictest about population (successful, deduplicated, wall time) and arithmetic (exact median). Ballast's "drag" (`max - median`) is the absolute part of Bloodpipe's rule and costs nothing to emit as evidence.

### C05 · Bytes ratio of the slowest task

* **Formula.** For the slowest eligible task, `(input bytes + shuffle read bytes) / median of the same over eligible tasks`.
* **Fields.** `Input Metrics.Bytes Read`, `Shuffle Read Metrics.Local Bytes Read`, `Remote Bytes Read`.
* **Fit.** As evidence, yes: it tells the reader whether the slow task also read more data. The labels "key skew" and "straggler" assert a cause that the log cannot prove (a slow task reading even data can still be data-dependent CPU work), so Bloodpipe must not emit them. Spark Sentinel's first-wave suppression is a cause inference too and should not be copied.

### C06 · Shuffle partition size tail

* **Formula.** Per stage attempt with at least 10 shuffle-reading eligible tasks: `max shuffle read > 5 × median` and `max > 256 MiB`, matching Spark AQE's skew-join defaults [18]. Oversized partitions: p95 at least 256 MiB or max at least 2 GiB.
* **Fields.** Shuffle read counters per task.
* **Fit.** Exact, and the thresholds are Spark's own published defaults rather than invented ones, which makes them defensible.

### C07 · Spill

* **Formula.** Bloodpipe raises `DISK_SPILL` on any disk spill. SparkDoctor adds per-stage magnitude thresholds and per-task spill skew (`max > 5 × median > 0` and an absolute floor).
* **Fields.** `Disk Bytes Spilled`, `Memory Bytes Spilled`.
* **Fit.** Yes. Per-task maximum and median spill are useful evidence for the existing finding. Magnitude thresholds such as 256 MiB are arbitrary and add nothing to a finding that already reports the bytes.

### C08 · Failure, retry and speculation waste

* **Formula.** Count and summed wall duration and `executor_run_ms` of failed and killed attempts per stage attempt; speculative attempts and the share that won.
* **Fields.** `Task End Reason.Reason`, `Task Info.Speculative`, `Launch Time`, `Finish Time`, `Executor Run Time`.
* **Fit.** Exact. Dr. Elephant's failure-rate severities and SparkDoctor's 30-second floor are policy, not measurement. Bloodpipe already counts failed and speculative attempts; adding their summed time to `FAILED_ATTEMPTS` evidence answers "how much did retries cost?" without a threshold.

### C09 · Cores and idle core time

* **Formula.** Core-ms available is `Σ over executors of Total Cores × (removed or application end - added)`; core-ms busy is `Σ task wall duration` (DataFlint) or `Σ executor_run_ms` (Sparklens); idle share is `1 - busy / available`. Maximum concurrent cores comes from a sweep over add and remove events. Parallelism ratio is `stage tasks / maximum concurrent cores`. Tiny tasks: DataFlint uses more than 5,000 tasks with median under 500 ms; SparkDoctor uses at least 100 tasks with mean at most 500 ms and p95 at most 1,000 ms.
* **Fields.** `SparkListenerExecutorAdded.Timestamp` and `Executor Info.Total Cores`, `SparkListenerExecutorRemoved.Timestamp`, task intervals. Executor IDs are needed only as keys.
* **Fit.** Exact integer arithmetic if two caveats are visible: an executor with no removal is closed at application end and counted, and the driver's own cores in local mode appear as executor `driver`. Sparklens' "max executors × cores of the last executor" is wrong under heterogeneous or dynamic executors and must not be copied. Wall duration rather than run time is the honest numerator for "occupied".

### C10 · Executor imbalance

* **Formula.** SparkDoctor: one executor holds at least 75% of a stage's successful task time and at least 50% of its tasks. Dr. Elephant: max-to-median ratio of per-executor totals.
* **Fit.** Host names are excluded by section 13. Executor IDs can be replaced by ordinals in first-seen order. Low priority: it needs per-executor state that no other capability needs.

### C11 · Critical-path lower bound

* **Formula.** Per job, the longest path through the stage DAG, weighting each stage by its longest task; summed over serial job groups, plus time outside jobs.
* **Fields.** `SparkListenerJobStart.Stage Infos[].Parent IDs` and task durations.
* **Fit.** It is a model, not a measurement: it ignores scheduling, deserialisation, shuffle fetch and the fact that the longest task of a parent need not gate every child. Sparklens weights by `executorRunTime` and merges attempts. Acceptable only as a separately labelled model with a published validation error.

### C12 · Executor-count simulation

Sparklens' simulator is its most distinctive feature and the hardest to defend. It assumes homogeneous cores, no failures, no AQE replanning, no data locality, and task times that do not change with concurrency; its own report warns of large model error. It is also the one capability that most directly produces "guaranteed savings" language, which the brief forbids.

### C13 · Bounds and drag

* **Formula.** Perfect parallelism is `outside-job time + Σ executor_run_ms / cores`; trace-analysis replaces stragglers with the median and re-simulates; Ballast's drag is `max - median` per stage.
* **Fit.** Drag is an exact difference of two observed durations and belongs in `LONG_TASK_TAIL` evidence. The other two are models (C11).

### C14 · Resource and cost accounting

Core-ms (C09) is exact. Dr. Elephant's MB-seconds with a 50% buffer and DataFlint's DCU and GiB-hours mix configured memory with observed time and an arbitrary allowance. Cost estimates are out of scope in brief section 2.

### C15 · Configuration audit

Dr. Elephant grades executor memory, cores and serializer against LinkedIn's thresholds; DataFlint recommends new `spark.executor.memory` values. These are prescriptions, not observations. Bloodpipe's settings allowlist and `SETTINGS_CHANGED` already cover the defensible part: show the value and flag a change between runs.

### C16 · Executor memory utilisation

Peak JVM and off-heap memory per executor reach the event log only when `spark.eventLog.logStageExecutorMetrics` is set, which defaults to false in Spark 4.1 [18]. Delight's Python memory split needs live `/proc` sampling. Not available in the logs Bloodpipe will usually see.

### C17 · SQL-plan and SQL-metric findings

* **Formula.** Numeric examples: average file size read or written (`bytes / files`, DataFlint flags under 3 MiB with more than 100 files), broadcast size, cross-join scanned rows, count of `Exchange` operators per execution (SparkDoctor flags at least 4).
* **Fields.** `SparkListenerSQLExecutionStart.sparkPlanInfo`, `SparkListenerSQLAdaptiveExecutionUpdate`, `SparkListenerDriverAccumUpdates`, task `Accumulables`.
* **Fit.** Numbers and operator counts are fine; plan text, table names, filter expressions and SQL descriptions must not appear in `analyse`, `diff` or `check`. The `api` mode must already answer the History Server's SQL endpoints (U3), so the projection work is shared.

### C18 · Cross-run stage mapping

SparkForensics shows a workable design: align SQL executions first, then stages within them, by normalised plan structure, and report the mapping, its score and what stayed unmatched. Brief section 7 forbids implicit matching in v1 and requires any future mapping to "expose its mapping and confidence", which this design does. For privacy, Bloodpipe would fingerprint normalised plans with a keyed hash and print only the hash and the score. A plain hash of a short query can be reversed by guessing, so the key should be random per invocation.

### C19 · CI budgets

SparkForensics and Sentinel fail a build on breached budgets (runtime, skew, spill, failure rate); Ballast and skew-doctor exit 1 on any skew. Bloodpipe's `check` is deliberately runtime-only in v1 with an explicit comparability assertion. Exiting non-zero on any detected skew, as Ballast does, turns an observation into a policy nobody chose and should not be copied.

### C20 · Input formats

* **Sync** orders Databricks rollover files by `Rollover Number` from the first record and refuses mixed `SparkContext Id`, gaps and duplicates. That is a concrete, evidence-based answer to brief section 10's "explicit recogniser" for Databricks rollover.
* **SparkDoctor** detects codecs by file extension; Sentinel lacks LZ4, LZF and Snappy.
* **Fit.** Bloodpipe should detect by signature, as section 10 already requires, and treat Sync's rules as the minimum for Databricks.

### C21 · Completeness

Sync aborts on a missing job end or stage completion; SparkDoctor keeps going and silences duration detectors when a sample is incomplete. Bloodpipe's partial status with located warnings already does better than both, and no change is needed.

### C22 · Graded severities

Five-level severities rank arbitrary thresholds as if they measured harm. Bloodpipe's findings are binary observations with evidence; ranking stays by measured duration.

### C23 · LLM advisors

AWS, Databricks, Fabric and DataFlint's commercial product attach an LLM to the evidence to name root causes and write fixes. An embedded LLM is out of scope (brief section 2). The useful role for Bloodpipe is to be the exact, local evidence source such an agent reads, which is the brief's agent workflow.

### C24 · Distribution summaries

* **Exact order statistics.** p50, p95 and max per metric are what every tool uses. Bloodpipe can compute them exactly from its sorted spill runs (ADR 0004).
* **Pearson's second coefficient** (Fabric) needs a standard deviation, which needs square roots and floating point. It is also hard to read, so reject it.
* **History Server quantiles** use floor indexing (section 2) and must be reproduced only in `api`.

### C25 · Timelines

Executor and task timelines (Sparklint, Delight, Synapse, trace-analysis) are visual. Slice 006's TUI could show a text core-occupancy strip from C09's data; nothing else is needed before then.

## 4. Recommendation

The U0 runs show that agents answer simple questions most cheaply through the History Server API, which they already know. Bloodpipe's own commands win only where one call replaces many: cross-stage aggregates, interval unions, and findings that would otherwise need a `taskList` call per stage. The capabilities below are chosen on that test, and on the brief's four rules.

### Adopt

The table lists what to reimplement, in which slice, and what Blood adds:

| Priority | Capability | Slice | What Bloodpipe adds over the existing tools |
|---|---|---|---|
| 1 | **C01 wall-time split**: `busy_ms`, `no_job_ms`, `job_without_task_ms` in `analyse` and their deltas in `diff` | 003 | Exact integer interval union over sorted spill runs, so it stays bounded at 10 million tasks; eventlog-insights does it in Python floats and Sparklens with a job-grouping heuristic. Answers section 12's candidate C directly. |
| 2 | **C02 counter dictionary**: project every `Task Metrics` counter, including nanosecond fields as exact integers | 001 (projection, needed by `api` anyway); 003 (exposed in `analyse`) | The `api` mode must already return these counters in History Server stage data, so the projection is sunk cost. Exact checked sums with per-counter sample counts, where sparkMeasure is live-only and sums peak memory. |
| 3 | **C03 task-time composition** as evidence ratios with explicit denominators: GC, fetch wait, shuffle write, CPU, summed scheduler delay | 003 | Exact rational arithmetic rounded once, nanosecond units handled without float conversion, and no stacked percentages. |
| 4 | **C04 plus C05 and C13 drag**: add `drag_ms` (`max - median`), p95, and the slowest task's bytes ratio to `LONG_TASK_TAIL` evidence | 003 | Exact median on the correct population; bytes ratio as evidence with no "key skew" or "straggler" label. |
| 5 | **C06 shuffle read tail**: a `SHUFFLE_READ_TAIL` finding at Spark's AQE defaults (at least 10 readers, `max > 5 × median`, `max > 256 MiB`) | 003 | Thresholds traceable to Spark's own configuration rather than invented; exact per-task medians. |
| 6 | **C07 spill tails**: per-task max and median disk and memory spill in `DISK_SPILL` evidence | 003 | No magnitude threshold; the bytes are the evidence. |
| 7 | **C08 retry cost**: summed duration and run time of failed and killed attempts in `FAILED_ATTEMPTS` evidence; speculative winners in `tasks` | 003 | Every terminal attempt counted once under section 10's identity rules; SparkDoctor drops all but the highest stage attempt. |
| 8 | **C20 input rules**: Databricks rollover by `Rollover Number` and one `SparkContext Id`, starting at 0, no gaps or duplicates; signature-based codec detection | 002 | Streaming, bounded decoding of Zstandard, LZ4 and Snappy framing with no JVM; refusal rather than guessing on ambiguous order. |
| 9 | **C09 capacity and idle cores**: executor core-ms available, task-busy core-ms, idle share, maximum concurrent cores, parallelism ratio per stage, and a `TINY_TASKS` observation | New slice 007 (capacity), after 004 | Exact sweep over executor events with visible caveats for unclosed executors and local mode; executor IDs never printed. Needs fixtures with dynamic allocation, which slice 004's captures can provide. |
| 10 | **C19 metric budgets**: allow `check` to take explicit limits on spill, failed attempts and stage-covered time, under the same comparability and completeness rules as runtime | 005, as a proposed accepted change to section 7 | Same exit semantics and inconclusive rules as the runtime policy; no default thresholds. |
| 11 | **C17 SQL numbers**: per-execution operator counts, file counts and sizes, broadcast sizes, with no plan text | New slice 008 (SQL metrics), after U3 lands the `api` SQL endpoints | Reuses the `api` SQL projection; numbers only in `analyse`, text only in `api` and `serve`. |
| 12 | **C18 stage mapping** in `diff`, reporting mapping, score and unmatched stages, using keyed hashes of normalised plans | New slice 009 (mapping), after 005 and 008 | Deterministic alignment with exposed confidence, as section 7 demands. Study SparkForensics' public documentation only. |

Three notes on the table:

* **Section 6 schema.** Rows 1 to 7 add result fields and evidence keys. Under section 6 they are optional additions for a minor version, but each needs a JSON Schema update, golden fixtures and `--help` text, and the help text was 80% of agent input in the second U0 run. Keep new fields out of `--summary` unless a task in U1 needs them.
* **Section 11 rules.** Every new ratio follows section 11: null when a counter is missing, sample counts published, findings carry the report's coverage state.
* **Oracle.** OR1's reference reducer needs each new formula before Bloodpipe implements it, so expected values are not derived from Bloodpipe.

### Defer behind a gate

Sparklens' critical path (C11) and the bounds in C13, other than drag, are models. If the owner wants them, put them in a new slice 010 with a separate `model` object in the JSON, never mixed with measurements, and a gate fixed before any run: on FX1 captures re-run at several executor counts, the predicted bound must hold (never above the observed runtime) on every capture. Executor-memory utilisation (C16) waits until a fixture with `spark.eventLog.logStageExecutorMetrics=true` exists.

### Reject

These capabilities should not be built, for the reasons given:

* **Executor-count simulation (C12).** It produces savings estimates the brief forbids, rests on assumptions the log cannot check, and Sparklens' own output warns of large error. Rejected unless a later gate shows a validated error bound on real captures.
* **Severity grades and policy thresholds (C22, C15, parts of C07 and C08).** Dr. Elephant's executor-memory and cores thresholds, its GC "ratio low" over-provisioning inference, DataFlint's memory recommendations and SparkDoctor's magnitude floors encode someone else's cluster policy.
* **Cost and waste accounting beyond core-ms (C14).** MB-seconds with a 50% buffer, DCU and GiB-hours mix configured memory with observed time; cost is out of scope.
* **Cause labels (C05).** "Key skew", "straggler", "JVM warm-up" and "slow node" are root-cause claims. Keep the ratios that motivate them.
* **Pearson's skewness coefficient (C24).** Not exact, not readable, and adds nothing to p50, p95 and max.
* **LLM advice (C23).** Out of scope; Bloodpipe supplies the evidence.
* **Live instrumentation.** sparkMeasure, Sparklint's live mode, DataFlint's live tab and Delight's `/proc` memory sampling need code inside the running application. Bloodpipe is offline by design.
* **Exit non-zero on any finding (C19 as Ballast does it).** A finding is an observation; only an explicit `check` policy may fail a build.

### Where existing tools are already good enough

These tools do their job well, so Bloodpipe should not compete with them:

* **sparkMeasure** for measuring a block of code inside a live session or notebook. It is maintained, simple and correct for that purpose.
* **DataFlint** for exploring SQL plans and node-level metrics visually inside a History Server. Bloodpipe's `serve` lets existing History Server clients work, but the UI pages are out of scope.
* **Platform advisors** on Databricks serverless and SQL warehouses, where no event log exists (`docs/research/log-availability.md`).
* **SparkDoctor** for offline SQL-plan inspection, including repeated subtrees, when a JVM is acceptable.

Bloodpipe's case rests on what none of these combine: History Server API answers without Java, byte-identical deterministic JSON, exact integer arithmetic with published sample counts, bounded memory on rolling Zstandard and ZIP input, sanitised reports, and `diff` and `check` with explicit comparability. Six new event-log CLIs appeared in 2026 alone, so these differentiators, not finding count, should decide scope.

# Citations

1. Qubole, "sparklens", GitHub repository, commit `7f2ea4bac91eff4435923881c263e6d42caa0949`, committed 21 August 2021. https://github.com/qubole/sparklens. Accessed 30 December 2026.
2. LinkedIn, "dr-elephant", GitHub repository, commit `916c25d5845f534ec2648fe17d978cd48a8bd284`, committed 9 April 2020. https://github.com/linkedin/dr-elephant. Accessed 30 December 2026.
3. Data Mechanics, "delight", GitHub repository (archived), commit `de7d5412dc32bb0df35ffe3a2e344e2278bf0d36`, committed 31 May 2024. https://github.com/datamechanics/delight. Accessed 30 December 2026.
4. J.-Y. Stephan, "Data Mechanics Delight: We're building a better Spark UI", Data Mechanics blog, 23 June 2020, Internet Archive capture of 28 January 2022. https://web.archive.org/web/20220128085554/https://www.datamechanics.co/blog-post/building-a-better-spark-ui-data-mechanics-delight. Accessed 30 December 2026. The live domain no longer hosts this content.
5. DataFlint, "spark" (DataFlint OSS), GitHub repository, commit `111862460cf88eb0a85d7bee18597d980818379e`, committed 25 May 2026. https://github.com/dataflint/spark. Accessed 30 December 2026.
6. L. Canali, "sparkMeasure", GitHub repository, commit `9359fcec5d99f45f60fb1e1119d4c6c5ae5fd0eb`, committed 30 December 2026. https://github.com/LucaCanali/sparkMeasure. Accessed 30 December 2026.
7. Sync Computing, "spark_log_parser", GitHub repository, commit `798e2c2e09e80c5390226d5eb173772d55239cfa`, committed 9 November 2023. https://github.com/synccomputingcode/spark_log_parser. Accessed 30 December 2026.
8. khodosko, "sparkDoctor", GitHub repository, commit `6705f29b55140b4eac7e72fa72a2205857ac85c5`, committed 20 August 2026. https://github.com/khodosko/sparkDoctor. Accessed 30 December 2026.
9. superbobry, "sparklint" (fork of `groupon/sparklint`), GitHub repository, branch `develop`, commit `e86b74726d69ed64a58d73ca2328f4ccc49d03a4`, committed 10 March 2017. https://github.com/superbobry/sparklint. Accessed 30 December 2026. The upstream `https://github.com/groupon/sparklint` returned "Not Found" from the GitHub API on the same date.
10. Scaladex, "groupon / sparklint 1.0.12". https://index.scala-lang.org/groupon/sparklint. Accessed 30 December 2026.
11. K. Ousterhout, "trace-analysis", GitHub repository, commit `a20a1ac8dc2f93d881b22095ab43d2209923e52b`, committed 19 May 2018; no licence file. https://github.com/kayousterhout/trace-analysis. Accessed 30 December 2026.
12. shuffle-works, "sparkforensics", GitHub repository, commit `45267855d26ca8e945c0308fb99fb60d0d61f159`, committed 22 December 2026; licence FSL-1.1-MIT; documentation read: `docs-site/user-guide/run-comparison/how-stages-are-matched.md` and `README.md`. https://github.com/shuffle-works/sparkforensics. Accessed 30 December 2026.
13. r4otxrhs3, "spark-sentinel", GitHub repository, commit `64befb3972f6f76f4d40df9f74ff8923bd87d188`, committed 25 November 2026. https://github.com/r4otxrhs3/spark-sentinel. Accessed 30 December 2026.
14. V. Pereira, "spark-eventlog-insights", GitHub repository, commit `31c2874090078793e0b13459a7723107a5aa5871`, committed 28 December 2026. https://github.com/vinpereira/spark-eventlog-insights. Accessed 30 December 2026.
15. S. R. Julakanti, "spark-skew-doctor", GitHub repository, commit `8d8d0e13434fa069ad4189a531fba014a59669bc`, committed 19 August 2026; README only. https://github.com/sivananda1995/spark-skew-doctor. Accessed 30 December 2026.
16. P. Kasindala, "Ballast", GitHub repository, commit `7d50c7fb43f223e3520fa02d0fdedc346684a18c`, committed 8 July 2026; README only. https://github.com/PrasannakumarKasindala/Ballast. Accessed 30 December 2026.
17. Apache Software Foundation, Apache Spark, tag `v4.1.0` (commit `e221b56be7b6d9e48e107fc4d1cf0c15f02700f8`): `core/src/main/scala/org/apache/spark/status/AppStatusUtils.scala`, `core/src/main/scala/org/apache/spark/status/AppStatusStore.scala` and `core/src/main/scala/org/apache/spark/util/JsonProtocol.scala`. https://github.com/apache/spark/tree/v4.1.0. Accessed 30 December 2026.
18. Apache Software Foundation, Apache Spark 4.1.0 documentation sources: `docs/configuration.md` (`spark.eventLog.logStageExecutorMetrics`, default `false`) and `docs/sql-performance-tuning.md` (`spark.sql.adaptive.skewJoin.skewedPartitionFactor` 5.0, `skewedPartitionThresholdInBytes` 256MB), tag `v4.1.0`. https://github.com/apache/spark/tree/v4.1.0/docs. Accessed 30 December 2026.
19. Microsoft, "Use extended Apache Spark history server to debug and diagnose Apache Spark applications", Azure Synapse Analytics documentation, last updated 23 July 2024. https://learn.microsoft.com/en-us/azure/synapse-analytics/spark/apache-spark-history-server. Accessed 30 December 2026.
20. Microsoft, "Spark advisor API", Microsoft Fabric documentation, last updated 10 September 2025. https://learn.microsoft.com/en-us/fabric/data-engineering/spark-advisor-api. Accessed 30 December 2026.
21. Microsoft, "Apache Spark advisor for real-time advice on notebooks", Microsoft Fabric documentation, last updated 24 April 2026. https://learn.microsoft.com/en-us/fabric/data-engineering/spark-advisor-introduction. Accessed 30 December 2026.
22. Databricks, "Query performance insights", Databricks on AWS documentation, last updated 15 December 2026. https://docs.databricks.com/aws/en/sql/user/queries/performance-insights. Accessed 30 December 2026.
23. Databricks, "Skew and spill", Databricks on AWS documentation, last updated 23 December 2026. https://docs.databricks.com/aws/en/optimizations/spark-ui-guide/long-spark-stage-page. Accessed 30 December 2026.
24. Amazon Web Services, "Spark Troubleshooting and Optimization Agents", Amazon EMR Release Guide (no date shown). https://docs.aws.amazon.com/emr/latest/ReleaseGuide/spark-troubleshoot.html. Accessed 30 December 2026.
25. Amazon Web Services, "Troubleshooting features and capabilities", Amazon EMR Release Guide (no date shown). https://docs.aws.amazon.com/emr/latest/ReleaseGuide/spark-troubleshooting-features.html. Accessed 30 December 2026.
26. GitHub REST API, `GET /repos/{owner}/{repo}` for each repository above (fields `archived`, `license`, `created_at`, `pushed_at`, `stargazers_count`). https://docs.github.com/en/rest/repos/repos. Queried 30 December 2026.
