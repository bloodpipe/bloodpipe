# Limitations

This page lists what Bloodpipe does not read, what it reads only in part, where `api` differs from the Spark History Server, the resource ceilings, the budget misses and the evaluation's losses. Every item names its source. It is a reference page required by spec PUB-04 ([spec](../specs/004-captures-scale-evaluation/spec.md)); the supported inputs are listed in the compatibility matrix, generated from [`tools/compat/rows.json`](../tools/compat/rows.json).

Every refusal below ends the run with the exit status shown and a fixed message that names no path or input value. The messages are in the registries: [001a](../specs/001-analyse-plain-log/contracts/registry.md), [001b](../specs/001b-api/contracts/registry.md), [002](../specs/002-rolling-and-compressed/contracts/registry.md), [003](../specs/003-findings-and-diff/contracts/registry.md) and [`report/registry.blood`](../report/registry.blood).

## Unsupported inputs and their refusal codes

### Codecs

Bloodpipe reads plain JSON Lines, Zstandard (including concatenated frames), gzip, and Spark's LZ4, Snappy and LZF framings. LZ4, Snappy and LZF ship because each passed its framing gate on 31 December 2026 ([ADR 0010](decisions/0010-codecs.md)). The following are refused:

| Input | Code | Exit | Source |
| --- | --- | --- | --- |
| A Zstandard frame that needs a dictionary. | `UNSUPPORTED_CODEC` | 3 | [002 registry](../specs/002-rolling-and-compressed/contracts/registry.md), widened meaning; [ADR 0003](decisions/0003-zstandard.md) `NeedsDictionary`; row `analyse-refused-zstd-dictionary`. |
| A doubly compressed stream: decoded content that starts with another codec's signature (002 spec COD-09). | `UNSUPPORTED_CODEC` | 3 | [002 registry](../specs/002-rolling-and-compressed/contracts/registry.md); row `analyse-refused-zstd-dictionary`. |
| A decoded stream that starts with a ZIP signature. | `NESTED_ARCHIVE` | 3 | [002 registry](../specs/002-rolling-and-compressed/contracts/registry.md) (COD-09); row `analyse-refused-rollover-nested-part`. |
| A codec whose framing gate fails (none at present). | `UNSUPPORTED_CODEC` | 3 | [002 spec](../specs/002-rolling-and-compressed/spec.md), permitted exclusions; [ADR 0010](decisions/0010-codecs.md). |
| A file name that names a codec its content does not match. | `CODEC_CONFLICT` | 3 | [001a registry](../specs/001-analyse-plain-log/contracts/registry.md). |
| A Zstandard window, LZ4 block or Snappy block above 64 MiB, such as a Zstandard level 22 log (128 MiB window). | `RESOURCE_LIMIT` | 6 | [002 data model](../specs/002-rolling-and-compressed/data-model.md) `max_codec_window_bytes`; [ADR 0003](decisions/0003-zstandard.md) consequences. |
| Compressed data damaged or truncated before any useful event. | `CORRUPT_STREAM` | 3 | [002 registry](../specs/002-rolling-and-compressed/contracts/registry.md) (COD-04). |

### Formats, files and archives

These single-file and archive inputs are refused:

