# Shared reading layer additions, slice 002

This contract extends [001a's reading layer](../../001-analyse-plain-log/contracts/reading-layer.md) (RL-01 to RL-03, with 001b's N1 to N5) for every input form of this slice (spec RL-04 to RL-07). `analyse`, `api` and `serve` (through 001b's engine) all read through it. The additions are numbered N6 to N13 after 001b's; none changes what `analyse` reports for a plain file or a single-file ZIP, which 001a's tests keep proving.

## Modules

| Module | Holds |
| --- | --- |
| `source/reading.blood` | The facade, extended: `select` returns a multi-segment `LogSource`. |
| `source/inventory.blood` | Directory listing, entry classification, the Spark grammar, ordering, `InventoryReport` (new). |
| `source/rollover.blood` | Databricks first-record reading and ordering (new). |
| `source/zip.blood` | 001a's reader, with set membership and multi-member verification. |
| `source/sniff.blood` | 001a's sniffer: a codec signature now selects a decoder instead of refusing. |
| `codec/stream.blood` | The `CodecStream` interface: push chunks, take decoded bytes, end with a `StreamBoundary` (new). |
| `codec/zstd.blood`, `codec/gzip.blood`, `codec/lz4.blood`, `codec/snappy.blood`, `codec/lzf.blood`, `codec/xxhash32.blood` | One decoder each (new). |

## Operations

| Operation | Change | Refusals and facts |
| --- | --- | --- |
| `open(path, limits, watcher)` (N6) | Accepts a directory: opens a directory descriptor and records the directory's own snapshot. | 001a's refusals, except that a directory is no longer `UNSUPPORTED_INPUT`. |
| `select(input)` (N7) | Returns a `LogSource` over an ordered list of `Segment`s and an `InventoryReport` (`data-model.md`). For a directory: lists entries (ceiling per entry), classifies them without following links, parses names, reads Databricks first records through their codecs, orders. For a ZIP: 001a's membership with set roles, then the verification pass over every event member. For a file: one segment; the Spark-name check for `isolated_segment`. | Refusals for every command: `UNSAFE_DIRECTORY_ENTRY`, `UNSUPPORTED_LAYOUT` for a directory that is not a recognised set or an `events_` name outside the index grammar, 001a's ZIP refusals, `NESTED_ARCHIVE`, `CODEC_CONFLICT`, `UNSUPPORTED_CODEC`, `RESOURCE_LIMIT`. Every other layout condition is a fact in `InventoryReport`, never a refusal (research R3). `CORRUPT_STREAM` is never the layer's: a boundary is a fact, and the command decides from what it replayed. |
| `LogSource.report()` (N8) | The `InventoryReport`. | None. |
| `LogSource.segments()` (N9) | The ordered `Segment`s: ordinal, internal name, codec, stored size, modification time in milliseconds, identity, ZIP CRC. | None. |
| `LogSource.lines(callback)` | Now per segment in order: lines numbered from 1 within each segment, `Location.segment` the ordinal, line kinds as 001a; a codec's decoded bytes flow through the same line reader; a segment's last line without LF is `Unterminated`. When a segment's stream ends, the layer calls `on_segment_end` (N13) before passing on the text after the segment's last LF, and follows the command's answer; at a `Corrupt` boundary the layer always drops that text and reads no later segment. | Polls the watcher every 8 MiB of decoded line bytes, at a line boundary (and at each segment's first chunk and every 64 MiB stored; PR #6); opens each segment relative to the directory descriptor without following links and checks it against its record, giving a `changed` fact and stopping if it differs. |
| `LogSource.on_segment(callback)` (N10) | Called before each segment's first line with its ordinal, so a command can locate whole-segment codes. | None. |
| `LogSource.on_segment_end(callback)` (N13) | Called once per segment when its stream ends, with its ordinal and `StreamBoundary`, before any text after the segment's last LF is passed on. The callback answers `Continue` (pass the text on as an `Unterminated` line, then read the next segment) or `DropAndStop` (drop the text uncounted and read no later segment). For a `Corrupt` boundary the layer drops and stops whatever the answer. `analyse` answers `DropAndStop` for `Truncated` on a segment that is not last (spec COD-04) and `Continue` otherwise; `api` answers `Continue`. | None. |
| `LogSource.stored_files()` (N11) | Every regular file of the set except checksum sidecars, in name order, with stored sizes and snapshots, for `/logs`; and a `stored_cursor(file)` giving the file's stored (not decoded) bytes in bounded chunks, reopened with 001b's N3 identity check and finished with its end-of-file checks. | `INPUT_CHANGED`, `INPUT_UNREADABLE` as 001b's N3 and N4. |
| `LogSource.finish()` | Adds `boundaries` (one `StreamBoundary` per segment that did not end `Clean`), the directory re-list result as `changed`, and `in_progress` from the status file. | None. |
| `rollover_first_record(bytes)` (N12) | Projects only `DBCEventLoggingListenerMetadata`'s approved keys from one line, for ordering (spec RL-06). | Returns invalid rather than failing; the caller sets `ambiguous_order`. |

## Guarantees

- One decoder is live at a time (spec COD-08); memory is bounded by the line ceiling, one read chunk, the Deflate window and staging bound for a ZIP member, and the codec's window or block ceiling.
- Every segment's decoded bytes are charged to one `max_decoded_bytes` budget (spec COD-10).
- Order depends only on indices and rollover numbers (spec INV-04, VEN-04); listing order and times never matter.
- Names never leave the layer except through `stored_files()`, which only `/logs` writes into a ZIP body.
- Each operation and each decoder has unit tests in `source/*_tests.blood` and `codec/*_tests.blood`, separate from replay (spec RL-07).
