# Research: rolling, compressed and vendor event logs (slice 002)

**Feature**: [spec.md](./spec.md) · **Plan**: [plan.md](./plan.md) · **Date**: 2026-12-31

Each entry records a decision, its rationale and the alternatives considered. Sources are cited by path, or for Spark by file at tag `v4.1.4` (`core/src/main/scala/org/apache/spark/...`), read on 31 December 2026.

## R1. Spark's rolling layout and reader order

- **Decision**: Reproduce `RollingEventLogFilesWriter` and `RollingEventLogFilesFileReader` exactly where they define the format, and add the brief's stricter checks where they define validity:
  - Event file: a regular file whose name starts with `events_`; its index is the text up to the next `_`, read as a `Long` (`getEventLogFileIndex`). Bloodpipe accepts only ASCII digits up to 2^63 - 1 and refuses any other `events_` name with `UNSUPPORTED_LAYOUT`, where Spark throws.
  - Status file: a regular file whose name starts with `appstatus_`; `.inprogress` at its end means incomplete (`completed`). Spark requires at least one and uses the first it lists; Bloodpipe requires exactly one.
  - Compacted file: name ends `.compact` (`EventLogFileWriter.isCompacted`); sort key index + 0.1; `dropBeforeLastCompactFile` keeps the last compacted file and everything after it.
  - Codec: `codecName` takes the last `.`-separated part after stripping `.compact` and `.inprogress`.
  - Spark's `require((indices.head to indices.last) == indices)` fails on any gap or repeat after the compacted file; Bloodpipe turns a gap into `MISSING_SEGMENT` (brief section 10) and a repeat into `DUPLICATE_SEGMENT`.
  - `/logs`: `zipEventLogFiles` writes `rootPath.getName + "/"`, then every file of `fs.listStatus(rootPath)`, which on Hadoop's local file system omits checksum files (`ChecksumFileSystem`'s default filter: a name starting with `.` and ending `.crc`). The golden `fx1-4.1.4-zstd-rolling` confirms the folder entry, seven segments, the status file and no `.crc`.
  - Replay: `FsHistoryProvider.parseAppEventLogs` replays each file separately with `maybeTruncated = !completed`, and stops at the first file whose `replay` returns false; the listing pass also re-reads the tail of the last file (`lookForEndEvent`), which 001b's listing already reproduces for one file.
- **Rationale**: Section 10 ("implement the pinned Spark reader's event filename grammar"); constitution VIII. Recognising by content rather than by the `eventlog_v2_` prefix serves the brief's own workflow (`bloodpipe analyse ./before`).
- **Alternatives considered**: Requiring the `eventlog_v2_` prefix (rejected: a renamed copy would be refused although its files are unchanged). Ordering by name or modification time (forbidden by section 10).

## R2. Reading a directory safely in Blood

- **Decision**: Open PATH as a directory descriptor; list it through `std.os` (`DirFd.list_dir_into` or a streaming listing if the toolchain offers one, with the entry ceiling checked per entry); classify each entry with `BorrowedDirFd.fstatat` without following links; open each segment with `BorrowedDirFd.open_at_bytes` and `std.os.o_nofollow()`; compare the descriptor's `fstat` with the inventory record; re-list at the end. Task T010 confirms the exact functions, the capability they need (`std.os.Libc` through `.Fs`) and both platforms' behaviour before any inventory code is written; if a needed primitive is missing, the fallback is `std.sys.Fs.lstat` plus open plus an identity comparison, which still detects substitution after the fact, and the gap is recorded as a Blood `pain` issue.
- **Rationale**: Section 13 ("prevent symlink substitution using descriptor-based checks where available"); constitution II. `blood map` lists `std.os.BorrowedDirFd.fstatat`, `open_at_bytes`, `open_dir_at_nofollow`, `list_dir_into`, `std.os.o_nofollow` and `o_directory` in the pinned toolchain.
- **Outcome of task T010 (31 December 2026)**: the fallback applies. Every `std.os.DirFd` and `BorrowedDirFd` call needs `std.os.Libc`, an `extern service` that a package reaches only with `ffi: Ffi {}` in its manifest; Bloodpipe declares no `ffi`, and ADR 0005 makes adding it a reviewed change. `std.sys.Fs`, which the package already has through `.Fs`, gives everything the fallback needs, and `source/dirfd_tests.blood` proves each on the pinned toolchain:
  - `Fs.list_lossless(dir)` lists without following links and returns names that are not UTF-8 apart (APFS refuses such names; Linux file systems accept them);
  - `Fs.stat(path)` is `lstat`: it tells regular files, directories, links and FIFOs (`FileKind.Other`) apart;
  - `Fs.open_os(path, .ReadNonBlockNoFollow)` refuses a final-component link (`O_NOFOLLOW`) and never blocks on a FIFO;
  - `Fs.stat_fd(fd)` gives the opened file's device, inode, size and modification time, so an entry replaced between listing and opening is detected after the fact;
  - a directory opens read-only as a descriptor whose `stat_fd` identity matches its path, which records the directory's own snapshot (N6).

  What the fallback forfeits: an intermediate component replaced by a link between listing and opening is detected only by the identity comparison, not prevented; and `Fs.list_lossless` returns the whole listing at once, so the directory-entry ceiling is checked on the listing's length rather than per entry while listing. Both are recorded for a Blood `pain` issue ("descriptor-relative directory calls without `ffi`"), to be filed by the owner.
