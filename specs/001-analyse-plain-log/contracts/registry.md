# Code registry, slice 001

This is the one finite registry of codes that brief section 10 requires, for the build that ships slice 001. The schema types codes by pattern; `tests/contract/test_registry.py` parses the tables below and fails if Bloodpipe emits a code that is not here, or if `report/registry.blood` and this file disagree.

Later slices add rows (for example `COMPACTED_SOURCE`, `AMBIGUOUS_ORDER`, the section 7 reason codes, and `SETTINGS_CHANGED`, which `diff` raises in slice 003 when an allowlisted setting differs between runs and which sets comparability to changed); adding a code is a schema minor change.

## Errors

An error ends the run with status `error`, a null result, no warnings, and the fixed message below. In text mode the same code and message go to stderr as `bloodpipe: CODE: message`. Messages never contain a path, a member name, a value from the input, or system error text (brief sections 5 and 13).

| Code | Exit | When | Message |
| --- | --- | --- | --- |
| `USAGE` | 2 | The command line is invalid and JSON mode is recognised (spec CLI-02, CLI-06, CLI-07, CLI-08). | `The command line is not valid. Run 'bloodpipe analyse --help' for usage.` |
| `INPUT_NOT_FOUND` | 3 | The path does not exist. | `The input path does not exist.` |
| `INPUT_UNREADABLE` | 3 | The input cannot be opened or read (permissions, I/O error). | `The input cannot be read.` |
| `UNSUPPORTED_INPUT` | 3 | A device, FIFO, socket or other non-regular file; `-`; a URL. (Slice 002: a directory is read as a possible rolling or rollover set.) | `The input must be a regular local file or directory; devices, standard input and URLs are not supported.` |
| `UNSUPPORTED_FORMAT` | 3 | A JSON array or a pretty-printed multi-line JSON document, given directly or as a ZIP's event member. | `The input is not a JSON Lines Spark event log.` |
| `UNSUPPORTED_CODEC` | 3 | Slice 002: a codec whose framing gate failed (LZ4, Snappy or LZF; `specs/002-rolling-and-compressed/` COD-06), a Zstandard dictionary frame, or decoded content that starts with another codec signature (COD-09). | `This compression format is not supported.` |
| `CODEC_CONFLICT` | 3 | The file name names a codec its content does not match. | `The file name and the content disagree about compression.` |
| `UNSUPPORTED_ARCHIVE` | 3 | A ZIP using encryption, a compression method other than Stored or Deflate, or more than one disk. | `The archive uses a ZIP feature this version does not support.` |
| `UNSAFE_ARCHIVE_MEMBER` | 3 | A ZIP member with an unsafe name or a symbolic-link mode (spec IN-10). | `The archive holds a member with an unsafe name or type.` |
| `UNSAFE_DIRECTORY_ENTRY` | 3 | Slice 002: a directory input holds a symbolic link, a device, a FIFO, a socket or another non-regular entry, or an entry name above 1,024 bytes or not UTF-8 (002 spec INV-03). All commands. | `The input directory holds a link or a special file; only regular files are read.` |
| `NESTED_ARCHIVE` | 3 | The ZIP's event member is itself an archive; slice 002: a decoded stream that starts with a ZIP signature (COD-09). | `The archive holds another archive; nested archives are not supported.` |
| `AMBIGUOUS_ARCHIVE` | 3 | The ZIP holds more than one candidate event file. | `The archive holds more than one event log; download or analyse one application attempt at a time.` |
| `UNSUPPORTED_LAYOUT` | 3 | The ZIP holds an event file deeper than one folder. Slice 002: a directory that is not a recognised set (every command); for `analyse`, a stray visible file or sub-directory in a set, or a set without exactly one status file; an `events_` name whose index is not a number up to 2^63 - 1 (every command). | `The input layout is not supported; give one event file, one rolling or rollover directory, or a ZIP holding one.` |
| `DUPLICATE_SEGMENT` | 3 | Slice 002: two ordinary event files, or two compacted files, share an index, or two Databricks parts share a `Rollover Number` (002 spec INV-04, VEN-04). | `The rolling log holds two files with the same segment number.` |
| `AMBIGUOUS_ORDER` | 3 | Slice 002: a Databricks part's first record is not a valid metadata record, so the parts cannot be ordered (002 spec VEN-04). | `The order of the log's parts cannot be determined from their contents.` |
| `CORRUPT_ARCHIVE` | 3 | The ZIP's end record, central directory or local header is damaged or inconsistent; the event member's CRC or size does not match its cleanly decoded data; or its Deflate data is damaged before any useful event (a valid used event other than the metadata events of spec RP-07). The directory, header, CRC and size faults are found by the verification pass before replay; the no-useful-event case is decided by `analyse` after replaying the lines before the boundary that the reading layer reports. | `The archive is damaged.` |
| `CORRUPT_STREAM` | 3 | Slice 002: compressed data is damaged or truncated before any useful event (002 spec COD-04). | `The compressed event data is damaged.` |
| `NO_USABLE_EVENTS` | 3 | No valid used event other than `SparkListenerLogStart`, `SparkListenerEnvironmentUpdate` and (slice 002) `DBCEventLoggingListenerMetadata`, a ZIP with no candidate event file, or (slice 002) a set with no event file. | `The input holds no usable Spark listener events.` |
| `MULTIPLE_APPLICATIONS` | 3 | Two application starts with different identities, in any segments of one input; slice 002: Databricks parts with different `SparkContext Id` values. | `The input holds more than one application; analyse one application attempt at a time.` |
| `AMBIGUOUS_APPLICATION` | 3 | A second, non-identical application start where either lacks an `App ID`. | `The input holds application starts that cannot be told apart.` |
| `RESOURCE_LIMIT` | 6 | A count, volume, decoded-size, archive or storage ceiling is reached, or scratch storage runs out; slice 002: segments, directory entries, a codec window or block, and the decoded budget across segments. | `A resource limit was reached; reduce the input or change the documented build limits.` |
| `ARITHMETIC_OVERFLOW` | 6 | A checked arithmetic operation overflowed. | `An exact counter exceeded its supported range.` |
| `INTERNAL_ERROR` | 1 | An unexpected internal failure. | `An unexpected internal error occurred.` |

With `--strict`, the first partial-marking warning below becomes an error with exit 3 and that warning's code; its message is the warning's meaning from the table below, which is also fixed text.

Two outcomes have no stdout document, so they appear only on stderr:

| Code | Exit | When | Stderr text |
| --- | --- | --- | --- |
| `OUTPUT_FAILED` | 1 | Writing to stdout failed, including a broken pipe. | `bloodpipe: OUTPUT_FAILED: The report could not be written.` |
| `INTERRUPTED` | 130 | SIGINT, or SIGTERM outside `serve` (which exits 143 with `TERMINATED`, slice 001c). | `bloodpipe: INTERRUPTED: Interrupted; no report was written.` |

**Known limit: a signal during process start-up.** Every command opens its signal watchers as the first thing `main` does, before it reads its arguments or touches a file (001c, PR #4), and keeps one open until it exits. A SIGINT or SIGTERM that arrives before then, while the operating system is still starting the process (`exec`, the dynamic loader, and Blood's runtime start-up), meets the signal's default action: the process ends by the signal itself, with no stderr line, no exit status of ours, and nothing written, since no file or scratch directory exists yet. No program code runs in that window, so it cannot be closed from within `bloodpipe`. Measured on 1 January 2027 from the moment `exec` succeeds, 20 to 30 signals at each delay: on macOS 27.2 (Apple silicon, load average 4 to 8), every signal within 1 ms, a few up to 5 ms, and none from 5.5 ms; on Linux (Ubuntu 24.04 in a container on the same host), 3 of 20 at 0.2 ms and none from 0.5 ms. On macOS the first launch of a newly built or newly signed binary adds 70 to 80 ms of signature checking to that window, more on a loaded host.

A command this build lacks (`api` and `serve` until 001b and 001c land, and `diff`, `check`, `tui`) exits 2 with `bloodpipe: 'NAME' is not available in this build.` on stderr and no code (spec CLI-04).

## Warnings

A warning is grouped by side and code in the report. "Partial" means one occurrence makes the status `partial` (exit 4) and, with `--strict`, ends the run. "Info" never changes the status and never triggers `--strict`.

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
| `UNTESTED_VERSION` | Info | Yes | `The Spark version is outside the tested matrix.` |
| `LEGACY_ATTEMPT_ID` | Info | Yes | `No record carries a stage attempt ID; every stage and task record was read as attempt 0.` |
| `COMPACTED_SOURCE` | Partial | Segment | `The rolling log starts from a compacted file, which may have dropped events.` |
| `MISSING_SEGMENT` | Partial | Segment | `A segment of the rolling log is missing.` |
| `ISOLATED_SEGMENT` | Partial | Segment | `The input is one segment of a rolling log, read without the rest of its directory.` |
| `TRUNCATED_STREAM` | Partial | Segment | `The compressed stream ends early; the last decoded data was read.` |
| `CORRUPT_STREAM_DATA` | Partial | Segment | `The compressed data is damaged after valid records; replay stopped there.` |
| `MISSING_APPLICATION_START` | Partial | No | `The application start is missing.` |
| `MISSING_APPLICATION_END` | Partial | No | `The application end is missing.` |
| `CONTRADICTORY_ENDPOINTS` | Partial | No | `An end time precedes its start time.` |
| `UNRESOLVED_JOB` | Partial | No | `A job has no recognised outcome.` |
| `UNRESOLVED_STAGE` | Partial | No | `A stage attempt has no completion.` |
| `UNMATCHED_TASK_START` | Partial | No | `A task start has no matching task end.` |
| `UNTIMED_SUCCESS` | Partial | No | `A successful task attempt has no usable index or duration.` |
| `CORRUPT_ARCHIVE_DATA` | Partial | No | `The archive's event data is damaged after valid records; replay stopped there.` (Structural Deflate damage or truncation only; found by the verification pass, so replay stops before the damage.) |
| `IN_PROGRESS_INPUT` | Partial | No | `The input is marked as still being written.` |
| `INPUT_CHANGED` | Partial | No | `The input changed or disappeared while it was being read.` |

