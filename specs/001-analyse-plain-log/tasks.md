---

description: "Task list for slice 001: analyse one plain Spark event log"
---

# Tasks: analyse one plain Spark event log

**Input**: Design documents from `specs/001-analyse-plain-log/`

**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/](./contracts/), [quickstart.md](./quickstart.md)

**Tests**: Required. Brief section 17 asks for "failing tests before feature code", and constitution principle IX requires it. Every test task comes before the code it covers and must fail when first run.

**Expected values**: Only from `oracle/` (hand-written `expected.json` files and `oracle/reduce.py`) and from the brief, through the hand-written examples in `contracts/`. Never copy Bloodpipe output into an expectation (constitution principle IX). New vectors follow `oracle/README.md`: synthetic logs laid out by `oracle/vectors/generate.py`, with `brief_states` and `hand_derived` lists.

**Gate**: `/speckit.implement` for this slice waits until U0 passes (`docs/utility-gate.md`). Tasks marked OR1 continue task OR1 in `docs/plan.md` and may start before U0 passes.

**Organisation**: Tasks are grouped by user story, keeping the brief's story IDs: US1 (inspect a run, P1), US2 (trust an imperfect single-file export, P1) and US5 (use the output in an agent or CI job, P2). Requirement IDs are the spec's.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel: a different file and no dependency on an unfinished task.
- **[Story]**: The user story the task serves.
- Every task names its files, its requirement IDs, and, where it implements a constrained field, the `data-model.md` `Entity.field` it implements.

## Path conventions

