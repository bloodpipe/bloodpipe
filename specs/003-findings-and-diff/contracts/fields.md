# JSON field dictionary, slice 003

This file extends slice 001a's dictionary (`specs/001-analyse-plain-log/contracts/fields.md`), whose conventions, types, units and expansion rule apply, with two extensions: the schema walker also follows the `then` and `else` branches of the 1.1 schema's `if` on `command`, so each command's shapes are compared separately; and it follows every entry of a plain `allOf` (one without `if`), as in `diff_analysis`, so `result.baseline.*` and `result.candidate.*` expand to the `analysis` paths. It adds the new `analyse` rows, which `analyse --help` prints after 001a's rows of the same section in the places shown, and the `diff` rows, which `diff --help` prints. `tests/contract/test_fields.py` fails if the help output, the two dictionaries and the 1.1 schema disagree.

New units: `ns` (nanoseconds), and `half` after `ms` or `bytes` means the exact string may end in `.5` (an exact median).

New expansion placeholders: `<counter>` expands to the 27 keys of `result.counters` in order; `<delta>` to the 15 keys of `result.deltas` in order; `<metric delta>` to the eight metric keys among them; `<analyse result path>` to every path of 001a's "Full result" section and of this file's "Full result additions", with the leading `result.` removed.

## Envelope changes

| Path | Type | Unit | Meaning |
| --- | --- | --- | --- |
| `schema_version` | string | text | `1.2` in this build. |
| `command` | string | enum | `analyse` or `diff`. |
| `status` | string | enum | `complete`, `partial` (analyse) or `inconclusive` (diff), or `error`. |
| `warnings[].side` | string | enum | `input` (analyse), or `baseline` or `candidate` (diff). |
| `error.side` | string? | enum | Diff only: `baseline` or `candidate` for an error raised while reading that input; null for a usage error or an internal error outside either side. |

## Full result additions (`analyse`; printed in the places listed below the table)

