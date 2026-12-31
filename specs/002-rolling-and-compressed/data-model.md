# Data model: rolling, compressed and vendor event logs (slice 002)

**Feature**: [spec.md](./spec.md) · **Plan**: [plan.md](./plan.md) · **Date**: 2026-12-31

This model extends 001a's (`specs/001-analyse-plain-log/data-model.md`) and 001b's (`specs/001b-api/data-model.md`). Tasks cite fields as `data-model.md` `Entity.field`. Codes are in [contracts/registry.md](./contracts/registry.md); the layer's operations in [contracts/reading-layer.md](./contracts/reading-layer.md).

Types follow 001a: `u64` is parsed exactly; `i64` is a signed 64-bit integer parsed exactly; names are bytes, internal only, never emitted by `analyse`.

## Limits (additions)

001a's `Limits` gains these fields; the binary uses the defaults and only tests lower them.

| Field | Default | On reaching it |
| --- | --- | --- |
| `max_segments` | 10,000 | `RESOURCE_LIMIT`, exit 6, checked before inserting an event file or Databricks part into the inventory (brief section 13). |
| `max_directory_entries` | 32,768 (provisional; decision record with measurements) | `RESOURCE_LIMIT`, exit 6, checked per entry while listing a directory. |
| `max_codec_window_bytes` | 67,108,864 (64 MiB) | Zstandard window, LZ4 block and Snappy block above it: `RESOURCE_LIMIT`, exit 6, before allocation. LZF chunks are at most 65,535 bytes by format. |
| `max_decoded_bytes` | 68,719,476,736 (64 GiB; 001a) | Now charged across every segment of one input. |

## InputForm

What `select` found at PATH (spec INV-01, ARC-01).

| Value | Meaning |
| --- | --- |
| `SingleFile { codec }` | One regular file, or one ZIP candidate member, plain or compressed. |
| `SparkRolling` | A Spark v2 rolling set in a directory or a ZIP folder (INV-02). |
| `DatabricksRollover` | A Databricks rollover set in a directory or a ZIP folder (VEN-04). |

