# Code registry additions, slice 003

This file lists the codes slice 003 adds to the one finite registry of brief section 10. Slice 001a's registry (`specs/001-analyse-plain-log/contracts/registry.md`) stays canonical for every code it lists, with its effect, exit, message and detection order; nothing there changes except the `USAGE` message, which now names the command (below). `tests/contract/test_registry.py` parses both files and fails if Bloodpipe emits a code that neither lists, or if `report/registry.blood` disagrees with either. Adding a code is a schema minor change (001a research R14).

## Comparison reasons

These appear in `result.reasons` of a `diff` document, sorted in byte order without repeats (spec CMP-06). They are facts about the two inputs, not warnings, and never change the exit code. A partial side is shown by the status `inconclusive` and by each delta's `PARTIAL_INPUT` reason, never in `reasons` (brief section 7).

| Code | Sets comparability to `changed` | When | Meaning |
| --- | --- | --- | --- |
| `WORKLOAD_UNVERIFIED` | No | Every `diff`. | `Equal workloads are not established by the logs; data, environment, warm-up and correctness need external checks.` |
| `INPUT_BYTES_CHANGED` | Yes | Both `metrics.input_bytes` totals are non-null and differ. | `The measured input bytes differ between the runs.` |
| `INPUT_UNKNOWN` | No | Either `metrics.input_bytes` total is null. | `The measured input bytes are unavailable for at least one run.` |
| `VERSION_CHANGED` | Yes | Both `source.spark_version` values are non-null and differ. | `The runs used different Spark versions.` |
| `VERSION_UNKNOWN` | No | Either `source.spark_version` is null. | `The Spark version is unknown for at least one run.` |
| `SOURCE_CHANGED` | Yes | The `source.family` values differ. | `The logs come from different source families.` |
| `SETTINGS_CHANGED` | Yes | At least one allowlisted setting is non-null on both sides and the values differ in meaning: sizes as bytes in Spark's binary units, booleans ignoring case, plain numbers by exact value, different kinds always differing (spec CMP-07; brief accepted change of 31 December 2026). Each such setting is listed in `result.settings_changes` with both written values. | `An allowlisted performance setting differs between the runs.` |

The meanings are the fixed text `diff --help` prints; text mode prints the codes only, on its `Reasons:` line.

## Delta reasons

These appear in `result.deltas.<key>.reason`. Exactly one applies, the first in this table's order (spec CMP-04); null means a defined difference with no caveat. The meanings are the fixed text `diff --help` prints.

| Code | Effect on the delta | When | Meaning |
| --- | --- | --- | --- |
| `PARTIAL_INPUT` | `absolute` and `percent` null; `before` and `after` kept. | Either side is partial. | `At least one run is partial, so no difference was computed.` |
| `MISSING_METRIC` | `absolute` and `percent` null; the available operand kept. | Either operand is null. | `A value is unavailable for at least one run.` |
| `UNTIMED_INTERVALS` | Numbers kept; the figure is inexact because intervals were left out (a lower bound for `stage_covered_ms` and `busy_ms`, an upper bound for `outside_stages_ms`, `idle_ms` and `no_job_ms`, and of unknown direction for `job_without_task_ms`). | A wall-time key whose union left out an untimed interval on either side (data-model.md `Delta`; escalation E3). | `Untimed intervals were left out, so the figure is inexact.` |
| `ZERO_BASELINE` | `absolute` kept; `percent` null. | `before` is `"0"`. | `The baseline value is zero, so no percentage is defined.` |

`UNTIMED_INTERVALS` with a zero baseline keeps `UNTIMED_INTERVALS` as its reason, and `percent` is still null, because `percent` is null whenever `before` is `"0"`.

## Findings

| Code | Evidence | Rule |
| --- | --- | --- |
| `SHUFFLE_READ_TAIL` | `readers`, `median_shuffle_read_bytes`, `max_shuffle_read_bytes`, `ratio`, `largest_task_id` | Spec FND-04; data-model.md `Finding evidence`. Thresholds are Spark's adaptive execution skew defaults, `spark.sql.adaptive.skewJoin.skewedPartitionFactor` 5.0 and `skewedPartitionThresholdInBytes` 256MB (268,435,456 bytes), from `docs/sql-performance-tuning.md` and `SQLConf.scala` at tag `v4.1.0`. |

The evidence added to `LONG_TASK_TAIL`, `DISK_SPILL` and `FAILED_ATTEMPTS` is listed in data-model.md. Findings remain observations, never causes (brief section 11): no evidence field, text sentence or help line names a cause such as skew, a straggler or a slow host.

## Errors in `diff`

`diff` uses 001a's error codes, exits and messages unchanged, with three differences:

- The error object carries `side`: `baseline` or `candidate` for a code raised while reading that input, null for `USAGE` and for an `INTERNAL_ERROR` outside either side (spec CMP-11).
- In text mode the stderr line is `bloodpipe: <side>: CODE: message` (for example `bloodpipe: candidate: TRUNCATED_RECORD: The last record is truncated.`), and `bloodpipe: CODE: message` when the side is null.
- With `--strict`, a partial-marking warning becomes an error with that warning's code, its fixed meaning as the message, and its side; the baseline's detection order (001a) is exhausted before the candidate is opened.

`OUTPUT_FAILED` and `INTERRUPTED` behave as in 001a: stderr only, exits 1 and 130.

## `USAGE` message

001a's message names `analyse`. The message now names the command whose line was invalid:

| Command | Message |
| --- | --- |
| `analyse` | `The command line is not valid. Run 'bloodpipe analyse --help' for usage.` (unchanged) |
| `diff` | `The command line is not valid. Run 'bloodpipe diff --help' for usage.` |
| `api` | `The command line is not valid. Run 'bloodpipe api --help' for usage.` (slice 001b) |
| `serve` | `The command line is not valid. Run 'bloodpipe serve --help' for usage.` (slice 001c) |
| `tui` | `The command line is not valid. Run 'bloodpipe tui --help' for usage.` (slice 006) |
| `demo` | `The command line is not valid. Run 'bloodpipe demo --help' for usage.` (DEMO1) |

This table is the one home of each command's `USAGE` message; a later command adds its row here, not to its own feature's "Additional kinds and messages" table. A message for a different cause stays with its feature, such as `api`'s refusal of an undecodable request target in `specs/001b-api/contracts/registry.md`.

## Warnings in `diff`

Warnings are 001a's codes with 001a's effects. In a `diff` document each group's `side` is `baseline` or `candidate`, and its `segment` and `line` locate the first occurrence within that side's input. A partial-marking warning on either side makes the status `inconclusive` (exit 4) instead of `partial`.

## Statuses

`diff` uses `complete`, `inconclusive` and `error`. `analyse` keeps `complete`, `partial` and `error`. `breach` belongs to `check` (slice 005).
