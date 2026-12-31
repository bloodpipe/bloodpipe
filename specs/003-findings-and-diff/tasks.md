---

description: "Task list for slice 003: findings and comparison"
---

# Tasks: findings and comparison (slice 003)

**Input**: Design documents from `specs/003-findings-and-diff/`

**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/](./contracts/), [quickstart.md](./quickstart.md)

**Tests**: Required. Brief section 17 asks for "failing tests before feature code", and constitution principle IX requires it. Every test task comes before the code it covers and must fail when first run.

**Expected values**: Only from `oracle/` (hand-written `expected.json` and `oracle/diffs/*.json` files, and `oracle/reduce.py`, which is checked against them) and from the brief, through the hand-written examples in `contracts/`. Never copy Bloodpipe output into an expectation (constitution IX). New vectors follow `oracle/README.md`: synthetic logs laid out by `oracle/vectors/generate.py`, with `brief_states` and `hand_derived` lists. Tasks marked OR1 continue task OR1 in `docs/plan.md`.

**Gate**: `/speckit.implement` waits for three things: this feature's analyse pass reporting no critical, high or medium finding; a dated accepted change at the top of `docs/brief.md` recording the owner's decisions on escalations E1 (`SETTINGS_CHANGED` with null values), E3 (`UNTIMED_INTERVALS`) and E5 (`diff --summary` per-side content), whether or not they keep the defaults; and this spec's governing revision updated to cite that change (constitution, Governance, "Accepted changes come first"). If a decision differs from its default, the spec, contracts and affected tasks change first. Slice 001a must be merged (it is, apart from 001a's T097 CI walkthrough).

**Organisation**: Tasks are grouped by user story, keeping the brief's story IDs: US3 (diagnose a costly stage, P1), US4 (compare two runs, P1) and US5 (use `diff` in an agent or CI job, P2). Requirement IDs are the spec's. US3 and US4 share the foundational phase; US4's comparison of wall-time figures needs US3's `wall_time`, so US4 follows US3.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel: a different file and no dependency on an unfinished task.
- **[Story]**: The user story the task serves.
- Every task names its files and requirement IDs and, where it implements a constrained field, the `data-model.md` `Entity.field` it implements. "001a `data-model.md`" means `specs/001-analyse-plain-log/data-model.md`; a bare `data-model.md` means this feature's.

## Path conventions