| Input | Code | Exit | Source |
| --- | --- | --- | --- |
| A device, FIFO, socket or other non-regular file; standard input (`-`); a URL. | `UNSUPPORTED_INPUT` | 3 | [001a registry](../specs/001-analyse-plain-log/contracts/registry.md), widened by [002](../specs/002-rolling-and-compressed/contracts/registry.md); row `analyse-refused-stdin-url`. |
| A JSON array or a pretty-printed multi-line JSON document. | `UNSUPPORTED_FORMAT` | 3 | [001a registry](../specs/001-analyse-plain-log/contracts/registry.md); row `analyse-refused-json-document`. |
| A ZIP using encryption, a compression method other than Stored or Deflate, or more than one disk. | `UNSUPPORTED_ARCHIVE` | 3 | [001a registry](../specs/001-analyse-plain-log/contracts/registry.md); row `analyse-refused-zip-features`. |
| A ZIP member with an unsafe name or a symbolic-link mode. | `UNSAFE_ARCHIVE_MEMBER` | 3 | [001a registry](../specs/001-analyse-plain-log/contracts/registry.md). |
| A ZIP whose event member is itself an archive (`.zip`, `.jar`, `.tar`, `.tgz`, `.7z` or `.rar`). | `NESTED_ARCHIVE` | 3 | [001a registry](../specs/001-analyse-plain-log/contracts/registry.md); [001a data model](../specs/001-analyse-plain-log/data-model.md), archive rules; row `analyse-refused-zip-nested`. |
| A ZIP holding more than one candidate event file, such as two application attempts. | `AMBIGUOUS_ARCHIVE` | 3 | [001a registry](../specs/001-analyse-plain-log/contracts/registry.md); row `analyse-refused-zip-two-attempts`. |
| A ZIP whose event file is deeper than one folder. | `UNSUPPORTED_LAYOUT` | 3 | [001a registry](../specs/001-analyse-plain-log/contracts/registry.md); row `analyse-refused-rollover-zip-deep`. |
| A damaged ZIP end record, central directory or local header, or a CRC or size mismatch. | `CORRUPT_ARCHIVE` | 3 | [001a registry](../specs/001-analyse-plain-log/contracts/registry.md). |
| An input with no usable Spark listener events. | `NO_USABLE_EVENTS` | 3 | [001a registry](../specs/001-analyse-plain-log/contracts/registry.md), widened by [002](../specs/002-rolling-and-compressed/contracts/registry.md). |
| Two applications in one input. | `MULTIPLE_APPLICATIONS` | 3 | [001a registry](../specs/001-analyse-plain-log/contracts/registry.md); rows `analyse-refused-two-applications` and `diff-refused-two-applications`. |
| A second, non-identical application start where either lacks an `App ID`. | `AMBIGUOUS_APPLICATION` | 3 | [001a registry](../specs/001-analyse-plain-log/contracts/registry.md). |

Archive formats other than ZIP (tar, tgz, 7z, rar) are not read (row set `out_of_scope` in [`rows.json`](../tools/compat/rows.json); [002 spec](../specs/002-rolling-and-compressed/spec.md), permitted exclusions).

### Directory layouts

A directory is read only as one Spark rolling set or one Databricks rollover set (002 spec INV-02 to INV-04, VEN-04). These are refused:

| Input | Code | Exit | Source |
| --- | --- | --- | --- |
| A directory of several applications (a whole `spark.eventLog.dir`), a directory holding one single-file log, or nested application directories. | `UNSUPPORTED_LAYOUT` | 3 | [002 spec](../specs/002-rolling-and-compressed/spec.md), permitted exclusions; rows `analyse-refused-dir-several` and `analyse-refused-dir-single-log`. |
| For `analyse`, a stray visible file or sub-directory in a set, or a set without exactly one status file. | `UNSUPPORTED_LAYOUT` | 3 | [002 registry](../specs/002-rolling-and-compressed/contracts/registry.md); 002 spec INV-03. |
| An `events_` name whose index is not a number up to 2^63 - 1. | `UNSUPPORTED_LAYOUT` | 3 | [002 registry](../specs/002-rolling-and-compressed/contracts/registry.md); 002 spec INV-02. |
| A symbolic link, device, FIFO, socket or other non-regular entry, or an entry name above 1,024 bytes. Every command. | `UNSAFE_DIRECTORY_ENTRY` | 3 | [002 registry](../specs/002-rolling-and-compressed/contracts/registry.md); 002 spec INV-03. |
| Two event files, or two compacted files, with one index; two Databricks parts with one `Rollover Number`. | `DUPLICATE_SEGMENT` | 3 | [002 registry](../specs/002-rolling-and-compressed/contracts/registry.md); rows `analyse-refused-rolling-duplicate` and `analyse-refused-dbc-repeated-number`. |
| A Databricks part whose first record is not a valid metadata record, so the parts cannot be ordered. | `AMBIGUOUS_ORDER` | 3 | [002 registry](../specs/002-rolling-and-compressed/contracts/registry.md); row `analyse-refused-dbc-no-metadata`. |
| Databricks parts with different `SparkContext Id` values. | `MULTIPLE_APPLICATIONS` | 3 | [002 registry](../specs/002-rolling-and-compressed/contracts/registry.md). |

