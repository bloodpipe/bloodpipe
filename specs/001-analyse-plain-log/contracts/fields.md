# JSON field dictionary, slice 001

This is the canonical list of every field in an `analyse` JSON document, with its type and unit, as the accepted change of 30 December 2026 (self-describing help, after U0) requires. `bloodpipe analyse --help` prints the table below, one field per line in the form `PATH  TYPE  UNIT  MEANING`, in this order. `tests/contract/test_fields.py` fails if the help output, this file and [report.schema.json](./report.schema.json) disagree: every schema leaf path must appear here and in the help, and nothing else may.

Types: `string` (an exact base-10 string unless the unit says otherwise), `integer`, `boolean`, `object`, `array`, each followed by `?` when it can be null. Units: `ms` (milliseconds), `bytes`, `count`, `id` (an identifier written as an exact string), `ratio` (a decimal string with two places), `enum` (one of the listed values), `text` (a validated short string), `-` (a container).

`[]` marks an array element; `<code>` marks a key that is a registry code.

**Expansion rule.** For comparison with the schema, each row expands to concrete paths: `<metric>` to the eight metric keys in `result.metrics` order; `<outcome>` to `success`, `failed`, `killed`, `other` and `speculative`; `<key>` to the keys of the object named before it in the full result (`coverage`, `jobs`, `tasks`) or, under `standout`, to the eight standout keys; `<code>` stands for the keys of a map. `tests/contract/test_fields.py` compares only two kinds of path, ignoring rows and schema nodes whose type is an object with fixed properties: **leaves** (strings, integers, booleans, nulls and their unions) and **arrays** (each array is one path, and if its items are objects their own leaves follow as `path[].key`; an array of scalars, such as `longest_stages[].findings`, is one path only). It walks the schema from the root through `properties`, `items`, `$ref`, `anyOf`, `oneOf` and the `then` branches of `allOf` (finding evidence), and treats an object with `additionalProperties` and no fixed properties (`finding_counts`, `warning_counts`) as the map leaf `path.<code>`. After expansion, the rows here and the schema's paths must be the same set, separately for the full and the summary view, and `analyse --help` must print the rows in this file's order, in four columns, unchanged.

**Keys containing dots.** Settings keys contain dots: the path `result.settings.spark.memory.fraction` names the key `spark.memory.fraction` inside `settings`. Each settings row gives the `jq` form in its meaning text, so the help's four columns stay intact.

## Envelope

| Path | Type | Unit | Meaning |
| --- | --- | --- | --- |
| `schema_version` | string | text | `1.2` in this build. |
| `tool_version` | string | text | The `bloodpipe --version` version. |
| `command` | string | enum | Always `analyse` in this build. |
| `status` | string | enum | `complete`, `partial` or `error`. |
| `result` | object? | - | The analysis; null on error. Its shape follows the view: full, `--summary` or `--fields`. |
| `warnings` | array | - | Warning groups; empty in the summary view and on error. |
| `warnings[].code` | string | enum | A registry warning code. |
| `warnings[].side` | string | enum | Always `input` in this build. |
| `warnings[].segment` | integer? | count | One-based ordinal of the file in read order; null when found at end of input. |
| `warnings[].line` | integer? | count | One-based line within that file; null for codes about a whole file and for conditions found at end of input. |
| `warnings[].count` | integer | count | Occurrences of the code. |
| `warnings_omitted` | integer | count | Warning groups not listed: beyond 50, or all of them in the summary view. |
| `error` | object? | - | Null unless `status` is `error`. |
| `error.code` | string | enum | A registry error code, or a partial-marking warning code under `--strict`. |
| `error.message` | string | text | The registry's fixed message. |

## Full result (default view; `--fields` returns a subset of its top-level keys)

