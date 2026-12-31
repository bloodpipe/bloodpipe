# Code registry additions, slice 002

This file adds rows to 001a's registry ([`specs/001-analyse-plain-log/contracts/registry.md`](../../001-analyse-plain-log/contracts/registry.md)) and to 001b's ([`specs/001b-api/contracts/registry.md`](../../001b-api/contracts/registry.md)), which together stay the one finite registry the brief requires (section 10). `report/registry.blood` gains these rows, and `tests/contract/test_registry.py` parses this file beside the earlier ones and fails if a code is emitted that none lists, or if the Blood registry and the files disagree. Adding a code is a schema minor change (`schema/README.md`). Every message is fixed text: it names no path, file name, member name or input value.

## Errors

An error ends the run with status `error`, a null result, no warnings and the fixed message. In text mode, and for `api`, the code and message go to stderr as `bloodpipe: CODE: message`.

| Code | Exit | When | Message |
| --- | --- | --- | --- |
| `UNSAFE_DIRECTORY_ENTRY` | 3 | A directory input holds a symbolic link, a device, a FIFO, a socket or another non-regular entry, or an entry name above 1,024 bytes (spec INV-03). All commands. | `The input directory holds a link or a special file; only regular files are read.` |
| `DUPLICATE_SEGMENT` | 3 | Two ordinary event files, or two compacted files, share an index, or two Databricks parts share a `Rollover Number` (spec INV-04, VEN-04). `analyse`. | `The rolling log holds two files with the same segment number.` |
| `AMBIGUOUS_ORDER` | 3 | A Databricks part's first record is not a valid metadata record, so the parts cannot be ordered (spec VEN-04). `analyse`. | `The order of the log's parts cannot be determined from their contents.` |
| `CORRUPT_STREAM` | 3 | `analyse`: compressed data is damaged or truncated before any useful event (spec COD-04). `api` and `serve`: compressed data is damaged anywhere (spec SHS-06). | `The compressed event data is damaged.` |

001a's codes keep their exits and messages, with these widened meanings in this slice:

| Code | Widened meaning |
| --- | --- |
| `UNSUPPORTED_LAYOUT` | Also: a directory that is not a recognised set (every command); for `analyse`, a stray visible file or sub-directory in a set, or a set without exactly one status file; an `events_` name whose index is not a number up to 2^63 - 1 (every command); a directory with no Spark name whose files are neither all Databricks parts nor explained by VEN-04. New message: `The input layout is not supported; give one event file, one rolling or rollover directory, or a ZIP holding one.` |
| `UNSUPPORTED_INPUT` | No longer covers a directory, which is now read as a possible set. New "When": a device, FIFO, socket or other non-regular file; `-`; a URL. New message: `The input must be a regular local file or directory; devices, standard input and URLs are not supported.` |
| `UNSUPPORTED_CODEC` | Now only: a codec whose framing gate failed (COD-06), a Zstandard dictionary, a doubly compressed stream (COD-09). Message: `This compression format is not supported.` |
| `NESTED_ARCHIVE` | Also: a decoded stream that starts with a ZIP signature (COD-09). |
| `MULTIPLE_APPLICATIONS` | Also: Databricks parts with different `SparkContext Id` values; identities across segments (INV-10, VEN-04). |
| `NO_USABLE_EVENTS` | Also: a set with no event file, or with only a status file. A useful event excludes `DBCEventLoggingListenerMetadata` as well as 001a's two metadata events. |
| `RESOURCE_LIMIT` | Also: segments, directory entries, a codec window or block, and the decoded budget across segments (LIM-04). |

## Warnings

A warning is grouped by side and code. "Partial" means one occurrence makes the status `partial` (exit 4) and, with `--strict`, ends the run with exit 3 and the warning's meaning as its message. All are `analyse` codes; `api` and `serve` never emit warnings.

| Code | Effect | Located | Meaning (also the strict-mode message) |
| --- | --- | --- | --- |
| `COMPACTED_SOURCE` | Partial | Segment 1, null line | `The rolling log starts from a compacted file, which may have dropped events.` |
| `MISSING_SEGMENT` | Partial | Segment after the break, null line | `A segment of the rolling log is missing.` |
| `ISOLATED_SEGMENT` | Partial | Segment 1, null line | `The input is one segment of a rolling log, read without the rest of its directory.` |
| `TRUNCATED_STREAM` | Partial | The segment, null line | `The compressed stream ends early; the last decoded data was read.` |
| `CORRUPT_STREAM_DATA` | Partial | The segment, null line | `The compressed data is damaged after valid records; replay stopped there.` |

`count` is one per occurrence: one per break for `MISSING_SEGMENT`; `COMPACTED_SOURCE`, `ISOLATED_SEGMENT`, `TRUNCATED_STREAM` and `CORRUPT_STREAM_DATA` occur at most once. `IN_PROGRESS_INPUT` and `INPUT_CHANGED` keep 001a's meaning and also cover a status file ending `.inprogress` and a changed directory membership.

**Detection order** (for `--strict` and for the first location of each group): inventory facts before the first line, as `COMPACTED_SOURCE`, then each `MISSING_SEGMENT` in segment order, then `ISOLATED_SEGMENT`; then located record defects and codec boundaries in read order; then 001a's end-of-input order.

## `HISTORY_SERVER_CANNOT_LOAD` causes (`api` and `serve`)

001b's message gains these fixed variants, one per cause the History Server's reader or listing has (spec SHS-05):

| Cause | Message |
| --- | --- |
| A rolling set whose read files (from the last compacted file on) repeat an index or break after the first read index. | `The Spark History Server cannot list this log: its rolling segments are not numbered consecutively.` |
| A rolling set without a status file, or with two or more (the second case a documented difference). | `The Spark History Server cannot list this log: the rolling directory does not hold exactly one status file.` |
| A rolling set with no event file. | 001b's `The Spark History Server cannot list this log: it has no application start event.` |
| gzip content. | `The Spark History Server cannot list this log: it has no gzip codec.` |
| A Databricks rollover set. | `The Spark History Server cannot list this log: it does not read Databricks rollover parts.` |

`serve` prints its note `bloodpipe: note: input N is not listed by the History Server (HISTORY_SERVER_CANNOT_LOAD).` for each, unchanged from 001c.

## Additional kinds and messages for existing codes

Keyed by (Code, Command, Phase), as 001b's table:

| Code | Command | Phase | Kind | Exit | Message on stderr |
| --- | --- | --- | --- | --- | --- |
| `CORRUPT_STREAM` | `api` | load | Error | 3 | `The compressed event data is damaged; no answer was given.` |
| `INPUT_CHANGED` | `api` | answer | Answer failure | 3 | 001b's text, now also for any file of a set. |