Bloodpipe never orders parts by modification time and never tails a growing log ([brief](brief.md) section 10).

### Versions, vendors and commands

These are outside the tested scope, with no compatibility claim:

- Spark versions other than 3.5.10 and 4.1.4. `analyse` reads them and adds the `UNTESTED_VERSION` information warning ([001a registry](../specs/001-analyse-plain-log/contracts/registry.md); [004 spec](../specs/004-captures-scale-evaluation/spec.md), permitted exclusions).
- Databricks runtimes and EMR releases other than the tested samples ([002 spec](../specs/002-rolling-and-compressed/spec.md), permitted exclusions).
- Photon-specific claims, and Databricks serverless and SQL warehouse query profiles ([brief](brief.md) section 16).
- The Fabric and Synapse diagnostic-emitter envelope, EMR on EKS vendor rotation, EMR Serverless and Glue layouts ([002 spec](../specs/002-rolling-and-compressed/spec.md), permitted exclusions; `docs/research/log-availability.md`).
- The `check` and `tui` commands, which exit 2 with `'NAME' is not available in this build.` ([001a registry](../specs/001-analyse-plain-log/contracts/registry.md); [brief](brief.md) section 18).

## Partial results

A partial result is still produced. `analyse` sets status `partial` and exit 4; with `--strict` the first partial-marking warning becomes an error with exit 3 and that warning's code. `diff` reports a partial side as status `inconclusive`, exit 4, with `PARTIAL_INPUT` on each affected delta ([001a registry](../specs/001-analyse-plain-log/contracts/registry.md); [003 registry](../specs/003-findings-and-diff/contracts/registry.md)). `api` and `serve` emit no warnings ([002 registry](../specs/002-rolling-and-compressed/contracts/registry.md)).

A complete report means no integrity defect was detected; it cannot prove that Spark wrote every record ([brief](brief.md) section 10).

The known partial cases are:

| Case | Code | Effect | Source |
| --- | --- | --- | --- |
| A rolling log that starts from a compacted file, which may have dropped events. Reading starts at the last compacted file, as Spark does. | `COMPACTED_SOURCE` | Partial | [002 registry](../specs/002-rolling-and-compressed/contracts/registry.md); row `analyse-4.1.4-compacted-zstd`. |
| A gap in the segment indices, the leading gap included. | `MISSING_SEGMENT` | Partial, one per gap | [002 registry](../specs/002-rolling-and-compressed/contracts/registry.md); row `analyse-synthetic-gapped-plain`. |
| One segment of a rolling log read without its directory. | `ISOLATED_SEGMENT` | Partial | [002 registry](../specs/002-rolling-and-compressed/contracts/registry.md). |
| A compressed stream that ends early. | `TRUNCATED_STREAM` | Partial | [002 registry](../specs/002-rolling-and-compressed/contracts/registry.md); rows `analyse-*-abrupt-zstd`. |
| Compressed data damaged after valid records; replay stops there. | `CORRUPT_STREAM_DATA` | Partial | [002 registry](../specs/002-rolling-and-compressed/contracts/registry.md). |
| ZIP event data damaged after valid records. | `CORRUPT_ARCHIVE_DATA` | Partial | [001a registry](../specs/001-analyse-plain-log/contracts/registry.md). |
| A truncated last record. | `TRUNCATED_RECORD` | Partial | [001a registry](../specs/001-analyse-plain-log/contracts/registry.md). |
| An in-progress log: a file marked as still being written, or a status file ending `.inprogress`. Appended data is never read. | `IN_PROGRESS_INPUT` | Partial | [001a registry](../specs/001-analyse-plain-log/contracts/registry.md); [002 registry](../specs/002-rolling-and-compressed/contracts/registry.md); rows `analyse-*-abrupt-*`. |
| The input, or a set's membership, changed while it was read. | `INPUT_CHANGED` | Partial for `analyse`; exit 3 for `api` and `serve` | [001a registry](../specs/001-analyse-plain-log/contracts/registry.md); [001b registry](../specs/001b-api/contracts/registry.md). |
| A malformed or structurally invalid record, including a used event missing a required key. The record is set aside and adds nothing to any total. | `INVALID_RECORD` | Partial | [001a registry](../specs/001-analyse-plain-log/contracts/registry.md); [001a data model](../specs/001-analyse-plain-log/data-model.md), approved keys. |
| A record without `Stage Attempt ID` in a log where another record carries it (quarantined). | `INVALID_RECORD` | Partial | [001a registry](../specs/001-analyse-plain-log/contracts/registry.md); [brief](brief.md), accepted change of 30 December 2026. |
| A record above the 16 MiB line limit. | `OVERSIZED_RECORD` | Partial | [001a registry](../specs/001-analyse-plain-log/contracts/registry.md). |
| Legacy attempt IDs: no record carries `Stage Attempt ID`, so every stage and task record is read as attempt 0. | `LEGACY_ATTEMPT_ID` | Information only | [001a registry](../specs/001-analyse-plain-log/contracts/registry.md); [brief](brief.md), accepted changes. |