| Path | Type | Unit | Meaning |
| --- | --- | --- | --- |
| `result.source.family` | string | enum | `spark`, `databricks_classic` (a Databricks metadata record with standard events) or `emr` (an `-amzn-` version tag). |
| `result.source.spark_version` | string? | text | The validated Spark version; null when absent or invalid. |
| `result.source.segments` | integer | count | Files read, 1 to 10,000. |
| `result.source.compacted` | boolean | - | True when the rolling log starts from a compacted file. |
| `result.settings.spark.memory.fraction` | string? | text | Allowlisted setting as written (a plain number, size or boolean); null when absent or not plain. In `jq`: `.result.settings["spark.memory.fraction"]`. |
| `result.settings.spark.memory.storageFraction` | string? | text | As above. In `jq`: `.result.settings["spark.memory.storageFraction"]`. |
| `result.settings.spark.sql.shuffle.partitions` | string? | text | As above. In `jq`: `.result.settings["spark.sql.shuffle.partitions"]`. |
| `result.settings.spark.default.parallelism` | string? | text | As above. In `jq`: `.result.settings["spark.default.parallelism"]`. |
| `result.settings.spark.executor.memory` | string? | text | As above; a size such as `4g`. In `jq`: `.result.settings["spark.executor.memory"]`. |
| `result.settings.spark.executor.cores` | string? | text | As above. In `jq`: `.result.settings["spark.executor.cores"]`. |
| `result.settings.spark.executor.instances` | string? | text | As above. In `jq`: `.result.settings["spark.executor.instances"]`. |
| `result.settings.spark.driver.memory` | string? | text | As above; a size. In `jq`: `.result.settings["spark.driver.memory"]`. |
| `result.settings.spark.speculation` | string? | text | As above; a boolean. In `jq`: `.result.settings["spark.speculation"]`. |
| `result.settings.spark.sql.adaptive.enabled` | string? | text | As above; a boolean. In `jq`: `.result.settings["spark.sql.adaptive.enabled"]`. |
| `result.settings.spark.dynamicAllocation.enabled` | string? | text | As above; a boolean. In `jq`: `.result.settings["spark.dynamicAllocation.enabled"]`. |
| `result.coverage.records` | integer | count | Nonblank physical lines, invalid ones included. |
| `result.coverage.ignored` | integer | count | Recognised events Bloodpipe does not use. |
| `result.coverage.invalid` | integer | count | Malformed, oversized, truncated or quarantined lines. |
| `result.coverage.unknown` | integer | count | Lines with an unrecognised event name. |
| `result.runtime_ms` | string? | ms | Application end minus start; null when either is missing or contradictory. |
| `result.jobs.succeeded` | integer | count | Jobs ending `JobSucceeded`. |
| `result.jobs.failed` | integer | count | Jobs ending `JobFailed`. |
| `result.jobs.unresolved` | integer | count | Jobs with no recognised end. |
| `result.tasks.success` | integer | count | Distinct terminal task attempts ending `Success`. |
| `result.tasks.failed` | integer | count | Attempts ending in a recognised failure. |
| `result.tasks.killed` | integer | count | Attempts ending `TaskKilled`. |
| `result.tasks.other` | integer | count | Attempts ending for any other reason. |
| `result.tasks.speculative` | integer | count | Terminal attempts whose `Speculative` flag is true, whatever their outcome; not part of the outcome counts above. |
| `result.metrics.executor_run_ms` | string? | ms | Sum of `Executor Run Time` over measured attempts; null if any measured attempt lacks it or none has it. |
| `result.metrics.jvm_gc_ms` | string? | ms | Sum of `JVM GC Time`; same null rule. |
| `result.metrics.input_bytes` | string? | bytes | Sum of `Input Metrics.Bytes Read`; same null rule. |
| `result.metrics.shuffle_read_bytes` | string? | bytes | Sum of local plus remote shuffle bytes read; same null rule. |
| `result.metrics.shuffle_write_bytes` | string? | bytes | Sum of `Shuffle Bytes Written`; same null rule. |
| `result.metrics.disk_spill_bytes` | string? | bytes | Sum of `Disk Bytes Spilled`; same null rule. |
| `result.metrics.memory_spill_bytes` | string? | bytes | Sum of `Memory Bytes Spilled`; same null rule. |
| `result.metrics.max_task_peak_execution_bytes` | string? | bytes | Largest `Peak Execution Memory`; same null rule. |
| `result.samples.<metric>` | integer | count | For each of the eight metric keys above, the measured attempts that carried the counter. |
| `result.unmeasured_attempts` | integer | count | Terminal attempts with no `Task Metrics`; counted in `tasks` but in no metric. |
| `result.stage_count` | integer | count | Stage attempts in the log. |
| `result.stages_omitted` | integer | count | Stage attempts not listed because of `--top`. |
| `result.stages` | array | - | Stage attempts, longest first, at most `--top`. |
| `result.stages[].stage_id` | string | id | Stage ID. |
| `result.stages[].attempt_id` | string | id | Stage attempt ID. |
| `result.stages[].outcome` | string | enum | `succeeded`, `failed` or `unresolved`. |
| `result.stages[].duration_ms` | string? | ms | Completion minus submission; null when untimed. |
| `result.stages[].tasks.<outcome>` | integer | count | As `result.tasks`, for this stage attempt, `speculative` included. |
| `result.stages[].metrics.<metric>` | string? | ms or bytes | As `result.metrics`, for this stage attempt. |
| `result.stages[].samples.<metric>` | integer | count | As `result.samples`, for this stage attempt. |
| `result.stages[].unmeasured_attempts` | integer | count | As `result.unmeasured_attempts`, for this stage attempt. |
| `result.stages[].duration_samples` | integer | count | Winning successful timed attempts, one per task index. |
| `result.stages[].median_ms` | string? | ms | Exact median of winner durations; may end in `.5`. |
| `result.stages[].max_ms` | string? | ms | Longest winner duration. |
| `result.stages[].slowest_tasks` | array | - | Up to five winners, longest first. |
| `result.stages[].slowest_tasks[].task_id` | string | id | Task ID. |
| `result.stages[].slowest_tasks[].index` | string? | id | Task index within the stage attempt. |
| `result.stages[].slowest_tasks[].attempt` | string? | id | Task attempt number. |
| `result.stages[].slowest_tasks[].duration_ms` | string | ms | Finish minus launch. |
| `result.stages[].slowest_tasks[].speculative` | boolean? | - | The attempt's `Speculative` flag. |
| `result.findings_omitted` | integer | count | Findings beyond 50. |
| `result.findings` | array | - | Findings, by stage, attempt and code. |
| `result.findings[].code` | string | enum | `DISK_SPILL`, `FAILED_ATTEMPTS` or `LONG_TASK_TAIL`. |
| `result.findings[].stage_id` | string | id | Stage ID. |
| `result.findings[].attempt_id` | string | id | Stage attempt ID. |
| `result.findings[].evidence.duration_samples` | integer | count | `LONG_TASK_TAIL`: winners measured. |
| `result.findings[].evidence.median_ms` | string | ms | `LONG_TASK_TAIL`: median winner duration. |
| `result.findings[].evidence.max_ms` | string | ms | `LONG_TASK_TAIL`: longest winner duration. |
| `result.findings[].evidence.ratio` | string | ratio | `LONG_TASK_TAIL`: max divided by median. |
| `result.findings[].evidence.slowest_task_id` | string | id | `LONG_TASK_TAIL`: the longest winner. |
| `result.findings[].evidence.disk_spill_bytes` | string | bytes | `DISK_SPILL`: the stage attempt's disk spill. |
| `result.findings[].evidence.measured_attempts` | integer | count | `DISK_SPILL`: attempts that measured disk spill. |
| `result.findings[].evidence.failed_count` | integer | count | `FAILED_ATTEMPTS`: failed attempts. |
| `result.findings[].evidence.total_attempts` | integer | count | `FAILED_ATTEMPTS`: all terminal attempts of the stage attempt. |

