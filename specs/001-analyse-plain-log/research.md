# Research: analyse one plain Spark event log

**Feature**: [spec.md](./spec.md) · **Plan**: [plan.md](./plan.md) · **Date**: 2026-12-30

Each entry records a decision, why it was taken, and what else was considered. Most decisions apply an accepted M0 ADR to slice 001; the rest settle a "NEEDS CLARIFICATION" item from the plan's technical context. Nothing here changes product behaviour away from the brief.

## R1. Toolchain and dependencies

- **Decision**: Blood 0.0.26, the pin in `BLOOD_VERSION` (tag `v0.0.26`, commit `5e39bf1df33b6f948a10ad29dc8060682bf0233d`), with `toolchain: "0.0.26"` in `package.blood`, `BLOOD_TOOLCHAIN_AUTO=0` in CI and `--frozen` on every command. The only package dependency is `uint` 0.1.0 from the same tag (ADR 0002), locked in `package.lock` with its blake3 hash `f8a460d1…c83e`. Zstandard and SQLite stay out: this slice reads plain files only, and ADR 0004 removed `bsqlite`.
- **Rationale**: ADR 0001 and ADR 0002. `uint` is pure Blood from the compiler's own repository, so it adds no native linkage or licence notice.
- **Alternatives considered**: Hand-written 128-bit arithmetic (rejected in ADR 0002 as duplicate work with more risk); `std.compress.zstd` now (rejected: slice 002).

## R2. Capabilities, signals and offline operation

- **Decision**: `caps: [.Env, .Fs, .Stdio, .Random, .Process]` for the root package. `.Env` reads arguments and `TMPDIR`; `.Fs` reads the input and writes scratch files; `.Stdio` writes output; `.Random` names the scratch directory; `.Process` is required by `std.sys.Signals.Live`. A probe on 2026-12-30 confirmed that `blood check` refuses `std.sys.Signals.open` without `.Process` ("package does not declare capability `.Process`"). `.Net`, `.Clock`, `.Tty`, `.Db` and `.Scheduler` are not granted, so `blood check` refuses any network, clock, terminal or database use at compile time.
- **Guard**: `.Process` would also allow starting processes, which constitution principle I forbids. A source scan test (`tests/policy/test_source_policy.py`) fails if any `.blood` file outside `spikes/` names `std.sys.Process` functions other than the signal layer's needs, `@overflow(wrap)`, or a `.Net` API. Code review checks the same.
- **Rationale**: Section 13 requires clean-up "after success, errors and catchable termination", which needs a signal watcher. Polling `std.sys.Signals.try_recv` once per input chunk (1 MiB) and once per merge block keeps the latency of an interrupt well under a second without threads.
- **Alternatives considered**: Leaving SIGINT at its default (rejected: no clean-up, breaks section 13); a separate signal thread (rejected: needs `.Scheduler` and adds concurrency for no gain).

## R3. Reading the file

- **Decision**: First stat the named path with `std.sys.Fs.stat_follow_os` and refuse anything that is not a regular file with `UNSUPPORTED_INPUT` without opening it (a missing path gives `INPUT_NOT_FOUND`, any other pre-check failure `INPUT_UNREADABLE`), because opening a FIFO read-only blocks until a writer appears and opening a UNIX socket fails with an error that would otherwise read as `INPUT_UNREADABLE`. Then open the path once, read-only, with `std.sys.OpenHow.ReadNonBlock` (`std.sig` line 5430), so a FIFO substituted between the two steps cannot block the open; an open that fails with `ENXIO` or `EOPNOTSUPP` is `UNSUPPORTED_INPUT`. The descriptor check is authoritative: run every check on the open descriptor with `stat_fd`: regular file, length, modification time, device and inode, and refuse a non-regular descriptor with `UNSUPPORTED_INPUT` before reading. Non-blocking mode has no effect on reads from a regular file. Read with `std.sys.Fs.read_some_max(fd, buf, 1 MiB)` (ADR 0002 decision 2) and stop at the length recorded at open. At end of input, `fstat` the descriptor again and stat the path again; any change of length, modification time, device or inode gives `INPUT_CHANGED`. A length above 64 GiB at open gives `RESOURCE_LIMIT` before any read.
- **Symbolic links**: the user's own path, symlink or not, is their explicit choice and is resolved twice before reading, by the pre-check and by the open. The `stat_fd` check on the open descriptor decides; the pre-check only avoids opening FIFOs and sockets. After that, nothing is looked up by name except the end-of-input identity check, so a substitution after open cannot change what is read (section 13, "descriptor-based checks").
- **Calls** (checked in the pinned `std.sig` on 2026-12-30): `std.sys.Fs.stat_follow_os(path)` for the pre-check, `std.sys.Fs.open(path, .ReadNonBlock)` to open, `std.sys.Fs.stat_fd(fd)` for every check on the descriptor (line 5381), and `std.sys.Fs.stat_follow_os(path)` for the end-of-input path check (line 5408). `std.sys.Stat` carries `kind`, `len`, `modified`, `dev` and `inode` (line 5366), which are exactly the `InputSnapshot` fields.
- **Path gone at the re-check**: if the path no longer exists or cannot be stat'ed at end of input (for example, Spark renamed a `.inprogress` file when it finished), that is `INPUT_CHANGED` too. The bytes already read came from the open descriptor, so the report stays usable and is marked partial.
- **Alternatives considered**: `std.sys.Fs.read_regular_bounded` (rejected: reads the whole file into memory); `O_NOFOLLOW` on the user's path (rejected: refuses ordinary symlinked paths the user chose, which the brief does not require for a single file).