Events that Bloodpipe does not use are excluded without a warning: the ignored list (executor, block-manager, SQL and adaptive-plan events, among others) and unknown event names are counted in the report's coverage and never add to a total, and cumulative executor or SQL updates are never added to task totals ([001a data model](../specs/001-analyse-plain-log/data-model.md), used and ignored events; [brief](brief.md) section 10).

The other partial-marking codes (`CONFLICTING_EVENT`, `UNKNOWN_TASK_END_REASON`, `UNCLASSIFIED_JOB_RESULT`, `CONTRADICTORY_VERSION`, `MISSING_APPLICATION_START`, `MISSING_APPLICATION_END`, `CONTRADICTORY_ENDPOINTS`, `UNRESOLVED_JOB`, `UNRESOLVED_STAGE`, `UNMATCHED_TASK_START` and `UNTIMED_SUCCESS`) are defined in the [001a registry](../specs/001-analyse-plain-log/contracts/registry.md). The Databricks single-file sample in `sync-computing-logs` is partial with `MISSING_APPLICATION_END` (row `analyse-sample-databricks-single-zip`).

## `api` and the History Server

### Normalisations

Parity compares bodies byte for byte. The harness applies only these normalisations, each for a cause other than the log ([`docs/shs-compatibility.md`](shs-compatibility.md), "Normalisations"):

| ID | What differs | Normalisation |
| --- | --- | --- |
| N1 | `lastUpdated` and `lastUpdatedEpoch`, which depend on the file system's modification time or the server's clock. | Replaced by a marker. |
| N2 | On incomplete logs only, durations computed as "now" minus a start time. Bloodpipe uses the log's modification time, so its answers repeat. | Replaced by a marker. |
| N3 | The body of Jersey's own 404 page. `api` prints an empty body and a note. | Status compared, body ignored. |
| N4 | The body of a 500 page. Bloodpipe returns the same status with a plain explanation. | Status compared, body ignored. |
| N5 | `/logs` ZIP entry timestamps and member order. | Compared by member names and bytes. |
| N6 | The order of `startTimeEpoch`, `endTimeEpoch` and `lastUpdatedEpoch` in attempt objects, which changes between JVM launches ([ADR 0006](decisions/0006-shs-json.md)). | Compared as a set; Bloodpipe writes one fixed order. |

### Other documented differences

These differences are documented in [`docs/shs-compatibility.md`](shs-compatibility.md):