- **Alternatives considered**: Path-based `stat` then `open` (rejected: a race window for substitution).

## R3. Inventory facts versus refusals

- **Decision**: The reading layer refuses only what is unsafe or unreadable for every command (symbolic links and non-regular entries, a directory that is not a set, an `events_` name outside the grammar, ZIP safety, nested archives, codec conflicts, unsupported codecs, ceilings). Layout conditions are facts in an `InventoryReport` that each command maps: `analyse` refuses unrelated entries and sub-directories, duplicate segments and bad status files, and marks gaps, compaction and isolated segments partial; `api` and `serve` follow Spark's own checks on the files it reads: a repeated index among the read files, a break after the first read index, and a missing status file give `HISTORY_SERVER_CANNOT_LOAD` (two status files too, as a documented difference, because Spark's choice is not deterministic); a leading gap and repeats before the last compacted file are read as Spark reads them; unrelated entries and sub-directories are ignored; compaction is read silently. Stream boundaries are facts too: the layer reports `Truncated` and `Corrupt` as the decoder found them, and the command decides.
- **Rationale**: 001a's RL-01 already leaves "which code follows from a boundary" to the command; the History Server ignores unrelated files, so refusing them in `api` would fail gate 2's "loads more" criterion; brief section 10 asks `analyse` to refuse them.
- **Alternatives considered**: One refusal policy for all commands (rejected: either `analyse` breaks section 10 or `api` refuses logs the History Server loads).

## R4. Zstandard

- **Decision**: Port `spikes/zstd/codec.blood` (`Stream`, `Tracker`, `Report`, `Fault`) into `codec/zstd.blood` with its tests and vectors, keeping ADR 0003's construction `DecodeOptions.strict_window(remaining_budget, 64 MiB)`. Map faults:

  The last two columns are `analyse`'s mapping; `api` and `serve` treat every `Truncated` alike (answered from the decoded bytes, Spark's per-file last-line rule, replay continuing) and every `Corrupt` as `CORRUPT_STREAM`.

  | Fault | Last segment read | Earlier segment | Code |
  | --- | --- | --- | --- |
  | `Empty` (zero bytes, or a proper prefix of the signature, in a codec-named file) | Truncated | Corrupt | `TRUNCATED_STREAM` or `CORRUPT_STREAM_DATA` |
  | `TruncatedFrameHeader`, `TruncatedBlock`, `MissingFrameEnd`, `MissingChecksum`, `TruncatedSkippable` | Truncated | Corrupt | as above |
  | `Corrupt`, `ChecksumMismatch`, `TrailingGarbage` | Corrupt | Corrupt | `CORRUPT_STREAM_DATA` |
  | `WindowTooLarge`, `OutputLimit` | Ceiling | Ceiling | `RESOURCE_LIMIT`, exit 6 |
  | `NeedsDictionary` | Unsupported | Unsupported | `UNSUPPORTED_CODEC`, exit 3 |
  | `Io` | Unreadable | Unreadable | `INPUT_UNREADABLE`, exit 3 |
  | `NotZstd` | Not reachable: the codec is chosen by signature. | | |

  Any "Truncated" or "Corrupt" with no useful event replayed before it becomes `CORRUPT_STREAM`, exit 3.
- **Rationale**: ADR 0003 decisions 1 to 6 and its consequence "Partial bytes need a policy", answered in the spec's clarifications.
- **Alternatives considered**: Stopping at `verified` (rejected: `api` would differ from the History Server on every abrupt capture, and `analyse` would lose complete, structurally valid lines that Spark shows).

## R5. The 64 MiB window

