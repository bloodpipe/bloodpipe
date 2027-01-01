# History Server engine, slice 001b

**Status**: the contract 001c (`specs/001c-serve/`) depends on. `bloodpipe api` (001b) and `bloodpipe serve` (001c) both answer through this interface, and 001c re-implements none of it. A change to an operation, type or guarantee below is a change to 001c's plan and needs its owner's agreement.

The engine loads inputs, decodes request targets, routes them to the History Server's v1 resources, and returns answers whose bodies are produced in bounded steps. It carries every History Server behaviour: `JsonProtocol` decoding, `AppStatusListener` and `SQLAppStatusListener` replay with their write points and retention, `FsHistoryProvider` listing and merging, Jersey's matching and parameter conversion, Spark's error texts, Jackson's bytes (ADR 0006) and the `/logs` ZIP. It does not render Jetty's HTML pages, frame HTTP, read a clock, open a socket, or write to stdout or stderr: those belong to the calling command.

Spec: API-01 to API-16, in particular API-12 (targets), API-14 (failures), API-15 (`/logs`) and API-16 (the engine). Data model: [data-model.md](../data-model.md). Design: [research.md](../research.md) R2, R8 to R13.

## Modules

| Module | Holds |
| --- | --- |
| `shs/engine.blood` | The facade: `decode_target`, `match_path`, `load`, `answer`, `close`, re-exporting the types below. Callers import only this module. |
| `shs/target.blood` | `decode_target`, `Request`, `Param`, `TargetOutcome`, `BadTarget` (ported from `spikes/serve/wire.blood`). |
| `shs/route.blood` | `Route`, `match_path` and `PathMatch`, Jersey matching and parameter conversion, `JerseyNotFound`. |
| `shs/catalogue.blood` | `Catalogue`, `ApplicationEntry`, `AttemptEntry`, `PathOutcome`, `LoadResult`, the merge of attempts across PATHs. |
| `shs/listing.blood` | `AppListingListener`: the listing filter, the halt and tail rule, `ListingInfo`. |
| `shs/decode.blood`, `shs/replay.blood` | `JsonProtocol` decoding and `ReplayListenerBus` rules. |
| `shs/status/listener.blood`, `shs/status/live.blood`, `shs/status/sql.blood`, `shs/status/plan_graph.blood`, `shs/status/metric_format.blood` | Replay into the store. |
| `shs/store/kv.blood`, `shs/store/tasks.blood` | The read-only store after load: the record log, indexes and positioned reads. |
| `shs/answer.blood` | `Answer`, `AnswerKind`, `Producer`, `Failure`, `Explanation`. |
| `shs/resources/*.blood` | One module per resource family (`applications`, `jobs`, `stages`, `tasks`, `executors`, `storage`, `environment`, `sql`, `misc`, `threads`, `streaming`), each returning an `Answer`. |
| `shs/logs_zip.blood` | The `/logs` producer: stored members, data descriptors, ZIP64. |
| `jackson/writer.blood`, `jackson/jdouble.blood`, `jackson/pow10_table.blood`, `jackson/escape.blood`, `jackson/jdate.blood`, `jackson/text.blood` | Jackson's bytes and `JText` (ADR 0006). |
| `scala/order.blood` | Scala 2.13 map and set order. |

## Operations

The table lists every operation a command calls, in the order it calls them:

| Operation | Returns | Refusals, ceilings and notes |
| --- | --- | --- |
| `decode_target(raw: str) -> TargetOutcome` | `Ok(Request)` with `segments`, `params` (in order, repeats kept, `+` as a space), `api_prefixed` and `raw_path`; or `Bad(BadTarget { reason })`. | Pure; no I/O. Percent-decoding per path segment with `%2F` kept inside its segment; `//` gives `Ambiguous URI empty segment`; a malformed `%` or an escape that does not decode to UTF-8 gives `Bad Request`; a trailing `/` adds no segment; a leading `/api/v1` sets `api_prefixed` and is removed. `api` turns `Bad` into `USAGE`, exit 2; `serve` sends Jetty's bad-message 400 with `reason`. `serve` sends its own 404 page when `api_prefixed` is false; `api` accepts both forms (API-01). |
| `match_path(request: Request) -> PathMatch` | `Matched` or `Unmatched`. | Pure; no I/O and no catalogue. Says whether the segments name a v1 resource, as Jersey's resource matching does before it selects a method and before it converts parameters. `serve` answers 405 for a method other than `GET` and `HEAD` on a `Matched` path, and Jersey's 404 for an `Unmatched` one. A `Matched` path can still give `JerseyNotFound` from `answer` when a parameter does not convert. |
| `load(paths: [str], options: LoadOptions) -> LoadResult fails { LoadError } needs { std.sys.Fs }` | `LoadResult { catalogue: Catalogue, outcomes: Vec<PathOutcome> }`, one outcome per PATH in argument order: `Loaded`, or `Unlisted { input_index, cause }` (slice 002 widened 001b's `field: MissingField` to `cause: UnlistedCause`; see "Slice 002 additions"). | Each PATH is read once through 001a's reading layer (`open`, `select`, `lines` (from slice 002, `read`), `finish`), with a SIGINT-only watcher of the engine's own, which the layer polls every 8 MiB of decoded line bytes at a line boundary (and at each file's first chunk and every 64 MiB stored, for input that yields no complete line), while the engine polls a SIGTERM-only watcher of its own on the same 8 MiB budget during replay, and all three watchers, `options.watcher` included, between PATHs. Each signal therefore has one reader during replay, so its kind survives on Linux, where a `signalfd` read dequeues a signal for every other watcher (001c, PR #4's first Linux run). `options.scope` (`LoadScope`, default `Full`) chooses what each line costs: `Full` replays every line into each attempt's store; `Listing` reads every line through the reading layer but parses and decodes only the lines the listing listener reads (`listing_line`), builds no store, and gives each attempt `AttemptBuild.NotReplayed`. A `Listing` catalogue answers only the routes `load_scope` gives `Listing` for. Every count ceiling counts over the whole catalogue (all PATHs together); per-input ceilings stay per input. Fails with `LoadError { code, input_index, signal }` for: any reading-layer refusal (its code, exit 3); `INPUT_CHANGED` (exit 3); `DUPLICATE_ATTEMPT` (the same application and attempt in two PATHs, exit 3, a code of this feature's registry); `AMBIGUOUS_LOG_NAME` (two attempts of one application with equal log names, exit 3); `RESOURCE_LIMIT` or `ARITHMETIC_OVERFLOW` at any ceiling of `options.limits` (exit 6); and a signal, reported as `code` `INTERRUPTED` with `signal` `Some(Sigint)` or `Some(Sigterm)`, so `serve` exits 130 with `INTERRUPTED` or 143 with its own `TERMINATED`, while `api` exits 130 with `INTERRUPTED` for both (001a's behaviour). `signal` is `None` for every other failure. On every failure, the signal included, the scratch directory is already removed and every descriptor closed. Replay happens here, completely: no answer replays or re-reads anything except `/logs` bytes. `Unlisted` is not a failure: `api` refuses it with `HISTORY_SERVER_CANNOT_LOAD`, exit 3; `serve` leaves it out of the listing and prints its note by `input_index`. |
| `load_scope(r: Request) -> LoadScope` | `Listing` when `r` routes to `/version`, `/applications`, `/applications/[app-id]`, `/applications/[app-id]/[attempt-id]` or a `/logs` route; `Full` otherwise, unmatched targets included. | Added 1 January 2027 (spec "Session 2027-01-01"). `api` loads with the scope this gives; `serve` always loads `Full`. In `Listing` scope, `load` fails as above except for the faults only replaying the other lines finds: their nesting depth and arithmetic, the count and store ceilings of `options.limits`, and the scratch budget; and no attempt is `CannotBuild`. |
| `Catalogue.listed() -> u64` | The number of loaded attempts. | `api` with one PATH has 0 or 1. |
| `answer(catalogue: Catalogue, request: Request) -> Answer needs { std.sys.Fs }` | `Answer { status, kind, working_set, body: Producer }`. | Bounded work: matching, parameter conversion, lookups and creating the producer; no body bytes are produced here. Every body is a producer, including a short error text and the empty body of `JerseyNotFound` and `ServerError` (a producer that is complete at once). `working_set` is `Small` or `Large`, fixed when the answer is created and never changed by `fill` (see "Working set and descriptors"), so `serve` can admit `Large` answers under its own limit while `Small` answers never wait. Never fails: a fault that prevents an answer is `ServerError { explanation }` with status 500, or, for an internal defect, `Failure.code` `INTERNAL_ERROR` on the producer. Answers are independent and may be created and driven in any interleaving. |
| `Producer.fill(out: std.bytes.Bytes, budget: u64) -> bool needs { std.sys.Fs }` | Appends at most `budget` + 8,192 bytes, and at least one byte unless the body is empty, complete or failed; returns true when the body is complete or the producer has failed. `budget` is at least 1. | The bound holds for every answer: the writer can suspend inside a long string, array or object, so no element forces more bytes into one step (a 16 MiB string of control characters, 96 MiB once escaped, takes many steps). Each call does bounded work; a `Large` producer's first calls may build its parameter-dependent ordering, within the bounds of "Working set and descriptors". Reads use positioned reads on the catalogue's one read-only descriptor and the producer's own buffers. Never polls a signal watcher: the caller decides when to stop (`serve` drains answers after a signal; `api` polls between calls). |
| `Producer.failure() -> Option<Failure>` | `Some` once the producer has failed; `fill` then returns true and appends nothing more. | `Failure.code` is one of: `INPUT_CHANGED` or `INPUT_UNREADABLE` (a `/logs` producer only, see "When the input changed on disk"), or `INTERNAL_ERROR` (a defect, such as an ordering above `ShsLimits.max_producer_working_bytes`). No ceiling or arithmetic fault can arise in an answer, because every derived value is computed and checked at load. `serve` cuts the stream with no last chunk and closes the connection; `api` exits 3 or 1 (API-14). |
| `Producer.release() needs { std.sys.Fs }` | Nothing. | Frees buffers and closes any descriptor the producer opened. Called after completion, failure, a `HEAD` probe, or a closed connection. Idempotent. |
| `Catalogue.close() needs { std.sys.Fs }` | Nothing. | Removes the scratch directory and closes every descriptor. Every producer must be released first. Idempotent; called on every exit path, including signals. |
| `Explanation.text() -> str`, `MissingField.name() -> str` | Fixed text from [registry.md](./registry.md). | Never contains a path, file name or input value. |

## Answer kinds

`Answer.kind` says which History Server layer would have answered, so each command can render and frame it:

| Kind | Status | Body from the engine | Working set | `api` prints | `serve` sends (001c) |
| --- | --- | --- | --- | --- | --- |
| `Resource` | 200 | Jackson's pretty-printed JSON. | `Small`, except `Large` for the parameter-dependent orders: `taskList` with `sortBy` other than `ID`, a stage answer with `details=true` and `taskStatus`, `taskSummary`, and a stage answer with `withSummaries=true`. | The body, then LF. | Jersey resource headers, `application/json`. |
| `Logs { file_name }` | 200 | The `/logs` ZIP. | `Large`. | The body, no LF; refused on a terminal (API-13). | Jersey resource headers, `application/octet-stream`, `Content-Disposition: attachment; filename=<file_name>`. |
| `SparkText` | 400, 404, 503 | Spark's exact message, UTF-8. | `Small`. | The body, then LF. | Spark's `text/plain` error headers. |
| `JerseyNotFound` | 404 | Empty (complete at once). | `Small`. | LF only and the fixed stderr note (API-12). | Jetty's HTML 404 page for `Request.raw_path`. |
| `ServerError { explanation }` | 500 | Empty (complete at once). | `Small`. | `explanation.text()`, then LF. | Jetty's HTML 500 page; the connection closes. |

A 405 for a method other than `GET` and `HEAD`, a 431 for an oversized head, and the bad-message 400 are `serve`'s own and never reach the engine, except that the bad-message reason comes from `decode_target`.

## `/logs`

`shs/logs_zip.blood` writes one stored member per selected attempt log, in the attempts' catalogue order, with general-purpose flag bit 3 and a data descriptor after each member, and flag bit 11 for a non-ASCII name. The member name is `LoadedLog.name` (API-10). A member of at least 2^32 - 1 bytes, a local-header offset at or above 2^32 - 1, and a central directory whose offset, size or entry count reaches its 32-bit or 16-bit field get ZIP64 records as [research.md](../research.md) R13 sets out. The bytes come from `LogSource.byte_cursor()` (needed change N4) on the input reopened by path with the load snapshot's identity check (`reopen`, needed change N3); the member's size and, for a ZIP input, its verified CRC come from `LogSource.size()` and `LogSource.member_crc32()` at load (needed change N5). Attempt selection, the fallback to attempt `1` and the `no such app` texts follow the History Server.

### When the input changed on disk

A `/logs` producer checks its input at three points and fails with `Failure.code` `INPUT_CHANGED` at the first that does not hold:

1. **Reopen**, in the first `fill` of each member: the descriptor's device, inode, size and modification time must equal `LoadedLog.snapshot`. If the first member fails here, the producer fails before its first byte; a later member fails after the earlier members' bytes.
2. **While streaming**: a read error gives `INPUT_UNREADABLE`; a file that ends before the snapshot size gives `INPUT_CHANGED`.
3. **At the member's end**, before its data descriptor: the CRC-32 of a ZIP member must equal the CRC the load verified (`LoadedLog.member_crc32`), and the reading layer's end-of-input re-check of the snapshot must pass.

On failure, `fill` returns true, `failure()` is `Some`, the bytes already appended stay, and nothing more is appended: no data descriptor for the failed member and no central directory. The archive is therefore never complete, so no client can read a whole ZIP built from changed bytes; `serve` cuts the stream with no last chunk and closes the connection, and `api` exits 3 with a truncated stdout (API-14). A plain file rewritten in place with its size and modification time restored is not detected, which is the same guarantee 001a's snapshot gives `analyse`. A log still being written (an `.inprogress` file that grows after load) fails the reopen check on every `/logs` request, while the History Server streams its current bytes; this is a documented difference (owner item O5 in the plan), consistent with the snapshot rule of brief section 10.

## Working set and descriptors

These figures are fixed by design, so 001c can budget memory and descriptors:

| Item | Bound |
| --- | --- |
| `Answer.working_set` `Small` | At most 73,728 bytes of buffers: 8,192 bytes of pending output and one 65,536-byte read block; no ordering buffer and no descriptor of its own. |
| `Answer.working_set` `Large` | A JSON producer with a parameter-dependent ordering: at most 4,268,032 bytes; a `/logs` producer: at most 368,640 bytes and one descriptor while streaming. |
| Pending output in a producer | At most 8,192 bytes; each `fill` appends at most `budget` + 8,192 bytes. |
| Ordering buffers a producer builds (only for parameter-dependent orders: `taskList` by run time, a stage's `tasks` map under `taskStatus`, `taskSummary` and distribution columns) | At most `ShsLimits.max_producer_working_bytes`, 4,194,304 bytes: 100,000 retained tasks or `ShsLimits.max_executors` summaries, at most 32 bytes each. Orders that do not depend on parameters are fixed at load and cost a producer nothing. |
| Read block | 65,536 bytes per producer. |
| Total per JSON or text producer | At most 4,268,032 bytes, whatever the answer's size. |
| Total per `/logs` producer | 8,192 + 65,536 bytes, plus, for a Deflate ZIP member, the reading layer's decoder window (32 KiB) and staging bound (`Limits.inflate_stage_high_bytes`, 256 KiB): at most 368,640 bytes. |
| Descriptors held by a catalogue after `load` | Exactly 1: the read-only record log. No input stays open. |
| Descriptors held during `load` | The input being read (one at a time), the record log, and at most 32 SQL spill runs at once while one execution is aggregated (more runs are merged in passes of 32). All but the record log are closed when `load` returns or fails. |
| Descriptors per `/logs` producer | 1 while streaming a member (its input, reopened); closed before the next member and on `release`. JSON and text producers open none. |

With 001c's current figures (no PATH ceiling of its own, so `ShsLimits.max_paths` applies; 128 connections; at most 16 `Large` answers at once), the engine holds 1 descriptor for the catalogue plus at most 16 for `Large` `/logs` answers, whatever the number of PATHs, and at most 16 × 4,268,032 bytes of `Large` working sets plus 128 × 73,728 bytes of `Small` ones; 001c's descriptor budget of 152 covers this.

## Guarantees

- **One behaviour.** For the same catalogue and request, `api` and `serve` get the same status, kind and body bytes.
- **No re-reading.** After `load`, inputs are read again only by a `/logs` producer, and only as the bytes of the load snapshot.
- **No clock.** N1 and N2 use `LoadedLog.mtime_ms`; nothing reads `std.sys.Clock` (`tests/policy/test_api_policy.py` checks the source).
- **Read-only catalogue.** After `load` returns, no operation writes to the store, so producers need no locking and any number may be interleaved on one thread.
- **Bounded steps.** No operation other than `load` and `close` does work proportional to the input; every body is a producer, and each `fill` appends at most `budget` + 8,192 bytes.
- **Bounded memory.** Every growing structure has a ceiling in `ShsLimits` or 001a's `Limits`; reaching one at load gives `RESOURCE_LIMIT`, exit 6, before any answer exists. A `Listing` load builds no store, so only the reading layer's ceilings and those on listing lines apply to it. Each producer's working set is bounded as "Working set and descriptors" states.
- **No polling in producers.** Only `load` polls signal watchers (the reading layer's SIGINT-only one and the engine's SIGTERM-only one every 8 MiB of decoded lines, and all of them between PATHs); producers never do, so `serve` can drain answers after a signal.
- **Safe errors.** No operation returns or prints a path, a file name or an input value in an error. Bodies are History Server answers and carry log content by design (constitution II's exception).
- **Tests.** Each operation has unit tests beside its module (`shs/*_tests.blood`); `shs/engine_tests.blood` drives two producers interleaved step by step over one catalogue and requires the same bytes as each run alone, checks the `budget` + 8,192 bound on every step of every answer kind at budgets of 1 byte and 64 KiB, and injects SIGINT and SIGTERM during `load`; `tests/api/` checks the bodies against the History Server goldens.

## Slice 002 additions

Slice 002 applies [its engine additions](../../002-rolling-and-compressed/contracts/engine-additions.md) to this contract. PATH is any form of [its PATH table](../../002-rolling-and-compressed/contracts/cli.md): a single file, plain or compressed; a Spark rolling directory; a Databricks rollover directory; or a ZIP holding one of these. In short:

- `load` reads each PATH through the extended reading layer, file by file in Spark's order, with Spark's per-file last-line rule for every file of a log in progress and no later file once one file's replay stops. Before any line, the inventory gives `Unlisted` with a cause: a repeated index or a break after the first read index (`SegmentIndex`), not exactly one status file (`StatusFile`), no event file (001b's no-application-start cause), gzip content (`Gzip`), a Databricks rollover set (`Databricks`), or, under SHS-09, a compressed file without a Spark codec suffix or a rolling directory without the `eventlog_v2_` prefix (`WrittenName`), which `api` answers as the History Server answers those names (an empty listing) instead of refusing. A damaged stream fails the load with `CORRUPT_STREAM`; a truncated one is replayed from its decoded bytes and the next file follows.
- `LoadedLog` holds the input's `form`, its `folder_name` for a set, its `mtime_ms` (a directory set's last event file's), its completion (a set's status file's name), and a `LoadedFile` (name, stored size, snapshot, verified CRC, and, for a ZIP set, the located member) for every file `/logs` writes, at most `Limits.max_directory_entries`.
- `/logs` for a set writes a folder entry named after the directory (or the ZIP folder, or the archive's name without `.zip` for a set at a ZIP's root), then one stored member per `LoadedFile` in name order, each reopened and checked by this section's three checks; a single file is written as before.
- The per-input ceilings `max_segments`, `max_directory_entries`, `max_codec_window_bytes` and `max_decoded_bytes` count per input (ADR 0011), beside ADR 0009's catalogue-wide counts.

## What 001c must not do

- Decode targets, match resources, convert parameters or write any Spark error text itself.
- Read an input, the store or scratch files except through a producer.
- Merge attempts, detect duplicates, or decide whether a log is listable.
- Write the `/logs` ZIP or any JSON body.