- **Snapshot, not tail.** The History Server follows a growing `.inprogress` log; Bloodpipe answers from the bytes it loaded, and a `/logs` stream that finds the file changed stops with `INPUT_CHANGED`.
- **Server configuration.** Bloodpipe assumes the History Server defaults; a server with other redaction, retention or ACL settings answers differently.
- **Ceilings.** A log within the History Server's limits but beyond a Bloodpipe ceiling is refused with `RESOURCE_LIMIT`, exit 6, never answered in part. For example, a SQL plan chain deeper than about 63 operators exceeds the nesting depth of 128 (golden `synthetic-sql-plan-deep`).
- **Arithmetic.** Where the JVM would wrap or narrow a number with loss, Bloodpipe refuses with `ARITHMETIC_OVERFLOW`, exit 6 ([001b registry](../specs/001b-api/contracts/registry.md)).
- **`serve` framing.** No gzip responses, `405` for `OPTIONS`, and the client limits of [ADR 0007](decisions/0007-serve-client-limits.md).

`api` adds these refusals of its own ([001b registry](../specs/001b-api/contracts/registry.md); [002 registry](../specs/002-rolling-and-compressed/contracts/registry.md)):

| Case | Code | Exit |
| --- | --- | --- |
| A log the History Server would never list (see below). | `HISTORY_SERVER_CANNOT_LOAD` | 3 |
| Compressed data damaged anywhere, not only before the first useful event. | `CORRUPT_STREAM` | 3 |
| Two inputs holding the same application attempt (`serve`). | `DUPLICATE_ATTEMPT` | 3 |
| Two attempts of one application with the same log file name. | `AMBIGUOUS_LOG_NAME` | 3 |
| Standard output is a terminal and the answer is a ZIP or holds a terminal control. | `UNSAFE_TERMINAL_OUTPUT` | 2 |

### Inputs the History Server cannot load

Of the 124 inputs in the Spark 4.1.4 golden index, the pinned History Server failed to load 46; all 11 inputs in the 3.5.10 index loaded ([`goldens/shs-4.1.4/index.json`](../goldens/shs-4.1.4/index.json), entries with `loaded` false; [`goldens/shs-3.5.10/index.json`](../goldens/shs-3.5.10/index.json)). The groups are:

| Inputs | Count | History Server outcome |
| --- | --- | --- |
| Hand-written SparkDoctor test logs (`sparkdoctor-*`, all but `sparkdoctor-real-spark-eventlog`). Two checked in U3 lack `User` in the application start ([`eval/results/U3.md`](../eval/results/U3.md)). | 16 | Not listed; replay fails at line 1 with `NullPointerException`. |
| Synthetic logs with no `App ID` or no `User` (`synthetic-no-app-id`, `synthetic-no-user`). | 2 | Not listed. |
| gzip content, and a `.zst` suffix (`set-plain-gzip`, `set-zstd-zst`, the five `sync-*.gz` inputs). | 7 | Not listed: `CODEC_NOT_AVAILABLE`. |
| Databricks rollover sets (`set-dbc-rollover` and seven `sync-*` rollover inputs). | 8 | Not listed. |
| Rolling sets with a leading or middle gap, a repeated index, no status file, or a renamed directory (both codecs). | 10 | Not listed. |
| A Zstandard rolling set without a codec suffix (`set-zstd-no-suffix`). | 1 | Not listed: `MalformedInputException`. |
| Logs cut mid-line without an in-progress marker (`eval-derived-cut-mid-line`, `synthetic-truncated-no-suffix`). | 2 | Listed, but `/jobs` answers 500. |

