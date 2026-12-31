# Research: findings and comparison (slice 003)

**Feature**: [spec.md](./spec.md) · **Plan**: [plan.md](./plan.md) · **Date**: 2026-12-31

Each entry records a decision, why it was taken, and what else was considered. Slice 001a's research (`specs/001-analyse-plain-log/research.md`, R1 to R18) still holds; entries here extend it and are numbered on from it to avoid confusion (R19 onwards). Nothing here changes product behaviour away from the brief except where the spec's Clarifications say so and escalate it.

## R19. Toolchain and dependencies

- **Decision**: Blood 0.0.26 as pinned in `BLOOD_VERSION` (ADR 0001), `uint` 0.1.0 for `U128` (ADR 0002), and nothing else. Every new figure is integer arithmetic over `u64`, `U128` and an exact signed form built from a sign and a `U128` magnitude; no floating point.
- **Rationale**: Constitution VII; the slice needs no codec, no database and no new capability. `package.blood`'s `caps` stay `[.Env, .Fs, .Stdio, .Random, .Process]`.
- **Alternatives considered**: A signed 128-bit type from a package (rejected: `blood pkg search` lists none at the pinned tag, and a sign plus a `U128` magnitude is all the deltas and the scheduler delay need).

## R20. `diff` pipeline and memory discipline