- **Decision**: Keep the ceiling. Limit tests: a 64 MiB-window stream (from `spikes/zstd/`'s generator) is decoded under 192 MiB peak RSS; a 128 MiB window and a 1 TiB declared size give `RESOURCE_LIMIT` at under 16 MiB RSS. Slice 004's scale suite adds a level-21 Spark capture before the ceiling is confirmed or lowered.
- **Rationale**: Section 13; ADR 0003 consequences; constitution V (changing a ceiling needs measurements).
- **Alternatives considered**: Lowering to 8 MiB now (rejected: refuses level-19-plus logs without measurement).

## R6. gzip

- **Decision**: `codec/gzip.blood` wraps `std.compress.gzip.Decoder` (`push_bounded`, `finish_bounded`, `members`, `staged_input`) with a fault classifier: a stream that ends inside a member is truncated; a CRC-32 or `ISIZE` mismatch, a bad header, or bytes after the last member that do not start a member are corrupt. Memory: the 32 KiB window plus the bounded staging of `push_bounded`. Task T011 confirms the decoder's multi-member behaviour and its error variants on the pinned toolchain.
- **Rationale**: Section 10 ("gzip as an optional vendor extension subject to a real fixture"); U2 and Sync Computing show Databricks rotations as gzip.
- **Alternatives considered**: A first-party package (rejected: std already has a streaming decoder).

## R7. LZ4 (lz4-java `LZ4BlockOutputStream`)

- **Decision**: `codec/lz4.blood` decodes Spark's framing: an 8-byte magic `LZ4Block`, a token (method `0x10` raw or `0x20` LZ4 in the high nibble; compression level in the low nibble, block size `1 << (10 + level)`), compressed length and decompressed length (little-endian 32-bit), a checksum (little-endian 32-bit, XXHash32 of the decompressed block with seed `0x9747b28c`, masked to 28 bits), then the block. A block with both lengths 0 ends one stream; another stream may follow (Spark's reader passes `disableConcatenationOfByteStream = false`). A declared decompressed length above `1 << (10 + level)` or above 64 MiB is refused before allocation. Truncation: input ends inside a header or block, or after the last block without an end block. Corruption: a bad magic, an unknown method, a raw block whose lengths differ, a block that decodes to a different length, or a checksum mismatch. XXHash32 is written in Bloodpipe (std has only `Xxh64`) and tested on the published reference vectors. The raw LZ4 block decoder is either the first-party `lz4` package, if its block API decodes into a caller-bounded buffer, or Bloodpipe's own; task T015 decides and records the dependency in a decision record (constitution VII).
- **Rationale**: Spark's `LZ4CompressionCodec` (`CompressionCodec.scala`, lines 130 to 161); `fixtures/capture/scan.py`'s independent decoder agrees on the FX1 captures.
- **Alternatives considered**: The LZ4 frame format (rejected: Spark does not write it).

## R8. Snappy (snappy-java `SnappyOutputStream`)

- **Decision**: `codec/snappy.blood` decodes a 16-byte header (`0x82 SNAPPY 0x00`, then two big-endian 32-bit version fields), then chunks of a big-endian 32-bit compressed length and a raw Snappy block; a repeated header between chunks starts a concatenated stream. The raw block's varint length is checked against 64 MiB before allocation. No checksum exists, so only structural damage is detectable. Raw block decoding comes from the first-party `snappy` package or Bloodpipe's own, decided in task T016 with a decision record.
- **Rationale**: Spark's `SnappyCompressionCodec`; `scan.py`'s decoder.
- **Alternatives considered**: The Snappy framing format with CRC-32C (rejected: Spark does not write it).

## R9. LZF (compress-lzf `LZFOutputStream`)

- **Decision**: `codec/lzf.blood` decodes chunks: `ZV`, a type byte (0 uncompressed with a big-endian 16-bit length, 1 compressed with big-endian 16-bit compressed and uncompressed lengths), then the payload. Chunk lengths are at most 65,535, so memory is fixed. The LZF block decoder is Bloodpipe's own (no package exists), about 40 lines, with back-reference bounds checked.
- **Rationale**: Spark's `LZFCompressionCodec`; `scan.py`'s decoder.
- **Alternatives considered**: None; no Blood package exists.

## R10. The codec framing gate (COD-06)

