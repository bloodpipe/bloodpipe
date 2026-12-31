# Engine additions for `api` and `serve`, slice 002

This file lists the changes slice 002 makes to 001b's engine contract ([`specs/001b-api/contracts/engine.md`](../../001b-api/contracts/engine.md)). No operation, answer kind or working-set bound changes. Two types change: `LoadedLog` (see `data-model.md` `LoadedLog`, which maps every 001b field) and `PathOutcome.Unlisted`, whose `field: MissingField` becomes `cause: UnlistedCause`. 001c reads only `input_index` from `Unlisted` and prints the same note, so its plan is unaffected except for the PATH forms it accepts (spec SHS-11). The changes apply after 001b and 001c land.

## `load`

- Each PATH is read through the extended reading layer ([reading-layer.md](./reading-layer.md)): `open`, `select`, `read` (each segment in order, with its start and end events), `finish`.
- The `InventoryReport` is mapped before any line is read, as `data-model.md` `InventoryReport` states for `api`: a repeated index among the read files, a break after the first read index, a status-file count other than one, no event file, and a Databricks rollover set give `PathOutcome.Unlisted` with the cause of [registry.md](./registry.md); a leading gap, repeats before the last compacted file, unrelated entries and sub-directories are read or ignored as Spark reads or ignores them; compaction is read normally.
- gzip content in any segment gives `Unlisted` (cause `gzip`).
- The listing pass and the replay pass each walk the segments in order, one file at a time, with `maybeTruncated` set for every file of an incomplete log and no later file once one file's replay stops (`FsHistoryProvider.parseAppEventLogs`). The listing pass's end-event search re-reads the tail of the last file only.
- A `Truncated` boundary on any segment is replayed from the decoded bytes, Spark's per-file last-line rule deciding the unterminated line, and the walk continues to the next file unless that file's replay stopped; a `Corrupt` boundary fails the load with `CORRUPT_STREAM` (`LoadError`, exit 3).
- The Databricks metadata event is skipped as an unknown event.
- `LoadedLog` takes the shape of `data-model.md` `LoadedLog`, holding a `LoadedFile` per file `/logs` writes; `mtime_ms` is the last event file's (the archive's for a ZIP).
- Ceilings: 001b's catalogue-wide counts (ADR 0009), plus this slice's per-input `max_segments`, `max_directory_entries`, `max_codec_window_bytes` and `max_decoded_bytes`, beside ADR 0009's per-input ceilings (spec LIM-05); `LoadedLog.files` is bounded by `max_directory_entries`.

## `/logs`

- A single file (plain or compressed): one member named after the file, with its stored bytes, as 001b writes it.
- A set: a directory entry `<folder_name>/`, then one stored member `<folder_name>/<name>` per `LoadedFile` in name order (N5 compares members as a set), each streamed from `LogSource.stored_cursor` (N11) after 001b's reopen check, its CRC or length checked at its end, and the producer failing with `INPUT_CHANGED` at the first check that does not hold, before the central directory.
- Working set: unchanged (one descriptor while streaming one member; 368,640 bytes at most).

## Unchanged

`decode_target`, `match_path`, `answer`, `Producer`, the answer kinds, the descriptor and memory bounds and every guarantee of 001b's contract hold as written.
