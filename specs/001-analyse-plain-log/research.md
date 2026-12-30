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
| Bytes `50 4B 03 04`, `50 4B 05 06` or `50 4B 07 08` (ZIP). | `UNSUPPORTED_ARCHIVE`, exit 3. |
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
- **Rationale**: ADR 0002 decision 3; the spike proved zero heap allocations per projection.

## R7. Exact numbers

- **Decision**: Port `spikes/reader/exact.blood` into `metrics/exact.blood`: `parse_counter` (exact `u64`, refusing `-0`, negatives, fractions, exponents, leading zeros and values above 2^64 - 1 with a reason), `Sum` over `uint.U128` with checked addition, `elapsed` with `std.u64.checked_sub`, `ratio_2dp` in integer arithmetic rounded half away from zero, and medians held as twice their value so that `half_ms` prints `"1000.5"`. Every `ArithOverflow` maps to `ARITHMETIC_OVERFLOW`, exit 6.
- **Proof that no metric path reaches the default trap**: unit tests feed `u64` max into every accumulator, subtraction and doubling path and assert either an exact result or `ARITHMETIC_OVERFLOW`; the source policy scan (R2) forbids `@overflow(wrap)`; and the e2e suite asserts that no run exits 101.
- **Rationale**: ADR 0002 decisions 4 and 5 and the T02 finding that default overflow exits 101.

## R8. Task store

- **Decision**: Port the sorted spill-run store from `spikes/store/ext.blood` and `passes.blood` into `store/`, as ADR 0004 decides, with the work it carries into M1:
  - One descriptor per run in a linear `Vec<std.os.Fd>`; a binary heap for the k-way merge; the record made move-only.
  - **Record width differs from the spike.** The spike reached 128 bytes by packing stage ID and stage attempt into u32 halves and holding `index` and `attempt` as u32. Brief section 11 and spec IN-04 accept any value up to 2^64 - 1, so this slice keeps every identifier and time at full u64 width. A task-end record is 144 bytes in memory and in identity runs: eight u64 fields (stage ID, stage attempt, task ID, arrival, index, attempt, launch, finish), nine u64 metric values, and 8 bytes of kind, reason, flags and presence bits. Task starts go into their own identity-ordered runs of 64 bytes (stage ID, stage attempt, task ID, arrival, index, attempt, launch, then 8 bytes of kind and presence bits, so an absent value never compares equal to an explicit 0), merged alongside the task-end runs in the identity pass. Later-run encodings grow from 48 to 56 bytes. Estimated scratch at the ceilings is about 2.2 GB for 10 million task ends plus 0.64 GB for 10 million starts, inside the 4 GiB budget. T029 measures the real high-water mark at both ceilings; if it exceeds the budget, that is a decision recorded against ADR 0004 before the slice ships. ADR 0004's choice of store is unchanged; only the record layout moves.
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
  `INPUT_CHANGED` cannot arise in a static oracle vector and is tested only in Blood unit tests.

## R13. Text rendering

- **Decision**: No colour or control sequences at all in this slice, so the section 5 rule about redirected output and `NO_COLOR` holds trivially, and no terminal detection is needed. Units and layout follow [contracts/text-output.md](./contracts/text-output.md). Every printed value is a number, a registry code, a fixed label, or the Spark version after it has passed the RP-08 grammar (ASCII letters, digits, `.` and `-`); no other input text reaches the terminal (section 13, V07; spec TXT-03).
- **Alternatives considered**: Colouring failed attempts (deferred: it needs `.Tty` and adds a test matrix for no product gain in M1).

## R14. Code registry and schema versioning

- **Decision**: The registry in [contracts/registry.md](./contracts/registry.md) is the single list of codes; `report/registry.blood` mirrors it, and `tests/contract/test_registry.py` checks that both agree and that every code a test run emits is listed. The JSON Schema types warning and error `code` fields with the pattern `^[A-Z][A-Z0-9_]*$` rather than a closed enum, so that new codes are additions rather than redefinitions; the registry test enforces the closed list for this build.
- **Schema policy**: The published schema describes a 1.0 producer exactly, so it uses `additionalProperties: false` and a closed list of finding codes, which lets the tests catch any stray field. Each minor release republishes the schema with its additions and keeps the earlier file. Consumers follow section 6: ignore unknown fields, reject an unknown major version, and treat an unknown status as inconclusive. They should validate against the schema of the version a document declares, not reject a newer minor version with an older schema. `schema/README.md` (T065 in tasks.md) says so.
- **Rationale**: Section 10 ("one finite registry of codes in the schema and tests") and section 6 ("minor releases may add optional fields").
- **Alternatives considered**: A closed `enum` in the schema (rejected: every new code in slices 002 to 005 would become a schema change that consumers' validators reject).

## R15. Where the brief and this slice meet limits

- **Decision**: Recorded for the plan's inconsistency list rather than resolved here:
  - Spark 4.1.4 writes Zstandard rolling logs by default (section 10; U2), so this slice reads a 4.1.4 log only when compression and rolling were turned off. `quickstart.md` says so.
  - The History Server and Fabric deliver ZIPs (U2); this slice refuses them (escalated in the spec).