## R4. Input sniffing

- **Decision**: Before replay, look at the file name's final suffix and the first 16 bytes (after a byte order mark):

| Evidence | Outcome |
| --- | --- |
| Bytes `28 B5 2F FD` (Zstandard), `1F 8B` (gzip), `4C 5A 34 42 6C 6F 63 6B` (Spark LZ4 block stream), `82 53 4E 41 50 50 59 00` (Spark Snappy stream), `5A 56` (LZF). | `UNSUPPORTED_CODEC`, exit 3. |
| Bytes `50 4B 03 04`, `50 4B 05 06` or `50 4B 07 08` (ZIP). | Read as an archive (R16); the event member's name and decoded bytes then pass through the other rows of this table exactly as a plain file's would, so a codec signature gives `UNSUPPORTED_CODEC` and a codec suffix on plain content gives `CODEC_CONFLICT` (data-model.md `ArchiveMember`). |
| Suffix `.zstd`, `.zst`, `.lz4`, `.lzf`, `.snappy` or `.gz` with content that is none of the above codecs. | `CODEC_CONFLICT`, exit 3. |
| First non-whitespace byte `[`. | `UNSUPPORTED_FORMAT` (JSON array), exit 3. |
| First nonblank line is `{` alone, after trimming spaces, tabs and CR. | `UNSUPPORTED_FORMAT` (pretty-printed document), exit 3. |
| Anything else. | Replay as JSON Lines; malformed lines are invalid records. |

- **Evidence**: the signatures were read from FX1's Spark 4.1.4 captures on 2026-12-30: `zstd` `28b52ffd`, `lz4` `4c5a34426c6f636b`, `snappy` `82534e41505059000000`, `lzf` `5a56`, plain `7b22`. The gzip and ZIP signatures are the formats' standard magic numbers.
- **Rationale**: Section 10, "inspect signatures and supported naming conventions before decoding" and "reject codec/metadata conflicts". A suffix with a matching signature is `UNSUPPORTED_CODEC` (support arrives in slice 002), not a conflict.
- **Alternatives considered**: Sniffing by suffix alone (rejected: Spark files are often renamed); trying to parse everything and failing late (rejected: a compressed file would show as thousands of invalid records instead of one clear refusal).

## R5. Line reader

- **Decision**: Port `LineReader` from `spikes/reader/lines.blood` into `source/lines.blood`: push-driven, one `max_line + 1` block reserved at construction, oversized lines discarded with `std.bytes.find_byte`, LF and CRLF, whitespace-only lines skipped but counted for line numbers, BOM only at byte 0, final line without LF passed to `finish`. Port its tests with it. Add one outcome: `finish` reports whether the final line was unterminated, so replay can tell `TRUNCATED_RECORD` from `INVALID_RECORD`.
- **Rationale**: ADR 0002 decision 1, measured at 19 MB peak on a 3 GiB line and proven on 821 single splits and 20,100 split pairs (V02).
- **Alternatives considered**: `std.io.FdLineReader` (rejected in ADR 0002: fails closed after one long line).

## R6. Projection

