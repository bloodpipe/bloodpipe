# Vectors

Each folder holds one synthetic input (usually `events.jsonl`, or
`events.zip` for an archive) and its hand-written expectation
(`expected.json`). The inputs are synthetic: the application name, user,
host, IDs and settings canaries are placeholders, so the folder is safe for a
public repository. Most slice 001 vectors are baseline B with one change, so
their `expected.json` names `baseline-b` in `same_as` and lists only what the
change moves.

## The vectors

The section 6 and 12 vectors and their sources in the brief are:

| Folder | Brief source | What it tests |
| --- | --- | --- |
| `idle` | Section 6. | The complete minimal report for a start and an end record only. |
| `baseline-b` | Section 12, B; AC-01; AC-05 eight-task case. | Runtime, stage duration, metric totals, median, max, ratio, `LONG_TASK_TAIL` and `DISK_SPILL`. |
| `candidate-c` | Section 12, C; AC-06. | Only the application end moves; stage metrics unchanged. |
| `variant-r` | Section 12, R; AC-05. | A killed speculative attempt counts towards resources but not durations. |
| `variant-d` | Section 12, D. | An exact repeat of R's killed task end counts once and warns. |
| `variant-m` | Section 12, M. | One missing `Remote Bytes Read` nulls the shuffle total and drops one sample. |
| `seven-tasks` | AC-05, seven tasks. | Fewer than eight samples suppress `LONG_TASK_TAIL`. |
| `overlapping-jobs` | AC-02. | Two jobs naming one stage attempt count its task metrics once. |
| `half-ms-median` | Section 11; V06. | An even-count median of 1000.5 ms. |

The slice 001 vectors that test a value or a view are:

| Folder | Source | What it tests |
| --- | --- | --- |
| `killed-no-metrics` | Owner decision on OQ-12; US1 scenario 12. | A killed attempt without `Task Metrics` counts as killed but is unmeasured: totals and samples cover the eight measured attempts; `unmeasured_attempts` 1. |
| `speculative-counts` | Accepted change after U0; US1 scenario 14. | A killed and a superseded successful speculative attempt: `tasks.speculative` 2 at both scopes; summary standout counts. |
| `speculative-success` | FR-05.1; OQ-7. | Two successes of one index finishing together: the lower task ID wins. |
| `stage-retry` | Section 10; V03. | Stage 3 attempt 0 fails with a `FetchFailed` task, attempt 1 succeeds: two rows and `FAILED_ATTEMPTS`; summary with a `failed` standout. |
| `huge-counters` | Section 11; V06. | Two `Executor Run Time` values of 2^64 - 1 sum exactly to 36893488147419103230. |
| `many-stages` | Section 5. | Seven stage attempts with ties and an untimed row: ranking, `--top 1`, `--top 100`, `stages_omitted`, and the summary's three longest. |
| `job-end-only` | FR-01.2a. | A job end without a start counts by its result, with no warning. |
| `task-reasons` | Section 11; FR-01.3. | `TaskResultLost` failed; `UnknownReason`, `TaskCommitDenied`, `Resubmitted` other, with no warning. |
| `untested-version`, `tested-version` | RP-10. | 3.4.1 raises an informational `UNTESTED_VERSION` at its record; 4.1.4 raises nothing. |
| `legacy-attempt-ids` | IN-07. | No record carries `Stage Attempt ID`: attempt 0 and one `LEGACY_ATTEMPT_ID` counting 18 records. |
| `mixed-attempt-ids` | IN-07. | One task end lacks it while others carry it: quarantined as `INVALID_RECORD`, which also leaves its start unmatched. |
| `settings`, `settings-conflict` | FR-01.9. | The allowlist: plain numbers, sizes and booleans as written; `016`, `auto`, `${VAR}`, a JSON boolean and an absent key null; canaries never read; an equal second update used silently, a different one `CONFLICTING_EVENT`. |
| `unknown-extension` | AC-03. | An unknown event is counted in `coverage.unknown`, with no warning. |
| `job-start-stage-ids` | Research R6. | A job start repeated with different `Stage IDs` is an exact repeat. |
| `mixed-crlf-no-final-lf`, `bom-start` | IN-01. | Mixed line endings, no final LF, and a byte order mark at byte 0 change nothing. |

`baseline-b` also carries views: its `--summary` must equal the 879-byte
`contracts/examples/summary-baseline-b.json`, and it lists a `--fields`
selection and two usage errors.

The damaged inputs, each with a `--strict` expectation, are:

| Folders | Code | What changes |
| --- | --- | --- |
| `malformed-middle`, `invalid-utf8`, `duplicate-key`, `negative-counter`, `above-u64`, `minus-zero`, `bad-extra-counter`, `lone-surrogate`, `deep-nesting`, `long-app-id`, `form-feed-line`, `bom-mid-file`, `non-boolean-speculative` | `INVALID_RECORD` | One added or inserted line is refused and changes no total. `duplicate-key` and `deep-nesting` also hold a line just inside the rule (an unapproved repeated key, depth exactly 128) that is accepted. |
| `truncated-last` | `TRUNCATED_RECORD` | An unterminated, incomplete last line. |
| `oversized-line` | `OVERSIZED_RECORD` | A 16 MiB line (accepted) and a line one byte longer (refused). Generated, gitignored. |
| `conflicting-task-end`, `conflicting-app-end`, `app-start-conflict` | `CONFLICTING_EVENT` | The first record is kept. |
| `unknown-task-reason`, `unclassified-job-result` | `UNKNOWN_TASK_END_REASON`, `UNCLASSIFIED_JOB_RESULT` | The latter also raises `UNRESOLVED_JOB`. |
| `job-without-end`, `missing-app-start`, `missing-app-end`, `app-end-before-start`, `stage-end-before-start`, `unmatched-task-start`, `untimed-success`, `stage-without-events` | The end-of-input codes | One each of `UNRESOLVED_JOB` (counted per job), `MISSING_APPLICATION_START`, `MISSING_APPLICATION_END`, `CONTRADICTORY_ENDPOINTS` (application and stage), `UNMATCHED_TASK_START`, `UNTIMED_SUCCESS` and `UNRESOLVED_STAGE`. |
| `invalid-version`, `contradictory-version` | `INVALID_VERSION`, `CONTRADICTORY_VERSION` | The first is informational and complete. |
| `inprogress` | `IN_PROGRESS_INPUT` | B named `events.jsonl.inprogress`. |
| `many-warnings` | All located codes | Every located warning code in one log, each twice where the registry allows it, fixing group order, counts and first locations; with its summary. |

The inputs that end in an error are:

| Folders | Code |
| --- | --- |
| `two-applications` | `MULTIPLE_APPLICATIONS` |
| `ambiguous-application`, `ambiguous-application-first` | `AMBIGUOUS_APPLICATION` (the second or the first start lacks an `App ID`) |
| `empty`, `whitespace-only`, `metadata-only`, `unknown-only`, `invalid-only` | `NO_USABLE_EVENTS` (`invalid-only` gives `INVALID_RECORD` under `--strict`) |
| `too-many-jobs` | `RESOURCE_LIMIT` (100,001 jobs; generated, gitignored) |
| `json-array`, `pretty-printed` | `UNSUPPORTED_FORMAT` |
| `zstd-content`, `gzip-content` | `UNSUPPORTED_CODEC` |
| `codec-conflict` | `CODEC_CONFLICT` |
| `input-directory`, `input-dash`, `input-url` | `UNSUPPORTED_INPUT` |
| `input-missing` | `INPUT_NOT_FOUND` |

The ZIP vectors (spec IN-08 to IN-13) are:

| Folders | Outcome |
| --- | --- |
| `zip-baseline-b`, `zip-stored`, `zip-folder`, `zip-macos`, `zip-descriptor`, `zip64`, `zip-comment` | Exactly B's report. |
| `zip-inprogress` | B's report with `IN_PROGRESS_INPUT`, from the member's name. |
| `zip-damaged-late` | All 22 lines, then structural damage: B's report with `CORRUPT_ARCHIVE_DATA`. |
| `zip-truncated-late`, `zip-damaged-midline` | Data cut, or damaged mid-line, after line 19: lines 1 to 19 replayed, partial. |
| `zip-two-attempts` | `AMBIGUOUS_ARCHIVE`. |
| `zip-empty` | `NO_USABLE_EVENTS`. |
| `zip-rolling`, `zip-deep` | `UNSUPPORTED_LAYOUT`. |
| `zip-nested`, `zip-nested-content` | `NESTED_ARCHIVE`, by name and by content. |
| `zip-compressed-member` | `UNSUPPORTED_CODEC`. |
| `zip-unsafe-*` (nine) | `UNSAFE_ARCHIVE_MEMBER`: `..`, absolute, drive letter, backslash, empty component, control character, not UTF-8, over 1,024 bytes, symbolic link. |
| `zip-encrypted`, `zip-bzip2` | `UNSUPPORTED_ARCHIVE`. |
| `zip-crc-mismatch`, `zip-stored-flip`, `zip-size-overrun`, `zip-local-mismatch`, `zip-bad-cd`, `zip-damaged-early` | `CORRUPT_ARCHIVE`. |
| `zip-declared-huge` | `RESOURCE_LIMIT`. |

The damaged ZIP members put the damage at a byte-aligned full-flush boundary
(research R16). Every conforming decoder has then emitted exactly the
preceding bytes when it detects the damage.

