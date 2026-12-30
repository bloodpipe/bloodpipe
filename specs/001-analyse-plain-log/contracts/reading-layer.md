# Shared reading layer, slice 001a

This contract fixes the interface that `analyse` (001a) and `api` (001b, `specs/001b-api/`) both read through (spec RL-01 to RL-03). It carries no event semantics: it opens, checks, unpacks and splits an input, and parses JSON on request. Each command decodes records with its own rules: `analyse` with this feature's approved keys and record rules (IN-04, IN-06, IN-07, RP), `api` with Spark's `JsonProtocol` semantics (001b, API-04). Whether an event is useful, and which code follows from a replay boundary, is always the calling command's decision.

## Operations

The facade is `source/reading.blood`; `json.pull` lives in `source/json.blood`, built in Phase 2 so the projection can use it, and the facade re-exports it. The table lists its operations in the order a command calls them:

| Operation | Returns | Refusals, ceilings and notes |
| --- | --- | --- |
| `open(path, limits, watcher)` | An `Input`: the descriptor, the `InputSnapshot` (`data-model.md`), whether the input is plain or a ZIP, and the signal watcher the caller passes (`Option<SignalWatcher>`; tests pass a `std.sys.Signals.Test` watcher). | `UNSUPPORTED_INPUT`, `INPUT_NOT_FOUND`, `INPUT_UNREADABLE`, `RESOURCE_LIMIT` (spec IN-03, CLI-05, LIM-01). |
| `select(input)` | A `LogSource`: for a plain file, the file after sniffing; for a ZIP, the one event member after the membership rules, sniffing of its name and leading bytes, and the verification pass. | `UNSUPPORTED_FORMAT`, `UNSUPPORTED_CODEC`, `CODEC_CONFLICT`, `UNSUPPORTED_ARCHIVE`, `UNSAFE_ARCHIVE_MEMBER`, `NESTED_ARCHIVE`, `AMBIGUOUS_ARCHIVE`, `UNSUPPORTED_LAYOUT`, `CORRUPT_ARCHIVE` (a damaged directory or header, or a CRC or size mismatch on cleanly decoded data), `NO_USABLE_EVENTS` for an archive with no candidate, `RESOURCE_LIMIT` (spec IN-02, IN-08 to IN-13). |
| `LogSource.name()` | The log's file name: the file's final path component, or the ZIP event member's final name component. | Never written to output by the layer. |
| `LogSource.mtime_ms()` | The modification time in whole milliseconds since 1970-01-01T00:00:00Z: the file's, or the ZIP archive's, by floor division of `std.sys.Stat.modified` (as Java's `File.lastModified` truncates). | None. |
| `LogSource.lines(callback)` | Calls back once per line with its `Location` (segment 1, one-based line number counting blank lines), its bytes without the LF and without one CR before it, and its kind: `Line`, `Blank`, `Oversized { length }` or `Unterminated` for a final line without LF. A byte order mark at byte 0 is removed from the first line. For a ZIP member with structural damage, lines stop at the replay boundary of spec IN-12, and the incomplete text after the last LF is not passed on. | Polls the watcher once per read chunk and returns `INTERRUPTED` on a signal. Line ceiling `Limits.max_line_bytes`. |
| `LogSource.bytes(callback)` | Calls back with the selected log's raw decoded bytes, exactly as stored (terminators, CR and any byte order mark included), in bounded chunks, from the same snapshot and after the same verification pass as `lines`. 001b uses it to build `/logs` answers. | Polls the watcher once per chunk. Bounded by `Limits.max_input_bytes` for a plain file and `Limits.max_decoded_bytes` for a ZIP member; it never holds more than one chunk. For a ZIP member with structural damage it stops at the boundary byte (the last LF before detection, inclusive), as `lines` does. |
| `LogSource.finish()` | End-of-input facts: `INPUT_CHANGED` (snapshot re-check, or a replay CRC that differs from the verification pass's) and `IN_PROGRESS_INPUT` conditions, and `boundary`, which says whether a ZIP member's lines stopped at a structural-damage boundary. The caller decides between `CORRUPT_ARCHIVE_DATA` and `CORRUPT_ARCHIVE` from whether the lines before the boundary held an event it counts as useful. | None. |
| `json.pull(bytes)` | A `std.json.Pull` created with `Surrogates.Reject` and depth limit 128, with `parse_counter` for exact `u64` reads (refusing `-0`, negatives, fractions, exponents, leading zeros and values above 2^64 - 1, each with a named reason) and `read_raw` for callers that apply Spark's own number coercions to the raw text. | No allocation per value for skipped content. |

## Guarantees

- The same input gives the same lines, bytes, locations and reading refusals for every command (spec RL-02).
- No byte is read past the size recorded at open, nothing is extracted to disk, and memory is bounded by the line ceiling, one read chunk and the Deflate decoder's window and staging bound.
- Paths and member names are never written to output by the layer.
- Every operation has unit tests: `json.pull` in `source/json_tests.blood` and the rest in `source/reading_tests.blood`, both separate from `analyse`'s replay tests (spec RL-03).