- **Decision**: Port `spikes/reader/project.blood` into `spark/project.blood` and extend it to every approved key in [data-model.md](./data-model.md#approved-keys): `Spark Version`, `App ID`, `App Attempt ID`, `Job ID`, `Submission Time`, `Completion Time`, `Stage IDs`, `Job Result`.`Result`, and the task and stage fields the spike already projects. Use `std.json.Pull` created with `Surrogates.Reject`; match keys with `std.json.key_eq`; keep a per-object bitmask of seen approved keys to refuse duplicates; read numbers with `Pull.read_raw` and the spike's `parse_counter`; skip everything else with `Pull.skip_value`; depth limit 128 (`std.json.MAX_DEPTH`).
- **Strings**: `App ID` and `App Attempt ID` are copied into bounded owned buffers of 1,024 bytes; a longer value makes the record invalid. `Spark Version` is copied only when it is at most 64 bytes and matches the grammar; a longer or malformed value leaves the record valid, gives a null version and raises the informational `INVALID_VERSION` (spec RP-08). Nothing is ever truncated. `Job Result`.`Result` and `Task End Reason`.`Reason` map to enums and are never kept as text. `Failure Reason` is reduced to a presence flag (spike behaviour).
- **`Stage IDs`**: validated as an array of non-negative 64-bit integers and then dropped. No output in this slice uses the job-to-stage link, so keeping the array would be an unbounded allocation with no use. Duplicate and conflict detection for `SparkListenerJobStart` therefore compares `Job ID` and `Submission Time` only. **Oracle update**: the reducer also compares `Stage IDs`.
- **Legacy attempt IDs** (accepted change after U0): `Stage Attempt ID` becomes optional in the projection. A record without it is projected with a `legacy` flag and attempt 0; the reducer tracks whether any record carried the field, and finalisation either accepts or quarantines the flagged records (data-model.md, Legacy attempt IDs). The flag costs one bit in the task record's 8 flag bytes.
- **Settings** (accepted change after U0): for `SparkListenerEnvironmentUpdate`, only `Spark Properties` is entered; within it only the eleven allowlisted keys are matched with `std.json.key_eq`, and every other property is skipped unread with `Pull.skip_value`, so no other value is ever copied. A matched value is copied into a 32-byte buffer only if it is a string of at most 32 bytes matching the plain-value grammar; otherwise the setting is null. The event's other objects (`JVM Information`, `System Properties`, `Classpath Entries` and so on) are skipped. The FX1 captures confirm `Spark Properties` is an object of strings (`spark.sql.shuffle.partitions` `"16"`, `spark.driver.memory` `"1g"`), and the fetched public corpus shows sizes written as `47016m`, `931M` and `2G`, with no log holding a second environment update.
- **Rationale**: ADR 0002 decision 3; the spike proved zero heap allocations per projection.

## R7. Exact numbers

- **Decision**: Port `spikes/reader/exact.blood` into `metrics/exact.blood`: `parse_counter` (exact `u64`, refusing `-0`, negatives, fractions, exponents, leading zeros and values above 2^64 - 1 with a reason), `Sum` over `uint.U128` with checked addition, `elapsed` with `std.u64.checked_sub`, `ratio_2dp` in integer arithmetic rounded half away from zero, and medians held as twice their value so that `half_ms` prints `"1000.5"`. Every `ArithOverflow` maps to `ARITHMETIC_OVERFLOW`, exit 6.
- **Proof that no metric path reaches the default trap**: unit tests feed `u64` max into every accumulator, subtraction and doubling path and assert either an exact result or `ARITHMETIC_OVERFLOW`; the source policy scan (R2) forbids `@overflow(wrap)`; and the e2e suite asserts that no run exits 101.
- **Rationale**: ADR 0002 decisions 4 and 5 and the T02 finding that default overflow exits 101.

## R8. Task store

- **Decision**: Port the sorted spill-run store from `spikes/store/ext.blood` and `passes.blood` into `store/`, as ADR 0004 decides, with the work it carries into M1:
  - One descriptor per run in a linear `Vec<std.os.Fd>`; a binary heap for the k-way merge; the record made move-only.
  - **Record width differs from the spike.** The spike reached 128 bytes by packing stage ID and stage attempt into u32 halves and holding `index` and `attempt` as u32. Brief section 11 and spec IN-04 accept any value up to 2^64 - 1, so this slice keeps every identifier and time at full u64 width. A task-end record is 144 bytes in memory and in identity runs: eight u64 fields (stage ID, stage attempt, task ID, arrival, index, attempt, launch, finish), nine u64 metric values, and 8 bytes of kind, reason, flags and presence bits. Task starts go into their own identity-ordered runs of 64 bytes (stage ID, stage attempt, task ID, arrival, index, attempt, launch, then 8 bytes of kind and presence bits, so an absent value never compares equal to an explicit 0), merged alongside the task-end runs in the identity pass. Later-run encodings grow from 48 to 56 bytes. Estimated scratch at the ceilings is about 2.2 GB for 10 million task ends plus 0.64 GB for 10 million starts, inside the 4 GiB budget. T033 measures the real high-water mark at both ceilings; if it exceeds the budget, that is a decision recorded against ADR 0004 before the slice ships. ADR 0004's choice of store is unchanged; only the record layout moves.
  - Buffer cap 262,144 records (ADR 0004 decision 2), a `Limits` field so tests can lower it.
  - Three orders: identity (stage attempt, task ID, kind, arrival), winner (stage attempt, index, finish, task ID) and duration (stage attempt, duration descending, task ID).
  - Task starts are stored as records of kind `start` in the same identity order, so the identity pass also finds unmatched starts and repeated starts without an in-memory table.
  - The 10 million ceiling counts task-end records and, separately, task-start records before each insertion; a repeat counts towards it, so the check is conservative.
  - Every run's bytes are charged to the 4 GiB budget before writing; `ENOSPC` and `EDQUOT` map to `RESOURCE_LIMIT`.
  - A conflicting repeat raises `CONFLICTING_EVENT` and marks the report partial.
- **Scratch directory**: created only when the first run spills, so small inputs never touch disk. Its parent is `TMPDIR` when that is an absolute path to an existing directory, otherwise `/tmp`; its name is `bloodpipe-` plus 16 random bytes in hex; it is created with an exclusive `mkdir` and mode 0700, and each run file with `O_CREAT | O_EXCL` and mode 0600. Runs are deleted when their merge ends and the directory on every exit path, including signals (R2). Bloodpipe never lists or removes anything else.
- **Complexity** (ADR 0004): O(1) amortised insertion plus O(log c) run sorting, finalisation O(n log k) with the heap, memory O(c + k blocks), scratch O(n): about 171 bytes per task end with the spike's 128-byte layout, and an estimated 220 bytes per task end plus 64 per task start with this slice's layout.
- **Alternatives considered**: An in-memory table, SQLite (both rejected in ADR 0004); hashing for duplicate detection (rejected: a collision breaks exactness).

## R9. Other growing structures

- **Decision**: The table lists each structure that grows with input, its ceiling, and the test that reaches it:

| Structure | Bound | Behaviour at the bound | Test |
| --- | --- | --- | --- |
| Line buffer | 16 MiB decoded per line. | `OVERSIZED_RECORD`, line discarded. | `source/lines_tests.blood`; the `oversized-line` oracle vector. |
| JSON nesting | 128 levels. | `INVALID_RECORD`. | `spark/project_tests.blood`. |
| Bytes read | 64 GiB per application. | `RESOURCE_LIMIT`, exit 6, checked against the length at open. | `source/open_tests.blood` with a lowered limit. |
| Job table | 100,000 job IDs. | `RESOURCE_LIMIT`, exit 6. | `replay/reducer_tests.blood` with a lowered limit; `tests/limits/test_ceilings.py` at the real limit. |
| Stage-attempt table | 100,000 stage attempts. | `RESOURCE_LIMIT`, exit 6. | As above. |
| Task store | 10 million task ends, 10 million task starts. | `RESOURCE_LIMIT`, exit 6. | `store/spill_tests.blood` with a lowered limit. |
| Scratch storage | 4 GiB. | `RESOURCE_LIMIT`, exit 6. | `store/spill_tests.blood` with a lowered budget, and a failing-write injection for `ENOSPC`. |
| Warning tally | One entry per registry code. | Bounded by the registry; groups beyond 50 are counted in `warnings_omitted`. | `report/warnings_tests.blood`. |
| Findings | 50 kept, the rest counted. | `findings_omitted`. | `report/findings_tests.blood`. |
| Stage rows kept for output | `--top` N, at most 100. | `stages_omitted`. | `report/rank_tests.blood`. |
| Identity strings | 1,024 bytes (`App ID`, `App Attempt ID`). | `INVALID_RECORD`. | `spark/project_tests.blood`. |
| Archive central directory | 10,000 entries and 16 MiB, checked against the end record before reading; only the event member's record is kept, so memory does not grow with the entry count. | `RESOURCE_LIMIT`, exit 6. | `source/zip_tests.blood` with lowered limits. |
| Archive member decoding | 64 GiB decoded (`Limits.max_decoded_bytes`); declared size checked first; staged Deflate input at most `Limits.inflate_stage_high_bytes` plus one chunk. | `RESOURCE_LIMIT`, exit 6; `CORRUPT_ARCHIVE`, exit 3, when the decoded size or CRC disagrees with the declared one (spec IN-12). | `source/zip_tests.blood`; `tests/limits/test_zip_memory.py` measures peak RSS on a 4.6 GB member. |
| Provisional legacy-attempt records | The same ceilings as ordinary stage and task state. | `RESOURCE_LIMIT`, exit 6. | `replay/reducer_tests.blood`. |
| Version string | 64 bytes. | Null version and informational `INVALID_VERSION`; the record stays valid. | `spark/project_tests.blood`, `spark/version_tests.blood`. |
| Open run files and their read blocks | Derived, not configured: at most ⌈10,000,000 / 262,144⌉ = 39 task-end runs and 39 task-start runs per order, so at most 78 descriptors at once, well under the macOS default of 256. | Before opening a run, check the count against this derived bound and return `RESOURCE_LIMIT` if it would be exceeded. | `store/spill_tests.blood` with `Limits.spill_buffer_records` lowered so the bound is reached. |

- **Rationale**: Constitution principle V requires a ceiling, a behaviour and a test for each growing structure. The binary uses the brief's defaults only; tests construct a `Limits` value with smaller ceilings through the library entry point, so no runtime switch or environment variable can change a limit.

## R10. Determinism

- **Decision**: The program reads no clock, locale, time zone, terminal width or colour setting, and formats numbers with integer arithmetic only. The only environment variable it reads is `TMPDIR` (R8), which never reaches the output. Stage rows, slow tasks, findings and warnings follow the fixed orders in [data-model.md](./data-model.md). JSON field order is fixed by the writer's call order (ADR 0002 decision 6).
- **Verification**: `tests/determinism/run.sh` runs every vector under `LC_ALL=C`, `LC_ALL=C.UTF-8` and the first available of `de_DE.UTF-8` or `en_US.UTF-8`; `TZ=UTC` and `TZ=Asia/Kolkata`; `COLUMNS=40` and `COLUMNS=200`; with stdout redirected and under a pseudo-terminal (`script`), and compares the bytes (SC-03, V08).

## R11. Test harness

- **Decision**: Two layers:
  - `blood test` for units beside each module (`*_tests.blood`), including chunk-split tests (V02) and `std.sys.Signals.Test.inject` for interrupt handling.
  - A Python 3 standard-library harness under `tests/` that runs the built binary end to end: goldens against `oracle/`, the reference reducer on FX1 captures, damaged inputs, determinism, privacy canaries, offline and read-only runs, and the source policy scan.
- **Schema validation**: `jsonschema` (Python), version pinned with hashes in `tests/requirements.txt`, installed into the gitignored `.venv` by the opt-in `tests/setup.sh`. The test run itself uses no network. It is a test-harness dependency, not a product one, so it needs no ADR; its version is recorded here and in `quickstart.md`.
- **Offline run**: on macOS, `sandbox-exec` with a profile that denies `network*`; on Linux, `unshare --net --map-root-user`, falling back to `sudo unshare --net` on CI runners where unprivileged user namespaces are restricted. The input directory is made read-only with `chmod -w` for the same run.
- **Alternatives considered**: A hand-written schema validator (rejected: it would itself need testing, and a second reading of the 2020-12 rules is the point of using a maintained one); shell-only e2e tests (rejected: JSON comparison and canary scanning are clearer in Python, which the oracle already uses).

## R12. Golden expectations

- **Decision**: Expected outputs come only from `oracle/` (hand-written `expected.json` files and the reference reducer `oracle/reduce.py`) and from hand-written text snapshots derived from the brief and [contracts/text-output.md](./contracts/text-output.md). Bloodpipe output is never copied into an expectation. The JSON golden compares bytes: the expectation is serialised compactly in section 6 key order, and Bloodpipe's stdout must equal it plus LF.
- **New vectors**: The damaged-input and edge cases this slice needs are added under `oracle/vectors/` by hand, following `oracle/README.md`, as task OR1's continuation, before the code that satisfies them. Each has a `brief_states` and `hand_derived` list.
- **Oracle updates**: Before goldens are trusted, OR1 updates `oracle/reduce.py`, the affected `expected.json` files and `oracle/OPEN-QUESTIONS.md` to the clarified readings. A read of `reduce.py` on 2026-12-30 found these differences:
  1. Invalid UTF-8 ends the whole run with `INVALID_UTF8`; the spec makes it one `INVALID_RECORD`.
  2. Integers above 2^64 - 1 are accepted; the spec makes the record invalid.
  3. A truncated final line is `INVALID_RECORD`; the spec uses `TRUNCATED_RECORD`.
  4. No 16 MiB line ceiling; the spec uses `OVERSIZED_RECORD`.
  5. `Spark Version` is not validated; the spec applies the grammar and `INVALID_VERSION`, and compares only valid versions for `CONTRADICTORY_VERSION`.
  6. No `IN_PROGRESS_INPUT` for a `.inprogress` name.
  7. A stage completion before its submission is silently untimed; the spec adds `CONTRADICTORY_ENDPOINTS`.
  8. `Stage IDs` take part in job-start duplicate detection; the spec drops them (R6).
  9. `SparkListenerLogStart` counts as usable, so a metadata-only file is not `NO_USABLE_EVENTS`; the spec says it is.
  10. `UNRESOLVED_JOB` is raised once in total; the spec raises it once per unresolved job, like `UNRESOLVED_STAGE`.
  11. A second application start whose `App ID` differs from a first start without one gives `MULTIPLE_APPLICATIONS`; the spec gives `AMBIGUOUS_APPLICATION` whenever either start lacks an `App ID`.
  12. No `--strict` mode, and error messages are not the registry's fixed text.
  13. A second application start with the same identity and a different `Timestamp` gives `AMBIGUOUS_APPLICATION`; the spec makes it `CONFLICTING_EVENT` (partial), first kept.
  14. Duplicate keys are refused at every depth, including unapproved keys; the spec refuses only duplicate approved keys.
  15. No 128-level depth limit, `-0` accepted as 0, and lone surrogate escapes accepted; the spec refuses all three.
  16. `App ID` and `App Attempt ID` are not type-checked or length-capped; the spec requires strings of at most 1,024 bytes.
  17. `Submission Time`, `Completion Time`, the `Stage IDs` elements, and the task-start `Index`, `Attempt` and `Launch Time` are not type-checked, and a non-boolean `Speculative` becomes null; the spec makes each of these an invalid record.
  18. Blank lines are found with Python's `str.strip()`, which also strips form feed, NBSP and U+2028; the spec treats only space, tab and CR as blank (spec IN-01).
  19. A task end without `Task Metrics` nulls every total (OQ-12's earlier reading); the owner's decision makes it unmeasured: no effect on totals or samples, counted in `unmeasured_attempts` at application and stage scope.
  20. No `unmeasured_attempts`, `tasks.speculative` or `settings` fields; every committed `expected.json` gains them by hand (`unmeasured_attempts` 0 except in `killed-no-metrics`, `speculative` from each vector's flags, and `settings` all null, as no vector has an environment update). This changes the nine committed expectations, and the section 6 idle example in the brief likewise lacks these accepted fields.
  21. `SparkListenerEnvironmentUpdate` is ignored; the spec makes it used, as metadata, for `settings`.
  22. No `UNTESTED_VERSION`, no `LEGACY_ATTEMPT_ID` and no provisional legacy rule.
  23. No ZIP input; the reducer reads a ZIP with Python's `zipfile` under the same membership, safety and corruption rules (an independent implementation of R16's rules).
  24. No `--summary` or `--fields` views; the reducer derives both from its full report, so summary goldens come from the oracle.
  25. The 27 further `Task Metrics` counters are not validated; the spec makes a negative, fractional or out-of-range value in any of them an invalid record (CNT-01, R18).
  `INPUT_CHANGED` cannot arise in a static oracle vector and is tested only in Blood unit tests.

## R13. Text rendering

- **Decision**: No colour or control sequences at all in this slice, so the section 5 rule about redirected output and `NO_COLOR` holds trivially, and no terminal detection is needed. Units and layout follow [contracts/text-output.md](./contracts/text-output.md). Every printed value is a number, a registry code, a fixed label, or the Spark version and allowlisted settings after they have passed their grammars (ASCII letters, digits, `.` and `-`); no other input text reaches the terminal (section 13, V07; spec TXT-03).
- **Alternatives considered**: Colouring failed attempts (deferred: it needs `.Tty` and adds a test matrix for no product gain in M1).

## R14. Code registry and schema versioning

- **Decision**: The registry in [contracts/registry.md](./contracts/registry.md) is the single list of codes; `report/registry.blood` mirrors it, and `tests/contract/test_registry.py` checks that both agree and that every code a test run emits is listed. The JSON Schema types warning and error `code` fields with the pattern `^[A-Z][A-Z0-9_]*$` rather than a closed enum, so that new codes are additions rather than redefinitions; the registry test enforces the closed list for this build.
- **Schema policy**: The published schema describes a 1.0 producer exactly, so it uses `additionalProperties: false` and a closed list of finding codes, which lets the tests catch any stray field. Each minor release republishes the schema with its additions and keeps the earlier file. Consumers follow section 6: ignore unknown fields, reject an unknown major version, and treat an unknown status as inconclusive. They should validate against the schema of the version a document declares, not reject a newer minor version with an older schema. `schema/README.md` (T079 in tasks.md) says so.
- **Rationale**: Section 10 ("one finite registry of codes in the schema and tests") and section 6 ("minor releases may add optional fields").
- **Alternatives considered**: A closed `enum` in the schema (rejected: every new code in slices 002 to 005 would become a schema change that consumers' validators reject).

## R15. Where the brief and this slice meet limits

- **Decision**: Recorded for the plan's inconsistency list rather than resolved here:
  - Spark 4.1.4 writes Zstandard rolling logs by default (section 10; U2), so this slice reads a 4.1.4 log only when compression and rolling were turned off. `quickstart.md` says so.
  - The History Server and Fabric deliver ZIPs (U2); this slice accepts a ZIP holding one plain event file (owner decision; R16) and refuses rolling or compressed members until slice 002.

## R16. ZIP input: feasibility and design

The owner's accepted change of 30 December 2026 requires bounded, streaming ZIP reading with no extraction to disk. These findings come from probes run on 2026-12-30 in a scratch package outside the repository, with Blood 0.0.26.

- **The `zip` package does not stream.** `blood pkg search zip` lists `zip` 0.1.0 (pure Blood, same tag as the compiler). `blood map 'zip.*' --docs` shows `zip.Archive.from_bytes(data: [u8])`, which parses "one complete ZIP archive" held in memory; each `zip.Entry` carries `raw_compressed: Vec<u8>`; `Archive.bytes_into` decodes a whole entry into one buffer; and the default caps are 256 MiB per archive, 64 MiB per entry and 128 MiB inflated (`pkg.sig` lines 19790 to 19815). Using it would hold the archive and the decoded member in memory, which section 13 forbids for multi-GiB logs. **Rejected.**
- **`std.compress.deflate` has no streaming decoder.** Its inflate functions take one complete input slice (`inflate_into`, `inflate_prefix_into`); there is no decoder object that keeps state across chunks (`std.sig` lines 878 to 937).
- **`std.compress.gzip.Decoder` streams, and serves for ZIP.** It is documented as "the streaming RFC 1952 decoder", with `push_bounded(chunk, max_step_out, out)`, `finish_bounded`, `staged_input` and `Options { max_out }` (`std.sig` lines 939 to 957). A ZIP member's Deflate data is a raw RFC 1951 stream, and the central directory supplies its CRC-32 and size, so Bloodpipe feeds the decoder a synthetic 10-byte gzip header (`1f 8b 08 00 00000000 00 ff`), then the member's data read with `std.sys.Fs.read_at` in 1 MiB chunks, then an 8-byte trailer of the CRC-32 and the size modulo 2^32. The decoder then checks the CRC and size itself.
- **Measured** (probe `zipprobe`, Apple M2, macOS 27.2.1, release build, `/usr/bin/time -l`):

| Member | Compressed | Decoded | Ratio | Result | Peak RSS |
| --- | --- | --- | --- | --- | --- |
| Sync Computing `databricks.zip` | 403,785 B | 4,886,073 B | 12:1 | Bytes and 1,162 lines equal Python `zipfile`. | 3.8 MiB |
| Sync Computing `emr.zip` | 3,908,559 B | 75,628,621 B | 19:1 | Equal, 23,533 lines. | 6.5 MiB |
| Sync Computing `emr_missing_sql_events.zip` (data descriptor) | 5,753,781 B | 90,753,826 B | 16:1 | Equal, 39,098 lines. | 6.5 MiB |
| Synthetic ZIP64 member, bomb-shaped | 38,923,932 B | 4,600,519,616 B | 118:1 | Equal, 25,002,824 lines, decoder finished with CRC and wrapped size accepted, 2.7 s wall. | 6.6 MiB |

- **Two pitfalls found and fixed in the probe.** The default `Options.max_out` is 64 MiB (`DEFAULT_MAX_OUT`), so members above it fail unless `max_out` is set from the decoded budget. Pushing input faster than output is drained let `staged_input` grow to nearly the whole compressed member (3.6 MB of 3.9 MB); draining with empty pushes whenever more than 256 KiB is staged bounds it at about 1.3 MB for every input above.
- **Corruption is always detected.** On `emr.zip`, a member cut to half its length, a wrong CRC, and a single flipped byte at 30%, 60% and 90% of the data each ended in a decoder error; none was accepted. Bytes decoded before a structural error had already been handed on. That is why spec IN-12 verifies the whole member before replay: a CRC mismatch on cleanly decoded data then gives `CORRUPT_ARCHIVE` with nothing replayed, and only structural damage or truncation yields a partial report (`CORRUPT_ARCHIVE_DATA`), covering the complete lines before the detection point.
- **Real layouts.** Spark's History Server writes a single-file log as one member named after the file at the archive root, and a rolling log as `dir/` plus `dir/<segment>`; without an attempt ID in the request, it zips every attempt (`EventLogFileReaders.scala` lines 48 to 56, 200 to 202 and 267 to 272, SHA-256 `482cc582…1f4`; `FsHistoryProvider.scala` lines 729 to 754, SHA-256 `6f244af5…628`, both at tag `v4.1.4`). Java's `ZipOutputStream` writes Deflate members with data descriptors. The Sync Computing ZIPs (read only from `fixtures/fetched/`) add `__MACOSX/._*` AppleDouble members, `.DS_Store`, directory entries and a zipped top-level folder, and some use data descriptors. Getting a real `/logs` ZIP from the FX1 images needs a History Server run in the pinned container; that is a fixture task (T060 in tasks.md), not a precondition of this design.
- **Decision**: Write `source/zip.blood`, a bounded reader of our own: find the end record in the last 65,557 bytes; follow a ZIP64 locator; check entry count and central-directory size against the limits; scan the central directory in 1 MiB `read_at` chunks, classifying each member by the rules of `data-model.md` `ArchiveMember` and keeping only the event member; check its local header against the central directory; then verify the member in a first pass that decodes it with the output discarded, and only then stream it again into the line reader. Stored members go through `std.hash.crc32_from`; Deflate members through the gzip wrapper above with `max_out` set to the smaller of the declared size plus one byte and the remaining decoded budget, so an overrun is caught at one byte. The first pass exists because a CRC can only be checked at the end of a member: without it, a single flipped digit in a Stored member stays valid JSON and would reach the totals before the mismatch was known. A clean CRC or size mismatch is then `CORRUPT_ARCHIVE` with nothing replayed. Structural Deflate damage limits replay to the complete lines ending at or before the last LF within the bytes the decoder emitted before detecting it (`CORRUPT_ARCHIVE_DATA` if they hold a useful event). The detection point depends on the decoder, so the oracle's damaged vectors put the damage at a byte-aligned Deflate block boundary that follows an LF (a full-flush boundary, then an invalid block type or the end of the data), where every conforming decoder has emitted exactly the preceding blocks. Replay recomputes the CRC over the bytes it reads and compares it with the verification pass's value for the same span; a difference means the archive changed between passes and gives `INPUT_CHANGED`. The cost is a second decode of the member, about 2.7 s per 4.6 GB at the probe's measured rate, and no extra memory. Memory is about the chunk, the decoder window and the staging bound, independent of archive size and ratio. No file is written. `std.hash.crc32_from` and `std.sys.Fs.read_at` are in the pinned std (`std.sig` lines 1764 and 5396).
- **Alternatives considered**: The `zip` package (rejected above); extracting to the scratch directory (rejected: the accepted change says no extraction to disk); a native libz binding (rejected: a new native dependency needing an ADR, when std suffices); refusing ZIP (overruled by the owner).

## R17. Views and self-describing help

- **Decision**: `--summary` and `--fields` are views of the same frozen report, built after finalisation, so they cost nothing extra in reading and can never disagree with the full report. The summary's size bound is structural: at most three stage rows, at most eight standout values each, at most three finding codes per row, counts per code over a finite registry, and exact strings of at most 39 digits, which bounds the whole document below 4,096 bytes; the 879-byte baseline B summary is in `contracts/examples/`. `--fields` selects only top-level keys because the U0 transcripts show agents asking for whole objects (`tasks`, `stages`), and nested paths would make the output depend on argument spelling. The help's field list is generated from one table in the source (`cli/fields.blood`) that mirrors `contracts/fields.md`; `tests/contract/test_fields.py` compares the help, the file and the schema's leaf paths.
- **Rationale**: U0's cost finding: agents read 6 to 25 KB reports where `jq` read a few fields (`eval/results/U0.md`, "Why the prototype lost").
- **Alternatives considered**: A separate `summary` command (rejected: the accepted change names `analyse --summary`); JSON Pointer paths for `--fields` (rejected: the accepted change says top-level result fields); a hidden machine-readable help (rejected: one help text serves people and agents).

## R18. The split, the reading layer and the counter projection

- **Decision**: After the owner split slice 001 (30 December 2026), this feature keeps `analyse` and the shared reading layer; `api` is `specs/001b-api/` and `serve` is `specs/001c-serve/`. The reading layer's interface is [contracts/reading-layer.md](./contracts/reading-layer.md): it ends at lines, a raw byte stream and a JSON pull parser (`source/json.blood`), because `api` must decode with Spark's `JsonProtocol` semantics (defaults for missing fields, replay stopping at a missing required field) while `analyse` keeps this spec's stricter rules, and the two must not share event decoding.
- **Counters (CNT-01)**: The FX1 plain captures show Spark 4.1.4 writing 36 scalar counters in `Task Metrics` (34 in 3.5.10, without `Peak On Heap Execution Memory` and `Peak Off Heap Execution Memory`) plus the `Updated Blocks` array. The projection decodes and validates all 36 under the approved-key rules, but stores only the nine counters behind `analyse`'s eight metrics (`TaskRecord.metric_values`). Storing the other 27 as `u64` would add 216 bytes, plus 4 bytes of presence bits, to the 144-byte task-end record and to identity runs: about 2.2 GB more at the 10-million ceiling, which leaves no room in the 4 GiB scratch budget for the later runs (R8). Slice 003, which exposes them, widens the record with a measured budget.
- **Consequence for the oracle**: validating the 27 extra counters can turn a malformed extra counter into an `INVALID_RECORD` that the reducer does not see. This is difference 25 for OR1 (R12).
- **Alternatives considered**: Sharing one event decoder between `analyse` and `api` (rejected: their record rules differ by design, spec clarifications); storing every counter now (rejected: scratch budget, and no 001a output uses them); leaving the extra counters unread (rejected: the tool-survey decision places the projection in slice 001).