"Located" warnings carry the segment and the line of their first occurrence (within the ZIP's event member for a ZIP; from slice 002, `segment` is the one-based ordinal of the file in read order and `line` counts from 1 within it); "Segment" warnings (slice 002) carry the segment's ordinal and a null line; the others are found at end of input and carry null for both. `count` is one per occurrence. For a located code, an occurrence is a record; for `LEGACY_ATTEMPT_ID`, each stage or task record read as attempt 0. For `UNRESOLVED_JOB` it is a job; for `UNRESOLVED_STAGE` and `UNTIMED_SUCCESS`, a stage attempt; for `UNMATCHED_TASK_START`, a task start; for `CONTRADICTORY_ENDPOINTS`, the application or a stage attempt. `UNTESTED_VERSION`, `MISSING_APPLICATION_START`, `MISSING_APPLICATION_END`, `CORRUPT_ARCHIVE_DATA`, `IN_PROGRESS_INPUT` and `INPUT_CHANGED` occur at most once.

A record that lacks `Stage Attempt ID` in a log where some other record carries it is quarantined as `INVALID_RECORD` at its own line (brief accepted change of 30 December 2026, after U0). Because that is known only at end of input, it is detected after the last line.

Strict mode stops at the first partial-marking defect in detection order. Slice 002's inventory facts come first, before any line: `COMPACTED_SOURCE`, then each `MISSING_SEGMENT` in segment order, then `ISOLATED_SEGMENT`. Located defects found while reading are detected in read order (segment, then line), and a codec boundary (`TRUNCATED_STREAM`, `CORRUPT_STREAM_DATA`) is detected after its segment's last complete line and before the text after it; quarantined attempt-ID records and the unlocated codes are detected after the last line, quarantines first, then in the row order of this table.

## Findings

| Code | Evidence | Rule |
| --- | --- | --- |
| `LONG_TASK_TAIL` | `duration_samples`, `median_ms`, `max_ms`, `ratio`, `slowest_task_id` | Brief section 11; [data-model.md](../data-model.md) `Finding`. |
| `DISK_SPILL` | `disk_spill_bytes`, `measured_attempts` | Brief section 11. |
| `FAILED_ATTEMPTS` | `failed_count`, `total_attempts` | Brief section 11. |

Findings are observations, never causes (brief section 11).