For the causes the History Server's reader has, `api` refuses with `HISTORY_SERVER_CANNOT_LOAD` and a message naming the cause: a missing application start or required field, non-consecutive segments, a status-file count other than one, gzip content, and Databricks rollover parts ([001b registry](../specs/001b-api/contracts/registry.md); [002 registry](../specs/002-rolling-and-compressed/contracts/registry.md); rows `api-4.1.4-gapped-zstd`, `api-4.1.4-single-gzip` and `api-4.1.4-databricks-rollover`). For the two mid-line cuts, `api` returns the same 500 status with the explanation in the [001b registry](../specs/001b-api/contracts/registry.md). `analyse` and `diff` read all of these inputs under their own rules. Per-input parity outcomes are in [`eval/results/002-parity.md`](../eval/results/002-parity.md) and [`eval/results/004-parity.md`](../eval/results/004-parity.md).

## Resource ceilings

Every ceiling is checked before the structure grows, and reaching one ends the run with `RESOURCE_LIMIT`, exit 6, with no partial report and no scratch left. There is no fallback to unlimited memory. Changing a ceiling needs a recorded decision with measurements (constitution principle V; [brief](brief.md) section 13).

| Ceiling | Value | Source |
| --- | --- | --- |
| Decoded bytes per line | 16 MiB; a longer line is discarded with `OVERSIZED_RECORD` (partial). | [Brief](brief.md) section 13; [001a data model](../specs/001-analyse-plain-log/data-model.md). |
| JSON nesting depth | 128; a deeper record is `INVALID_RECORD`. | Same. |
| Input size and decoded bytes per application | 64 GiB each. | Same. |
| Codec window or block | 64 MiB, refused before allocation. | [ADR 0003](decisions/0003-zstandard.md); [002 data model](../specs/002-rolling-and-compressed/data-model.md). |
| ZIP entries; central directory | 10,000; 16 MiB. | [001a data model](../specs/001-analyse-plain-log/data-model.md). |
| Segments per application | 10,000. | [Brief](brief.md) section 13; [002 data model](../specs/002-rolling-and-compressed/data-model.md). |
| Directory entries | 32,768, provisional. | [ADR 0011](decisions/0011-directory-entries.md). |
| Job IDs; stage attempts | 100,000 each. | [Brief](brief.md) section 13. |
| Task attempts | 10 million task ends and 10 million task starts. | [Brief](brief.md) section 13; [ADR 0004](decisions/0004-task-store.md). |
| Scratch storage per process | 4 GiB, charged before each write; disk exhaustion gives the same code. | [Brief](brief.md) section 13; [ADR 0004](decisions/0004-task-store.md). |
| `api` and `serve` engine | 100,000 executors; 10 million other store entities; 1 GiB of resident text; 10,000 PATHs per catalogue; 64 MiB per stored record. | [ADR 0009](decisions/0009-api-ceilings.md). |
| Files loaded by `serve` | 1,000,000 across all its PATHs (about 0.3 GiB); beyond it, loading ends with `RESOURCE_LIMIT`, exit 6. `serve` is held to the same 1.5 GiB peak-footprint budget as `api`. | [Brief](brief.md), accepted changes of 1 January 2027 (owner decisions on memory). |
| Report rows | 50 findings and 50 warning groups, with omitted counts. | [Brief](brief.md) section 13. |

For `api` and `serve`, ADR 0009's count ceilings apply over the whole catalogue, while segments, directory entries, the codec window and decoded bytes apply per input ([ADR 0011](decisions/0011-directory-entries.md)). These limits do not guarantee that every combination of inputs fits ([brief](brief.md) section 13). `max_paths` has not yet been measured at its real value ([ADR 0009](decisions/0009-api-ceilings.md)).

The 10-million-task ceiling and the 4 GiB scratch limit are tested, not timed. Section 14's 5-million-task row is withdrawn from publication, and no 5M or 10M figure is a performance figure ([004 spec](../specs/004-captures-scale-evaluation/spec.md) SCL-07 and SCL-08, permitted exclusions; [README performance contract](../specs/004-captures-scale-evaluation/contracts/readme-performance.md)). The engineering measurements behind the current values are in [ADR 0004](decisions/0004-task-store.md) and [ADR 0009](decisions/0009-api-ceilings.md); in ADR 0009's check, `api` at 10 million task ends used 1,273.9 MiB of scratch, and one step past each ceiling every run ended with `RESOURCE_LIMIT`, exit 6, with no stdout byte and no scratch left.