- **Decision**: `cli/run.blood` gains `run_diff`, which runs 001a's whole `analyse` pipeline on the baseline path, freezes the result into a `FrozenSide` (data-model.md), then calls the store's and scratch directory's release (the same clean-up 001a runs at the end of `analyse`), and only then opens the candidate path. `compare/` holds pure functions from two `FrozenSide` values to the comparison (no file system access, brief section 9 "compare"). The document is built in one buffer after both sides finish (FR-08.10).
- **What a `FrozenSide` holds**: the full result with at most five stage rows (already bounded by 001a's `--top` machinery), up to 50 findings and their omitted count, the summary's three longest rows and finding codes per row, the warning tally (one entry per registry code, bounded by the registry), the status, the comparability inputs (`input_bytes`, `spark_version`, `family`, the eleven settings) and the wall-time untimed counts. Its size is independent of the log's size: about 60 KB at the schema maxima.
- **Order of failure**: a fatal baseline returns at once with side `baseline` (the candidate is never opened, so `INPUT_NOT_FOUND` on the candidate is not reported when the baseline is fatal). With `--strict`, the baseline's first partial-marking defect returns as an error before the candidate is opened. A partial baseline is kept, and a fatal candidate replaces it (brief section 5).
- **Signals**: 001a polls `std.sys.Signals` once per input chunk and merge block; the same watcher covers both sides, and the scratch directory that exists at the moment of the signal is removed. Because the baseline's directory is removed before the candidate's is created, at most one exists.
- **Testing the release**: (1) a unit test in `cli/run_tests.blood` lowers `Limits.max_scratch_bytes` so that each side needs about 60% of it and `Limits.spill_buffer_records` to 4 so both spill; the diff succeeds only if the first side's runs were deleted (SO-23, LIM-05); (2) the same test records, through a test-only event log `scratch_events()` that T052 adds to `store/scratch.blood`, that the baseline's directory no longer exists when the candidate's is created; (3) `tests/limits/test_diff_memory.py` measures peak resident memory of `analyse` on each of two generated 100,000-attempt logs and of `diff` on the pair (SO-23).
- **Alternatives considered**: Reading both inputs in one pass or interleaving them (rejected: brief section 13 forbids two live stores); keeping the baseline's runs on disk for a later pass (rejected: same reason, and no comparison needs task-level data, since stages are not matched, brief section 7).

## R21. Storing the further counters: a companion tail per identity run

- **Problem**: Application-scope `counters` and per-stage `task_time` need the 27 further counters and `Getting Result Time` summed once per distinct terminal attempt, which is known only in the identity pass (001a data-model.md `TaskRecord`, identity rule). They must therefore travel with the task-end record through the identity runs. Stored as fixed `u64` fields with presence bits, they would add 228 bytes to the 144-byte task-end record. 001a measured a scratch high-water mark of 2,709,520,384 bytes at the 10 million task-end and task-start ceilings (`store/spill.blood` header, 001a's T033); the fixed layout would add about 2.28 GB, giving about 5.0 GB, above the 4 GiB budget of brief section 13.
- **Decision**: Keep 001a's 144-byte identity-end record and its block reading unchanged, and write beside each identity-end run a **companion tail file** holding, in the run's own order, each record's further counters and `Getting Result Time`: a 32-bit presence mask followed by the present values as unsigned LEB128 varints. A run is consumed strictly in order during the merge, so its tail is read sequentially through a small buffer (64 KiB per run) in lockstep with the run's blocks; no random access is needed. The in-memory sort buffer holds the tail encoded too, so its memory grows with actual value sizes, and it is bounded by a new `Limits.spill_buffer_tail_bytes` (32 MiB) as well as by `Limits.spill_buffer_records`: whichever is reached first triggers the sort and write.
- **Estimate**: Values in a Spark task end are mostly small: block counts, record counts and millisecond times take one to three bytes as varints, and the nanosecond counters (`Executor CPU Time`, `Executor Deserialize CPU Time`, `Shuffle Write Time`) five to six. T024 measures the FX1 4.1.4 plain capture's tails; the working estimate is 64 bytes per task end, or about 0.64 GB at 10 million. Added to 001a's measured 2.71 GB identity-pass peak, with the wider winner records (0.24 GB), the launch runs (0.16 GB) and spill runs for, say, 10% of attempts with non-zero spill (0.06 GB), the estimated high-water mark is about 3.8 GB, inside the 4.29 GB budget with little margin; hence the measurement gate below. The worst case, every counter at 2^64 - 1, is 4 + 28 × 10 = 284 bytes per tail; a log of 10 million such task ends would exhaust the budget and end cleanly with `RESOURCE_LIMIT`, exit 6, which section 13 permits ("Their combination does not guarantee every possible workload fits").
- **Gate**: T024 measures the high-water mark at both 10 million ceilings with tails drawn from the FX1 4.1.4 capture's distribution, and records it in `store/spill.blood`'s header as 001a's T033 did. If it exceeds 4 GiB, the slice stops and records a decision against ADR 0004 before it ships (LIM-07, SO-24).
- **Open runs**: each identity-end run now holds two descriptors. Research R9's bound becomes 39 task-end runs × 2 + 39 task-start runs = 117 descriptors at once during the identity pass, still under macOS's default limit of 256; `open_run_bound` is updated and its test lowered as in 001a.
- **Alternatives considered**: The fixed 228-byte extension (rejected: over budget at the ceilings); variable-length records inside the main run (rejected: 001a's merge reads fixed 8,192-record blocks with `pread`, and every order would need a new block format); accumulating the counters at replay time and subtracting repeats later (rejected: a dropped repeat's counters are needed to subtract it, and comparing repeats needs every projected value, R26); a hash of the tail for duplicate detection (rejected: a collision breaks exactness, as ADR 0004 already decided); raising the 4 GiB budget (rejected: a section 13 product limit, changeable only by a recorded decision with measurements, constitution V).

## R22. New sorted passes and in-memory unions

- **Decision**: 001a's passes run in the order identity, winner, duration. This slice adds five later orders: the two spill orders use a 32-byte run record (stage ID, stage attempt ID, a `u64` key, task ID); the shuffle-read and read-bytes orders use a 40-byte record with a `U128` key, because their key is a sum of two or three `u64` counters and can exceed 2^64 - 1 on valid input, which must stay exact (constitution III) rather than end in exit 6; the launch order uses 16 bytes (launch, finish). Each order is produced where its population is known and consumed in a pass of its own:

| Order | Produced in | Population | Consumed for |
| --- | --- | --- | --- |
| Launch | Identity pass | Every kept, timed distinct terminal task end, clipped to the application window. | `busy_ms` and `job_without_task_ms`, by a sweep that merges the launch-ordered task intervals with the in-memory, start-ordered job intervals. |
| Disk spill | Identity pass | Kept measured ends with a non-zero `Disk Bytes Spilled`, per stage attempt. | `max_task_disk_spill_bytes`, `median_task_disk_spill_bytes`. |
| Memory spill | Identity pass | Kept measured ends with a non-zero `Memory Bytes Spilled`, per stage attempt. | `max_task_memory_spill_bytes`, `median_task_memory_spill_bytes`. |
| Shuffle read | Winner pass | Winners measuring both shuffle-read counters, per stage attempt. | `SHUFFLE_READ_TAIL`. |
| Read bytes | Winner pass | Winners measuring input and both shuffle-read counters, per stage attempt. | `median_read_bytes`, `slowest_read_bytes`. |

- **Winner-order record widened**: the winner pass must build the shuffle-read and read-bytes keys and count `StageAgg.shuffle_readers` and `StageAgg.read_readers`, so the winner-order encoding carries, after 001a's seven u64 fields, `Bytes Read`, `Local Bytes Read` and `Remote Bytes Read` as three u64 values, with their three presence bits at bits 32 to 34 of the trailing word, above the kind, reason and `flags` bytes that fill its low 24 bits (001a's `flags` byte, which already holds the metrics-present bit, is full): 88 bytes instead of 001a's 64. The duration order keeps 001a's 64-byte encoding, because the duration pass needs no metric. Winner runs are written during the identity pass, so this adds 24 bytes per timed success to the identity-pass peak (0.24 GB at 10 million).
- **Zeros left out of the spill orders**: spill is sparse in most logs, so only non-zero values are written; the number of zeros per stage attempt is the stage's sample count minus the non-zero count, both known from the identity pass, and the median position is found by rank arithmetic over "z zeros, then the sorted non-zero values". This keeps the spill runs empty for logs without spill.
- **Order statistics from sorted streams**: every population's size per stage attempt is known before its order is consumed (identity pass for the measured and spill populations, winner pass for the winners), so medians and the p95 rank are positions, not searches: for n values, the median uses ranks ⌈n/2⌉ and ⌊n/2⌋ + 1 (one-based), held as their sum (`median_twice`, as in 001a), and the p95 uses rank ⌈95n / 100⌉, computed as `(95n + 99) / 100` in checked integer arithmetic. The duration order (descending) gives the p95 at position n − rank + 1.
- **Stage and job unions**: stage intervals (at most 100,000) and job intervals (at most 100,000) are already in memory (`StageAttemptState`, `JobState`), so each union is a sort of at most 100,000 pairs and a linear merge.
- **Union of jobs and tasks**: one sweep over two start-ordered streams (jobs from memory, tasks from the launch order), keeping the running end of the task union and of the combined union separately, gives |T| and |J ∪ T| exactly in O(n + m) after the sorts.
- **Scratch**: the launch runs (16 bytes per timed end, 0.16 GB at 10 million) and the spill runs (32 bytes per non-zero value) coexist with the identity runs and winner runs during the identity pass; the shuffle-read and read-bytes runs (40 bytes per winner each, 0.8 GB together at 10 million winners) coexist with the duration runs during the winner pass, after the identity runs are deleted, so they stay below the identity-pass peak. R21's measurement covers the peak.
- **Alternatives considered**: Computing busy time per stage attempt and summing (rejected: stage attempts overlap, so the sum double-counts, brief AC-02); approximate quantiles (rejected: constitution III); one combined later order with several keys (rejected: each statistic needs its own sort key).

## R23. Exact arithmetic for the new figures

- **Decision**: Built on 001a's `metrics/exact.blood`:
  - **Ratios** (`TT-01`, `read_ratio`, `ratio`): `ratio_2dp(numerator, denominator)` over `U128`, rounded half away from zero, as 001a's. A nanosecond ratio is `ns_sum / (10^6 × ms_sum)`: with at most 10^7 attempts of at most 2^64 - 1 each, `ns_sum` is below 2^88 and `10^6 × ms_sum` below 2^108, and 001a's `ratio_2dp` multiplies the numerator by 200, so every intermediate stays below 2^128. A median denominator is held doubled: `max / median = 2 × max / median_twice`.
  - **Half values**: `drag_ms = max - median` is held as `2 × max - median_twice` and printed with 001a's `half_ms`; byte medians use the same text form.
  - **Signed values**: a `Signed` value is a sign and a `U128` magnitude. `absolute` is `after - before` computed by comparing first; `percent` is `ratio_2dp(100 × magnitude, before)` with the sign applied only when the rounded text is not `0.00`.
  - **Scheduler delay**: per attempt, `d = finish - launch`; if `d` is 0 the delay is 0; otherwise `g = finish - GRT` when `GRT > 0` (signed, since `GRT` can exceed `finish` in a damaged log) and 0 otherwise; the delay is `max(0, d - run - deser - ser - g)` over `Signed`, then summed in `U128`.
- **Proof that no path reaches Blood's default overflow trap**: unit tests feed `u64` maxima into every new sum, median, union, ratio and delta path and assert an exact result or `ARITHMETIC_OVERFLOW` (LIM-04), as 001a's T008 did.
- **Alternatives considered**: Floating point for ratios (rejected: constitution III); percentages computed from rounded values (rejected: section 7 "never compare rounded display values").

## R24. Comparison rules

- **Decision**: `compare/delta.blood` builds each delta from two optional exact values, the two sides' partial flags and, for the wall-time keys, the two sides' untimed counts, applying spec CMP-03 and CMP-04 in order. `compare/comparability.blood` builds `reasons` and `comparability` from the two `FrozenSide` inputs (CMP-05 to CMP-07). Settings are compared by meaning, only where both values are non-null (brief accepted change of 31 December 2026, E1): `compare/settings.blood` parses each value into `data-model.md` `SettingValue` (sizes to exact bytes in Spark's binary units, booleans ignoring case, numbers by exact decimal value) and lists each differing setting as a `SettingChange` with both written values. Parsing cannot fail, because 001a's grammar admitted only these forms.
- **Rationale**: Brief section 7 and the spec's Clarifications; the oracle's `reduce.py` `diff()` already implements most of it, which gives an independent cross-check once OR1 extends it.
- **Alternatives considered**: Byte-for-byte comparison (the proposed default, rejected by the owner: `4g` against `4096m` would set comparability to changed for the same memory); applying each property's default unit to bare numbers (rejected: it needs per-property knowledge of Spark's defaults, so a number against a size counts as different).

## R25. Schema 1.1

- **Decision**: Publish `schema/report-1.1.schema.json` beside `schema/report-1.0.schema.json`, as 001a's research R14 planned for minor versions. `schema_version` is `"1.1"` for every document this build emits; `command` is `analyse` or `diff`, and an `if`/`then` on `command` selects the result shapes. The changes are listed in [contracts/schema-1.1.md](./contracts/schema-1.1.md) as JSON Schema fragments; the published file is the 1.0 schema with those changes applied. `additionalProperties: false` stays, so the tests catch any stray field. Codes stay pattern-typed (`^[A-Z][A-Z0-9_]*$`); the closed lists live in the registry and its test.
- **Coordination**: slice 002 may also add optional fields; the version number is assigned at merge (escalation E2). If 002 merges first with 1.1, this slice republishes as 1.2 with both sets of additions, and the oracle's expectations change only in `schema_version`.
- **Alternatives considered**: Keeping `"1.0"` (rejected: the 1.0 schema forbids additional properties, so a 1.0 validator would reject the new fields, and section 6 says minor releases add optional fields under a new minor version).

## R26. Projection changes

- **Decision**: `spark/project.blood` adds `Task Info`.`Getting Result Time` (task ends only; u64; optional) to the approved keys, and keeps the 27 further counters it already decodes in the projection instead of discarding them; `TaskRecord` gains them (data-model.md). Duplicate detection compares every projected field, so a repeat that differs only in one of them becomes `CONFLICTING_EVENT` (spec Clarifications).
- **Rationale**: Brief section 10 ("Exact repeated projected lifecycle or terminal records count once"); spec TT-03 and CNT-02 need the values.
- **Alternatives considered**: Not projecting `Getting Result Time` and treating the getting-result time as 0 (rejected: Spark's formula subtracts it, so scheduler delay would be overstated for tasks whose results were fetched remotely).

## R27. Views and help

- **Decision**: `render/views.blood` gains the `diff` summary and selection views, built from the two frozen sides and the comparison, so they cost nothing extra and can never disagree with the full document. The summary's size bound is structural: at most three stage rows per side with at most four finding codes each, at most 11 deltas, counts per code over the finite registry, exact strings of at most 39 digits and percentages of at most 46 characters. A constructed worst case that a complete comparison can reach (every metric delta present at `U128` maxima, every changing reason, each side's informational warning codes) is 4,806 bytes, and the worst inconclusive case is 3,804 bytes, so the hard ceiling is 6,144 bytes rather than 001a's 4,096 for one side; T056 constructs both cases. Typical sizes stay near 1 KB (SO-21). `cli/fields.blood` gains the `diff` rows and the rule row `result.baseline.<analyse result path>`; `tests/contract/test_fields.py` expands the rule against the schema's `analysis` definition.
- **Rationale**: Spec Clarifications on the summary and on `diff --help`; U0 run 2's cost findings.

## R28. Text rendering

- **Decision**: The layouts are in [contracts/text-output.md](./contracts/text-output.md). Text mode still prints no control sequence and only numbers, registry codes, fixed labels, validated versions and allowlisted settings (001a TXT-03); `diff` adds no new kind of value. Signs: `+` before a positive difference, `-` before a negative one, none for zero.
- **Alternatives considered**: Side-by-side columns for the two rankings (rejected: they depend on terminal width, and section 5 requires output that does not).

## R29. Oracle updates (task OR1)

- **Decision**: Expected values come only from `oracle/`. Before the goldens that use them are trusted, OR1 changes the oracle by hand in these places (the tasks name each):
  1. `reduce.py` analyse: `schema_version` `"1.1"`; `wall_time`, `task_time` (application and stage), `counters` and `counter_samples`; the evidence additions of FND-01 to FND-03; `SHUFFLE_READ_TAIL`; `Getting Result Time` validated; duplicate detection over every projected field, including the further counters and `Getting Result Time`.
  2. `reduce.py` diff: the full section 6 shape (both results with five rows, comparability, reasons, deltas including the six wall-time keys); `UNTIMED_INTERVALS`; `SETTINGS_CHANGED` by meaning and `settings_changes` (brief accepted change of 31 December 2026); the error envelope with `side`; `--strict`; baseline-before-candidate and fatal-over-partial precedence; `--summary`; `--fields`; usage errors.
  3. Every committed `expected.json`: `schema_version`, and the new fields, written by hand with the arithmetic in `hand_derived`; for vectors expressed as changes to `baseline-b`, only the fields they move.
  4. `oracle/diffs/`: the two existing pairs rewritten as full envelopes, plus the new pairs listed in tasks.md.
  5. `check.py`: runs every diff pair in tolerant and strict mode and in each view it lists, and compares whole envelopes, key order included.
  6. `OPEN-QUESTIONS.md`: OQ-3 and OQ-14 closed by this spec's Clarifications; new readings recorded where the spec leaves one open.
- **Rationale**: Constitution IX; 001a's research R12 followed the same pattern.

## R30. Growing structures added by this slice

- **Decision**: The table lists each new structure that grows with input, its bound and the test that reaches it (constitution V):

| Structure | Bound | Behaviour at the bound | Test |
| --- | --- | --- | --- |
| Companion tail files | Charged to `Limits.max_scratch_bytes` with their runs. | `RESOURCE_LIMIT`, exit 6. | `store/spill_tests.blood` with a lowered budget. |
| Sort-buffer tails | `Limits.spill_buffer_tail_bytes` (32 MiB); a full buffer is sorted and written. | Spill, not an error. | `store/spill_tests.blood` with a lowered value. |
| Launch, spill, shuffle-read and read-bytes runs | At most one record per distinct task end; charged to the scratch budget; run count derived as in research R9. | `RESOURCE_LIMIT`, exit 6. | `store/spill_tests.blood`; T024's measurement. |
| Open run files | 117 descriptors (R21). | `RESOURCE_LIMIT` before opening one more. | `store/spill_tests.blood` with a lowered buffer. |
| Stage-attempt aggregates (`StageAgg`) | One per stage attempt, at most `Limits.max_stage_attempts`; this slice adds about 200 bytes each. | Bounded by the existing ceiling. | 001a's `tests/limits/test_ceilings.py`, rerun. |
| Job and stage interval lists | At most `Limits.max_jobs` and `Limits.max_stage_attempts` pairs. | Bounded by the existing ceilings. | As above. |
| Frozen side | Five stage rows, 50 findings, 50 warning groups, three summary rows, fixed fields. | Structural. | `compare/diff_tests.blood` builds one at the maxima. |
| `settings_changes` | At most 11 entries, one per allowlisted setting. | Structural. | `compare/settings_tests.blood` (T041). |
| Warning groups in `diff` | 50 shown across both sides. | `warnings_omitted`. | `compare/diff_tests.blood` (T042). |

## R31. Determinism

- **Decision**: No clock is read (R23's zero-duration rule replaces Spark's one clock read). The two sides are always processed in command-line order. Deltas, reasons and warnings follow the fixed orders in data-model.md. `tests/determinism/run.sh` gains the diff pairs.
