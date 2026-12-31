---

description: "Task list for slice 002: rolling, compressed and vendor event logs"
---

# Tasks: rolling, compressed and vendor event logs

**Input**: Design documents from `specs/002-rolling-and-compressed/`

**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/](./contracts/), [quickstart.md](./quickstart.md)

**Tests**: Required. Brief section 17 asks for "failing tests before feature code", and constitution principle IX requires it. Every test task comes before the code it covers and must fail when first run.

**Expected values**: Only from these oracles, and every test names its own (constitution IX):

- **Hand-written vectors and the reference reducer** in `oracle/` (task OR1's additions below), for every `analyse` report.
- **Spark itself**: each FX1 capture's `expected/` (job outcomes, rows) and `MANIFEST.json` (Spark's own decoded byte count and SHA-256 per event file), for codec output and job outcomes.
- **The pinned History Server 4.1.4**: the committed goldens under `goldens/shs-4.1.4/` through `goldens/check.py`, and the new synthetic set goldens once the goldens owner captures them (plan, "Needed changes"), for every `api` answer and for V09.
- **Independent decoders and encoders**: `fixtures/capture/scan.py`'s decoders, Python's standard library (`gzip`, `zlib`, `zipfile`, and `compression.zstd` on Python 3.14 or later) and the encoders of task T002, for codec vectors.
- **The approved order manifest** `fixtures/vendor/databricks-rollover-order.json`, for Databricks order.

Never from Bloodpipe's own output, and never from `proto/`. For AC-04, the expectation of every generated form is the hand-written expectation of its plain vector (spec EQ-01). A test whose oracle does not exist yet is skipped with its reason; it is never given an expectation from elsewhere.

**Gate**: `/speckit.implement` for this slice waits for: (1) this feature's `/speckit.analyze` reporting no critical, high or medium finding; (2) the owner committing constitution amendment A1 (research R16), on its own; (3) 001a's owner accepting the reading-layer additions N6 to N13 ([contracts/reading-layer.md](./contracts/reading-layer.md)) into `specs/001-analyse-plain-log/contracts/reading-layer.md`. Phase 5 (`api` and `serve`) also waits for 001b and 001c to be merged and their acceptance runs to pass, and for 001b's owner to accept [contracts/engine-additions.md](./contracts/engine-additions.md). The acceptance run T082 waits for the goldens owner's synthetic set goldens and the fixtures owner's FX2 capture. Escalations E1, E2 and E3 (plan) do not block: their defaults are specified and tested.

**Organisation**: Three user stories from the spec: US2 (P1, rolling, compressed and archived exports for `analyse`), US9 (P2, Databricks Classic and EMR), US10 (P1, `api` and `serve` for these inputs, after 001b and 001c). US2 is the MVP. Setup and Foundational phases carry no story label. Requirement IDs are the spec's.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel with other [P] tasks of its phase once the dependencies it states are complete: it writes a different file and needs no other unfinished task.
- **[Story]**: The user story the task serves.
- Every task names its files, its requirement IDs, and, where it implements a constrained field, the `data-model.md` `Entity.field` it implements.
- Tasks marked **(OR1)**, **(FX)** or **(GOLD)** are done by the oracle, fixtures or goldens owner under that directory's own rules; Bloodpipe's implementer never writes their expectations.

## Path conventions