| Path | Type | Unit | Meaning |
| --- | --- | --- | --- |
| `result.findings[].code` | string | enum | `DISK_SPILL`, `FAILED_ATTEMPTS`, `LONG_TASK_TAIL` or `SHUFFLE_READ_TAIL` (replaces 001a's row). |
| `result.findings[].evidence.drag_ms` | string | ms half | `LONG_TASK_TAIL`: longest minus median winner duration. |
| `result.findings[].evidence.p95_ms` | string | ms | `LONG_TASK_TAIL`: nearest-rank 95th percentile winner duration. |
| `result.findings[].evidence.slowest_read_bytes` | string? | bytes | `LONG_TASK_TAIL`: input plus shuffle bytes read by the slowest winner; null if any winner lacks a counter. |
| `result.findings[].evidence.median_read_bytes` | string? | bytes half | `LONG_TASK_TAIL`: median of the same over the winners. |
| `result.findings[].evidence.read_ratio` | string? | ratio | `LONG_TASK_TAIL`: slowest read bytes divided by the median; null when the median is 0. |
| `result.findings[].evidence.memory_spill_bytes` | string? | bytes | `DISK_SPILL`: the stage attempt's memory spill total. |
| `result.findings[].evidence.max_task_disk_spill_bytes` | string | bytes | `DISK_SPILL`: largest disk spill of one measured attempt. |
| `result.findings[].evidence.median_task_disk_spill_bytes` | string | bytes half | `DISK_SPILL`: median disk spill over the measured attempts. |
| `result.findings[].evidence.max_task_memory_spill_bytes` | string? | bytes | `DISK_SPILL`: largest memory spill of one measured attempt. |
| `result.findings[].evidence.median_task_memory_spill_bytes` | string? | bytes half | `DISK_SPILL`: median memory spill over the measured attempts. |
| `result.findings[].evidence.killed_count` | integer | count | `FAILED_ATTEMPTS`: killed attempts. |
| `result.findings[].evidence.failed_duration_ms` | string? | ms | `FAILED_ATTEMPTS`: summed duration of the failed attempts; null if any is untimed. |
| `result.findings[].evidence.failed_executor_run_ms` | string? | ms | `FAILED_ATTEMPTS`: summed executor run time of the measured failed attempts. |
| `result.findings[].evidence.killed_duration_ms` | string? | ms | `FAILED_ATTEMPTS`: summed duration of the killed attempts; null if none or any is untimed. |
| `result.findings[].evidence.killed_executor_run_ms` | string? | ms | `FAILED_ATTEMPTS`: summed executor run time of the measured killed attempts. |
| `result.findings[].evidence.readers` | integer | count | `SHUFFLE_READ_TAIL`: winners compared. |
| `result.findings[].evidence.median_shuffle_read_bytes` | string | bytes half | `SHUFFLE_READ_TAIL`: median shuffle read of the winners. |
| `result.findings[].evidence.max_shuffle_read_bytes` | string | bytes | `SHUFFLE_READ_TAIL`: largest shuffle read of one winner; above 5 times the median and above 268435456. |
| `result.findings[].evidence.ratio` | string? | ratio | `LONG_TASK_TAIL`: max over median duration. `SHUFFLE_READ_TAIL`: max over median shuffle read; null when the median is 0 (replaces 001a's row). |
| `result.findings[].evidence.largest_task_id` | string | id | `SHUFFLE_READ_TAIL`: the winner with the largest shuffle read. |
| `result.stages[].task_time.gc_ratio` | string? | ratio | JVM GC time over executor run time, this stage attempt; null if either sum is incomplete or run time is 0. |
| `result.stages[].task_time.fetch_wait_ratio` | string? | ratio | Shuffle fetch wait time over executor run time; same null rule. |
| `result.stages[].task_time.shuffle_write_ratio` | string? | ratio | Shuffle write time (ns, divided by 1,000,000) over executor run time; same null rule. |
| `result.stages[].task_time.cpu_ratio` | string? | ratio | Executor CPU time (ns, divided by 1,000,000) over executor run time; same null rule. The four ratios overlap and never sum to a whole. |
| `result.stages[].task_time.scheduler_delay_ms` | string? | ms | Summed scheduler delay, Spark's formula; null unless every measured attempt has its inputs. |
| `result.wall_time.stage_covered_ms` | string? | ms | Union of stage attempt intervals within the application; never a sum. |
| `result.wall_time.outside_stages_ms` | string? | ms | `runtime_ms` minus `stage_covered_ms`. |
| `result.wall_time.busy_ms` | string? | ms | Union of task attempt intervals, every outcome. |
| `result.wall_time.idle_ms` | string? | ms | `runtime_ms` minus `busy_ms`. |
| `result.wall_time.job_without_task_ms` | string? | ms | Time inside a job with no task running. |
| `result.wall_time.no_job_ms` | string? | ms | Time with no job and no task running. |
| `result.wall_time.untimed_stage_attempts` | integer | count | Stage attempts left out of `stage_covered_ms`; above 0 makes it a lower bound. |
| `result.wall_time.untimed_task_attempts` | integer | count | Task attempts left out of `busy_ms`; above 0 makes it a lower bound. |
| `result.wall_time.untimed_jobs` | integer | count | Jobs left out of the job union. |
| `result.task_time.gc_ratio` | string? | ratio | As in stage rows, for the application. |
| `result.task_time.fetch_wait_ratio` | string? | ratio | As in stage rows, for the application. |
| `result.task_time.shuffle_write_ratio` | string? | ratio | As in stage rows, for the application. |
| `result.task_time.cpu_ratio` | string? | ratio | As in stage rows, for the application. |
| `result.task_time.scheduler_delay_ms` | string? | ms | As in stage rows, for the application. |
| `result.counters.executor_deserialize_ms` | string? | ms | Sum of `Executor Deserialize Time` over measured attempts; null if any lacks it. |
| `result.counters.executor_deserialize_cpu_ns` | string? | ns | Sum of `Executor Deserialize CPU Time`; same null rule. |
| `result.counters.executor_cpu_ns` | string? | ns | Sum of `Executor CPU Time`; same null rule. |
| `result.counters.result_size_bytes` | string? | bytes | Sum of `Result Size`; same null rule. |
| `result.counters.result_serialization_ms` | string? | ms | Sum of `Result Serialization Time`; same null rule. |
| `result.counters.max_task_peak_on_heap_execution_bytes` | string? | bytes | Largest `Peak On Heap Execution Memory`; null for Spark 3.5 logs. |
| `result.counters.max_task_peak_off_heap_execution_bytes` | string? | bytes | Largest `Peak Off Heap Execution Memory`; null for Spark 3.5 logs. |
| `result.counters.shuffle_remote_blocks_fetched` | string? | count | Sum of `Remote Blocks Fetched`. |
| `result.counters.shuffle_local_blocks_fetched` | string? | count | Sum of `Local Blocks Fetched`. |
| `result.counters.shuffle_fetch_wait_ms` | string? | ms | Sum of `Fetch Wait Time`. |
| `result.counters.shuffle_remote_bytes_read_to_disk` | string? | bytes | Sum of `Remote Bytes Read To Disk`, a subset of remote shuffle bytes read. |
| `result.counters.shuffle_records_read` | string? | count | Sum of `Total Records Read`. |
| `result.counters.shuffle_remote_requests_ms` | string? | ms | Sum of `Remote Requests Duration`. |
| `result.counters.push_corrupt_merged_block_chunks` | string? | count | Sum of `Corrupt Merged Block Chunks`. |
| `result.counters.push_merged_fetch_fallback_count` | string? | count | Sum of `Merged Fetch Fallback Count`. |
| `result.counters.push_merged_remote_blocks_fetched` | string? | count | Sum of `Merged Remote Blocks Fetched`. |
| `result.counters.push_merged_local_blocks_fetched` | string? | count | Sum of `Merged Local Blocks Fetched`. |
| `result.counters.push_merged_remote_chunks_fetched` | string? | count | Sum of `Merged Remote Chunks Fetched`. |
| `result.counters.push_merged_local_chunks_fetched` | string? | count | Sum of `Merged Local Chunks Fetched`. |
| `result.counters.push_merged_remote_bytes_read` | string? | bytes | Sum of `Merged Remote Bytes Read`. |
| `result.counters.push_merged_local_bytes_read` | string? | bytes | Sum of `Merged Local Bytes Read`. |
| `result.counters.push_merged_remote_requests_ms` | string? | ms | Sum of `Merged Remote Requests Duration`. |
| `result.counters.shuffle_write_time_ns` | string? | ns | Sum of `Shuffle Write Time`. |
| `result.counters.shuffle_records_written` | string? | count | Sum of `Shuffle Records Written`. |
| `result.counters.input_records_read` | string? | count | Sum of `Input Metrics.Records Read`. |
| `result.counters.output_bytes_written` | string? | bytes | Sum of `Output Metrics.Bytes Written`. |
| `result.counters.output_records_written` | string? | count | Sum of `Output Metrics.Records Written`. |
| `result.counter_samples.<counter>` | integer | count | For each counter above, the measured attempts that carried it. |

The two rows marked "replaces 001a's row" take the place of 001a's rows with the same path; every other row is new. `analyse --help` prints the evidence rows after 001a's evidence rows, the stage `task_time` rows after 001a's `result.stages[].slowest_tasks[].speculative`, and the `wall_time`, `task_time`, `counters` and `counter_samples` rows after `result.findings[].evidence.*`.

## `diff` full result

| Path | Type | Unit | Meaning |
| --- | --- | --- | --- |
| `result.baseline` | object | - | The baseline's full analyse result with at most five stage rows. |
| `result.baseline.<analyse result path>` | as in analyse | as in analyse | Every field `bloodpipe analyse --help` lists under `result.`, for the baseline. |
| `result.candidate` | object | - | The candidate's full analyse result with at most five stage rows. |
| `result.candidate.<analyse result path>` | as in analyse | as in analyse | Every field `bloodpipe analyse --help` lists under `result.`, for the candidate. |
| `result.comparability` | string | enum | `unverified` or `changed`. |
| `result.reasons` | array | enum | Comparison reason codes, sorted, without repeats. |
| `result.settings_changes` | array | - | Allowlisted settings whose values differ in meaning (sizes as bytes, booleans ignoring case, numbers exactly), in allowlist order; empty when none. |
| `result.settings_changes[].setting` | string | enum | The setting's key, one of the 11 allowlisted keys. |
| `result.settings_changes[].before` | string | text | The baseline's value as written. |
| `result.settings_changes[].after` | string | text | The candidate's value as written. |
| `result.deltas.<delta>.before` | string? | ms or bytes | The baseline's value. |
| `result.deltas.<delta>.after` | string? | ms or bytes | The candidate's value. |
| `result.deltas.<delta>.absolute` | string? | ms or bytes | Candidate minus baseline, signed; null under `PARTIAL_INPUT` or `MISSING_METRIC`. |
| `result.deltas.<delta>.percent` | string? | ratio | 100 times `absolute` over `before`, signed, two places; null when `before` is 0 or `absolute` is null. |
| `result.deltas.<delta>.reason` | string? | enum | `PARTIAL_INPUT`, `MISSING_METRIC`, `UNTIMED_INTERVALS`, `ZERO_BASELINE` or null. |

`<delta>` is, in order: `runtime_ms`, `executor_run_ms`, `jvm_gc_ms`, `input_bytes`, `shuffle_read_bytes`, `shuffle_write_bytes`, `disk_spill_bytes`, `memory_spill_bytes`, `max_task_peak_execution_bytes`, `stage_covered_ms`, `outside_stages_ms`, `busy_ms`, `idle_ms`, `job_without_task_ms`, `no_job_ms`.

## `diff` summary result (`--summary`)

| Path | Type | Unit | Meaning |
| --- | --- | --- | --- |
| `result.comparability` | string | enum | As in the full result. |
| `result.reasons` | array | enum | As in the full result. |
| `result.runtime_ms.<key>` | as in deltas | as in deltas | The runtime delta: `before`, `after`, `absolute`, `percent`, `reason`. |
| `result.stage_covered_ms.<key>` | as in deltas | as in deltas | The stage-covered delta. |
| `result.outside_stages_ms.<key>` | as in deltas | as in deltas | The outside-stages delta. |
| `result.deltas.<metric delta>.<key>` | as in deltas | as in deltas | Only the metric deltas whose `absolute` is not 0 or whose reason is `MISSING_METRIC`; empty under `PARTIAL_INPUT`. |
| `result.baseline.status` | string | enum | `complete` or `partial`. |
| `result.baseline.longest_stages` | array | - | Up to three stage attempts, ranked as in analyse. |
| `result.baseline.longest_stages[].stage_id` | string | id | Stage ID. |
| `result.baseline.longest_stages[].attempt_id` | string | id | Stage attempt ID. |
| `result.baseline.longest_stages[].outcome` | string | enum | As in analyse. |
| `result.baseline.longest_stages[].duration_ms` | string? | ms | As in analyse. |
| `result.baseline.longest_stages[].findings` | array | enum | Finding codes of this stage attempt, in code order. |
| `result.baseline.finding_count` | integer | count | All findings of the baseline, including any beyond 50. |
| `result.baseline.warning_counts.<code>` | integer | count | Occurrences per warning code, only codes present, in code order. |
| `result.candidate.<key>` | as baseline | as baseline | The same fields for the candidate. |

`<key>` under a delta expands to `before`, `after`, `absolute`, `percent` and `reason`; under `result.candidate` it expands to the baseline rows above.