The slice 003 vectors (`specs/003-findings-and-diff/`, task T005) test the
new `analyse` fields; every one also carries the 1.1 fields. The vectors
committed before slice 003 gained them by hand in task T004, each with its
arithmetic in `hand_derived`:

| Folder | Source | What it tests |
| --- | --- | --- |
| `shuffle-read-tail` | FND-04; US3 scenario 6. | 12 winners, one reading 300,000,000 against a median of 1,000,000: `SHUFFLE_READ_TAIL`, ratio 300.00. |
| `shuffle-read-tail-edges` | FND-04; Edge cases. | Four stage attempts: exactly 5 times the median, exactly 268,435,456 bytes and nine winners raise nothing; a median of 0 fires with a null ratio. |
| `shuffle-read-tail-withheld` | FND-04. | An untimed success, and separately a winner without `Local Bytes Read`: no finding; partial with `UNTIMED_SUCCESS`. |
| `spill-tails` | FND-02. | Spill on 3 of 6 attempts, one failed: tails over all six measured attempts, medians of 50.5 and 0.5 bytes. |
| `failed-attempts-cost` | FND-03; US3 scenario 7. | Two failed and two killed attempts, one killed with `Finish Time` 0: `killed_duration_ms` null. |
| `task-time` | TT-01 to TT-03; US3 scenario 10. | Non-zero GC, fetch wait, shuffle write, CPU, deserialize, serialization and `Getting Result Time`; a negative scheduler-delay formula and a zero duration. |
| `wall-time` | WT-01 to WT-03. | Gaps between jobs, overlapping stage attempts and tasks, a task starting before the application, and a job with no task. |
| `wall-time-untimed` | WT-04. | A complete log with an untimed stage attempt, task attempt and job. |
| `counters-3-5` | CNT-02; US3 scenario 11. | Spark 3.5.10-shaped task ends without either peak: both null with 0 samples. |
| `p95-twenty` | FND-01. | 20 winners: p95 is the 19th value; a zero read-bytes median gives a null `read_ratio`. |
| `bad-getting-result-time` | Approved keys (addition). | A negative `Getting Result Time`: `INVALID_RECORD`. |
| `conflicting-extra-counter` | Clarifications. | A repeat differing only in `Executor CPU Time`: `CONFLICTING_EVENT`, first kept. |
| `read-bytes-tail` | FND-01. | A `LONG_TASK_TAIL` whose slowest task read 6 times the median bytes. |
| `memory-spill-b`, `input-bytes-b`, `input-bytes-missing` | For the diff pairs. | B with memory spill 512 on task 7; with 1,000 input bytes per task; with `Bytes Read` removed from task 3. |
| `settings-b2`, `settings-same-meaning`, `settings-512mb`, `settings-512m`, `settings-malformed-size`, `settings-bare-number` | CMP-07; for the diff pairs. | `settings` with one override applied to both environment updates (`generate.py` `settings(overrides=...)`), so the side stays complete. |
| `efficiency-e` | Slice 011 US1 scenario 1. | B with 250,000,000 input bytes, 90,000,000 local and 60,000,000 remote shuffle bytes and 50,000,000 shuffle bytes written per task, and 500,000 ns of CPU per ms of run time: every efficiency value defined, disk spill rounding to `0.00`. |
| `efficiency-e2`, `efficiency-e3` | Slice 011 US2 scenarios 1 and 2. | E with twice the input; E with twice the shuffle read. |
| `efficiency-no-cpu`, `efficiency-cpu-incomplete` | Slice 011 US1 scenario 5. | E without `Executor CPU Time` on every task (`MISSING_METRIC`), or on task 3 (`INCOMPLETE_METRIC`). |
| `efficiency-no-end` | Slice 011 US1 scenario 6. | E without its application end: partial, wall time per GB `MISSING_METRIC`. |
| `efficiency-no-spill` | Slice 011 US2 scenario 4. | E with no disk spill: a defined `0.00` from a zero numerator. |
| `efficiency-extreme` | Slice 011 edge cases. | `huge-counters` with 1 input byte and CPU time 2^64 - 1 per task: the largest values, printed in full. |

The diffs in `oracle/diffs/` (task T007) each name two vectors, or for
`fx1-3.5-vs-4.1` two FX1 captures, and give the whole `diff` envelope by hand,
with each side's result referring to its vector's hand-written expectation.
Most also give a `--summary` view:

| File | Source | What it tests |
| --- | --- | --- |
| `b-vs-c` | Section 12; AC-06; US4 scenarios 1, 10 and 11. | +3000 ms and 25.00% runtime outside every stage; the 958-byte summary example; `--fields` and the usage errors. |
| `c-vs-b` | US4 scenario 2. | Negative deltas, `-3000` and `-20.00`. |
| `b-vs-b`, `b-vs-zip` | Edge cases. | A log against itself, and against a ZIP of itself: all zero. |
| `b-vs-m` | Section 12, M; US4 scenario 4. | `MISSING_METRIC`. |
| `b-vs-r` | Section 12, R. | Two metric deltas, so two in the summary. |
| `zero-baseline` | US4 scenario 3. | Memory spill 0 to 512: `ZERO_BASELINE`. |
| `b-vs-truncated`, `truncated-vs-b` | US4 scenarios 5 and 6; CMP-10. | Inconclusive with `PARTIAL_INPUT`; `--strict` gives the first defect with its side. |
| `empty-vs-b`, `truncated-vs-two-applications`, `b-vs-missing` | US4 scenario 12; CMP-10, CMP-11. | A fatal baseline stops before the candidate; a fatal candidate wins over a partial baseline; a candidate input error. |
| `version-changed`, `version-unknown`, `input-changed`, `input-unknown` | US4 scenarios 7 and 8. | The version and input-bytes reasons. |
| `settings-changed`, `settings-same-meaning`, `settings-mb-vs-m`, `settings-malformed`, `settings-kind-differs`, `settings-null-one-side` | US4 scenario 14; CMP-07; OQ-26. | Settings compared by meaning. |
| `untimed-intervals` | CMP-04; E3. | `UNTIMED_INTERVALS` on the six wall-time deltas. |
| `fx1-3.5-vs-4.1` | V06; T007. | The FX1 plain captures: `VERSION_CHANGED` and `INPUT_BYTES_CHANGED`, hand-checked; the rest from the reducer. |
| `efficiency-input-doubled` | Slice 011 US2 scenario 1. | Doubled input with the same work: every ratio -50.00%, `INPUT_BYTES_CHANGED` kept; a `--fields efficiency_deltas` view. |
| `efficiency-more-shuffle` | Slice 011 US2 scenario 2. | Same input, twice the shuffle read: 0.60 to 1.20. |
| `efficiency-partial` | Slice 011 US2 scenario 3; EFF-10. | A partial candidate: `PARTIAL_INPUT` on every ratio, inconclusive. |
| `efficiency-zero-baseline` | Slice 011 US2 scenario 4. | A zero disk-spill ratio against a positive one: `ZERO_BASELINE`. |
| `efficiency-missing`, `efficiency-input-vanishes` | Slice 011 EFF-09. | A ratio null on one side: `MISSING_METRIC`, the other operand kept. |

## Where the numbers come from

The section 12 vectors use only the numbers in section 12, applied literally:

- Application start 100000 and end 112000 (115000 for C).
- One job, 0, submitted at 101000 and ended at 110000, naming stage 7.
- Stage 7 attempt 0, submitted at 101000 and completed at 110000.
- Eight tasks with indices and task IDs 0 to 7, all launched at 101000. Tasks 0
  to 6 finish at 102000 and task 7 at 109000, giving 1000 ms and 8000 ms.
- `Executor Run Time` equal to each duration.
- `Local Bytes Read` 60, `Remote Bytes Read` 40, and `Remote Bytes Read To
  Disk` 10 on every task.
- `Disk Bytes Spilled` 0, except 4096 on task 7.

The following choices are not in the brief. Each is stated in the vector's
`hand_derived` list:

- **Unmentioned counters are a measured zero.** Spark writes every task metric
  on every task end, so the vectors write 0 for `JVM GC Time`, `Input
  Metrics.Bytes Read`, `Shuffle Bytes Written`, `Memory Bytes Spilled`, `Peak
  Execution Memory`, and the rest, rather than leaving them out. See OQ-8.
- **Job times** match the stage's, as the brief gives none.
- **No `SparkListenerLogStart`**, so `spark_version` is null. The brief gives
  no version.
- **Task starts are included**, as Spark writes one for every task. They add
  to `coverage.records`.
- **Variant R's killed attempt** is task 8, index 7, attempt 1, speculative,
  launched at 105000 and killed at 109000 when task 7 succeeds. It reads 60
  local and 40 remote shuffle bytes (10 to disk), giving the brief's "another
  100 measured shuffle bytes", and its `Executor Run Time` is its 4000 ms
  duration, following the section 12 rule that run time equals duration.
- **Variant M** removes `Remote Bytes Read` from task 0.
- **`seven-tasks`** keeps B's shape with seven tasks; the slow task and its
  spill move to task 6.
- **`overlapping-jobs` and `half-ms-median`** use their own small numbers,
  listed in each `expected.json`. So do `stage-retry`, `huge-counters`,
  `many-stages` and `task-reasons`.
- **Damaged lines are appended as line 23** unless the vector says otherwise,
  so B's lines keep their numbers. A refused task end is for a new task 99,
  so it would change the totals if it were wrongly accepted.

The section 12 stage reads shuffle data but has no parent shuffle-map stage,
because the brief describes exactly one stage. Spark would normally show a
parent stage, perhaps skipped; the vectors do not model that.