- **Decision**: For each of LZ4, Snappy and LZF, the gate is: (1) both FX1 captures decode to the decoded SHA-256 and byte count that Spark's own `EventLogFileReader.openEventLog` recorded in the capture's `MANIFEST.json`; (2) synthetic vectors written by `tests/codec/make_vectors.py` (independent Python encoders producing stored and compressed blocks, and the damaged variants) decode as expected at chunk sizes 1, 2, 3, 7, 64, 4096, 65536 and 1048576 bytes; (3) a differential fuzz of 3,000 damaged streams per codec against `scan.py`'s decoders finds no unsafe acceptance. The outcome of each gate is recorded in `docs/decisions/` (the codec decision record, task T048) and in the plan's gate record. A failing codec keeps `UNSUPPORTED_CODEC` and its tests assert the refusal.
- **Rationale**: Section 10 ("Spark LZ4, LZF and Snappy require independent framing tests"); ADR 0003's evidence standard.
- **Alternatives considered**: Shipping without Spark-generated bytes (rejected: constitution VIII).

## R11. Databricks rollover

- **Decision**: Recognise a set by content, only in a directory with no Spark v2 name (Spark names are checked first, so Spark sets never have their other files opened): at least one visible regular file begins with a valid `DBCEventLoggingListenerMetadata` record. Read each part's first line (bounded by the 16 MiB line ceiling) during inventory, through its codec, projecting only the metadata's approved keys. Order by `Rollover Number`; require one `SparkContext Id`; refuse repeats and unknowable order; mark gaps partial.
- **Rationale**: Section 10 ("explicit recogniser ... never order by modification time ... `AMBIGUOUS_ORDER`"); the tool-survey decision adopting Sync Computing's documented rules (`docs/research/existing-tools.md`); the fetched samples show the current `eventlog` (plain, number 2) and rotated `eventlog-<date>.gz` parts (numbers 0 and 1), whose names do not sort by number.
- **Alternatives considered**: Ordering by the date in the rotated names (rejected: names are untrusted and the current part has none). Accepting a part without metadata at the end (rejected: section 10, "if sequence cannot be inferred unambiguously, reject").

## R12. Vendor family evidence

- **Decision**: `databricks_classic` from a valid metadata record plus a usable standard event; `emr` from a `-amzn-<digits>` suffix on the validated version; `spark` otherwise.
- **Rationale**: Section 6 ("only with positive format evidence"); the accepted change's settings allowlist forbids reading other properties. The Sync EMR sample `emr.zip` carries `3.0.1-amzn-0`; `emr_missing_sql_events.zip` carries `2.4.4` and reports `spark` (escalation E2).
- **Alternatives considered**: Inferring EMR from host names or YARN application IDs (rejected: host names are excluded fields, and YARN IDs are not EMR-specific).

## R13. ZIPs of sets