The root Blood package `bloodpipe` with module folders at the repository root, unit tests beside each module in `*_tests.blood`, and the end-to-end Python harness under `tests/`, as in [plan.md](./plan.md#source-code-repository-root).

---

## Phase 1: Setup (shared infrastructure)

**Purpose**: Generators, codec vectors, fixtures and CI. Nothing in the product changes.

- [X] T001 [P] Create `tests/inputs/make_sets.py`: a deterministic generator, layout only, that writes under the gitignored `tests/.out/sets/` every directory and ZIP input the tests need from given files (oracle vectors, FX1 captures and, when fetched, Sync members): rolling directories with chosen indices, codecs per segment, compacted files, status files (`appstatus_x` or `.inprogress`), `.crc` sidecars, stray files, sub-directories, a symbolic link and a FIFO (created at run time, never committed), and each set as a ZIP (Stored and Deflate, at the root or in one folder, with the History Server's folder entry). It writes each directory twice, entries created in forward and reverse order (research R19). It computes no expectation (spec INV-01 to INV-12, ARC-01).
- [X] T002 [P] Create `tests/codec/make_vectors.py`: independent Python encoders, sharing no code with Bloodpipe, for a Zstandard frame of raw and RLE blocks, gzip (standard library, single and multi-member), Spark's LZ4 block stream (raw blocks and literal-only LZ4 blocks, with an XXHash32 written from its specification, seed `0x9747b28c`, masked to 28 bits), snappy-java's stream (literal-only raw blocks, repeated headers) and LZF chunks (types 0 and 1); and their damaged variants cut at every structural point (inside a header, inside a block, after a block without the end marker, zero bytes) and corrupted (flipped block byte, LZ4 checksum mismatch, gzip CRC and length mismatch, trailing bytes, a declared LZ4 or Snappy block above 64 MiB, a 128 MiB Zstandard window, a Zstandard dictionary ID). It writes `codec/vectors/<codec>/` and `codec/vectors/expected.tsv` (vector, expected fault class, expected decoded length, SHA-256 of the expected bytes from the encoder's input), and `--check` regenerates and requires identical bytes (spec COD-01 to COD-09; research R7 to R10).
- [X] T003 [P] Create `tests/codec/fuzz_diff.py`: damages the clean vectors of T002 and the FX1 compressed captures at random (bit flips, truncations, insertions, deletions) with a fixed seed, 3,000 cases per codec per seed, and writes each case under the gitignored `tests/.out/fuzz/<codec>/` with the reference outcome from `fixtures/capture/scan.py`'s decoders (clean with the SHA-256 of its bytes, or refused) in `reference.tsv`; its `--compare` mode reads the outcomes that T029's `codec/fuzz_tests.blood` writes and fails on any unsafe acceptance: a case Bloodpipe reports clean whose bytes differ from a clean reference, or that the reference refuses. This task writes the tool only; it first runs in T074, after T029 exists (research R10).
- [X] T004 [P] Copy `spikes/zstd/vectors/` and its `expected.tsv` to `codec/vectors/zstd/`, and port `spikes/zstd/tools/zframes.py` to `tests/codec/zframes.py` (the independent frame walker), so the 31 spike vectors run against the product decoder (ADR 0003; spec COD-02).
- [X] T005 (FX) Write `fixtures/capture/compact.sh` and capture FX2: copy FX1's 4.1.4 `zstd-rolling` capture into a staging log directory, run the pinned 4.1.4 History Server image (`--network none`) with `spark.history.fs.eventLog.rolling.maxFilesToRetain=2` until it writes an `events_<k>_<app>.zstd.compact` file, and commit the result as `fixtures/spark/4.1.4/zstd-rolling-compacted/` with a `MANIFEST.json` recording the image digest, settings, every file's SHA-256 and Spark's decoded digest of the compacted file, after `fixtures/capture/scan.py` passes (spec INV-04, INV-06; constitution VIII).
- [X] T006 Create `tests/api/make_set_cases.py`: writes the synthetic inputs for new History Server goldens under `tests/.out/set-cases/<id>/` with a `cases.json` (ID, purpose, files, SHA-256). This is the one canonical list: from FX1's 4.1.4 `plain-rolling` and `zstd-rolling` captures, a middle gap (index 2 removed), a repeated index among the read files (`events_02_` beside `events_2_`), a leading gap (index 1 removed, which Spark reads), a repeat before a compacted file (from FX2), no status file, a renamed directory (`before/`); FX2 itself; the FX1 4.1.4 `zstd` file without its suffix and with `.zst`; a gzip copy of the 4.1.4 plain capture; and a Databricks-style rollover set built from the 4.1.4 plain capture (metadata records added, parts 0 to 2, part 0 gzip). A ZIP of a set gets no golden of its own: its directory's golden is the oracle (research R15). The goldens owner adds them to `goldens/golden_inputs.py` and captures them (GOLD, plan "Needed changes") (depends on T005; spec SHS-02, SHS-05, SHS-09).
- [X] T007 (FX) Write `fixtures/vendor/databricks-rollover-order.json` by hand, per `data-model.md` `OrderManifest.source`, `OrderManifest.members`, `OrderManifest.approved_by` and `OrderManifest.approved_on`: a reviewer prints each fetched Sync Computing rollover member's first record with `python3 -I -c` over `gzip` and `json` only, confirms the order from `Rollover Number` and the timestamps, and records each member's SHA-256 and number, before any Bloodpipe run; the file holds digests and numbers only (spec VEN-07; constitution IX).
- [X] T008 Add `/tests/.out/sets/`, `/tests/.out/set-cases/`, `/tests/.out/fuzz/` and `/oracle/.out/` to `.gitignore`. `tests/run.py` lists only suites that exist, so each test task below adds its own suite to `tests/run.py`'s `SUITES` when it writes it, after 001a's and 001b's, in task order: T030 `inputs/test_rolling.py`, T031 `limits/test_inventory_limits.py` and `limits/test_codec_limits.py`, T032 `inputs/test_codecs.py`, T033 `inputs/test_equivalence.py`, T037 `golden/test_v09.py`, T055 `inputs/test_vendor.py`, T061 `api/test_sets.py`, T063 `serve/test_sets.py` (depends on T001).
- [X] T009 Extend `.github/workflows/ci.yml`: pin Python 3.14 or later for the harness and `oracle/` (so `compression.zstd` is present and no Zstandard expectation is skipped); every matrix job runs `blood test`, `python3 -I oracle/check.py` and `python3 -I tests/run.py`; the scheduled job also fetches the Sync corpus (`python3 -I fixtures/fetch.py fetch sync-computing-logs`), runs `tests/inputs/test_vendor.py` with it, runs `tests/codec/fuzz_diff.py` with seeds 1 to 3 once T029 exists, and runs the memory limits once T031 exists (`BLOODPIPE_SCHEDULED=1`); keep the pinned installer and `--frozen` commands (constitution VII; forward dependencies on T029 and T031 are activated by those tasks).

**Checkpoint**: `python3 -I tests/codec/make_vectors.py --check && python3 -I tests/run.py --list` succeeds; no product file changed.

---

## Phase 2: Foundational (blocking prerequisites)

**Purpose**: Toolchain facts, the registry, limits, the codec interface, dependency decisions and the reading-layer contract. Every story depends on these.

**Blocking**: no user story work begins until this phase is complete.

- [X] T010 [P] Write `source/dirfd_tests.blood`, which proves on the pinned toolchain, before any inventory code exists: opening a directory as a descriptor; listing it with the ceiling checked per entry (a streaming listing if `std.os` has one, otherwise `DirFd.list_dir_into`); `BorrowedDirFd.fstatat` without following links telling regular files, directories, links, FIFOs and sockets apart; `open_at_bytes` with `std.os.o_nofollow()` refusing a link; and the capability each needs under the package's `caps`. Record the confirmed functions, or the fallback of research R2 and its Blood `pain` issue, under research R2 in this feature's `research.md` (spec INV-03, INV-09; constitution II).
- [X] T011 [P] Write `codec/gzip_probe_tests.blood`: confirms `std.compress.gzip.Decoder`'s behaviour on a multi-member stream, a truncated member, a CRC-32 mismatch, an `ISIZE` mismatch, `FEXTRA`, `FNAME` and `FCOMMENT` headers and trailing non-gzip bytes, with bounded output per step, and records each error variant's meaning for the fault table of research R6 (spec COD-05).
- [X] T012 Write the failing registry test first: extend `tests/contract/test_registry.py` to parse this feature's [contracts/registry.md](./contracts/registry.md) beside 001a's and 001b's (new errors, new warnings with their location rules, widened meanings, `HISTORY_SERVER_CANNOT_LOAD` causes, the `(Code, Command, Phase)` rows), and to fail if `report/registry.blood` disagrees (spec SRC-04).
- [X] T013 Add the rows of [contracts/registry.md](./contracts/registry.md) to `report/registry.blood`: `UNSAFE_DIRECTORY_ENTRY`, `DUPLICATE_SEGMENT`, `AMBIGUOUS_ORDER`, `CORRUPT_STREAM` (errors); `COMPACTED_SOURCE`, `MISSING_SEGMENT`, `ISOLATED_SEGMENT`, `TRUNCATED_STREAM`, `CORRUPT_STREAM_DATA` (partial warnings, with their segment-only locations); the new messages and meanings of `UNSUPPORTED_LAYOUT`, `UNSUPPORTED_INPUT`, `UNSUPPORTED_CODEC` and `NO_USABLE_EVENTS`; the `HISTORY_SERVER_CANNOT_LOAD` causes; and `CORRUPT_STREAM`'s `api` load row. 001a's contract file changes in T019 (depends on T012; spec SRC-04).
- [X] T014 Add to `report/limits.blood` the fields `data-model.md` `Limits.max_segments`, `Limits.max_directory_entries` and `Limits.max_codec_window_bytes`, as values only; tests construct lower values only through the existing test constructor. Charging every segment to one `Limits.max_decoded_bytes` budget is behaviour and is done in T044, after its tests (spec LIM-04).
- [X] T015 [P] Decide the raw LZ4 block decoder: review the first-party `lz4` package's block API offline from its locked source (`blood pkg info lz4` after `blood pkg add lz4 --dry-run`), and choose it only if it decodes into a caller-bounded buffer with typed errors and no `ffi`; otherwise plan Bloodpipe's own decoder in `codec/lz4.blood`. Draft the decision in `docs/decisions/` as the codec record that T048 completes (constitution VII; research R7).
- [X] T016 [P] Decide the raw Snappy block decoder the same way for the first-party `snappy` package, in the same codec record draft (constitution VII; research R8).
- [X] T017 Write `codec/stream_tests.blood` first: the fault table of research R4 and its gzip, LZ4, Snappy and LZF equivalents, mapping each fault to `data-model.md` `StreamBoundary.kind` (`Clean`, `Truncated`, `Corrupt`) exactly as the decoder found it, never reclassified by `Segment.last`, or to a refusal (`RESOURCE_LIMIT`, `UNSUPPORTED_CODEC`, `INPUT_UNREADABLE`) (spec COD-03, COD-04, SHS-06).
- [X] T018 Implement `codec/stream.blood`: the `CodecStream` interface (push a chunk, lend decoded bytes to a sink without copying, end with a `StreamBoundary`), `data-model.md` `Codec`, `StreamBoundary.kind`, `StreamBoundary.segment`, `StreamBoundary.decoded` and `StreamBoundary.verified`, and the fault table; plus a `Plain` pass-through (depends on T017; spec COD-01, COD-08).
- [X] T019 After 001a's owner accepts N6 to N13, add them to `specs/001-analyse-plain-log/contracts/reading-layer.md` under a heading "Additions accepted for 002 (N6 to N13)"; apply [contracts/cli.md](./contracts/cli.md) to `specs/001-analyse-plain-log/contracts/cli.md`, `text-output.md` and `fields.md`, and [contracts/registry.md](./contracts/registry.md)'s new messages to `specs/001-analyse-plain-log/contracts/registry.md`; and fix the schema minor number N (the next free number after the `schema/report-1.*.schema.json` files present, 1 if none) and record it in this feature's plan gate record and `docs/plan.md`'s S002 row, so OR1 and every later task use it (spec RL-04 to RL-07, SRC-03; research R16).

**Checkpoint**: `blood test` passes (the probes record facts; the new registry and stream tests pass); `python3 -I tests/contract/test_registry.py` passes.

---

## Phase 3: User story 2: rolled, compressed and archived exports in `analyse` (priority P1) 🎯 MVP

**Goal**: `analyse` reads every Spark rolling, compressed and archived form, with AC-04 equivalence and every gap, truncation, compaction and damage reported.

**Independent test**: `python3 -I tests/inputs/test_rolling.py`, `test_codecs.py`, `test_equivalence.py` and `tests/golden/test_captures.py` pass against `oracle/`.

### Expected values for user story 2 (OR1)

- [X] T020 [US2] (OR1) Extend `oracle/reduce.py` with the inventory: content recognition of Spark v2 sets in directories and ZIPs, the index grammar, roles, ordering with compaction, gaps, duplicates, status-file counts, sidecars, unrelated entries, sub-directories, symbolic links and non-regular entries, isolated segments, per-segment line numbering and locations, `source.segments` and `source.compacted`, the slice's codes and detection order, and `schema_version` 1.N with N as T019 fixed it; and `oracle/check.py` to run directory and ZIP vectors (spec INV-01 to INV-12, ARC-01 to ARC-06, SRC-01, SRC-02).
- [X] T021 [US2] (OR1) Extend `oracle/reduce.py` with codecs chosen by signature, decoded by its own Python decoders (Python 3.14's `compression.zstd`, which T009 pins, `gzip`, and LZ4, Snappy and LZF decoders of its own or `fixtures/capture/scan.py`'s), the suffix conflict rule, decoded-content sniffing, and the boundary rules of spec COD-03 and COD-04 (`TRUNCATED_STREAM`, `CORRUPT_STREAM_DATA`, `CORRUPT_STREAM`).
- [X] T022 [US2] (OR1) Add rolling vectors under `oracle/vectors/` with `generate.py` laying them out: baseline B split into three segments; segments 1, 3, 4; segments 2, 3 (leading gap); a compacted file at 5 with ordinary 4 to 7; a compacted file at 3 then 5 (gap after compaction); duplicate normal indices; duplicate compacted indices; `events_01_` beside `events_1_`; two applications across segments; an exact repeat across segments (`DUPLICATE_EVENT`); no status file; two status files; an `.inprogress` status file; a stray visible file; a sub-directory; an `events_x_` name; an index of 2^63; a status file only (`NO_USABLE_EVENTS`); a plain segment ending without LF before another segment; segments 1 to 12 with 2 missing (V04); an isolated `events_3_` file; a directory holding one plain log, and one holding two rolling sets (`UNSUPPORTED_LAYOUT`, INV-12); a ZIP of a rolling set at the root and in a folder; a ZIP of two sets; a ZIP set whose members exceed 001a's archive-entry ceiling (ARC-06). Symbolic links and FIFOs are generated at test time by T001 and their expectation is the refusal (spec INV-01 to INV-12, ARC-01).
- [X] T023 [US2] (OR1) Add codec vectors: baseline B as Zstandard (raw blocks), gzip, gzip of two members, LZ4, Snappy and LZF (stored forms); a Zstandard stream cut mid-frame after useful events with an incomplete last line; cut before any useful event; a corrupt block after useful events and before; trailing bytes after the last frame; a truncated non-final Zstandard segment; a zero-byte `.zstd` last segment and middle segment; a `.zstd` file holding only the first two bytes of the magic (COD-01's exception); a three-byte plain file named `.zstd` (`CODEC_CONFLICT`); a `.json`-named plain log (suffix ignored); a 128 MiB window header; a dictionary frame; skippable frames only; a gzip CRC mismatch and a truncated gzip; a `.zip.gz`; gzip holding Zstandard; plain content named `.gz`; Zstandard named `.lz4`; unsuffixed Zstandard; `.zst`; an LZ4 checksum mismatch; an LZ4 block declaring above 64 MiB (spec COD-01 to COD-10).
- [X] T024 [US2] (OR1) Write each new vector's `expected.json` by hand (`brief_states`, `hand_derived`), with `strict` outcomes; change `schema_version` to 1.N (T019) in every existing expectation, reviewing the diff; and add `oracle/vectors/forms.py`, which writes under `oracle/.out/forms/` every generated form of every vector that yields a report (Zstandard with frames of one line and of all lines, gzip, LZ4, Snappy and LZF, rolling splits into two segments and one segment per line, plain and compressed per segment, and a ZIP of each), whose expectation is the plain vector's minus `source` (spec EQ-01; research R15).

### Tests for user story 2 (write first; each must fail before its implementation)

- [X] T025 [P] [US2] Write `source/inventory_tests.blood`: name grammar (`data-model.md` `InventoryEntry.role`, `InventoryEntry.index`, `InventoryEntry.codec_suffix`), classification by kind without following links (`InventoryEntry.kind`), ordering by index with compacted files after ordinary ones, reading from the last compacted file, each `InventoryReport` field (`form`, `event_files`, `unrelated_entries`, `sub_directories`, `status_files`, `duplicate_index`, `gaps`, `compacted`, `isolated_segment`, `in_progress`), the entry and segment ceilings at lowered limits, checked index arithmetic at 2^63 - 1 (LIM-06), and identical results for the forward and reverse directories of T001 (spec INV-01 to INV-12).
- [X] T026 [P] [US2] Write `codec/zstd_tests.blood`: the 31 spike vectors of T004 and the Zstandard vectors of T002 at every chunk size from 1 to 199 bytes and at 4096, 65536 and 1048576, requiring identical `StreamBoundary` values and bytes; `strict_window` refusal of a 128 MiB window and of a 1 TiB declared size before allocation; the budget shared across two streams (spec COD-02, COD-07, COD-10; ADR 0003).
- [X] T027 [P] [US2] Write `codec/gzip_tests.blood`: the gzip vectors of T002 at the same chunk sizes; multi-member streams; truncation and corruption classes (spec COD-05).
- [X] T028 [P] [US2] Extend `source/reading_tests.blood`: a multi-segment `LogSource` gives lines numbered from 1 per segment with `Location.segment` the ordinal (`data-model.md` `Location.segment`, `Location.line`); `on_segment` fires before each segment; `on_segment_end` (N13) delivers each boundary before the segment's trailing text, and `DropAndStop` drops it uncounted and reads no later segment; a `Truncated` last segment passes every decoded byte and an `Unterminated` line; a `Corrupt` boundary stops at the last LF and reads no later segment; the decoded budget (`data-model.md` `Limits.max_decoded_bytes`) spans segments; a segment replaced after inventory is not read and gives `changed`; a re-listed directory with an added, removed or renamed entry gives `changed`; `stored_files` lists every non-checksum regular file in name order with stored sizes; a ZIP set verifies every member before the first line (spec RL-04 to RL-07, INV-08, INV-09, ARC-02).
- [X] T029 [P] [US2] Write `codec/spark_digests_tests.blood`: decodes every compressed event file of every FX1 capture (and FX2 once present) and requires the byte count and SHA-256 that `MANIFEST.json` records from Spark's own reader, including the decoded bytes of the abrupt files beyond the last complete frame; and `codec/fuzz_tests.blood`, which, when `tests/.out/fuzz/` exists, decodes every case T003 wrote and writes its outcome beside `reference.tsv` for T003 to compare (spec COD-02, COD-06; research R4, R10).
- [X] T030 [P] [US2] Write `tests/inputs/test_rolling.py`: every rolling and ZIP-set vector of T022 against its expectation (whole envelope, status, exit, `--strict`), the symbolic-link, FIFO and sub-directory sets of T001 (`UNSAFE_DIRECTORY_ENTRY` or `UNSUPPORTED_LAYOUT`, exit 3, before any record), and the forward and reverse directories byte-identical (spec story 2 scenarios 3 to 6, 12 to 14, 16, 17; V04).
- [X] T031 [P] [US2] Write `tests/limits/test_inventory_limits.py` and `tests/limits/test_codec_limits.py`: 10,001 one-line segments give `RESOURCE_LIMIT`, exit 6, before any record, and 10,000 are read; a directory of 32,769 entries gives `RESOURCE_LIMIT`; a 128 MiB window and a declared 1 TiB frame give `RESOURCE_LIMIT` with peak RSS under 16 MiB; with `BLOODPIPE_SCHEDULED=1`, SO-12's memory bounds (a 3 GiB Spark-shaped Zstandard stream from `spikes/zstd/tools/jni/run.sh`, a 1,000-segment set and a gzip stream above 100 to 1, each peaking at most 16 MiB above the same input cut short, the cut sized to hold at least twice `Limits.spill_buffer_records` task ends; a 64 MiB-window stream under 192 MiB), each with no scratch directory left (spec LIM-04, COD-07, COD-08, SO-12, SO-13).
- [X] T032 [P] [US2] Write `tests/inputs/test_codecs.py`: every codec vector of T023 against its expectation; the FX1 `zstd`, `abrupt-zstd` and `abrupt-zstd-rolling` captures against the reducer, with the job outcomes of `expected/job-status.json` where present; the FX1 `lz4`, `snappy` and `lzf` captures against the reducer or, for a codec whose gate failed, `UNSUPPORTED_CODEC` (spec story 2 scenarios 7 to 11, 15; V05).
- [X] T033 [P] [US2] Write `tests/inputs/test_equivalence.py`: for every form under `oracle/.out/forms/` of T024, including the section 12 vectors and the V06 `huge-counters` and `above-u64` vectors, `analyse --json`'s `status` and every `result` member except `source` equal the plain vector's expectation byte for byte, and its warnings have the expectation's codes and counts (spec EQ-01, SO-09; AC-04).
- [X] T034 [P] [US2] Extend `tests/golden/test_captures.py`: every FX1 capture (plain, rolling, Zstandard, gated codecs, abrupt) and FX2, each also as a ZIP made by T001, gives the reducer's whole report; `source` is as spec story 2 scenario 1 states for `zstd-rolling` (spec SC-02, ARC-05).
- [X] T035 [P] [US2] Extend `tests/inputs/test_zip.py`: a History Server-style `/logs` ZIP of each FX1 rolling capture (folder entry, segments, status member; Stored and Deflate) gives a report byte-identical to its directory's; a CRC mismatch in the third member is `CORRUPT_ARCHIVE` before any record; a ZIP holding a Zstandard member decodes through both decoders; member order in the archive reversed gives the same report (spec ARC-01 to ARC-06).
- [X] T036 [P] [US2] Extend `tests/contract/test_schema.py`, `tests/contract/test_fields.py`, `tests/golden/test_views.py` and `tests/privacy/test_canaries.py`: every new report, error and strict fixture validates against `schema/report-1.N.schema.json` and not against 1.0 where it uses a new value; `analyse --help` lists the changed field rows of [contracts/cli.md](./contracts/cli.md) line for line; the summary view carries the new `source`; and canary strings and ANSI controls planted in segment file names, directory names, ZIP folder and member names and status file names never appear in `analyse`'s stdout or stderr in JSON or text mode (spec SRC-03, PRV-04; V07; contracts/cli.md).
- [X] T037 [P] [US2] Write `tests/golden/test_v09.py`: for every FX1 capture, compares `analyse`'s job outcomes, stage attempts and outcomes, task counts per stage attempt, and per-stage totals with the committed History Server golden's `/jobs` and `/stages?details=false` bodies as research R18 maps them, and fails on any difference not listed with a semantic reason in `eval/results/002-v09.md` (spec SO-11; V09).

### Implementation for user story 2

- [X] T038 [US2] Port `spikes/zstd/codec.blood` into `codec/zstd.blood` behind `codec/stream.blood`: `DecodeOptions.strict_window(remaining budget, data-model.md Limits.max_codec_window_bytes)`, the `Tracker`, the `Report` (`decoded`, `verified`), and every fault of research R4 (depends on T018, T026; spec COD-02; ADR 0003).
- [X] T039 [US2] Implement `codec/gzip.blood` over `std.compress.gzip.Decoder` with the fault classes T011 recorded (depends on T018, T027; spec COD-05).
- [X] T040 [US2] Change `source/sniff.blood`: a codec signature selects `data-model.md` `Segment.codec` instead of refusing; the suffix check of `InventoryEntry.codec_suffix` gives `CODEC_CONFLICT`, except that a codec-named file that is empty or a proper prefix of its codec's signature is that codec, truncated (`Codec` `Plain` row), and an unknown suffix is ignored; decoded content is sniffed again for a ZIP signature (`NESTED_ARCHIVE`) or a codec signature (`UNSUPPORTED_CODEC`); a gated codec that is off gives `UNSUPPORTED_CODEC` (spec COD-01, COD-06, COD-09).
- [X] T041 [US2] Change `source/open.blood` for directories (N6): a directory descriptor and the directory's own snapshot, through the functions T010 confirmed (spec INV-09).
- [X] T042 [US2] Implement `source/inventory.blood`: listing with `data-model.md` `Limits.max_directory_entries` checked per entry, `InventoryEntry.name`, `InventoryEntry.kind`, `InventoryEntry.role`, `InventoryEntry.index`, `InventoryEntry.identity`, `InventoryEntry.size`, `InventoryEntry.mtime` and `InventoryEntry.codec_suffix`; `Limits.max_segments` before each insertion; ordering, compaction and the facts `data-model.md` `InventoryReport.form`, `InventoryReport.unrelated_entries`, `InventoryReport.sub_directories`, `InventoryReport.event_files`, `InventoryReport.status_files`, `InventoryReport.duplicate_index` (`InReadRange` or `BeforeRead`), `InventoryReport.gaps` (with `leading`), `InventoryReport.compacted`, `InventoryReport.isolated_segment` and `InventoryReport.in_progress`; `UNSUPPORTED_LAYOUT` for a directory that is not a set and for an `events_` name outside the grammar; `UNSAFE_DIRECTORY_ENTRY` for links, non-regular entries and names above 1,024 bytes (depends on T025, T041; spec INV-01 to INV-12).
- [X] T043 [US2] Change `source/zip.blood`: member roles for Spark sets (the status member used, not ignored), the root-or-one-folder rule for sets, `AMBIGUOUS_ARCHIVE` for two sets, and the verification pass over every event member before replay (depends on T042; spec ARC-01 to ARC-04, ARC-06).
- [X] T044 [US2] Change `source/lines.blood` and `source/reading.blood` (N7 to N11 and N13): a multi-segment `LogSource` with `report`, `segments` (`data-model.md` `Segment.ordinal`, `Segment.entry`, `Segment.codec`, `Segment.last`), `on_segment`, per-segment numbering, one live decoder, every segment charged to one `data-model.md` `Limits.max_decoded_bytes` budget, each segment opened relative to the directory descriptor without following links and checked against its record, the boundary rules, the end-of-input re-list, and `stored_files` with `stored_cursor` (depends on T028, T038, T039, T042, T043; spec RL-04 to RL-07, COD-03, COD-04, COD-08, COD-10, INV-08, INV-09).
- [X] T045 [US2] Change `replay/reducer.blood` and `report/warnings.blood`: map `data-model.md` `InventoryReport.unrelated_entries`, `InventoryReport.sub_directories`, `InventoryReport.event_files`, `InventoryReport.status_files`, `InventoryReport.duplicate_index`, `InventoryReport.gaps`, `InventoryReport.compacted`, `InventoryReport.isolated_segment` and `InventoryReport.in_progress`, and each `StreamBoundary.kind` with `Segment.last` (answering N13's `on_segment_end` with `DropAndStop` for a `Truncated` segment that is not last, `analyse` only, and `Continue` otherwise), to the codes of [contracts/registry.md](./contracts/registry.md) with their locations (`data-model.md` `Location.segment`, `Location.line`), apply 001a's identity rules across segments, decide `CORRUPT_STREAM` from whether a useful event preceded the boundary, and follow research R20's detection order for `--strict` (depends on T044; spec INV-03 to INV-07, INV-10, COD-03, COD-04, SRC-02).
- [X] T046 [US2] Change `report/model.blood`, `render/json.blood`, `render/text.blood` and `render/views.blood`: `data-model.md` `Source.segments` and `Source.compacted` from the reading layer (`Source.family` stays `spark` until US9), the text `Source:` line and segment-only warning locations of [contracts/cli.md](./contracts/cli.md), `schema_version` 1.N (depends on T045; spec SRC-01 to SRC-03, FR-03, PRV-04).
- [X] T047 [P] [US2] Write the gated codec tests first: `codec/xxhash32_tests.blood` (the published XXHash32 reference vectors), `codec/lz4_tests.blood`, `codec/snappy_tests.blood` and `codec/lzf_tests.blood` over T002's vectors at every chunk size, with each fault class (spec COD-06, COD-07).
- [X] T048 [US2] Implement `codec/xxhash32.blood`, `codec/lz4.blood`, `codec/snappy.blood` and `codec/lzf.blood` as research R7 to R9 define them, using the block decoders T015 and T016 chose; then run each codec's gate (T029's digests, T047's vectors, T003's fuzz) and complete the codec decision record in `docs/decisions/` with `data-model.md` `CodecGate.codec`, `CodecGate.passed` and `CodecGate.evidence` for each, filling the plan's gate record; a codec that fails is switched off in `source/sniff.blood` and keeps `UNSUPPORTED_CODEC`, with its tests asserting the refusal (depends on T003, T029, T047; spec COD-06).
- [X] T049 [US2] Change `cli/help.blood` and `cli/fields.blood` to [contracts/cli.md](./contracts/cli.md) (the PATH paragraph, naming only the codecs whose gate passed, and the changed field rows) (depends on T019, T048; spec contracts/cli.md).
- [X] T050 [US2] Publish `schema/report-1.N.schema.json` (N as T019 fixed it) as [contracts/cli.md](./contracts/cli.md) defines it, with `schema/fixtures/` gaining one error fixture per new error code and one strict fixture per new partial code, the existing `error-UNSUPPORTED_LAYOUT.json`, `error-UNSUPPORTED_INPUT.json`, `error-UNSUPPORTED_CODEC.json` and `error-NO_USABLE_EVENTS.json` carrying their new messages, and `schema/README.md` listing 1.N (depends on A1; spec SRC-03; research R16).
- [X] T051 [US2] Run T037, write `eval/results/002-v09.md` with every reconciled field and every difference's semantic reason, and make T037 pass (spec SO-11; V09).

**Checkpoint**: `blood test && python3 -I oracle/check.py && python3 -I tests/inputs/test_rolling.py && python3 -I tests/inputs/test_codecs.py && python3 -I tests/inputs/test_equivalence.py && python3 -I tests/golden/test_captures.py && python3 -I tests/golden/test_v09.py && python3 -I tests/run.py` all pass. US2 is complete and shippable for `analyse`.

---

## Phase 4: User story 9: Databricks Classic and EMR exports (priority P2)

**Goal**: Databricks metadata is used, rollover parts are ordered by their own metadata, and families are reported only on evidence.

**Independent test**: `python3 -I tests/inputs/test_vendor.py` passes on the synthetic vendor vectors, and, with the corpus fetched, on the Sync samples and the order manifest.

### Expected values for user story 9 (OR1)

- [X] T052 [US9] (OR1) Extend `oracle/reduce.py` with `DBCEventLoggingListenerMetadata` as used metadata (its approved keys), the version hint and `CONTRADICTORY_VERSION`, the family evidence, Databricks rollover recognition and ordering (`AMBIGUOUS_ORDER`, `MULTIPLE_APPLICATIONS` for context IDs, `DUPLICATE_SEGMENT`, `MISSING_SEGMENT`, a single part above 0), and an optional `--order-manifest` that reads members in the manifest's order; add vectors under `oracle/vectors/` (a synthetic rollover set of parts 0 to 2 with gzip rotated parts, as a directory and a ZIP; parts out of name order; a part without metadata; a part with an invalid metadata record; two context IDs; a repeated number; parts 1 and 2 only; parts 0 and 2; a single part numbered 2; metadata with log start and nothing else; metadata and log start with different versions; a later metadata record with another context ID; an `-amzn-` version; a stray JSON file in a rollover set) with hand-written `expected.json` files (spec VEN-01 to VEN-07).

### Tests for user story 9 (write first)

- [X] T053 [P] [US9] Extend `spark/project_tests.blood`, `spark/events_tests.blood` and `spark/version_tests.blood`: the metadata's approved keys and types per `data-model.md` `DatabricksMetadata` (`Rollover Number`, `SparkContext Id` from -2^63 to 2^63 - 1, `Spark Version`; `Timestamp` skipped unread), invalid forms (`-0`, fractions, a repeated key), its used-metadata class, and the `-amzn-<digits>` tag; and extend `tests/privacy/test_canaries.py` with canary strings and ANSI controls in the metadata's `Spark Version` (which must give `INVALID_VERSION` and never reach output) and in `SparkContext Id` positions (spec VEN-01 to VEN-03, PRV-04; V07).
- [X] T054 [P] [US9] Write `source/rollover_tests.blood`: first records read through each codec within the line ceiling; ordering by `data-model.md` `RolloverPart.rollover_number` only; `RolloverPart.context_id` equality; `ambiguous_order` for a missing, invalid, oversized or non-JSON first line; `UNSUPPORTED_LAYOUT` for a non-event visible file; gaps and duplicates; parts given in every name order give one order; a gap computed between `Rollover Number` 0 and 2^64 - 1 uses checked arithmetic without overflow (spec VEN-04, VEN-05, LIM-06).
- [X] T055 [P] [US9] Write `tests/inputs/test_vendor.py`: the synthetic vendor vectors of T052 against their expectations; with the corpus fetched (otherwise skipped with the reason), the Sync `databricks.zip`, the cleaned rollover members as a directory and as a ZIP (built by T001 without `databricks_pricing.json`) against the reducer in the order of `fixtures/vendor/databricks-rollover-order.json`, whose members' SHA-256 must match the fetched files, the original and messy rollover ZIPs (`UNSUPPORTED_LAYOUT`, `NESTED_ARCHIVE`), the five bad sets, and both EMR samples with their families (spec story 9 scenarios 1 to 6; V10).

### Implementation for user story 9

- [X] T056 [US9] Change `spark/events.blood` and `spark/project.blood`: `DBCEventLoggingListenerMetadata` as a used metadata event with the `data-model.md` `DatabricksMetadata` keys `Rollover Number`, `SparkContext Id` and `Spark Version`, `Timestamp` skipped unread (depends on T053; spec VEN-01, VEN-06).
- [X] T057 [US9] Change `spark/version.blood` and `replay/reducer.blood`: `data-model.md` `Source.spark_version` from the metadata's version when no log start exists, `CONTRADICTORY_VERSION` across both, `UNTESTED_VERSION` and `INVALID_VERSION` located at the supplying record, and `data-model.md` `Source.family` from the evidence of spec VEN-02; a later metadata record's different context ID gives `MULTIPLE_APPLICATIONS` (depends on T056; spec VEN-02, VEN-03, VEN-06).
- [X] T058 [US9] Implement `source/rollover.blood` (N12): first-record reading through each part's codec, `data-model.md` `RolloverPart.rollover_number`, `RolloverPart.context_id` and `RolloverPart.entry`; and integrate it into `source/inventory.blood` and `source/zip.blood` (`InventoryReport.ambiguous_order`, `InventoryReport.context_ids`, gaps, duplicates; first records captured during the ZIP verification pass); a single file whose first record is metadata numbered above 0 gives `MISSING_SEGMENT` at segment 1 (depends on T054, T042, T043; spec VEN-04, VEN-05, RL-06, ARC-02).
- [X] T059 [US9] Map the rollover facts in `replay/reducer.blood` (`AMBIGUOUS_ORDER`, `MULTIPLE_APPLICATIONS`, `DUPLICATE_SEGMENT`, `MISSING_SEGMENT`, `UNSUPPORTED_LAYOUT`) and emit `Source.family` in `render/` (depends on T057, T058; spec VEN-02, VEN-04).

**Checkpoint**: `blood test && python3 -I oracle/check.py && python3 -I tests/inputs/test_vendor.py && python3 -I tests/run.py` pass; with the corpus fetched, `BLOODPIPE_SCHEDULED=1 python3 -I tests/inputs/test_vendor.py` passes.

---

## Phase 5: User story 10: `api` and `serve` for these inputs (priority P1)

**Goal**: `api` and `serve` answer as the pinned History Server for every rolling and compressed input it loads, and refuse with a named cause what it cannot list.

**Independent test**: `python3 -I goldens/check.py --cmd 'bloodpipe api {log} {endpoint}' 'fx1-*'` reports `differ 0`; `python3 -I tests/api/test_sets.py` passes.

**Prerequisite**: 001b and 001c merged with their acceptance runs passing; 001b's owner has accepted [contracts/engine-additions.md](./contracts/engine-additions.md).

### Tests for user story 10 (write first)

- [X] T060 [P] [US10] Extend `tests/api/test_goldens.py` and `tests/api/zipwrap.py`: run `goldens/check.py` on every `fx1-*` golden (rolling, compressed, gated codecs, abrupt, both versions; a codec whose gate failed is expected to be refused with `UNSUPPORTED_CODEC` and counted apart), wrap each rolling input as a History Server-style ZIP (folder entry, members) and compare with the same golden under N1 and N5, and run the synthetic set goldens of T006 once captured (skipped with the reason until then) (spec SHS-01, SHS-02, SHS-09, SHS-10, SO-10).
- [X] T061 [P] [US10] Write `tests/api/test_sets.py`: each `HISTORY_SERVER_CANNOT_LOAD` cause of [contracts/registry.md](./contracts/registry.md) (a middle gap, a repeated index among the read files, no status file, two status files, no event file, gzip, Databricks rollover) with nothing on stdout and exit 3; a leading gap and a repeat before the compacted file answered as their goldens (skipped until captured); `CORRUPT_STREAM` for damaged Zstandard and gzip; a truncated middle Zstandard segment answered from its decoded bytes with the next file replayed; a stray file and a sub-directory in a rolling directory ignored with the golden's answers; a symbolic link refused with `UNSAFE_DIRECTORY_ENTRY` and a directory holding one plain log refused with `UNSUPPORTED_LAYOUT`; 10,001 one-line segments giving `RESOURCE_LIMIT`, exit 6, with no stdout byte and no scratch left (LIM-05); `/logs` on `fx1-4.1.4-zstd-rolling` holding the folder entry, every segment and the status file with stored bytes and no `.crc`, read back with `zipfile`; `/logs` failing with `INPUT_CHANGED` when a middle segment is replaced after load; stderr carrying no input value in any of these (spec SHS-04 to SHS-08, LIM-05, INV-01; story 10 scenarios 2, 3).
- [X] T062 [P] [US10] Extend `shs/catalogue_tests.blood`, `shs/listing_tests.blood` and `shs/logs_zip_tests.blood`: per-file replay with `maybeTruncated` on every file of an incomplete set and the stop rule; `lastUpdated` from the last event file (`data-model.md` `LoadedLog.mtime_ms`); `LoadedLog.form`, `LoadedLog.files`, `LoadedLog.folder_name` and `LoadedLog.in_progress`; the `/logs` member list for a set at a ZIP's root (spec SHS-02 to SHS-04, SHS-12).
- [ ] T063 [P] [US10] Extend 001c's `tests/serve/` suite with `tests/serve/test_sets.py`: `serve` started on a Zstandard rolling directory and a plain file of another application lists both as their goldens list them; a set whose read files repeat an index is left out with the note (SHS-05), and a rolling directory holding a symbolic link stops startup with exit 3 before any port is bound; a gzip file is left out with the note (spec SHS-11; story 10 scenario 5, as corrected on 1 January 2027). Done in 001c as its task T045.

### Implementation for user story 10

- [X] T064 [US10] Change `shs/catalogue.blood` and `shs/engine.blood`'s `load`: read each PATH through the extended layer, map `data-model.md` `InventoryReport.event_files`, `InventoryReport.status_files`, `InventoryReport.duplicate_index` (`InReadRange` only), `InventoryReport.gaps` (non-leading only), a Databricks rollover set and gzip segments to `PathOutcome.Unlisted` with the causes of [contracts/registry.md](./contracts/registry.md), refuse a `Corrupt` boundary with `CORRUPT_STREAM`, and build `data-model.md` `LoadedLog.form`, `LoadedLog.files` (bounded by `Limits.max_directory_entries` before each insertion), `LoadedLog.folder_name`, `LoadedLog.mtime_ms` and `LoadedLog.in_progress` with a `LoadedFile` per file (`LoadedFile.name`, `LoadedFile.size`, `LoadedFile.snapshot`, `LoadedFile.member_crc32`), map 001b's `LoadedLog.name`, `path`, `snapshot`, `size` and `member_crc32` as `data-model.md` `LoadedLog` states, and give `PathOutcome.Unlisted` its `UnlistedCause` (depends on T062; spec SHS-01, SHS-03, SHS-05 to SHS-08, SHS-12, LIM-05).
- [X] T065 [US10] Change `shs/listing.blood`, `shs/replay.blood` and `shs/decode.blood`: walk segments per file with Spark's `maybeTruncated` and stop rule, answering N13's `on_segment_end` with `Continue` so a `Truncated` boundary on any file is replayed from its decoded bytes and followed by the next file, the end-event search over the last file only, and the Databricks metadata event skipped as unknown (depends on T064; spec SHS-02, SHS-07).
- [X] T066 [US10] Change `shs/logs_zip.blood`: for a set, the folder entry and one stored member per `LoadedFile`, streamed from `stored_cursor` with 001b's reopen and end-of-member checks per file (depends on T064; spec SHS-04).
- [ ] T067 [US10] Change `cli/api.blood` and 001c's `serve` help (in `cli/help.blood`; done in 001c's T035) to [contracts/cli.md](./contracts/cli.md), and apply [contracts/engine-additions.md](./contracts/engine-additions.md) and the PATH table to `specs/001b-api/contracts/engine.md` and `specs/001c-serve/contracts/cli.md` (depends on T064; spec SHS-01, SHS-11).

**Checkpoint**: `blood test && python3 -I goldens/check.py --cmd 'bloodpipe api {log} {endpoint}' 'fx1-*' && python3 -I tests/api/test_sets.py && python3 -I tests/run.py` pass.

---

## Phase 6: Polish and cross-cutting concerns

- [X] T068 [P] Run `tests/privacy/test_canaries.py` (extended by T036 and T053) on every new vector, set and FX1 capture in both JSON and text mode, and confirm that `api`'s stderr for every refusal of T061 holds no planted canary; fix any leak with a failing case first (spec PRV-04; V07; constitution II).
- [X] T069 [P] Extend `tests/determinism/run.sh` to run every new vector and set, in both directory creation orders, under two locales, two time zones, two terminal widths and a pseudo-terminal, requiring byte-identical output (spec SC-03; V08).
- [X] T070 [P] Extend `tests/offline/run.sh` with a read-only copy of an FX1 rolling directory, a ZIP of it and a Zstandard file, run with the network disabled (constitution I).
- [X] T071 [P] Extend `tests/cli/test_exit_codes.py`: SIGINT and SIGTERM while a multi-segment input is being read and while a codec is decoding leave no scratch directory and exit 130; a broken pipe exits 1; every new error code's exit matches the registry (spec SO-13; V07).
- [X] T072 [P] Extend `tests/policy/test_source_policy.py`: no module under `codec/` or `source/` calls a process, network or clock API, and no ordering code reads a modification time (a source check of `source/inventory.blood` and `source/rollover.blood`) (constitution I; spec INV-04).
- [ ] T073 [P] Write `tests/limits/measure_inventory.py` and run it under brief section 14's host rules: peak memory and wall time for listing and ordering 10,000 segments with 10,000 sidecars and for 32,768 entries, one cold and ten warm runs; record the figures in a new decision record in `docs/decisions/` that sets `data-model.md` `Limits.max_directory_entries` as provisional with these measurements, and that also records, against ADR 0009's "every count ceiling ... counts over the whole catalogue", the per-input scope of `Limits.max_segments` and `Limits.max_directory_entries` for `api` and `serve` (spec LIM-05) with its reason (section 13 sets segments per application) and the measured worst case of 10,000 inputs at 10,000 segments each; fill the plan's gate record (spec LIM-04; constitution V).
- [X] T074 Run `tests/codec/fuzz_diff.py` with seeds 1 to 3 for every enabled codec (it writes the cases, `blood test codec/fuzz_tests.blood` decodes them, `fuzz_diff.py --compare` checks them) and record the totals in the codec decision record (depends on T003, T029; research R10).
- [X] T075 Update `fixtures/README.md`'s case table with FX2, and `goldens/README.md`'s input list with the synthetic set goldens and its sentence "`bloodpipe api` takes one log file or ZIP, never a directory" to the PATH forms of [contracts/cli.md](./contracts/cli.md), once those owners have captured them (plan, "Needed changes").
- [X] T076 Hand the documented differences of plan inconsistencies 3, 5, 6 and 7 and spec SHS-09 to the owner of `docs/shs-compatibility.md`, with the rewritten "Codecs" and "Compacted rolling logs" paragraphs as proposed text in `eval/results/002-parity.md`.
- [X] T077 Run [quickstart.md](./quickstart.md) end to end on macOS arm64 and record the outputs in `eval/results/002-quickstart.md`.
- [X] T078 [P] Update `README.md`'s input section and limits from the shipped behaviour: the accepted PATH forms, the codecs whose gate passed, and the partial cases (gaps, compaction, truncation), with no performance figure (brief section 18 checklist; constitution X).
- [X] T079 Update the slice's `docs/plan.md` row S002 with the gate outcomes and the escalations' state (orchestrator review).
- [ ] T080 Run the finish gate on macOS arm64 and Linux x86-64 in CI: `blood check`, `blood lint`, `blood test`, `blood build`, `python3 -I oracle/check.py` and `python3 -I tests/run.py`, with the scheduled job's vendor, fuzz and memory suites; record both runs' links in `eval/results/002-parity.md` (constitution VII; 001a's SO-04).
- [X] T081 Confirm the History Server goldens of T006 are captured and committed by the goldens owner, then rerun T060 without skips.
- [ ] T082 Run the acceptance: `goldens/check.py` on every FX1, FX2 and synthetic set golden and on the ZIP wrapper of each, `tests/inputs/test_equivalence.py`, `tests/golden/test_v09.py`, and, with the corpus fetched, `tests/inputs/test_vendor.py` and `goldens/check.py --local` for the Sync inputs; record totals, the exact share (at least 95%), every normalisation count, every refusal by cause and every codec gate outcome in `eval/results/002-parity.md` (depends on T051, T059, T067, T080, T081; spec SO-09 to SO-13, SC-02 to SC-04; V04, V05, V09, V10).

**Checkpoint**: T080 green on both platforms and T082 recorded with `differ 0`.

---

## Dependencies and execution order

### Phase dependencies

- **Setup (phase 1)**: none; T005 and T007 are owner tasks that may run at once; T006 needs T005; T008 needs T001; T009 needs T008 and activates its fuzz and memory jobs once T029 and T031 exist.
- **Foundational (phase 2)**: after setup; blocks every story. T013 needs T012; T018 needs T017; T019 needs 001a's owner's acceptance and fixes the schema number N before any OR1 expectation uses it.
- **US2 (phase 3)**: after phase 2. OR1 tasks T020 to T024 before the tests that read their vectors (T030, T032 to T034). Tests T025 to T037 before T038 to T051.
- **US9 (phase 4)**: after US2's T042 to T046 (it extends the inventory, ZIP and reducer); T052 before T053 to T055.
- **US10 (phase 5)**: after US2 (and US9 for the Databricks refusal), and after 001b and 001c land.
- **Polish (phase 6)**: after the stories it touches; T082 last.

### User story dependencies

- **US2**: none beyond phase 2. MVP.
- **US9**: extends US2's inventory and reducer.
- **US10**: consumes US2's reading layer through 001b's engine; independent of US9 except for the rollover refusal case in T061.

### Within each story

- Oracle expectations, then failing tests, then implementation; a test task's own checkpoint is that it fails for the stated reason before its implementation task starts.

### Parallel opportunities

- Phase 1: T001 to T004 together; T005 and T007 with their owners; T006 after T005.
- Phase 2: T010, T011, T015 and T016 together.
- Phase 3: tests T025 to T037 together once T020 to T024 exist; T047 beside the US2 implementation.
- Phase 5: T060 to T063 together.
- Phase 6: T068 to T073 and T078 together.

## Parallel example: user story 2

```bash
# Tests first, together:
Task: "Inventory cases in source/inventory_tests.blood"
Task: "Zstandard cases in codec/zstd_tests.blood"
Task: "gzip cases in codec/gzip_tests.blood"
Task: "Reading-layer cases in source/reading_tests.blood"
Task: "Rolling vectors in tests/inputs/test_rolling.py"
Task: "AC-04 forms in tests/inputs/test_equivalence.py"

# Then the decoders, independently:
Task: "Zstandard in codec/zstd.blood"
Task: "gzip in codec/gzip.blood"
```

## Implementation strategy

### MVP first (user story 2)

1. Phases 1 and 2.
2. Phase 3 up to T046 with Zstandard and gzip only: FX1 `zstd-rolling` analysed and equal to the reducer.
3. Add the gated codecs (T047, T048) and the schema (T050).
4. Stop and validate with the phase 3 checkpoint.

### Incremental delivery

1. US2: Spark 4.1.4's default output readable by `analyse`.
2. US9: Databricks and EMR samples.
3. US10: `api` and `serve` on the same inputs, after 001b and 001c.
4. Polish and acceptance.

## Notes

- Commit after each task or logical group, after checking `git diff --cached` for the public-repository rules in `AGENTS.md`; generated sets, fetched files and local goldens are never committed, and the Sync corpus stays local until its redaction review.
- Never edit an oracle expectation, a golden or the order manifest to match Bloodpipe.
- A codec whose gate fails is not a failure of the slice: its refusal is tested and recorded.