## Summary result (`--summary`)

| Path | Type | Unit | Meaning |
| --- | --- | --- | --- |
| `result.coverage.<key>` | integer | count | As in the full result. |
| `result.runtime_ms` | string? | ms | As in the full result. |
| `result.jobs.<key>` | integer | count | As in the full result. |
| `result.tasks.<key>` | integer | count | As in the full result, `speculative` included. |
| `result.unmeasured_attempts` | integer | count | As in the full result. |
| `result.metrics.<metric>` | string? | ms or bytes | As in the full result. |
| `result.stage_count` | integer | count | As in the full result. |
| `result.longest_stages` | array | - | Up to three stage attempts, ranked as `stages`. |
| `result.longest_stages[].stage_id` | string | id | Stage ID. |
| `result.longest_stages[].attempt_id` | string | id | Stage attempt ID. |
| `result.longest_stages[].outcome` | string | enum | As in `stages`. |
| `result.longest_stages[].duration_ms` | string? | ms | As in `stages`. |
| `result.longest_stages[].standout.<key>` | string or integer | bytes or count | Only the non-null, non-zero values among `input_bytes`, `shuffle_read_bytes`, `shuffle_write_bytes`, `disk_spill_bytes`, `memory_spill_bytes` (strings, bytes) and `failed`, `killed`, `speculative` (integers, count). |
| `result.longest_stages[].findings` | array | enum | Finding codes for this stage attempt, in code order. |
| `result.finding_counts.<code>` | integer | count | Findings per code, only codes present, in code order. |
| `result.warning_counts.<code>` | integer | count | Occurrences per warning code, only codes present, in code order. |