- **Decision**: Extend 001a's `source/zip.blood`: membership classification gains the rolling and rollover roles; the verification pass runs over every event member before replay, capturing each Databricks part's first line; replay streams members in inventory order, each through Deflate (or Stored) then its codec. Members stay inside one folder or at the root. Two decoders chain with fixed memory (the 32 KiB Deflate window and staging bound, plus the codec's bound).
- **Rationale**: The accepted change ("slice 002 rolling and compressed members"); 001a IN-08 to IN-13.
- **Alternatives considered**: Extracting to the scratch directory (rejected: the accepted change forbids extraction to disk).

## R14. `api` and `serve` on sets

- **Decision**: The engine's `load` takes the layer's ordered segments: the listing pass and the replay pass each walk them in order, per file, with Spark's per-file `maybeTruncated` and stop rule; `LoadedLog` gains a list of `LoadedFile` records (stored name, size, identity, modification time, ZIP member CRC) for `/logs`; `lastUpdated` is the last event file's modification time (the archive's for a ZIP). `/logs` for a set writes the folder entry and every file of the set except checksum sidecars, from the stored bytes, each file reopened and checked as 001b's N3 to N5 check one file. Inputs the History Server cannot list are refused with `HISTORY_SERVER_CANNOT_LOAD` and a cause from a fixed list. Codec corruption is `CORRUPT_STREAM`.
- **Rationale**: `docs/shs-compatibility.md`; 001b's engine contract; the goldens.
- **Alternatives considered**: Decoding to scratch and reusing the one-file path (rejected: doubles I/O, and `/logs` must stream stored bytes anyway).

## R15. Expected outputs

- **Decision**: `analyse`: new hand-written vectors and reducer extensions from task OR1 (tasks T020 to T024 in phase 3 and T052 in phase 4); the reducer gains inventory, codecs (Python 3.14's `compression.zstd`, which CI pins, and `fixtures/capture/scan.py`'s or its own decoders for the rest), Databricks ordering and families, and computes the reports for FX1 and Sync inputs, whose job outcomes and decoded digests are cross-checked against the captures' `expected/` and `MANIFEST.json`. `api`: the committed goldens for every FX1 input; new goldens captured by the goldens owner for the synthetic inputs task T006 lists (T006 is the canonical list). A ZIP of a rolling set has no golden of its own: the History Server cannot read a ZIP as a log, so the directory's golden is its oracle (N1, N5). AC-04: generated forms of every oracle vector, written by `oracle/vectors/forms.py` with independent encoders (stored Zstandard blocks, gzip from Python's standard library, stored LZ4, Snappy literals, LZF uncompressed chunks), compared with the plain report.
- **Rationale**: Constitution IX; brief section 15.
- **Alternatives considered**: Using Bloodpipe's plain report as the expectation for compressed forms (allowed only as an equivalence check between Bloodpipe runs, EQ-01, never as an expected value).

## R16. Schema version

- **Decision**: Publish `schema/report-1.N.schema.json`, N the next free minor, as a copy of 1.0 with `source.family` an enum of three, `source.segments` an integer 1 to 10,000, `source.compacted` a boolean, and the warning `segment`/`line` independent nulls (already allowed). `schema_version` becomes `1.N` in every document. Coordinate with slice 003, which also adds fields: the first slice to land takes 1.1. N is fixed in phase 2 (task T019), before any expectation uses it.
- **Constitution amendment A1**: constitution VI bullet 3 says "a minor release may only add optional fields", while `schema/README.md` says "a minor release may add optional fields, codes and enum values", and brief section 6 already defines `databricks_classic` and `emr` as v1 values of `family`, with `segments` counting files consumed. Widening `family`, `segments` and `compacted` therefore needs bullet 3 amended to match. Drafted wording (a MINOR amendment, 1.3.0, committed on its own by the owner): "A schema major change needs a migration note and a new golden suite; a minor release may add optional fields, registry codes, and values or ranges of an existing field that the brief already defines or implies (such as `source.family`'s three families and `source.segments` counting the files consumed), and republishes the schema beside the earlier file." `/speckit.implement` waits for it.
- **Rationale**: `schema/README.md` version rules; constitution VI; brief section 6.
- **Alternatives considered**: Editing 1.0 in place (rejected: the README promises 1.0 describes a 1.0 producer exactly).

## R17. Ceilings

- **Decision**: Reuse section 13's 10,000 segments and 64 GiB decoded; add `max_directory_entries` (32,768, provisional, covering one Hadoop `.crc` sidecar per segment and the status file) in a decision record with measurements (task T073); codec window and block ceilings at 64 MiB. For `api` and `serve`, 001b's count ceilings count over the catalogue (ADR 0009); the segment, directory-entry, window and decoded-byte ceilings count per input, beside ADR 0009's per-input ceilings, because section 13 sets segments and decoded bytes per application. T073's record states this scope against ADR 0009, with measurements, as constitution V requires for a ceiling change.
- **Rationale**: Constitution V; section 13.
- **Alternatives considered**: Applying 001a's 10,000 archive-entry ceiling to directories (rejected: a 10,000-segment directory copied from HDFS holds 10,000 `.crc` files too).

## R18. V09 reconciliation

- **Decision**: `tests/golden/test_v09.py` compares, for every FX1 capture, `analyse`'s job outcomes, stage attempts with their outcomes, per-stage-attempt task counts and per-stage totals (`executor_run_ms` with `executorRunTime`, `jvm_gc_ms` with `jvmGcTime`, `input_bytes` with `inputBytes`, `shuffle_read_bytes` with `shuffleLocalBytesRead + shuffleRemoteBytesRead`, `shuffle_write_bytes` with `shuffleWriteBytes`, `disk_spill_bytes` and `memory_spill_bytes`) with the History Server golden's `/jobs` and `/stages?details=false` bodies. Differences with a semantic reason (the History Server's stored negated metrics for unsuccessful tasks, write points, retention) are listed in `eval/results/002-v09.md`.
- **Rationale**: Section 15, V09; SC-02.
- **Alternatives considered**: None; V09 is in the ship gate.

## R19. Determinism of directory order

- **Decision**: Order depends only on parsed indices and rollover numbers; ties are refused (`DUPLICATE_SEGMENT`). Tests create the same set with entries in forward and reverse creation order and compare bytes.
- **Rationale**: SC-03; V08.

## R20. Strict mode and detection order

- **Decision**: Inventory defects are detected before the first line, in this order: `COMPACTED_SOURCE`, `MISSING_SEGMENT` (in segment order), `ISOLATED_SEGMENT`. Codec boundaries are detected while reading, in segment order; end-of-input conditions keep 001a's order. `--strict` stops at the first.
- **Rationale**: 001a's registry rule "strict mode stops at the first partial-marking defect in detection order".