The root Blood package `bloodpipe` with module folders at the repository root, unit tests beside each module in `*_tests.blood`, and an end-to-end Python harness under `tests/`, as in [plan.md](./plan.md#source-code-repository-root).

---

## Phase 1: Setup (shared infrastructure)

**Purpose**: Dependencies, capabilities, harness skeleton and CI.

- [ ] T001 Add the `uint` dependency (`Dep { name: "uint", source: .Blood }`) and set `caps: [.Env, .Fs, .Stdio, .Random, .Process]` in `package.blood`, then run `blood pkg lock` so `package.lock` holds `uint` 0.1.0 at commit `5e39bf1df33b` with hash `blake3:f8a460d1…c83e`, matching `spikes/reader/package.lock` (research R1, R2; constitution VII).
- [ ] T002 [P] Create `tests/lib/harness.py`: locate `./bloodpipe`; run it with an argv, an environment and stdin closed, capturing stdout bytes, stderr bytes and the exit code; serialise an oracle expectation compactly in key order followed by LF; load expectations through `oracle/check.py`'s `resolve`; count nonblank physical lines of a file independently, where a line is blank when, after removing a byte order mark at byte 0 of the file, it holds only spaces, tabs and CR (research R11, R12; SC-04).
- [ ] T003 [P] Create `tests/run.py` (runs every suite in a fixed order, prints one line per suite, exits non-zero if any fails, `--list` prints the suites), `tests/setup.sh` (creates the gitignored `.venv` and installs `tests/requirements.txt` with `--require-hashes`; the only step that uses the network) and `tests/requirements.txt` pinning `jsonschema==4.23.0` and its dependencies with hashes (research R11).
- [ ] T004 [P] Add `/tests/.out/` and `/oracle/vectors/oversized-line/events.jsonl` to `.gitignore`, so generated large inputs are never committed (constitution II).
- [ ] T005 [P] Extend `.github/workflows/ci.yml` so that each matrix job runs `tests/setup.sh` and `python3 -I tests/run.py` after building the root package, keeping the existing pinned installer and `--frozen` commands (constitution VII; SO-04).

**Checkpoint**: `blood --frozen pkg fetch && blood --frozen check && python3 -I tests/run.py --list`

---

## Phase 2: Foundational (blocking prerequisites)

**Purpose**: Oracle updates, the code registry, limits, exact numbers, the line reader, the projection, the JSON writer and the task store. Every user story depends on these.

**⚠️ CRITICAL**: No user story work begins until this phase is complete.

### Oracle and registry tests (OR1 and contract)

- [ ] T006 OR1: update `oracle/reduce.py` by hand for the eighteen differences listed in research R12: invalid UTF-8 makes one line `INVALID_RECORD` (drop the whole-file `INVALID_UTF8`); integers above 2^64 - 1 are invalid; an unterminated final line that does not parse is `TRUNCATED_RECORD`; a line over 16 MiB is `OVERSIZED_RECORD`; `Spark Version` follows the grammar of `data-model.md` `ApplicationState.spark_version`, otherwise null with informational `INVALID_VERSION`, and only valid versions are compared; a `.inprogress` name gives `IN_PROGRESS_INPUT`; a stage completion before its submission gives `CONTRADICTORY_ENDPOINTS`; `Stage IDs` are excluded from job-start duplicate detection; a file whose only used records are `SparkListenerLogStart` gives `NO_USABLE_EVENTS`; `UNRESOLVED_JOB` counts one occurrence per unresolved job; a non-identical second application start where either lacks `App ID` gives `AMBIGUOUS_APPLICATION`; `--strict` returns the first partial-marking defect as an error, and `oracle/check.py` learns to check strict expectations; error envelopes carry the fixed messages of `contracts/registry.md`; a second application start with the same identity and a different timestamp is `CONFLICTING_EVENT`; only approved keys are checked for duplicates; depth above 128, `-0` and lone surrogates are refused; `App ID` and `App Attempt ID` are strings of at most 1,024 bytes; every approved number and `Speculative` is type-checked; a blank line holds only spaces, tabs and CR. Give `oracle/vectors/generate.py` a mode that writes any generated vector whose `events.jsonl` is missing (such as `oversized-line`), and make `oracle/check.py` call it first, so a fresh clone and CI pass. Record each resolution against its OQ number in `oracle/OPEN-QUESTIONS.md`, then run `python3 -I oracle/check.py` (constitution IX).
- [ ] T007 [P] Write `tests/contract/test_registry.py`: parse the error, warning and finding tables of `specs/001-analyse-plain-log/contracts/registry.md`; parse the code table in `report/registry.blood`; fail on any difference in code, effect, exit or message; expose `registry_codes()` so other suites can assert that every emitted code is registered (FR-02, FR-08.6; research R14).

### Unit tests (write first; each must fail before its implementation task)

- [ ] T008 [P] Port `spikes/reader/exact_tests.blood` to `metrics/exact_tests.blood` and add: `u64` max parsed exactly and two of them summed to `36893488147419103230`; refusal of `18446744073709551616`, `-0`, `-1`, `01`, `1.0`, `1e3`; `elapsed` failing when end precedes start; `Sum` addition at `U128` max returning `ArithOverflow`; doubling a `u64` max median exactly; `ratio_2dp` on the 12 rounding cases in `oracle/check.py` `helper_checks`; half-millisecond text `"1000.5"` and whole `"1000"` (LIM-02, FR-05.2, FR-08.2; V06).
- [ ] T009 [P] Port `spikes/reader/lines_tests.blood` to `source/lines_tests.blood`, keeping the 821 single-split and split-pair cases, and add: an unterminated final line reported with an "unterminated" flag; a byte order mark accepted at byte 0 only; a body of exactly `Limits.max_line_bytes` accepted and one byte more reported oversized, at the default and at a lowered limit of 64 bytes (IN-01, IN-05, IN-06; V02).
- [ ] T010 [P] Port `spikes/reader/project_tests.blood` to `spark/project_tests.blood` and add a case for each row of `data-model.md` Approved keys: required key missing, wrong type, `null` for a number, negative, fraction, exponent, leading zero, above 2^64 - 1, duplicate approved key (including one spelled with an escape), approved key in the wrong parent ignored, field order permuted, nesting at 128 accepted and 129 refused, `Stage IDs` validated then dropped, `App ID` at 1,024 bytes accepted and 1,025 refused, `Spark Version` above 64 bytes leaving the record valid with a null version and `INVALID_VERSION` (never truncated), missing `Stage Attempt ID` refused, lone surrogate refused, missing `Event` refused, and zero heap allocations per projection under `@budget(max_heap_allocs: 0)` (RP-01, IN-04, IN-07; research R6).
- [ ] T011 [P] Write `spark/version_tests.blood` for the grammar of `data-model.md` `ApplicationState.spark_version`: accept `3.5.10`, `4.1.4`, `3.0.0-preview`, `3.5.1-amzn-0`, `1.2.3.4`; refuse `3`, `03.5`, `3.5.`, `3.5.1.2.3`, `3.5-`, `3.5.1+build`, a value with ESC (`\u001b`), and a 65-byte value (RP-08).
- [ ] T012 [P] Write `spark/events_tests.blood`: every name in the used and ignored lists of `data-model.md` `RecordClass` classified correctly, an unlisted name unknown, a missing or non-string `Event` invalid; every `JobResult`, `TaskReason` and `StageOutcome` mapping in `data-model.md` Enumerations, including `TaskResultLost` failed, `UnknownReason` other without a warning, and an unlisted reason other with `UNKNOWN_TASK_END_REASON` (RP-02, FR-01.2, FR-01.3).
- [ ] T013 [P] Write `report/warnings_tests.blood`: grouping by side and code; the smallest located (segment, line) kept as the first location; null segment and line for end-of-input codes; byte-order sort; `Limits.max_warning_groups` lowered to 2 giving `warnings_omitted`; strict detection order (line order, then the end-of-input order of `contracts/registry.md`) (FR-02.2, FR-02.3).
- [ ] T014 [P] Port `spikes/reader/emit_tests.blood` to `render/json_tests.blood` and add: the section 6 idle envelope byte for byte against `oracle/vectors/idle/expected.json` in compact form; ESC and DEL escaped as `\u001b` and `\u007f`; each file in `specs/001-analyse-plain-log/contracts/examples/` reproduced byte for byte by the error-envelope writer (FR-08.1, FR-08.2, FR-08.6).
- [ ] T015 [P] Write `store/spill_tests.blood`, porting the spike's finalisation cases from `spikes/store/`, with `Limits.spill_buffer_records` set to 4 so every case spills: first arrival kept per identity; an identical repeat counted as a duplicate and a different one as a conflict, across run boundaries; a start record with no end reported unmatched; winner order (earliest finish, then lowest task ID, including a finish tie); duration order (descending, then task ID); `Limits.max_task_ends`, `Limits.max_task_starts` and `Limits.max_scratch_bytes` reached before insertion or write giving `RESOURCE_LIMIT`; an injected `ENOSPC` write failure giving `RESOURCE_LIMIT`; after each `RESOURCE_LIMIT`, no run file and no scratch directory remain; the open-run count never exceeds the bound derived in research R9, checked at a lowered buffer (LIM-01, LIM-03, RP-04, FR-05.1; ADR 0004; V07 disk full).
- [ ] T016 [P] Write `store/scratch_tests.blood`: no directory exists until the first spill; the directory is created exclusively with mode 0700 and each run file with `O_CREAT | O_EXCL` and mode 0600; the parent is `TMPDIR` when it is an absolute existing directory and `/tmp` otherwise; the directory is removed after success and after an error; a planted neighbouring file in the parent is untouched (PRV-02; research R8).
- [ ] T017 [P] Write `report/registry_tests.blood`: every code has an effect, an exit and a message; every message is printable ASCII of at most 200 bytes; no message contains `/`, `\` or `%`; the outcome-to-exit mapping matches `data-model.md` "Outcome and exit mapping" (FR-08.5, FR-08.6).

### Implementation

- [ ] T018 [P] Implement `report/limits.blood` with every field and default of `data-model.md` `Limits`: `Limits.max_line_bytes`, `Limits.max_depth`, `Limits.max_input_bytes`, `Limits.max_jobs`, `Limits.max_stage_attempts`, `Limits.max_task_ends`, `Limits.max_task_starts`, `Limits.max_scratch_bytes`, `Limits.spill_buffer_records`, `Limits.max_findings`, `Limits.max_warning_groups`, `Limits.max_slow_tasks`, `Limits.max_version_bytes` and `Limits.max_identity_bytes`, with a `Limits.brief()` constructor that only `main.blood` calls (LIM-01; research R9).
- [ ] T019 [P] Implement `report/registry.blood` from `contracts/registry.md`: the code enumeration, each code's effect (partial, informational or fatal), exit and fixed message; `data-model.md` `Status`; and the outcome-to-exit mapping of `data-model.md` "Outcome and exit mapping" (FR-02, FR-02.1, FR-08.5, FR-08.6).
- [ ] T020 [P] Port `spikes/reader/exact.blood` to `metrics/exact.blood`: `parse_counter`, `Sum` over `uint.U128`, `elapsed` with `std.u64.checked_sub`, checked doubling, `ratio_2dp` and `half_ms`; every `ArithOverflow` surfaces as `ARITHMETIC_OVERFLOW` (LIM-02, FR-08.2; research R7).
- [ ] T021 [P] Port `spikes/reader/lines.blood` to `source/lines.blood` with the unterminated-final-line flag, reporting each line's `data-model.md` `Location.segment` (always 1) and `Location.line` (one-based, counting blank lines) (IN-01, IN-05, IN-06; research R5).
- [ ] T022 [P] Implement `report/warnings.blood`: one tally entry per code with its occurrence count and smallest `data-model.md` `Location.segment` and `Location.line`, `WarningGroup` ordering, and `Limits.max_warning_groups` (FR-02.3).
- [ ] T023 [P] Implement `spark/events.blood`: `data-model.md` `RecordClass.used`, `RecordClass.ignored`, `RecordClass.unknown` and `RecordClass.invalid` with the used and ignored event lists, and the enumerations `JobResult`, `TaskReason` and `StageOutcome` with their mappings (RP-02, FR-01.2, FR-01.3).
- [ ] T024 Port and extend `spikes/reader/project.blood` into `spark/project.blood` (depends on T020, T023): decode exactly the keys of `data-model.md` Approved keys in their parents; bounded copies of `App ID` and `App Attempt ID` up to `Limits.max_identity_bytes` and of `Spark Version` only when it is at most `Limits.max_version_bytes` (a longer value leaves the record valid and goes to `spark/version.blood` as invalid, giving `INVALID_VERSION`); depth limit `Limits.max_depth`; `Stage IDs` validated and dropped; `Failure Reason` as a presence flag; `Surrogates.Reject` (RP-01, IN-04, IN-07; research R6).
- [ ] T025 [P] Implement `spark/version.blood`: the grammar of `data-model.md` `ApplicationState.spark_version` (RP-08).
- [ ] T026 [P] Port `spikes/reader/emit.blood` to `render/json.blood` as the compact writer, and add the error envelope (`Envelope.status` `error`, `Envelope.result` null, `Envelope.warnings` empty, `Envelope.warnings_omitted` 0, `Error.code`, `Error.message`) per `data-model.md` Report entities (FR-08.1, FR-08.6).
- [ ] T027 [P] Implement `store/record.blood`: the move-only 144-byte task-end record (every identifier and time at full u64 width, research R8) holding `data-model.md` `TaskRecord.kind`, `TaskRecord.stage_id`, `TaskRecord.attempt_id`, `TaskRecord.task_id`, `TaskRecord.arrival`, `TaskRecord.index`, `TaskRecord.attempt`, `TaskRecord.launch`, `TaskRecord.finish`, `TaskRecord.speculative`, `TaskRecord.reason`, `TaskRecord.metrics_present` and `TaskRecord.metric_values` (with its presence bitmask), plus the 64-byte task-start run encoding (seven u64 fields and 8 bytes of kind and presence bits) and the 56-byte encodings for later runs (research R8; ADR 0004).
- [ ] T028 Implement `store/scratch.blood` (depends on T018): lazy private directory, `TMPDIR` or `/tmp` parent, 16 random bytes in the name, exclusive creation with modes 0700 and 0600, byte accounting against `Limits.max_scratch_bytes`, `ENOSPC` and `EDQUOT` mapped to `RESOURCE_LIMIT`, removal on every exit path (PRV-02, LIM-01; research R8).
- [ ] T029 Port `spikes/store/ext.blood` and `spikes/store/passes.blood` to `store/spill.blood` (depends on T027, T028): sorted runs of `Limits.spill_buffer_records`, one descriptor per run in a linear `Vec<std.os.Fd>`, a binary-heap merge, the identity, winner and duration orders, start records in the identity order, and the ceilings `Limits.max_task_ends` and `Limits.max_task_starts` checked before each insertion, the open-run bound of research R9 checked before each run is opened, and a measurement of the scratch high-water mark at 10 million task ends plus 10 million task starts recorded in `store/spill.blood`'s header comment (if it exceeds `Limits.max_scratch_bytes`, stop and record a decision against ADR 0004) (LIM-01, LIM-03, RP-04, FR-05.1; ADR 0004).

**Checkpoint**: `blood --frozen check && blood --frozen lint && blood --frozen test && python3 -I oracle/check.py && python3 -I tests/contract/test_registry.py`

---

## Phase 3: User story 1, inspect a run (priority P1) 🎯 MVP

**Goal**: `bloodpipe analyse PATH [--json] [--top N]` reports one complete plain log exactly as section 6 and section 12 require, with findings.

**Independent test**: Every vector in `oracle/vectors/` and both FX1 `plain` captures give byte-identical JSON to their oracle expectations, and the text goldens match.

### Tests for user story 1 (write first; they must fail)

- [ ] T030 [P] [US1] OR1: add hand-written vectors under `oracle/vectors/`, laid out by `oracle/vectors/generate.py`, each with `brief_states` and `hand_derived`: `stage-retry` (stage 3 attempt 0 fails with one `FetchFailed` task, attempt 1 succeeds: two rows and a `FAILED_ATTEMPTS` finding; V03); `speculative-success` (two successful attempts of one index finishing at the same millisecond: the lower task ID wins, the other is not in `slowest_tasks`; V03, OQ-7); `killed-no-metrics` (a killed attempt without `Task Metrics`: every total null, samples one lower, status complete; OQ-12); `huge-counters` (two task ends with `Executor Run Time` 18446744073709551615: total `36893488147419103230`; V06); `many-stages` (seven stage attempts with a duration tie and one untimed row: ranking order, `stage_count` 7, `stages_omitted` 2); `job-end-only` (a job end without a start counts as succeeded, no warning); `task-reasons` (`TaskResultLost` failed; `UnknownReason`, `TaskCommitDenied` and `Resubmitted` other; no warning); then run `python3 -I oracle/check.py` (FR-01, FR-01.2a, FR-01.3, FR-01.4, FR-01.6, FR-04, FR-05).
- [ ] T031 [P] [US1] Write `tests/golden/test_vectors.py`: for each vector of an explicit US1 list (the nine committed vectors, `idle` to `variant-r`, and the seven from T030; US2's vectors belong to T056), run `./bloodpipe analyse --json` and assert stdout equals the compact expectation plus LF, stderr is empty, and the exit is 0 for `complete` and 4 for `partial`; for `many-stages` and `baseline-b`, also run `--top 1` and `--top 100` and compare with `python3 -I oracle/reduce.py analyse --top N`; assert every warning and finding code is in `registry_codes()` (FR-01, FR-01.1, FR-01.6, FR-04, FR-05, CLI-02, SC-02; V01, V03; AC-01, AC-02, AC-05).
- [ ] T032 [US1] Hand-write text goldens `tests/golden/text/idle.txt` and `tests/golden/text/baseline-b.txt` from the worked examples in `contracts/text-output.md`, and `variant-r.txt`, `variant-m.txt` and `stage-retry.txt` from the same rules, recording each derivation in `tests/golden/text/README.md`; extend `tests/golden/test_vectors.py` to compare text-mode stdout with them (depends on T030, T031) (TXT-01, TXT-02, TXT-03; AC-01; SO-01).
- [ ] T033 [P] [US1] Write `tests/golden/test_captures.py`: for `fixtures/spark/3.5.10/plain` and `fixtures/spark/4.1.4/plain`, assert the JSON report equals `python3 -I oracle/reduce.py analyse` on the same file, `spark_version` equals the capture's `MANIFEST.json` runtime version, job outcomes equal `expected/job-status.json`, status `complete` and exit 0 (US1 scenario 11; SC-02; constitution VIII).
- [ ] T034 [P] [US1] Write `replay/reducer_tests.blood`: two overlapping jobs naming one stage attempt count its task metrics once (AC-02); `runtime_ms` never includes stage durations; a job end without a start counts by its result; a repeated job start is a duplicate and a differing one a conflict; a stage completion supplies a missing submission time; task records create a provisional stage row; `Limits.max_jobs` and `Limits.max_stage_attempts` lowered to 3 give `RESOURCE_LIMIT` on the fourth distinct key and not on a repeat of an existing key (RP-03, RP-04, RP-06, FR-01.2a, FR-01.5, LIM-01).
- [ ] T035 [P] [US1] Write `replay/finalise_tests.blood`: winner selection per task index; median for odd and even counts, including a half millisecond; maximum and `slowest_tasks` from the winner population in the specified order; `UNTIMED_SUCCESS` for a success without an index, without a launch time, with `Finish Time` 0, and with finish before launch; an attempt without `Task Metrics` nulling every total at stage and application scope; `shuffle_read_bytes` measured only with both counters; `max_task_peak_execution_bytes` as a maximum; stage `CONTRADICTORY_ENDPOINTS` (FR-01.4, FR-05.1, FR-05.2, FR-05.3, FR-05.4, RP-09).
- [ ] T036 [P] [US1] Write `report/findings_tests.blood` and `report/rank_tests.blood`: `LONG_TASK_TAIL` fires at exactly 3 × median with exactly 1,000 ms above it and not one millisecond below either bound, not with seven samples, not with median 0, not with an untimed success; `DISK_SPILL` not for a null or zero total; `FAILED_ATTEMPTS` evidence; findings sorted by numeric stage, attempt and code and capped at `Limits.max_findings` with `findings_omitted`, including findings for rows outside the top N; stage ranking with ties broken by stage and attempt and untimed rows last (FR-04, FR-01.6, CLI-02).
- [ ] T037 [P] [US1] Write `render/text_tests.blood` for each format row in `contracts/text-output.md`: `0 ms`, `999 ms`, `999.5 ms`, `1.00 s` for 1000, `1.01 s` for 1005, `1.00 s` for 1004, `1023 B`, `1.00 KiB` for 1024, `1024.00 KiB` for 1048575, `1.50 MiB` for 1572864, a `U128` total in `YiB`; `n/a`; singular and plural; the `FAILED` label; omitted-row lines (TXT-01, TXT-02, TXT-03).
- [ ] T038 [P] [US1] Write `cli/args_tests.blood`: options before and after `PATH`; `--` before a path beginning with `-`; a lone `-` parsed as `PATH` both before and after `--`, never as an option; `--top` values `1` and `100` accepted and `0`, `101`, `05`, `+5`, `5x`, missing and `--top=5` refused; repeated `--json`, `--strict` or `--top`; two paths; unknown option; `--version`, `--help`, `-h` and `analyse --help` alone accepted and with a further argument refused; `diff`, `check` and `tui` refused with exit 2 (CLI-01, CLI-02, CLI-03, CLI-04, CLI-06).
- [ ] T039 [P] [US1] Write the V02 invariance test in `cli/run_tests.blood`: feed `oracle/vectors/baseline-b/events.jsonl` through the pipeline in one-byte chunks and split at every byte offset, and with its task-end records in reverse order, and assert that every run's JSON equals the compact `oracle/vectors/baseline-b/expected.json`, warning locations excepted, so the reference is the oracle and never another Bloodpipe run (V02; constitution IX).
- [ ] T040 [P] [US1] Write `tests/limits/test_ceilings.py`: generate into `tests/.out/` one log with 100,000 distinct job IDs and one with 100,001, and one with 100,000 stage attempts and one with 100,001; every job starts and ends with `JobSucceeded` and every stage attempt is submitted and completed, inside one application start and end; assert the first of each pair is `complete` with exit 0 and the second gives `RESOURCE_LIMIT` with exit 6, the JSON error envelope with `--json`, nothing on stdout in text mode, and no `bloodpipe-*` directory left under a test `TMPDIR` (LIM-01; SO-03).
- [ ] T041 [P] [US1] Write `tests/privacy/test_canaries.py` (V07): generate logs that put a canary string and the bytes ESC, BEL and CSI sequences into `App Name`, `App ID`, `App Attempt ID`, `User`, `Spark Version` (a canary that breaks the version grammar, for example one containing `_` or ESC; a grammar-valid suffix such as `-amzn-0` is passed through by design, spec TXT-03), `Failure Reason`, `Kill Reason`, a stack trace, an SQL description, an environment property, an executor host name and the file name; run text and JSON modes, successful and failing; assert no canary and no control byte other than LF appears in stdout or stderr, and that text output is printable ASCII plus LF (PRV-01, TXT-03; constitution II).
- [ ] T042 [P] [US1] Write `source/open_tests.blood` for opening: `-` and `scheme://` paths refused with `UNSUPPORTED_INPUT` before any open; a directory, a FIFO with no writer, a UNIX socket and `/dev/null` refused with `UNSUPPORTED_INPUT` promptly (the test fails if the call takes more than 5 seconds), never `INPUT_UNREADABLE`; a missing path `INPUT_NOT_FOUND`; a mode-000 file `INPUT_UNREADABLE`; a size above a lowered `Limits.max_input_bytes` giving `RESOURCE_LIMIT` before any read; reading stopping at the size recorded at open (IN-03, CLI-05, LIM-01).
- [ ] T043 [US1] Add to `cli/run_tests.blood` (after T039, which creates the file) the exit-6 path for the store ceilings: `run(args, limits)` with lowered `Limits.max_task_ends`, `Limits.max_task_starts` and `Limits.max_scratch_bytes` (and `Limits.spill_buffer_records` 4) on `oracle/vectors/variant-r/events.jsonl` returns `RESOURCE_LIMIT` with exit 6, writes no report, and leaves no scratch directory (LIM-01; SO-03).

### Implementation for user story 1

- [ ] T044 [US1] Implement `source/open.blood` for a plain file per research R3, in this order: (1) refuse `-` and `scheme://` paths with `UNSUPPORTED_INPUT` before touching the file system; (2) pre-check the path with `std.sys.Fs.stat_follow_os`: no such file gives `INPUT_NOT_FOUND`, a permission or other I/O error gives `INPUT_UNREADABLE`, and anything but a regular file gives `UNSUPPORTED_INPUT`, all without opening it; (3) open once, read-only, with `std.sys.OpenHow.ReadNonBlock`, mapping `ENXIO` and `EOPNOTSUPP` to `UNSUPPORTED_INPUT`, `ENOENT` to `INPUT_NOT_FOUND` and any other failure to `INPUT_UNREADABLE`; (4) check the descriptor with `std.sys.Fs.stat_fd`, which is authoritative: refuse a non-regular descriptor with `UNSUPPORTED_INPUT` and record `data-model.md` `InputSnapshot.size`, `InputSnapshot.mtime`, `InputSnapshot.device` and `InputSnapshot.inode`; (5) refuse a size above `Limits.max_input_bytes` with `RESOURCE_LIMIT` before reading; (6) read 1 MiB chunks with `std.sys.Fs.read_some_max` up to the recorded size only (IN-03, CLI-05, LIM-01; research R3).
- [ ] T045 [US1] Implement `replay/reducer.blood` (depends on T024, T029): classify each line per `data-model.md` `RecordClass`; keep `ApplicationState.identity`, `ApplicationState.start`, `ApplicationState.end` and `ApplicationState.spark_version`; `JobState.job_id`, `JobState.start` and `JobState.end`; `StageAttemptState.stage_id`, `StageAttemptState.attempt_id`, `StageAttemptState.submitted`, `StageAttemptState.completed`, `StageAttemptState.completion_seen`, `StageAttemptState.failure_reason_present`, `StageAttemptState.submitted_projection` and `StageAttemptState.completed_projection`; check `Limits.max_jobs` and `Limits.max_stage_attempts` before inserting a new key; send every task start and end to the store as a `TaskRecord` (RP-02, RP-03, RP-04, RP-06, FR-01.2, FR-01.2a, FR-01.5, LIM-01).
- [ ] T046 [US1] Implement `metrics/aggregate.blood`: `data-model.md` `MetricAggregate.key` in its fixed order, `MetricAggregate.total`, `MetricAggregate.samples` and `MetricAggregate.attempts` with the null rule; `DurationStats.winners`, `DurationStats.median_twice`, `DurationStats.max`, `DurationStats.slowest` (up to `Limits.max_slow_tasks`) and `DurationStats.untimed_success` (FR-01.4, FR-05.1, FR-05.2, FR-05.3, FR-05.4).
- [ ] T047 [US1] Implement `replay/finalise.blood` (depends on T045, T046): run the identity, winner and duration passes over the store; resolve end of input per the transitions of `data-model.md` `ApplicationState`, `JobState`, `StageAttemptState` and `TaskRecord` (missing start or end, contradictory endpoints, unresolved jobs and stages, unmatched starts, untimed successes); compute `runtime_ms` from the application endpoints only; free the store before rendering (FR-01.1, RP-06, RP-09, FR-05.1, FR-05.4).
- [ ] T048 [P] [US1] Implement `report/model.blood` with every field of `data-model.md` Report entities: `Envelope.schema_version`, `Envelope.tool_version`, `Envelope.command`, `Envelope.status`, `Envelope.result`, `Envelope.warnings`, `Envelope.warnings_omitted`, `Envelope.error`; `Result.source`, `Result.coverage`, `Result.runtime_ms`, `Result.jobs`, `Result.tasks`, `Result.metrics`, `Result.samples`, `Result.stage_count`, `Result.stages_omitted`, `Result.stages`, `Result.findings_omitted`, `Result.findings`; `Source.family`, `Source.spark_version`, `Source.segments`, `Source.compacted`; `Coverage.records`, `Coverage.ignored`, `Coverage.invalid`, `Coverage.unknown`; `StageRow.stage_id`, `StageRow.attempt_id`, `StageRow.outcome`, `StageRow.duration_ms`, `StageRow.tasks`, `StageRow.metrics`, `StageRow.samples`, `StageRow.duration_samples`, `StageRow.median_ms`, `StageRow.max_ms`, `StageRow.slowest_tasks`; `SlowTask.task_id`, `SlowTask.index`, `SlowTask.attempt`, `SlowTask.duration_ms`, `SlowTask.speculative`; `Finding.code`, `Finding.stage_id`, `Finding.attempt_id`, `Finding.evidence`; `WarningGroup.code`, `WarningGroup.side`, `WarningGroup.segment`, `WarningGroup.line`, `WarningGroup.count`; `Error.code`, `Error.message` (FR-01, FR-01.6, FR-08.2).
- [ ] T049 [US1] Implement `report/findings.blood` and `report/rank.blood` (depends on T048): the `Finding` rules and evidence of `data-model.md`; the stage, slow-task and finding orderings of `data-model.md` Orderings; `Limits.max_findings`; `CommandLine.top` limiting rows, never totals (FR-04, FR-01.6, CLI-02).
- [ ] T050 [US1] Implement the report body in `render/json.blood` in section 6 key order, and `render/text.blood` per `contracts/text-output.md`, both from the same frozen `report/model.blood` value (FR-08, FR-08.1, FR-08.2, TXT-01, TXT-02, TXT-03).
- [ ] T051 [US1] Implement `cli/args.blood` and `cli/help.blood`: `data-model.md` `CommandLine.command`, `CommandLine.path`, `CommandLine.json`, `CommandLine.top` and `CommandLine.strict` with their validation; the root and `analyse` help of `contracts/cli.md`; `diff`, `check` and `tui` exit 2 with the stderr message of `contracts/registry.md` (CLI-01, CLI-02, CLI-03, CLI-04, CLI-06).
- [ ] T052 [US1] Implement `cli/run.blood` (depends on T044 to T051): validate arguments, open, read lines, project, reduce, finalise, build the report, render it into one buffer, map the outcome to an exit per `report/registry.blood`, and write the text-mode error line `bloodpipe: CODE: message` to stderr for every error reached so far (open refusals, `RESOURCE_LIMIT`, `ARITHMETIC_OVERFLOW`); expose `run(args, limits)` for tests (FR-08.7, FR-02.1).
- [ ] T053 [US1] Update `main.blood` and `main_tests.blood`: provide the host layers, call `run` with `Limits.brief()`, write stdout once with `std.sys.Stdio.write_out_no_sigpipe`, and update the help and version tests to `contracts/cli.md` (CLI-04, CLI-06).

**Checkpoint**: `blood --frozen check && blood --frozen lint && blood --frozen test && blood --frozen build && python3 -I tests/golden/test_vectors.py && python3 -I tests/golden/test_captures.py && python3 -I tests/limits/test_ceilings.py && python3 -I tests/privacy/test_canaries.py`

---

## Phase 4: User story 2, trust an imperfect single-file export (priority P1)

**Goal**: Damaged, unsupported and ambiguous single-file inputs are classified separately, located, never lost, and refused or marked partial as the registry says; `--strict` turns the first defect into an error.

**Independent test**: Every damaged vector gives its oracle expectation in tolerant and strict mode, every refused input gives its registry code and exit 3, and `coverage.records` always equals the nonblank line count.

### Tests for user story 2 (write first; they must fail)

- [ ] T054 [P] [US2] OR1: add hand-written damaged vectors under `oracle/vectors/`, each with a tolerant expectation and a strict expectation (status `error`, the first defect's code, exit 3) in the oracle's format: `truncated-last`, `malformed-middle`, `invalid-utf8`, `oversized-line` (generated deterministically by `oracle/vectors/generate.py` into its gitignored path), `duplicate-key`, `negative-counter`, `above-u64`, `missing-stage-attempt`, `bom-mid-file`, `mixed-crlf-no-final-lf` (complete), `unknown-extension` (complete; AC-03), `conflicting-task-end`, `conflicting-app-end`, `unknown-task-reason`, `unclassified-job-result`, `missing-app-start`, `missing-app-end`, `app-end-before-start`, `stage-end-before-start`, `unmatched-task-start`, `untimed-success`, `stage-without-events`, `invalid-version` (complete with `INVALID_VERSION`), `contradictory-version`, `two-applications` (`MULTIPLE_APPLICATIONS`), `ambiguous-application` (`AMBIGUOUS_APPLICATION`), `empty`, `whitespace-only`, `metadata-only`, `unknown-only` and `invalid-only` (all `NO_USABLE_EVENTS`), `deep-nesting` (129 levels), `long-app-id` (1,025 bytes), `minus-zero`, `lone-surrogate`, `app-start-conflict` (same identity, different timestamp: `CONFLICTING_EVENT`), `form-feed-line` (a line holding only form feed is not blank: `INVALID_RECORD`), and `many-warnings` (one log holding every located warning code at least twice, except `TRUNCATED_RECORD`, which can only be last and appears once, and `OVERSIZED_RECORD`, which has its own vector; it fixes group order, counts and first locations; the registry has fewer than 50 warning codes, so the 50-group cap is tested only by T013 with a lowered limit); then run `python3 -I oracle/check.py` (FR-02, FR-02.1, FR-02.2, FR-02.3, IN-01, IN-04 to IN-07, RP-04 to RP-09; AC-03; V05).
- [ ] T055 [P] [US2] Write `tests/inputs/make_inputs.py`, which lays out refused inputs in `tests/.out/inputs/` without computing any expectation: a JSON array, a pretty-printed document, a ZIP (Python `zipfile`) and a gzip file (Python `gzip`) holding a plain vector, plain content named `x.zstd` and `x.lz4`, plain content named `x.inprogress`, a directory, a FIFO, a UNIX socket, the device `/dev/null`, a missing path, a mode-000 file, a plain vector copied to a file literally named `a*b.jsonl` (to show no glob expansion), and references to the FX1 Spark 4.1.4 `zstd`, `lz4`, `snappy` and `lzf` files (IN-02, IN-03, CLI-05).
- [ ] T056 [P] [US2] Write `tests/inputs/test_damaged.py`: run every vector from T054 in tolerant and `--strict` mode against its expectation; run each input from T055 and assert the registry code and exit 3 from `contracts/registry.md` (`UNSUPPORTED_FORMAT`, `UNSUPPORTED_ARCHIVE`, `UNSUPPORTED_CODEC`, `CODEC_CONFLICT`, `UNSUPPORTED_INPUT`, `INPUT_NOT_FOUND`, `INPUT_UNREADABLE`), with `IN_PROGRESS_INPUT` and status `partial` for the `.inprogress` file; assert `analyse -`, `analyse -- -` and `analyse https://example.invalid/x` give `UNSUPPORTED_INPUT` with exit 3, and `a*b.jsonl` is read as that one file; assert `coverage.records` equals the harness's independent nonblank line count for every report; run both FX1 `abrupt-plain` captures and compare with `python3 -I oracle/reduce.py analyse` (FR-02, FR-02.1, FR-02.2, SC-04; AC-03; V05).
- [ ] T057 [P] [US2] Write `source/sniff_tests.blood`: every signature and suffix row in research R4, including a byte order mark before `[`, whitespace lines before a lone `{`, and a suffix with a matching signature giving `UNSUPPORTED_CODEC` rather than `CODEC_CONFLICT` (IN-02).
- [ ] T058 [P] [US2] Extend `source/open_tests.blood` with the end-of-input re-check: bytes appended after open are not read and give `INPUT_CHANGED`; a file replaced at the path after open is still read from the original descriptor and gives `INPUT_CHANGED`; a path removed or renamed before the re-check gives `INPUT_CHANGED` with the report otherwise intact; a `.inprogress` name gives `IN_PROGRESS_INPUT` (IN-03; V07 symlink change).
- [ ] T059 [P] [US2] Extend `replay/reducer_tests.blood` with the transitions of `data-model.md` `ApplicationState`: identical repeated start is a duplicate; the same identity with a different timestamp is `CONFLICTING_EVENT`, first kept; different identities with both `App ID` present give `MULTIPLE_APPLICATIONS`; a non-identical repeat where either lacks `App ID` gives `AMBIGUOUS_APPLICATION`; a differing application end is a conflict; two valid versions give `CONTRADICTORY_VERSION`; an invalid version gives `INVALID_VERSION` without partial status (RP-04, RP-05, RP-08).

### Implementation for user story 2

- [ ] T060 [US2] Implement `source/sniff.blood` per research R4 and call it from `cli/run.blood` before replay (IN-02).
- [ ] T061 [US2] Extend `source/open.blood` with `data-model.md` `InputSnapshot.in_progress` and the end-of-input re-check of `InputSnapshot.size`, `InputSnapshot.mtime`, `InputSnapshot.device` and `InputSnapshot.inode`, with `std.sys.Fs.stat_fd` and `std.sys.Fs.stat_follow_os` (research R3), raising `IN_PROGRESS_INPUT`, and `INPUT_CHANGED` for any change or a path that no longer stats (IN-03).
- [ ] T062 [US2] Add to `replay/reducer.blood` the application identity, version, duplicate and conflict transitions of `data-model.md` `ApplicationState` and `JobState`, the fatal `MULTIPLE_APPLICATIONS` and `AMBIGUOUS_APPLICATION`, and `NO_USABLE_EVENTS` when no used record other than `SparkListenerLogStart` was seen (RP-04, RP-05, RP-07, RP-08).
- [ ] T063 [US2] Implement `--strict` in `cli/run.blood`: stop at the first partial-marking defect in detection order and return its code as an error with no result, exit 3 (FR-02.2).
- [ ] T064 [US2] Map every refusal and fatal condition added in this phase (sniffing, application identity, `NO_USABLE_EVENTS`, strict rejections) to the error envelope in JSON mode and the stderr line in text mode, in `cli/run.blood` and `render/json.blood`, with a fatal condition replacing any earlier partial one (FR-02, FR-08.5, FR-08.6).

**Checkpoint**: `blood --frozen check && blood --frozen lint && blood --frozen test && blood --frozen build && python3 -I oracle/check.py && python3 -I tests/inputs/test_damaged.py && python3 -I tests/golden/test_vectors.py`

---

## Phase 5: User story 5, use the output in an agent or CI job (priority P2)

**Goal**: The JSON contract is published and validated, every exit code is exercised, the output is byte-stable, and interrupts and output failures behave as section 5 requires.

**Independent test**: Schema validation, exit-code, determinism and interrupt suites pass on their own against the built binary.

### Tests for user story 5 (write first; they must fail)

- [ ] T065 [P] [US5] Publish the contract in the repository: copy `specs/001-analyse-plain-log/contracts/report.schema.json` to `schema/report-1.0.schema.json`, and hand-write `schema/fixtures/analyse-idle.json` (the brief's section 6 example in compact form) and one `schema/fixtures/error-<code>.json` per error code in `contracts/registry.md` and one `schema/fixtures/error-strict-<code>.json` per partial-marking warning code (each envelope built from the registry's code and fixed message, never from Bloodpipe output), with `schema/README.md` stating the version rules of brief section 6 (FR-08.3; V08).
- [ ] T066 [P] [US5] Write `tests/contract/test_schema.py` (run with `.venv/bin/python -I`): check `schema/report-1.0.schema.json` against the 2020-12 meta-schema and assert it equals the contract copy; validate every report produced by the golden and damaged suites, every file in `schema/fixtures/` and every file in `contracts/examples/`; assert that, for each error code with a trigger in the damaged or limits suites, Bloodpipe's JSON output equals its `schema/fixtures/error-<code>.json` byte for byte; assert rejection of a document missing an envelope key, with status `inconclusive`, with a number where an exact string belongs, with a finding missing evidence, and with `result` present on an error (FR-08.3; SO-02; V08).
- [ ] T067 [P] [US5] Write `tests/cli/test_exit_codes.py` for every row of the streams table in `contracts/cli.md`: `--version` and `--help` exit 0 on stdout; no arguments exit 2 with help on stderr; a usage error with a non-existent path exits 2 with `USAGE`, proving syntax is checked before I/O, as text on stderr and as an envelope with `--json`; `diff`, `check` and `tui` exit 2; complete 0; partial 4; refusals 3; a ceiling 6 (from T040's inputs); stdout to a pipe whose reader has closed gives exit 1 and `OUTPUT_FAILED` on stderr; as a smoke test only, SIGINT sent to a run on T040's largest input gives either exit 130 with empty stdout or a normal finish, and never leaves a `bloodpipe-*` directory (the deterministic interrupt test is T069); and no run in any suite exits 101 (FR-08.5, CLI-03, CLI-04, CLI-06).
- [ ] T068 [P] [US5] Write `tests/determinism/run.sh`: run every vector with `--json` and in text mode under `LC_ALL=C`, `LC_ALL=C.UTF-8` and the first available of `de_DE.UTF-8` and `en_US.UTF-8`; `TZ=UTC` and `TZ=Asia/Kolkata`; `COLUMNS=40` and `COLUMNS=200`; redirected and under a pseudo-terminal with `script`; and fail unless every output for one vector and mode is byte-identical (FR-08.4, SC-03; V08).
- [ ] T069 [P] [US5] Write interrupt and output-failure tests in `cli/run_tests.blood`: `std.sys.Signals.Test.inject` of `Int` and of `Term` during line reading, and during a spill merge with `Limits.spill_buffer_records` set to 4, gives outcome 130, an empty stdout buffer and a removed scratch directory; `std.sys.Stdio.BrokenPipe` gives exit 1 (FR-08.5, PRV-02; V07 interrupt).

### Implementation for user story 5

- [ ] T070 [US5] Wire `std.sys.Signals` into `cli/run.blood` and `main.blood`: open a watcher for `Int` and `Term`, poll `try_recv` once per input chunk and per merge block, and on a signal remove the scratch directory and return `INTERRUPTED` with exit 130 and no stdout document (FR-08.5, PRV-02; research R2).
- [ ] T071 [US5] Implement JSON-mode recognition (`data-model.md` `CommandLine.json` before `--`) and the `USAGE` envelope in `cli/args.blood`, and `OUTPUT_FAILED` handling in `main.blood` (CLI-06, FR-08.6, FR-08.7).

**Checkpoint**: `blood --frozen check && blood --frozen lint && blood --frozen test && blood --frozen build && .venv/bin/python -I tests/contract/test_schema.py && python3 -I tests/cli/test_exit_codes.py && tests/determinism/run.sh`

---

## Phase 6: Polish and cross-cutting concerns

**Purpose**: Offline and policy guards, the full suite, both platforms, and the record of what changed.

- [ ] T072 [P] Write `tests/policy/test_source_policy.py`: fail if any `.blood` file outside `spikes/` contains `@overflow(wrap)`, a `std.sys.Net` or socket API, or a process-spawning API of `std.sys.Process`, or if `package.blood` grants `.Net`, `.Clock`, `.Tty`, `.Db` or `.Scheduler` (constitution I, III; research R2, R7).
- [ ] T073 [P] Write `tests/offline/run.sh`: copy the vectors and the FX1 plain captures into a temporary directory made read-only with `chmod -w`, then run the golden suite with the network disabled (`sandbox-exec` with a profile denying `network*` on macOS; `unshare --net --map-root-user`, or `sudo unshare --net` where unprivileged namespaces are restricted, on Linux), and fail if any result differs (constitution I; PRV-03).
- [ ] T074 Complete `tests/run.py` so it regenerates `oracle/vectors/oversized-line/events.jsonl`, then runs, in order, `test_registry.py`, `test_vectors.py`, `test_captures.py`, `test_damaged.py`, `test_ceilings.py`, `test_canaries.py`, `test_exit_codes.py`, `test_schema.py` (under `.venv`), `determinism/run.sh`, `offline/run.sh` and `test_source_policy.py` (SO-04).
- [ ] T075 Add a dated note to `docs/decisions/0001-toolchain.md` under decision 6 that slice 001 replaced the placeholder exit 1 for unavailable commands with exit 2 (spec CLI-04).
- [ ] T076 Run the finish gate on both targets through CI: `blood --frozen check`, `blood --frozen lint`, `blood --frozen test`, `blood --frozen build` and `python3 -I tests/run.py` on `macos-15` and `ubuntu-24.04`; record the passing run's ID and date under Platform checks in `specs/001-analyse-plain-log/quickstart.md` (constitution VII; SO-04).
- [ ] T077 Walk through `specs/001-analyse-plain-log/quickstart.md` on macOS arm64 and Linux x86-64 and correct any step that does not behave as written (SO-04).

**Checkpoint**: `python3 -I tests/run.py` passes locally and in CI on both platforms.

---

## Dependencies and execution order

### Phase dependencies

- **Setup (Phase 1)**: none.
- **Foundational (Phase 2)**: depends on Setup; blocks every story. T006 (oracle update) must finish before any golden test is trusted.
- **US1 (Phase 3)**: depends on Foundational. It is the MVP.
- **US2 (Phase 4)**: depends on Foundational and on US1's pipeline (T044 to T052), which it extends; its tests (T054 to T059) can be written in parallel with US1's implementation.
- **US5 (Phase 5)**: depends on US1's binary (T053); its tests can be written as soon as Phase 2 ends. Its interrupt test uses T040's generated input.
- **Polish (Phase 6)**: depends on all stories.

### Within each story

- OR1 vectors and test tasks come first and must fail before implementation.
- Models and pure modules before the reducer; the reducer before finalisation; finalisation before rendering; rendering before CLI wiring.

### Parallel opportunities

- Phase 1: T002 to T005.
- Phase 2: the unit tests T008 to T017 together; then T018 to T023, T025 to T027 together; T024, T028 and T029 follow their dependencies.
- Phase 3: T030, T031 and T033 to T042 together (T032 follows T030 and T031; T043 follows T039, as both write `cli/run_tests.blood`); T048 alongside T044 to T047.
- Phase 4: T054 to T059 together.
- Phase 5: T065 to T069 together.
- Phase 6: T072 and T073 together.

## Parallel example: user story 1

```bash
# Tests first, together:
Task: "OR1 vectors stage-retry, speculative-success, killed-no-metrics, huge-counters, many-stages, job-end-only, task-reasons in oracle/vectors/"
Task: "JSON goldens in tests/golden/test_vectors.py"
Task: "Capture goldens in tests/golden/test_captures.py"
Task: "Reducer unit tests in replay/reducer_tests.blood"
Task: "Text format tests in render/text_tests.blood"

# Then the independent implementation modules:
Task: "Report model in report/model.blood"
Task: "Open and snapshot in source/open.blood"
```

## Implementation strategy

### MVP first (user story 1 only)

1. Complete Phase 1 and Phase 2.
2. Complete Phase 3.
3. Stop and validate with the Phase 3 checkpoint command: the section 6 idle report and the section 12 vectors are byte-exact.

### Incremental delivery

1. Setup and Foundational: the reader, projection, numbers and store are proven by unit tests.
2. US1: complete plain logs analysed exactly (MVP).
3. US2: damaged and unsupported inputs classified and located.
4. US5: the published schema, exit codes, determinism and interrupts.
5. Polish: offline, policy, both platforms.

## Notes

- `[P]` tasks touch different files and depend on no unfinished task.
- Commit after each task or logical group, after checking `git diff --cached` for the public-repository rules in `AGENTS.md`.
- Do not edit an oracle expectation to match Bloodpipe; when they disagree, work out the answer from the brief by hand (`oracle/README.md`).