Container: `File`, `Directory` or `Zip` (001a's ZIP rules). A `Directory` must hold a `SparkRolling` or `DatabricksRollover` set (INV-12).

## InventoryEntry

One directory entry or ZIP member. Held only during inventory; the consumed ones become `Segment`s.

| Field | Type | Constraint |
| --- | --- | --- |
| `name` | bytes | Final name component; internal only (PRV-04). |
| `kind` | enum `Regular`, `Directory`, `Symlink`, `Other` | From `fstatat` without following links, or the ZIP member's mode. `Symlink` and `Other` refuse the input: `UNSAFE_DIRECTORY_ENTRY` (directory) or `UNSAFE_ARCHIVE_MEMBER` (ZIP). |
| `role` | enum `EventFile { index, compacted }`, `StatusFile { in_progress }`, `Hidden`, `RolloverPart`, `Unrelated`, `SubDirectory` | From the name grammar (INV-02, INV-03) and, for rollover sets, the first record (VEN-04). |
| `index` | u64 ≤ 2^63 - 1 | `EventFile` only; ASCII digits; compared by value. |
| `identity` | (device, inode) | Directory entries only; compared at open and at the end (INV-09). |
| `size` | u64 | Stored size; reading stops here. A ZIP member's sizes are 001a's `ArchiveMember`'s. |
| `mtime` | `std.time.Timestamp` | Compared exactly at the end; the last event file's, in milliseconds, is `api`'s `lastUpdated`. |
| `codec_suffix` | enum `None`, `Zstd`, `Zst`, `Lz4`, `Lzf`, `Snappy`, `Gz`, `Other` | Spark's `codecName` rule: the last `.` part after removing `.compact` and `.inprogress`. |

**Validation**: names of directory entries are at most 1,024 bytes (else `UNSAFE_DIRECTORY_ENTRY`). An event file's own `.inprogress` suffix is only stripped for the codec suffix, as Spark strips it; a rolling set's in-progress marker is its status file.

## InventoryReport

The layout facts `select` hands to the command (spec RL-05). The layer refuses nothing here; the command maps each fact.

| Field | Type | `analyse` | `api` and `serve` |
| --- | --- | --- | --- |
| `form` | `InputForm` | Reported in `source`. | Selects the listing and `/logs` shape. |
| `unrelated_entries` | u64 | > 0: `UNSUPPORTED_LAYOUT`, exit 3. | Ignored. |
| `sub_directories` | u64 | > 0: `UNSUPPORTED_LAYOUT`, exit 3. | Ignored. |
| `event_files` | u64 | 0: `NO_USABLE_EVENTS`, exit 3. | 0: `HISTORY_SERVER_CANNOT_LOAD` (cause `no event file`, from 001b's no-application-start cause). |
| `status_files` | u64 | ≠ 1: `UNSUPPORTED_LAYOUT`, exit 3. | 0: `HISTORY_SERVER_CANNOT_LOAD` (cause `status file`); 2 or more: the same cause, a documented difference. |
| `duplicate_index` | enum `None`, `InReadRange`, `BeforeRead` | Any duplicate: `DUPLICATE_SEGMENT`, exit 3. | `InReadRange`: `HISTORY_SERVER_CANNOT_LOAD` (cause `segment index`); `BeforeRead` (files before the last compacted file, or a compacted file Spark drops): ignored, as Spark ignores them. |
| `gaps` | list of `{ordinal, leading}`, at most `max_segments` | One `MISSING_SEGMENT` per entry (partial), the leading gap included. | Any gap with `leading` false: `HISTORY_SERVER_CANNOT_LOAD` (cause `segment index`); a leading gap is read as Spark reads it. |
| `compacted` | bool | `COMPACTED_SOURCE` (partial); `source.compacted`. | Read normally. |
| `isolated_segment` | bool | `ISOLATED_SEGMENT` (partial). | Ignored (a single log). |
| `in_progress` | bool | `IN_PROGRESS_INPUT` (partial). | Completion for listing and N2. |
| `ambiguous_order` | bool | `AMBIGUOUS_ORDER`, exit 3. | `HISTORY_SERVER_CANNOT_LOAD` (cause `Databricks rollover`). |
| `context_ids` | count of distinct `SparkContext Id` values | > 1: `MULTIPLE_APPLICATIONS`, exit 3. | Not reached (the set is refused). |

## Segment

One file read, in read order (spec INV-08, SRC-01).

| Field | Type | Constraint |
| --- | --- | --- |
| `ordinal` | u64, 1 to `max_segments` | One-based read order; `Location.segment`. |
| `entry` | `InventoryEntry` | Its record at inventory. |
| `codec` | `Codec` | From the signature (COD-01). |
| `last` | bool | The last segment read; decides truncation versus corruption (COD-03, COD-04). |

## Codec

| Value | Signature | Window or block bound | Checksum |
| --- | --- | --- | --- |
| `Plain` | None of the below. A file whose suffix names a codec and whose content is empty or a proper prefix of that codec's signature is that codec, truncated (spec COD-01). | None. | None. |
| `Zstd` | `28 B5 2F FD` (or a skippable frame `5? 2A 4D 18`). | Frame window ≤ 64 MiB. | Optional per frame (Spark writes none). |
| `Gzip` | `1F 8B`. | 32 KiB window. | CRC-32 and length per member. |
| `Lz4` | `LZ4Block`. | Block ≤ `1 << (10 + level)` and ≤ 64 MiB. | XXHash32 (seed `0x9747b28c`, 28 bits) per block. |
| `Snappy` | `82 53 4E 41 50 50 59 00`. | Raw block ≤ 64 MiB. | None. |
| `Lzf` | `ZV`. | Chunk ≤ 65,535 bytes. | None. |

`Lz4`, `Snappy` and `Lzf` are enabled only when their gate passed (`CodecGate`); otherwise their signature gives `UNSUPPORTED_CODEC`. A skippable Zstandard frame at the start is recognised by its magic range `0x184D2A50` to `0x184D2A5F` (little-endian).

## StreamBoundary

The end of one segment's codec stream (spec COD-03, COD-04; research R4).

| Field | Type | Constraint |
| --- | --- | --- |
| `kind` | enum `Clean`, `Truncated`, `Corrupt` | From the codec fault table of research R4 (and its gzip, LZ4, Snappy and LZF equivalents), as the layer reports it; the layer never reclassifies. `analyse` treats `Truncated` on a segment with `last` false as `Corrupt` (spec COD-04); `api` and `serve` do not (spec SHS-06). |
| `segment` | u64 | The segment's ordinal. |
| `decoded` | u64 | Bytes handed to the line reader. |
| `verified` | u64 | Bytes up to the last complete frame, block or chunk. |

**Transitions**: the layer delivers each boundary through `on_segment_end` (contracts/reading-layer.md, N13) before the text after the segment's last LF. `Clean` continues to the next segment. `Truncated`: the layer passes on every decoded byte (unless the command answers `DropAndStop`), an unterminated final line keeps its kind, and the command decides: `analyse` gives `TRUNCATED_STREAM` on the last segment and stops as for `Corrupt` on an earlier one; `api` applies Spark's per-file last-line rule and continues to the next file. `Corrupt`: lines end at the last LF before detection, the rest is dropped uncounted, no later segment is read; `analyse` gives `CORRUPT_STREAM_DATA` after a useful event, `CORRUPT_STREAM` (exit 3) otherwise; `api` gives `CORRUPT_STREAM` (exit 3).

## RolloverPart

A Databricks file (spec VEN-04, VEN-05).

| Field | Type | Constraint |
| --- | --- | --- |
| `rollover_number` | u64 | From the first record; the only order key. |
| `context_id` | i64 | `SparkContext Id`; equal across parts; internal only. |
| `entry` | `InventoryEntry` | Its file or member. |

## DatabricksMetadata (approved keys)

`DBCEventLoggingListenerMetadata` joins 001a's used metadata events (spec VEN-01).

| Parent | Key | Type | Req |
| --- | --- | --- | --- |
| record | `Event` | `"DBCEventLoggingListenerMetadata"` | req |
| record | `Spark Version` | string, 001a's version grammar; outside it: `INVALID_VERSION`, record stays valid | opt |
| record | `Rollover Number` | u64 | req |
| record | `SparkContext Id` | JSON integer from -2^63 to 2^63 - 1, no fraction, exponent or `-0` | req |

`Timestamp` and every other key are skipped unread (constitution II: only approved keys are decoded, and nothing uses the timestamp).

A missing required key, a wrong type or a repeated approved key makes the record invalid (`INVALID_RECORD`). When it is a part's first record during inventory, an invalid or absent metadata record makes order unknowable (`AMBIGUOUS_ORDER`).

## Source (changes to 001a)

| Field | Type | Constraint |
| --- | --- | --- |
| `family` | enum `spark`, `databricks_classic`, `emr` | Spec VEN-02. |
| `spark_version` | string or null | 001a's rules; may come from the Databricks metadata (VEN-03). |
| `segments` | integer 1 to 10,000 | Files read (SRC-01). |
| `compacted` | boolean | A compacted file was read (INV-06). |

## Location (changes to 001a)

| Field | Type | Constraint |
| --- | --- | --- |
| `segment` | integer or null | The segment's ordinal; null only for end-of-input conditions. |
| `line` | integer or null | One-based within the segment; null for whole-segment codes (SRC-02) and end-of-input conditions. |

## CodecGate

The recorded outcome of COD-06 for one codec.

| Field | Type | Constraint |
| --- | --- | --- |
| `codec` | `Lz4`, `Snappy`, `Lzf` | |
| `passed` | bool | All three checks of research R10. |
| `evidence` | path | The decision record holding the digests, vector counts and fuzz totals. |

## OrderManifest

The test-side record of the approved Databricks order (spec VEN-07). Committed as `fixtures/vendor/databricks-rollover-order.json`; it lists no content, only digests and numbers.

| Field | Type | Constraint |
| --- | --- | --- |
| `source` | string | `sync-computing-logs` and the member path prefix in `fixtures/corpus.lock.json`. |
| `members` | list of `{sha256, rollover_number}` | In approved order; SHA-256 of each member's stored bytes. |
| `approved_by`, `approved_on` | string, date | The reviewer and date; written before Bloodpipe reads the members. |

## LoadedLog (changes to 001b)

001b's `LoadedLog` describes one file. For this slice it describes one input:

| Field | Type | Constraint |
| --- | --- | --- |
| `form` | `InputForm` | |
| `files` | list of `LoadedFile`, at most `Limits.max_directory_entries`, checked before each insertion (`RESOURCE_LIMIT`, exit 6) | Every file `/logs` writes, in name order: the event files read and not read, the status file and other non-checksum regular files, unrelated and hidden ones included (SHS-04). |
| `folder_name` | bytes or none | The directory's or ZIP folder's name (or the archive's name without `.zip` for a set at a ZIP's root); none for a single file. |
| `mtime_ms` | i64 | The last event file's, in milliseconds; the archive's for a ZIP (SHS-03). |
| `in_progress` | bool | The status file's name for a set; the file name for a single file. |

`LoadedFile`: `name` (bytes), `size` (u64, stored), `snapshot` (001a's `InputSnapshot`), `member_crc32` (`Option<u32>`). A `/logs` producer reopens each file in turn under 001b's N3 to N5 rules.

001b's one-file fields map as follows: `LoadedLog.name` becomes, for a set, `folder_name` (the name `AMBIGUOUS_LOG_NAME` compares, as the History Server would see two log directories of one name), and for a single file the file's name as before; `LoadedLog.path` is kept (the PATH as given); `LoadedLog.snapshot`, `LoadedLog.size` and `LoadedLog.member_crc32` move into each `LoadedFile`. 001b's `PathOutcome.Unlisted { input_index, field: MissingField }` becomes `Unlisted { input_index, cause: UnlistedCause }`, where `UnlistedCause` is 001b's `MissingField` causes or one of this slice's causes ([contracts/registry.md](./contracts/registry.md)); `serve`'s note is unchanged.

## Registry codes added

The finite list is [contracts/registry.md](./contracts/registry.md): errors `UNSAFE_DIRECTORY_ENTRY`, `DUPLICATE_SEGMENT`, `AMBIGUOUS_ORDER`, `CORRUPT_STREAM`; warnings `MISSING_SEGMENT`, `COMPACTED_SOURCE`, `ISOLATED_SEGMENT`, `TRUNCATED_STREAM`, `CORRUPT_STREAM_DATA`; and new `HISTORY_SERVER_CANNOT_LOAD` causes.
