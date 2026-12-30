# Code registry, slice 001

This is the one finite registry of codes that brief section 10 requires, for the build that ships slice 001. The schema types codes by pattern; `tests/contract/test_registry.py` parses the tables below and fails if Bloodpipe emits a code that is not here, or if `report/registry.blood` and this file disagree.

Later slices add rows (for example `COMPACTED_SOURCE`, `AMBIGUOUS_ORDER`, the section 7 reason codes); adding a code is a schema minor change.

## Errors

An error ends the run with status `error`, a null result, no warnings, and the fixed message below. In text mode the same code and message go to stderr as `bloodpipe: CODE: message`. Messages never contain a path, a value from the input, or system error text (brief sections 5 and 13).

| Code | Exit | When | Message |
| --- | --- | --- | --- |
| `USAGE` | 2 | The command line is invalid and JSON mode is recognised (spec CLI-02, CLI-06). | `The command line is not valid. Run 'bloodpipe analyse --help' for usage.` |
| `INPUT_NOT_FOUND` | 3 | The path does not exist. | `The input path does not exist.` |
| `INPUT_UNREADABLE` | 3 | The input cannot be opened or read (permissions, I/O error). | `The input cannot be read.` |
| `UNSUPPORTED_INPUT` | 3 | A directory, device, FIFO, socket or other non-regular file; `-`; a URL. | `The input must be one regular local file; directories, devices, standard input and URLs are not supported in this version.` |
| `UNSUPPORTED_FORMAT` | 3 | A JSON array or a pretty-printed multi-line JSON document. | `The input is not a JSON Lines Spark event log.` |
| `UNSUPPORTED_CODEC` | 3 | A Zstandard, gzip, LZ4, Snappy or LZF stream. | `Compressed event logs are not supported in this version; decompress the log first.` |
| `CODEC_CONFLICT` | 3 | The file name names a codec its content does not match. | `The file name and the content disagree about compression.` |
| `UNSUPPORTED_ARCHIVE` | 3 | A ZIP archive. | `Archives are not supported; extract the event log first.` |
| `NO_USABLE_EVENTS` | 3 | No valid used event other than `SparkListenerLogStart`. | `The input holds no usable Spark listener events.` |
| `MULTIPLE_APPLICATIONS` | 3 | Two application starts with different identities. | `The input holds more than one application; analyse one application attempt at a time.` |
| `AMBIGUOUS_APPLICATION` | 3 | A second, non-identical application start where either lacks an `App ID`. | `The input holds application starts that cannot be told apart.` |
| `RESOURCE_LIMIT` | 6 | A count, volume or storage ceiling is reached, or scratch storage runs out. | `A resource limit was reached; reduce the input or change the documented build limits.` |
| `ARITHMETIC_OVERFLOW` | 6 | A checked arithmetic operation overflowed. | `An exact counter exceeded its supported range.` |
| `INTERNAL_ERROR` | 1 | An unexpected internal failure. | `An unexpected internal error occurred.` |

With `--strict`, the first partial-marking warning below becomes an error with exit 3 and that warning's code; its message is the warning's meaning from the table below, which is also fixed text.

Two outcomes have no stdout document, so they appear only on stderr:

| Code | Exit | When | Stderr text |
| --- | --- | --- | --- |
| `OUTPUT_FAILED` | 1 | Writing to stdout failed, including a broken pipe. | `bloodpipe: OUTPUT_FAILED: The report could not be written.` |
| `INTERRUPTED` | 130 | SIGINT or SIGTERM arrived. | `bloodpipe: INTERRUPTED: Interrupted; no report was written.` |

A command this build lacks (`diff`, `check`, `tui`) exits 2 with `bloodpipe: 'NAME' is not available in this build.` on stderr and no code (spec CLI-04).

## Warnings

A warning is grouped by side and code in the report. "Partial" means one occurrence makes the status `partial` (exit 4) and, with `--strict`, ends the run. "Info" never changes the status.

| Code | Effect | Located | Meaning (also the strict-mode message) |
| --- | --- | --- | --- |
| `INVALID_RECORD` | Partial | Yes | `A record is malformed or structurally invalid.` |
| `OVERSIZED_RECORD` | Partial | Yes | `A record exceeds the 16 MiB line limit.` |
| `TRUNCATED_RECORD` | Partial | Yes | `The last record is truncated.` |
| `DUPLICATE_EVENT` | Info | Yes | `A record exactly repeats an earlier one and was counted once.` |
| `CONFLICTING_EVENT` | Partial | Yes | `A record conflicts with an earlier one for the same identity; the first was kept.` |
| `UNKNOWN_TASK_END_REASON` | Partial | Yes | `A task ended for an unrecognised reason.` |
| `UNCLASSIFIED_JOB_RESULT` | Partial | Yes | `A job ended with an unrecognised result.` |
| `CONTRADICTORY_VERSION` | Partial | Yes | `The input names more than one Spark version.` |
| `INVALID_VERSION` | Info | Yes | `The Spark version is not a recognised version string.` |
| `MISSING_APPLICATION_START` | Partial | No | `The application start is missing.` |
| `MISSING_APPLICATION_END` | Partial | No | `The application end is missing.` |
| `CONTRADICTORY_ENDPOINTS` | Partial | No | `An end time precedes its start time.` |
| `UNRESOLVED_JOB` | Partial | No | `A job has no recognised outcome.` |
| `UNRESOLVED_STAGE` | Partial | No | `A stage attempt has no completion.` |
| `UNMATCHED_TASK_START` | Partial | No | `A task start has no matching task end.` |
| `UNTIMED_SUCCESS` | Partial | No | `A successful task attempt has no usable index or duration.` |
| `IN_PROGRESS_INPUT` | Partial | No | `The input is marked as still being written.` |
| `INPUT_CHANGED` | Partial | No | `The input changed or disappeared while it was being read.` |

"Located" warnings carry segment 1 and the line of their first occurrence; the others are found at end of input and carry null for both. `count` is one per occurrence. For a located code, an occurrence is a record. For `UNRESOLVED_JOB` it is a job; for `UNRESOLVED_STAGE` and `UNTIMED_SUCCESS`, a stage attempt; for `UNMATCHED_TASK_START`, a task start; for `CONTRADICTORY_ENDPOINTS`, the application or a stage attempt. `MISSING_APPLICATION_START`, `MISSING_APPLICATION_END`, `IN_PROGRESS_INPUT` and `INPUT_CHANGED` occur at most once.

Strict mode stops at the first partial-marking defect in detection order. Located defects are detected in line order; end-of-input defects are detected after the last line, in the row order of this table.

## Findings

| Code | Evidence | Rule |
| --- | --- | --- |
| `LONG_TASK_TAIL` | `duration_samples`, `median_ms`, `max_ms`, `ratio`, `slowest_task_id` | Brief section 11; [data-model.md](../data-model.md) `Finding`. |
| `DISK_SPILL` | `disk_spill_bytes`, `measured_attempts` | Brief section 11. |
| `FAILED_ATTEMPTS` | `failed_count`, `total_attempts` | Brief section 11. |

Findings are observations, never causes (brief section 11).