The root Blood package `bloodpipe` with module folders at the repository root and unit tests beside each module in `*_tests.blood`, plus the end-to-end Python harness under `tests/`, as in [plan.md](./plan.md#source-code-repository-root). The new module folder is `compare/`.

---

## Phase 1: Setup (shared infrastructure)

**Purpose**: Harness support for two-input runs and the new suites.

- [ ] T001 Extend `tests/lib/harness.py`: run `./bloodpipe diff` with two paths and options, capturing stdout bytes, stderr bytes and the exit code; load a diff expectation from `oracle/diffs/<name>.json` through `oracle/check.py`'s loader; serialise it compactly in key order followed by LF (research R29; constitution IX).
- [ ] T002 [P] Register the new suites in `tests/run.py` in this order after the existing golden suites: `tests/golden/test_diffs.py`, then, after `test_zip_memory.py`, `tests/limits/test_diff_memory.py`; `--list` prints them (SO-04).

**Checkpoint**: `python3 -I tests/run.py --list`

---

## Phase 2: Foundational (blocking prerequisites)

**Purpose**: Oracle updates, the registry additions, limits, exact numbers, interval unions, order statistics, task time, the projection and the task store. Both user stories depend on these.

**⚠️ CRITICAL**: No user story work begins until this phase is complete.

### Oracle (OR1) and registry contract

- [ ] T003 OR1: extend `oracle/reduce.py` `analyse` by hand for research R29 item 1: `schema_version` `"1.1"`; `wall_time` per `data-model.md` `WallTime` (unions clipped to the application window, untimed counts); `task_time` at application and stage scope per `data-model.md` `TaskTimeAggregate` and `TaskTime` (Spark's scheduler delay with the zero-duration rule); `counters` and `counter_samples` per `data-model.md` `Counters`; the evidence additions of `data-model.md` Finding evidence, using the order statistics of `data-model.md` Order statistics (median of two middle values, nearest-rank p95); `SHUFFLE_READ_TAIL`; `Task Info.Getting Result Time` validated as an approved u64; duplicate detection comparing every projected field, including the 27 counters and `Getting Result Time`; then run `python3 -I oracle/check.py` and expect the committed expectations to fail only on the new fields (spec WT-01 to WT-04, TT-01 to TT-03, CNT-02, FND-01 to FND-05).
- [ ] T004 OR1: update every committed `oracle/vectors/*/expected.json` by hand: `schema_version` `"1.1"`, and the new fields, written from each vector's events with the arithmetic in `hand_derived` (for vectors expressed as changes to `baseline-b`, only the fields they move); repoint `baseline-b`'s `--summary` view at `specs/003-findings-and-diff/contracts/examples/summary-baseline-b.json`, the 1.1 copy of 001a's 879-byte example; then `python3 -I oracle/check.py` passes for every existing vector (constitution IX; FR-08.8).
- [ ] T005 OR1: add hand-written analyse vectors under `oracle/vectors/`, laid out by `oracle/vectors/generate.py`, each with `brief_states` and `hand_derived`: `shuffle-read-tail` (12 winners, one reading 300,000,000 shuffle bytes against a median of 1,000,000: fires, `ratio` `"300.00"`); `shuffle-read-tail-edges` (four stage attempts: largest exactly 5 × median; largest exactly 268,435,456; nine winners; median 0 with largest 300,000,000, which fires with a null `ratio`); `shuffle-read-tail-withheld` (an untimed success, and separately a winner without `Local Bytes Read`: no finding); `spill-tails` (disk and memory spill on 3 of 6 attempts, one of them failed: tails over all 6 measured attempts, a half-byte median); `failed-attempts-cost` (two failed, one killed with a duration, one killed with `Finish Time` 0: `killed_duration_ms` null); `task-time` (non-zero `JVM GC Time`, `Fetch Wait Time`, `Shuffle Write Time`, `Executor CPU Time`, deserialize and result serialization times and `Getting Result Time`, including one attempt whose scheduler delay formula is negative and one of zero duration); `wall-time` (gaps between jobs, overlapping stage attempts, overlapping tasks, a task interval starting before the application start, and a job with no task); `wall-time-untimed` (a complete log with a stage completed without any submission time, a failed task with `Finish Time` 0 and a job end without `Completion Time`); `counters-3-5` (Spark 3.5.10-shaped task ends without the on-heap and off-heap peaks: both null with 0 samples); `p95-twenty` (20 winners: p95 is the 19th value); `bad-getting-result-time` (a negative `Getting Result Time`: `INVALID_RECORD`); `conflicting-extra-counter` (a task end repeated with a different `Executor CPU Time`: `CONFLICTING_EVENT`, first kept); `read-bytes-tail` (a `LONG_TASK_TAIL` whose slowest task also read 6 times the median bytes); and, for T007's pairs: `memory-spill-b` (B with `Memory Bytes Spilled` 512 on task 7), `input-bytes-b` (B with `Input Metrics.Bytes Read` 1,000 on every task), `input-bytes-missing` (B with `Bytes Read` removed from task 3) and `settings-b2` (`settings` with `spark.executor.memory` changed from its value there to another plain size); then run `python3 -I oracle/check.py` (spec US3 scenarios 1 to 11; FND-01 to FND-05, WT-01 to WT-04, TT-01 to TT-03, CNT-02; V01, V03, V06).
- [ ] T006 OR1: extend `oracle/reduce.py` `diff` by hand for research R29 item 2: the full result of `data-model.md` `DiffResult` (both results at `--top 5`, `comparability`, `reasons`, the 15 deltas of `data-model.md` `Delta` in key order); `UNTIMED_INTERVALS`; `SETTINGS_CHANGED` under escalation E1's default; error envelopes with `error.side`; `--strict`; the order of work and precedence of `contracts/cli.md`; the `--summary` view of `data-model.md` `DiffSummaryResult` and `SideSummary`; `--fields`; usage errors; and a `diff` mode for `oracle/check.py` that compares whole envelopes, key order included, for every pair and view (CMP-01 to CMP-12, CLI-10, CLI-13, CLI-14).
- [ ] T007 OR1: rewrite `oracle/diffs/b-vs-c.json` and `oracle/diffs/b-vs-m.json` as full envelopes, and add hand-written pairs, each with `brief_states` and `hand_derived`: `c-vs-b` (negative runtime delta `"-3000"`, `"-20.00"`); `b-vs-b` (all zero); `b-vs-zip` (B against `zip-baseline-b`: same deltas and reasons as `b-vs-b`); `b-vs-r` (B against `variant-r`: `executor_run_ms` 15000 to 19000, `"26.67"`, and `shuffle_read_bytes` 800 to 900, `"12.50"`, so its summary carries two metric deltas); `zero-baseline` (B against T005's `memory-spill-b`: memory spill 0 to 512, `ZERO_BASELINE`); `b-vs-truncated` (`truncated-last` as candidate: `inconclusive`, `PARTIAL_INPUT`, side `candidate` warnings; with a `--strict` expectation giving `TRUNCATED_RECORD`, side `candidate`); `truncated-vs-b` (`--strict`: baseline error first); `empty-vs-b` (baseline `NO_USABLE_EVENTS`, side `baseline`, candidate never opened); `truncated-vs-two-applications` (a fatal candidate wins over a partial baseline); `b-vs-missing` (candidate `INPUT_NOT_FOUND`); `version-changed` (`tested-version` against `untested-version`); `version-unknown` (B against `tested-version`); `input-changed` (B against T005's `input-bytes-b`) and `input-unknown` (B against T005's `input-bytes-missing`); `settings-changed` (`settings` against T005's `settings-b2`) and `settings-null-one-side` (`settings` against B: E1's default raises nothing for null); `untimed-intervals` (B against `wall-time-untimed`); `fx1-3.5-vs-4.1` (the FX1 3.5.10 and 4.1.4 plain captures, expectation from the reducer with `VERSION_CHANGED` hand-checked); summary, `--fields` and usage-error views on `b-vs-c` (`--top 3`, one path, three paths, `--summary --fields deltas`, `--fields nope`, `--fields deltas` without `--json`); record OQ-3 and OQ-14 as closed by this spec's Clarifications in `oracle/OPEN-QUESTIONS.md` with any new readings; then `python3 -I oracle/check.py` passes (spec US4 scenarios 1 to 13; T17, T18; V06).
- [ ] T008 [P] Extend `tests/contract/test_registry.py` to parse `specs/003-findings-and-diff/contracts/registry.md` as well as 001a's: the comparison-reason, delta-reason and finding tables, the per-command `USAGE` messages and the `diff` statuses; fail on any difference from `report/registry.blood` (spec CMP-06, CMP-04, FND-04, CMP-11).

### Unit tests (write first; each must fail before its implementation task)

- [ ] T009 [P] Extend `metrics/exact_tests.blood`: `Signed` subtraction in both directions and equal values; signed percentages for +25.00, -20.00, +100.00 and a negative value that rounds to `0.00` (never `-0.00`); a nanosecond ratio `ns / (10^6 × ms)` at 10^7 attempts of u64 maxima without overflow; `2 × max / median_twice`; half-value text for bytes (`"50.5"`); each new path fed u64 maxima giving an exact result or `ArithOverflow` (LIM-04; research R23; V06).
- [ ] T010 [P] Write `metrics/intervals_tests.blood`: union length of disjoint, touching, nested and overlapping intervals; clipping to a window, including intervals wholly outside it and of zero length; the job-and-task sweep giving |T| and |J ∪ T| on hand-built streams, including a task outside every job; intervals at 0 and at u64 maximum (WT-02, WT-03; research R22).
- [ ] T011 [P] Write `metrics/order_tests.blood`: the median of `data-model.md` Order statistics from a sorted stream for n from 1 to 20, odd and even, with half values; the nearest-rank p95 rank `(95n + 99) / 100` for n from 1 to 200 against a hand table at n = 1, 8, 19, 20, 21, 100 and 200; the zero-padded spill population (z zeros then m values) for every split of 6 values; a descending stream giving the p95 at position n - rank + 1 (FR-05.5, FND-01, FND-02).
- [ ] T012 [P] Write `metrics/task_time_tests.blood`: each ratio of `data-model.md` `TaskTime` null when a measured attempt lacks its numerator or `Executor Run Time`, when no attempt is measured, and when the denominator is 0; unmeasured attempts ignored; the scheduler delay of `data-model.md` `TaskTimeAggregate.scheduler_delay_total` for `Getting Result Time` 0, positive, and above `Finish Time`, for a negative formula clamped to 0, for zero duration, and null when a measured attempt is untimed or lacks an input (TT-01 to TT-03).
- [ ] T013 [P] Extend `spark/project_tests.blood`: `Task Info.Getting Result Time` on a task end decoded as u64 and refused when negative, fractional, above 2^64 - 1 or repeated; a task start's `Getting Result Time` left unread; the 27 counters of `data-model.md` Counters kept in the projection in order with presence; zero heap allocations per projection still hold (data-model.md Approved keys addition; R26).
- [ ] T014 [P] Extend `store/spill_tests.blood` with `Limits.spill_buffer_records` 4: companion tails round-trip exactly across run boundaries in identity order, with every presence pattern and u64 maxima; a full `Limits.spill_buffer_tail_bytes` (lowered to 256) triggers a run; a repeat differing only in a tail value is a conflict and an identical one a duplicate; winner-order records round-trip the three read counters and their presence exactly; each of the five later orders of research R22 sorted correctly, including a shuffle-read key of 2 × (2^64 - 1) kept exactly; the open-run bound of research R21 (117 at the defaults) checked before opening, reached at a lowered buffer; `Limits.max_scratch_bytes` reached by tail bytes gives `RESOURCE_LIMIT`; an injected `ENOSPC` on a tail write gives `RESOURCE_LIMIT`; no run or tail file and no scratch directory remain after each failure (LIM-07; research R21, R22, R30).
- [ ] T015 [P] Extend `report/registry_tests.blood`: every new code of `contracts/registry.md` has its effect and message; every message is printable ASCII of at most 200 bytes without `/`, `\` or `%`; `USAGE`'s message names `analyse` or `diff` by command; the `diff` outcome-to-exit mapping matches `data-model.md` Outcome and exit mapping for `diff` (FR-08.9, CMP-11).

### Implementation

- [ ] T016 [P] Add to `report/limits.blood` the fields `Limits.spill_buffer_tail_bytes`, `Limits.diff_rows`, `Limits.summary_rows`, `Limits.shuffle_tail_min_readers`, `Limits.shuffle_tail_factor` and `Limits.shuffle_tail_threshold_bytes` of `data-model.md` Limits (additions), with their defaults (LIM-06; research R30).
- [ ] T017 [P] Add to `report/registry.blood` the `data-model.md` Enumerations (additions) `ComparisonReason`, `DeltaReason`, `Side`, `Status` (`inconclusive`) and `FindingCode` (`SHUFFLE_READ_TAIL`), with the meanings and effects of `contracts/registry.md` and the per-command `USAGE` message (CMP-04, CMP-06, CMP-11, FND-04).
- [ ] T018 [P] Extend `metrics/exact.blood` with `Signed` (`data-model.md` `Delta.absolute`), signed two-place percentages (`Delta.percent`) and the nanosecond ratio, all checked (LIM-04; research R23).
- [ ] T019 [P] Implement `metrics/intervals.blood`: clipped union length and the job-and-task sweep (WT-02; research R22).
- [ ] T020 [P] Implement `metrics/order.blood`: the order statistics of `data-model.md` Order statistics over sorted streams with known counts, including the zero-padded spill population (FR-05.5; research R22).
- [ ] T021 Implement `metrics/task_time.blood` (depends on T018): `data-model.md` `TaskTimeAggregate.gc_total`, `TaskTimeAggregate.fetch_wait_total`, `TaskTimeAggregate.shuffle_write_ns_total`, `TaskTimeAggregate.cpu_ns_total` and `TaskTimeAggregate.scheduler_delay_total` with their completeness flags, and `TaskTime.gc_ratio`, `TaskTime.fetch_wait_ratio`, `TaskTime.shuffle_write_ratio`, `TaskTime.cpu_ratio` and `TaskTime.scheduler_delay_ms` (TT-01 to TT-03).
- [ ] T022 Extend `spark/project.blood` (depends on T013): decode `Task Info.Getting Result Time` on task ends under the approved-key rules, and keep the 27 counters already validated as projected values in `data-model.md` Counters order (R26; CNT-02).
- [ ] T023 Extend `store/record.blood` (depends on T022): `data-model.md` `TaskRecord.getting_result` and `TaskRecord.counters`, built from the projection; the companion-tail encoding of `data-model.md` TaskRecord (32-bit presence mask, LEB128 values); `same_projection` comparing them; the 88-byte winner-order encoding carrying `Bytes Read`, `Local Bytes Read` and `Remote Bytes Read` with presence bits (the duration order keeps 64 bytes), and the five later orders of research R22 with their 40-byte (`U128` key), 32-byte and 16-byte encodings and comparators (research R21, R22).
- [ ] T024 Extend `store/spill.blood` (depends on T016, T023): a companion tail file written beside each identity-end run and read sequentially in lockstep during the merge, the in-memory tail buffer bounded by `Limits.spill_buffer_tail_bytes`, tail bytes charged to `Limits.max_scratch_bytes`, sorters for the five later orders, and `open_run_bound` updated to research R21's 117; then measure the scratch high-water mark at 10 million task ends plus 10 million task starts with tails drawn from the counter-value distribution of `fixtures/spark/4.1.4/plain` and the 88-byte winner records, compared with research R21's estimate of about 3.8 GB, with the opt-in test of 001a's T033 extended, and record the figure, host and command in `store/spill.blood`'s header; if it exceeds 4 GiB, stop and record a decision against ADR 0004 before the slice ships (LIM-07, SO-24; research R21).

**Checkpoint**: `blood --frozen check && blood --frozen lint && blood --frozen test && python3 -I oracle/check.py && python3 -I tests/contract/test_registry.py`

---

## Phase 3: User story 3, diagnose a costly stage (priority P1) 🎯 MVP

**Goal**: `analyse` reports `wall_time`, `task_time` at both scopes, `counters` with `counter_samples`, the richer evidence of the three findings and `SHUFFLE_READ_TAIL`, exactly as the oracle says.

**Independent test**: Every vector in `oracle/vectors/`, including T005's, and both FX1 plain captures give byte-identical JSON to their oracle expectations, and the text goldens match.

### Tests for user story 3 (write first; they must fail)

- [ ] T025 [P] [US3] Extend `tests/golden/test_vectors.py`: add T005's vectors to the explicit list, and compare every vector's `analyse --json` stdout with its 1.1 expectation plus LF, exit 0 or 4 as its status says; assert every finding code is in `registry_codes()`; confirm 001a's V02 split test in `cli/run_tests.blood` still compares against the updated `oracle/vectors/baseline-b/expected.json` (FND-01 to FND-05, WT-01 to WT-04, TT-01 to TT-03, CNT-02, FR-05; SC-02; V01, V03, V06; AC-05).
- [ ] T026 [P] [US3] Extend `tests/golden/test_captures.py`: for `fixtures/spark/3.5.10/plain` and `fixtures/spark/4.1.4/plain`, the new fields equal `python3 -I oracle/reduce.py analyse` on the same file; the 3.5.10 capture's on-heap and off-heap peaks are null with 0 samples, hand-checked against its task ends; `busy_ms + job_without_task_ms + no_job_ms` equals `runtime_ms` (CNT-02, WT-03; SC-02; constitution VIII).
- [ ] T027 [US3] Hand-write text goldens: update `tests/golden/text/baseline-b.txt`, `variant-r.txt`, `variant-m.txt`, `stage-retry.txt` and `idle.txt` with the lines of `contracts/text-output.md` "analyse additions", and add `shuffle-read-tail.txt`, `failed-attempts-cost.txt` and `wall-time-untimed.txt`, recording each derivation in `tests/golden/text/README.md`; extend `tests/golden/test_vectors.py` to compare them (depends on T005, T025) (TXT-04, TXT-06).
- [ ] T028 [P] [US3] Extend `replay/finalise_tests.blood`: `wall_time` on hand-built stage, job and task records, including clipping and the untimed counts of `data-model.md` `WallTime`; `task_time` at both scopes; counters with a missing counter on one measured attempt (null, samples reduced) and an unmeasured attempt (ignored); `AttemptCost` for failed and killed sets; a killed speculative attempt counted in counters, task time and busy time but in no winner statistic (variant R, FR-05); the spill populations with zeros left out of the runs; a conflict on a counter tail keeping the first record's values; u64 maxima through every new aggregate giving an exact value or `ARITHMETIC_OVERFLOW` (WT-01 to WT-04, TT-01 to TT-03, CNT-02, FR-05, LIM-04).
- [ ] T029 [P] [US3] Extend `report/findings_tests.blood`: `LONG_TASK_TAIL` evidence keys in order with `drag_ms` half values, p95, read fields null when one winner lacks `Bytes Read`, and `read_ratio` null for a zero median; `DISK_SPILL` evidence with memory fields null when the memory total is null; `FAILED_ATTEMPTS` evidence nulls for an empty killed set and an untimed killed attempt; `SHUFFLE_READ_TAIL` firing at just above both thresholds and not at exactly 5 × median, exactly 268,435,456 bytes, nine winners, an untimed success or a winner without shuffle-read counters, with `largest_task_id` tie-breaking; four codes sorted in byte order within a stage attempt and capped at `Limits.max_findings` (FND-01 to FND-05).
- [ ] T030 [P] [US3] Extend `render/text_tests.blood`: half byte values, the wall-time split line with and without the `; inexact, left out:` suffix and for a null runtime, the task-time lines with `n/a`, and every finding sentence of `contracts/text-output.md` with null values (TXT-04, TXT-06).
- [ ] T031 [P] [US3] Extend `cli/args_tests.blood`: `analyse --fields wall_time,task_time,counters,counter_samples` accepted in any order and emitted in result order; `--fields counters` without `--json` refused (CLI-14).

### Implementation for user story 3

- [ ] T032 [US3] Extend `metrics/aggregate.blood`: the counters of `data-model.md` Counters, each with its aggregate (sum, or maximum for the two peaks), null rule and sample count: `Counters.executor_deserialize_ms`, `Counters.executor_deserialize_cpu_ns`, `Counters.executor_cpu_ns`, `Counters.result_size_bytes`, `Counters.result_serialization_ms`, `Counters.max_task_peak_on_heap_execution_bytes`, `Counters.max_task_peak_off_heap_execution_bytes`, `Counters.shuffle_remote_blocks_fetched`, `Counters.shuffle_local_blocks_fetched`, `Counters.shuffle_fetch_wait_ms`, `Counters.shuffle_remote_bytes_read_to_disk`, `Counters.shuffle_records_read`, `Counters.shuffle_remote_requests_ms`, `Counters.push_corrupt_merged_block_chunks`, `Counters.push_merged_fetch_fallback_count`, `Counters.push_merged_remote_blocks_fetched`, `Counters.push_merged_local_blocks_fetched`, `Counters.push_merged_remote_chunks_fetched`, `Counters.push_merged_local_chunks_fetched`, `Counters.push_merged_remote_bytes_read`, `Counters.push_merged_local_bytes_read`, `Counters.push_merged_remote_requests_ms`, `Counters.shuffle_write_time_ns`, `Counters.shuffle_records_written`, `Counters.input_records_read`, `Counters.output_bytes_written`, `Counters.output_records_written`; `data-model.md` `AttemptCost.count`, `AttemptCost.duration_total` and `AttemptCost.run_total`; `data-model.md` `StageAgg additions` fields `StageAgg.measured`, `StageAgg.task_time`, `StageAgg.disk_spill_nonzero`, `StageAgg.memory_spill_nonzero`, `StageAgg.failed_cost`, `StageAgg.killed_cost`, `StageAgg.winners`, `StageAgg.shuffle_readers` and `StageAgg.read_readers` (CNT-02, FND-03).
- [ ] T033 [US3] Extend `replay/finalise.blood` (depends on T019, T020, T021, T024, T032): in the identity pass, sum the counter tails and task time at both scopes, fill the attempt costs and untimed counts, and feed the launch and spill orders; in the winner pass, feed the shuffle-read and read-bytes orders and count readers; in the duration pass, take the p95; then consume the five later orders for `data-model.md` `WallTime.stage_covered_ms`, `WallTime.outside_stages_ms`, `WallTime.busy_ms`, `WallTime.idle_ms`, `WallTime.job_without_task_ms`, `WallTime.no_job_ms`, `WallTime.untimed_stage_attempts`, `WallTime.untimed_task_attempts` and `WallTime.untimed_jobs`, and for the spill, shuffle and read order statistics; poll the signal watcher once per merge block as 001a does (WT-01 to WT-04, TT-01 to TT-03, FR-05, FR-05.5; research R22).
- [ ] T034 [US3] Extend `report/model.blood`: `data-model.md` AnalyseAdditions (`wall_time`, `task_time`, `counters` and `counter_samples` with every `Counters` field of T032), the stage row's `task_time`, and the evidence fields of `data-model.md` Finding evidence in emitted order: `LongTaskTailEvidence.drag_ms`, `LongTaskTailEvidence.p95_ms`, `LongTaskTailEvidence.slowest_read_bytes`, `LongTaskTailEvidence.median_read_bytes`, `LongTaskTailEvidence.read_ratio`, `DiskSpillEvidence.memory_spill_bytes`, `DiskSpillEvidence.max_task_disk_spill_bytes`, `DiskSpillEvidence.median_task_disk_spill_bytes`, `DiskSpillEvidence.max_task_memory_spill_bytes`, `DiskSpillEvidence.median_task_memory_spill_bytes`, `FailedAttemptsEvidence.killed_count`, `FailedAttemptsEvidence.failed_duration_ms`, `FailedAttemptsEvidence.failed_executor_run_ms`, `FailedAttemptsEvidence.killed_duration_ms`, `FailedAttemptsEvidence.killed_executor_run_ms`, `ShuffleReadTailEvidence.readers`, `ShuffleReadTailEvidence.median_shuffle_read_bytes`, `ShuffleReadTailEvidence.max_shuffle_read_bytes`, `ShuffleReadTailEvidence.ratio`, `ShuffleReadTailEvidence.largest_task_id` (FND-01 to FND-04).
- [ ] T035 [US3] Extend `report/findings.blood` (depends on T034): compute `LongTaskTailEvidence.drag_ms`, `LongTaskTailEvidence.p95_ms`, `LongTaskTailEvidence.slowest_read_bytes`, `LongTaskTailEvidence.median_read_bytes`, `LongTaskTailEvidence.read_ratio`, `DiskSpillEvidence.memory_spill_bytes`, `DiskSpillEvidence.max_task_disk_spill_bytes`, `DiskSpillEvidence.median_task_disk_spill_bytes`, `DiskSpillEvidence.max_task_memory_spill_bytes`, `DiskSpillEvidence.median_task_memory_spill_bytes`, `FailedAttemptsEvidence.killed_count`, `FailedAttemptsEvidence.failed_duration_ms`, `FailedAttemptsEvidence.failed_executor_run_ms`, `FailedAttemptsEvidence.killed_duration_ms`, `FailedAttemptsEvidence.killed_executor_run_ms`, `ShuffleReadTailEvidence.readers`, `ShuffleReadTailEvidence.median_shuffle_read_bytes`, `ShuffleReadTailEvidence.max_shuffle_read_bytes`, `ShuffleReadTailEvidence.ratio`, `ShuffleReadTailEvidence.largest_task_id` under their null rules, and the `SHUFFLE_READ_TAIL` trigger of `data-model.md` `ShuffleReadTailEvidence` with `Limits.shuffle_tail_min_readers`, `Limits.shuffle_tail_factor` and `Limits.shuffle_tail_threshold_bytes` in exact arithmetic; sorting and capping unchanged (FR-04, FND-01 to FND-05).
- [ ] T036 [US3] Extend `render/json.blood` (depends on T034): `schema_version` `"1.1"`; the new result keys after `findings`, the stage row's `task_time` after `slowest_tasks`, and the evidence keys, in `data-model.md` order (FR-08.8, 001a FR-08.2).
- [ ] T037 [P] [US3] Extend `render/text.blood` (depends on T034): the `analyse` additions of `contracts/text-output.md` (TXT-04, TXT-06).
- [ ] T038 [US3] Extend `cli/args.blood` and `render/views.blood` (depends on T036): `analyse --fields` accepts and selects the four new keys (`data-model.md` `CommandLine.fields`); `--summary` gains nothing but `schema_version` (CLI-14).
- [ ] T039 [P] [US3] Extend `cli/fields.blood` with the "Full result additions" rows of `contracts/fields.md`, printed by `analyse --help` in the places that file names (CLI-15).

**Checkpoint**: `blood --frozen check && blood --frozen lint && blood --frozen test && blood --frozen build && python3 -I oracle/check.py && python3 -I tests/golden/test_vectors.py && python3 -I tests/golden/test_captures.py`

---

## Phase 4: User story 4, compare two runs (priority P1)

**Goal**: `bloodpipe diff BASELINE CANDIDATE [--json] [--strict]` gives section 7's deltas, comparability and reasons, suppresses differences for a partial side with exit 4, never matches stages, and releases the baseline's store before the candidate is opened.

**Independent test**: Every pair in `oracle/diffs/` gives byte-identical JSON to its expectation in tolerant and strict mode, with the expected exit code, and the B against C text equals its hand-written golden.

### Tests for user story 4 (write first; they must fail)

- [ ] T040 [P] [US4] Write `compare/delta_tests.blood`: every rule of `data-model.md` `Delta` (`Delta.before`, `Delta.after`, `Delta.absolute`, `Delta.percent`, `Delta.reason`): positive, negative and zero differences; zero baseline; each operand null; partial on either side; `UNTIMED_INTERVALS` for each wall-time key and only for the untimed counts that key depends on; the precedence `PARTIAL_INPUT`, `MISSING_METRIC`, `UNTIMED_INTERVALS`, `ZERO_BASELINE`; `UNTIMED_INTERVALS` with a zero baseline keeping a null `percent`; values at U128 maxima (CMP-02 to CMP-04; AC-06; V06).
- [ ] T041 [P] [US4] Write `compare/comparability_tests.blood`: each reason of `data-model.md` Enumerations `ComparisonReason` raised by its condition and only then; `SETTINGS_CHANGED` for a byte difference with both values non-null, not for a null on one side, and for `4g` against `4096m` (E1's default); `PARTIAL_INPUT` never in `reasons`; byte-order sorting without repeats; `Comparability.comparability` `changed` exactly for the four changing codes (CMP-05 to CMP-07; FR-07).
- [ ] T042 [P] [US4] Write `compare/diff_tests.blood`: `data-model.md` `DiffResult` key order; `FrozenSide.result` stage rows cut to `Limits.diff_rows`; warnings of both sides grouped by side and code with their own locations, sorted with `baseline` first, capped at 50 across both; no output field relates a baseline stage row to a candidate one when both have stage 7 attempt 0; a `FrozenSide` built at the schema maxima (five rows, 50 findings, every warning code) and its size recorded (CMP-01, CMP-09, CMP-12; research R20, R30).
- [ ] T043 [P] [US4] Extend `cli/args_tests.blood` for `diff`: options before, between and after the paths; `--` before a path beginning with `-`; `data-model.md` `CommandLine.paths` with one, two and three paths; `--top 3`; repeated flags; `--summary --fields deltas`; `--fields deltas` without `--json`; unknown and repeated field names; `diff --help` alone and with a further argument; JSON mode recognised before `--` only; `check` and `tui` still unavailable with exit 2 (CLI-09 to CLI-12, CLI-14).
- [ ] T044 [US4] Write `tests/golden/test_diffs.py` (depends on T001, T007): for each pair in `oracle/diffs/`, run `./bloodpipe diff --json` and assert stdout equals the compact expectation plus LF, stderr is empty, and the exit is 0 for `complete`, 4 for `inconclusive` and 3 or 6 for an error; run each `--strict` expectation; for `empty-vs-b`, assert through a candidate path that does not exist that only the baseline's error is reported; assert every code is in `registry_codes()` (CMP-01 to CMP-12, FR-08.9; SC-02, SC-04; AC-06; T17, T18; V06).
- [ ] T045 [US4] Hand-write `tests/golden/text/diff-b-vs-c.txt` from `contracts/text-output.md`'s worked example, and `diff-b-vs-truncated.txt` and `diff-version-changed.txt` from its rules, recording each derivation in `tests/golden/text/README.md`; extend `tests/golden/test_diffs.py` to compare text-mode stdout, and assert for `diff-b-vs-c.txt` that no line names stage 7 outside the two stage sections and the findings sections (depends on T044) (TXT-05, TXT-06; SO-20; V13).
- [ ] T046 [P] [US4] Extend `cli/run_tests.blood` with the `diff` order of work and memory discipline: a fatal baseline returns its error with side `baseline` and never opens the candidate (checked through `scratch_events()` and a candidate path that would fail differently); a partial baseline and a fatal candidate give the candidate's error; `--strict` stops at the baseline's first defect; with `Limits.spill_buffer_records` 4 and `Limits.max_scratch_bytes` lowered so each of two inputs needs about 60% of it, the diff completes with exit 0, and `scratch_events()` (added by T052) records that the baseline's scratch directory was removed before the candidate's was created; SIGINT and SIGTERM injected during the baseline and during the candidate each give exit 130, no stdout document and no `bloodpipe-*` directory (LIM-05, LIM-06, CMP-10; SO-23; research R20).

### Implementation for user story 4

- [ ] T047 [P] [US4] Implement `report/freeze.blood`: build `data-model.md` `FrozenSide.status`, `FrozenSide.result` (stage rows cut to `Limits.diff_rows`), `FrozenSide.summary_rows` (up to `Limits.summary_rows`), `FrozenSide.finding_count`, `FrozenSide.warnings` (side set) and `FrozenSide.untimed` from a finished analysis, holding nothing that refers to the store (LIM-05; research R20).
- [ ] T048 [P] [US4] Implement `compare/delta.blood`: `data-model.md` `Delta.before`, `Delta.after`, `Delta.absolute`, `Delta.percent` and `Delta.reason` for the 15 keys of `data-model.md` `Delta` in order (FR-06, CMP-02 to CMP-04).
- [ ] T049 [P] [US4] Implement `compare/comparability.blood`: `data-model.md` `Comparability.comparability` and `Comparability.reasons` (CMP-05 to CMP-07).
- [ ] T050 [US4] Implement `compare/diff.blood` (depends on T047, T048, T049): `data-model.md` `DiffResult.baseline`, `DiffResult.candidate`, `DiffResult.comparability`, `DiffResult.reasons` and `DiffResult.deltas`, and the merged warning groups of `data-model.md` Orderings (additions), with no file system access (CMP-01, CMP-08, CMP-09, CMP-12).
- [ ] T051 [US4] Extend `cli/args.blood` (depends on T043): `data-model.md` `CommandLine.command` (`Diff`, `DiffHelp`), `CommandLine.paths`, `CommandLine.json`, `CommandLine.strict`, `CommandLine.top` (refused for `Diff`), `CommandLine.view` and `CommandLine.fields` for `diff` (CLI-09 to CLI-12, CLI-14).
- [ ] T052 [US4] Add to `store/scratch.blood` a test-only event log, `scratch_events() -> Vec<ScratchEvent>` with `Created` and `Removed` entries in order (compiled into tests only, never read by the product), then implement `run_diff` in `cli/run.blood` (depends on T047, T050, T051): the order of work of `contracts/cli.md`, the release of the baseline's store and scratch directory before the candidate is opened, the precedence and strict rules, signal handling across both sides, and the outcome mapping of `data-model.md` Outcome and exit mapping for `diff` (CMP-08, CMP-10, LIM-05, LIM-06, FR-08.9, FR-08.10).
- [ ] T053 [US4] Extend `render/json.blood` and `render/text.blood` (depends on T050): the full `diff` envelope with `command` `diff` and `data-model.md` Error (extends 001a) `side`; error stderr lines with the side; the `diff` text layout of `contracts/text-output.md` (CMP-11, TXT-05, TXT-06, PRV-04).

**Checkpoint**: `blood --frozen check && blood --frozen lint && blood --frozen test && blood --frozen build && python3 -I oracle/check.py && python3 -I tests/golden/test_diffs.py`

---

## Phase 5: User story 5, use `diff` in an agent or CI job (priority P2)

**Goal**: `diff --summary`, `diff --fields`, self-describing `diff --help`, schema 1.1 for both commands, stable exit codes and the measured memory discipline.

**Independent test**: Every document validates against the 1.1 schema, the summary and selection views equal their oracle expectations, the help matches the field dictionary and the schema, and the exit-code and memory suites pass.

### Tests for user story 5 (write first; they must fail)

- [ ] T054 [P] [US5] Extend `tests/contract/test_schema.py`: validate every `analyse` and `diff` document and error the suites produce, and every 1.1 fixture, against `schema/report-1.1.schema.json`, and the 1.0 fixtures against `schema/report-1.0.schema.json`; assert the 1.1 schema rejects a missing envelope key, an unknown status, `command` `check`, a `diff` result under `command` `analyse`, an `analyse` error with `side`, and a fifth finding code (FR-08.8; SO-22; V08).
- [ ] T055 [P] [US5] Extend `tests/contract/test_fields.py`: `diff --help` prints the `diff` rows of `contracts/fields.md` in order in four columns; the rule rows `result.baseline.<analyse result path>` and `result.candidate.<analyse result path>` expand to the schema's `analysis` paths; the `<delta>`, `<metric delta>` and `<counter>` placeholders expand as that file says; `analyse --help` prints the additions in their places; help, dictionaries and schema are the same set of paths, separately for each view (CLI-15; SO-22).
- [ ] T056 [P] [US5] Extend `tests/golden/test_diffs.py` for the views: `diff --summary --json` on B and C equals `specs/003-findings-and-diff/contracts/examples/diff-summary-b-vs-c.json` (958 bytes); every pair's summary equals its oracle expectation; constructed worst cases at the schema maxima (complete: three rows per side with four codes, every metric delta present at `U128` maxima, every changing reason, each side's informational warning codes; inconclusive: every warning code on both sides) are at most 6,144 bytes; every summary size is printed, and the median over the non-error pairs is at most 1,152 bytes; the `--fields` views and usage errors of T007; the three error examples in `specs/003-findings-and-diff/contracts/examples/` reproduced byte for byte (CLI-13, CLI-14; SO-21).
- [ ] T057 [P] [US5] Extend `tests/cli/test_exit_codes.py` for `diff`: 0 for a complete pair, a slower complete candidate included (AC-07); 2 for usage; 3 for each side's refused input and for `--strict`; 4 for an inconclusive pair; 6 for a lowered limit through the library entry point's test, cross-referenced; 1 for a closed stdout pipe, never 0; 130 for SIGINT; never 101 (FR-08.9).
- [ ] T058 [P] [US5] Write `tests/limits/test_diff_memory.py`: generate into `tests/.out/` two logs of 100,000 terminal attempts each (one stage per 1,000 tasks, every attempt timed, distinct seeds); measure peak resident memory with `/usr/bin/time -l` on macOS and `/usr/bin/time -v` on Linux for `analyse` on each and `diff` on the pair; assert the `diff` peak is at most the larger `analyse` peak plus 8 MiB, the exit codes are 0, and no `bloodpipe-*` directory remains under the test `TMPDIR`; print every measurement with the host (SO-23; LIM-05; constitution X).

### Implementation for user story 5

- [ ] T059 [US5] Extend `render/views.blood` (depends on T050, T053): the `diff` summary of `data-model.md` `DiffSummaryResult` (`DiffSummaryResult.comparability`, `DiffSummaryResult.reasons`, `DiffSummaryResult.runtime_ms`, `DiffSummaryResult.stage_covered_ms`, `DiffSummaryResult.outside_stages_ms`, `DiffSummaryResult.deltas`, `DiffSummaryResult.baseline`, `DiffSummaryResult.candidate`) and `SideSummary` (`SideSummary.status`, `SideSummary.longest_stages`, `SideSummary.finding_count`, `SideSummary.warning_counts`), the `diff` selection view, and the summary text layout of `contracts/text-output.md` (CLI-13, CLI-14).
- [ ] T060 [US5] Extend `cli/fields.blood` and `cli/help.blood` (depends on T051): the `diff` rows of `contracts/fields.md`, `diff --help` in the order of `contracts/cli.md` "Help text" with the reason meanings of `contracts/registry.md`, and the root help listing `diff` (CLI-09, CLI-15).
- [ ] T061 [US5] Publish `schema/report-1.1.schema.json` by applying `contracts/schema-1.1.md` to `schema/report-1.0.schema.json`, add the 1.1 fixtures it lists to `schema/fixtures/` (each hand-written from the oracle expectation or contract example it names), and update `schema/README.md` with the 1.1 changes and escalation E2's note (FR-08.8; SO-22).

**Checkpoint**: `blood --frozen check && blood --frozen lint && blood --frozen test && blood --frozen build && .venv/bin/python -I tests/contract/test_schema.py && python3 -I tests/contract/test_fields.py && python3 -I tests/golden/test_diffs.py && python3 -I tests/cli/test_exit_codes.py && python3 -I tests/limits/test_diff_memory.py`

---

## Phase 6: Polish and cross-cutting concerns

- [ ] T062 [P] Extend `tests/privacy/test_canaries.py` (V07): run `diff` on two canary logs (canaries and ESC, BEL and CSI bytes in every untrusted field 001a's test plants, different in each input, and in both file names and ZIP member names), in text and JSON, complete, inconclusive and error, and assert no canary and no control byte other than LF appears on stdout or stderr (PRV-04; constitution II).
- [ ] T063 [P] Extend `tests/determinism/run.sh` to run every pair of `oracle/diffs/` in JSON, text and summary views under the locales, time zones, widths and terminal modes of 001a's research R10, and compare the bytes (FR-08.10; SC-03; V08).
- [ ] T064 [P] Extend `tests/offline/run.sh` to run `tests/golden/test_diffs.py` against read-only copies of the vectors with the network disabled (constitution I).
- [ ] T065 [P] Extend `tests/policy/test_source_policy.py` to fail if any file under `compare/` names `std.sys.Fs`, `std.sys.Env` or `std.sys.Random`, so the comparison stays free of file system access (brief section 9; plan structure decision).
- [ ] T066 OR1: run `uv run --no-project --with jsonschema python3 -I oracle/check.py --schema` against `schema/report-1.1.schema.json`, and record every reading the implementation needed that the spec left open in `oracle/OPEN-QUESTIONS.md` (constitution IX).
- [ ] T067 Run the finish gate on both targets through CI: `blood --frozen check`, `blood --frozen lint`, `blood --frozen test`, `blood --frozen build` and `python3 -I tests/run.py` on `macos-15` and `ubuntu-24.04`; record the passing run's ID and date under a "Platform checks" heading in `specs/003-findings-and-diff/quickstart.md` (constitution VII; SO-04).
- [ ] T068 Walk through `specs/003-findings-and-diff/quickstart.md` on macOS arm64 and Linux x86-64 and correct any step that does not behave as written (SO-04).

**Checkpoint**: `python3 -I tests/run.py` passes locally and in CI on both platforms.

---

## Dependencies and execution order

### Phase dependencies

- **Setup (Phase 1)**: no dependencies.
- **Foundational (Phase 2)**: depends on Phase 1. T003 before T004, T005 and T006; T004, T005 and T006 before T007. Unit tests T009 to T015 before their implementations T016 to T024. Blocks every story.
- **US3 (Phase 3)**: depends on Phase 2.
- **US4 (Phase 4)**: depends on Phase 2 and on US3's T033 to T036, because the wall-time deltas and each side's full result need US3's fields.
- **US5 (Phase 5)**: depends on US4.
- **Polish (Phase 6)**: depends on every story.

### Within each user story

- Tests first, and they must fail before the implementation they cover.
- Model before findings and rendering; `compare/` before `cli/run.blood`; JSON before views.
- Each phase ends at its checkpoint command.

### Parallel opportunities

- Phase 2: T008 to T015 together; then T016 to T020 together, and T021 after T018; T022, T023 and T024 in sequence.
- Phase 3: T025, T026, T028, T029, T030 and T031 together; T037 and T039 beside T036 and T038.
- Phase 4: T040 to T043 and T046 together; T047, T048 and T049 together.
- Phase 5: T054 to T058 together.
- Phase 6: T062 to T065 together.

## Parallel example: user story 4

```text
Task: "T040 [P] [US4] Write compare/delta_tests.blood ..."
Task: "T041 [P] [US4] Write compare/comparability_tests.blood ..."
Task: "T042 [P] [US4] Write compare/diff_tests.blood ..."
Task: "T043 [P] [US4] Extend cli/args_tests.blood for diff ..."
Task: "T046 [P] [US4] Extend cli/run_tests.blood with the diff order of work ..."
```

## Implementation strategy

### MVP first

Complete Phases 1 and 2, then US3: `analyse` gains every new field and finding, and can ship alone as an M2 increment because `diff` is still unavailable. Validate with the Phase 3 checkpoint.

### Incremental delivery

1. Setup and foundational: the oracle, the store's tails and orders, the new arithmetic.
2. US3: the new `analyse` fields; checkpoint.
3. US4: `diff`; checkpoint.
4. US5: views, help, schema, exit codes and memory; checkpoint.
5. Polish: privacy, determinism, offline, policy, CI and the quickstart walkthrough.

## Notes

- 68 tasks: 2 setup, 22 foundational, 15 for US3, 14 for US4, 8 for US5, 7 polish.
- Brief section 18's T15 maps to T009 to T011, T020, T028 and T029; T16 to T029, T033 to T035; T17 to T040, T041, T048 to T050; T18 to T007, T044 and T046.
- Every expectation names its oracle: `oracle/vectors/`, `oracle/diffs/`, `oracle/reduce.py` or a hand-written example in `contracts/`.