### Ceiling checks (task T037)

These are test results, not performance figures ([ADR 0013](decisions/0013-high-window-zstandard-allowance.md)). `analyse` ran on each generated 10 million shape, with one first run and two warm repetitions:

| Case | Outcome | Peak scratch |
| --- | --- | --- |
| 10,000,000 task attempts over 1,000 stages, Zstandard | Completes. | 3,435 MiB, under the 4 GiB budget. |
| 10,000,000 task attempts in one stage, Zstandard | Completes. | 3,382 MiB. |
| One task attempt over the ceiling, plain | `RESOURCE_LIMIT`, exit 6, no scratch left. | 2,416 MiB. |

## High-window Zstandard

A log whose Zstandard frames declare a window above 8 MiB (Spark's levels 20 and 21) needs more memory, because the decoder holds up to 2 × window + 128 KiB. That is at most 128.1 MiB at the 64 MiB ceiling. Section 14's memory budgets carry an allowance of exactly that amount for such logs. The allowance is read from the frame headers, and such logs are read, not refused ([brief](brief.md), accepted changes of 1 January 2027; [ADR 0013](decisions/0013-high-window-zstandard-allowance.md)). On the 100,000-task generated log, level 21 raised `analyse`'s peak from about 80 MiB to 225.8 MiB, and `api`'s from about 52 MiB to 189 to 191 MiB. A window above 64 MiB, such as level 22's, is refused with `RESOURCE_LIMIT`, exit 6, before allocation ([ADR 0003](decisions/0003-zstandard.md)).

## Several questions with `api`

Each `api` call replays the whole log, so several separate queries of a large log take longer in total than the History Server's single load. To ask several questions, use `serve`, which loads the log once. A planned multi-threaded replay shortens each replay; it is not in this release (slice S014, ADR 0012; [brief](brief.md), accepted change of 1 January 2027 on the replay pipeline). Gate 2's criterion 6 is reported on this single-threaded build as measured, passed or not.

## Utility evaluation losses

> **Placeholder.** Task T046 fills this section from [`eval/results/T22.md`](../eval/results/T22.md): every task where Bloodpipe's arms did no better than a baseline, every voided task with its reason, and any criterion miss ([tasks](../specs/004-captures-scale-evaluation/tasks.md) T046; [004 spec](../specs/004-captures-scale-evaluation/spec.md) PUB-04).

## Known evaluation limits

These limits hold by design, before any result:

- **Host names, user names, job groups, application names, paths and SQL text.** `analyse` and `diff` leave them out, so they cannot answer questions that need them; `api` and `serve` return those fields as the History Server does ([brief](brief.md) section 13).
- **T12 and T14.** The scripted Bloodpipe arm answers `unanswerable` to T12 (which job group submitted the longest stage attempt) and T14 (which host ran the killed attempt), because job groups and host names are excluded from Bloodpipe's output ([brief](brief.md) section 13 and the accepted settings change; [`eval/tasks.md`](../eval/tasks.md); [`eval/baselines/bloodpipe/T12.sh`](../eval/baselines/bloodpipe/T12.sh) and [`T14.sh`](../eval/baselines/bloodpipe/T14.sh)). An `unanswerable` answer scores as incorrect, and T12 to T15 are never counted towards the verdict ([`eval/AGENT.md`](../eval/AGENT.md), "Verdict rule").
- **SparkDoctor test logs.** The hand-written SparkDoctor logs have task ends without `Task End Reason`, a required key, so each task end is set aside as `INVALID_RECORD` and stage metrics are unknown for them ([001a data model](../specs/001-analyse-plain-log/data-model.md), approved keys). For example, `skewed-eventlog.json` gives status `partial` with 10 `INVALID_RECORD`, `LEGACY_ATTEMPT_ID`, `UNRESOLVED_JOB` and `UNRESOLVED_STAGE`. The History Server cannot load these logs either (see above).
