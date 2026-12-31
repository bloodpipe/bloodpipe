# Feature specification: findings and comparison (slice 003)

**Feature directory**: `specs/003-findings-and-diff` (the project works on `main`; no feature branch)

**Created**: 2026-12-31

**Status**: Specified, clarified, planned and broken into tasks; the owner decided escalations E1 to E5 on 31 December 2026 (E1 differs from the proposed default and is applied below); ready for `/speckit.implement` once the analyse pass is clean (tasks.md, Gate).

**Governing revision**: `docs/brief.md` revision 1.0 with every accepted change through 31 December 2026, in particular: the revised report contract after the failed U0 gate (the `settings` allowlist and `SETTINGS_CHANGED`, `diff --summary` with stage-covered time, `--fields`, self-describing help); the owner decisions on the tool survey (`docs/research/existing-tools.md`): for slice 003, busy and idle wall time from an exact union of task intervals, separate task-time ratios never stacked to 100%, richer evidence for the three findings and a `SHUFFLE_READ_TAIL` finding at Spark's documented adaptive execution thresholds, and for slice 001 the exact projection of every task counter, which this slice exposes; the split of slice 001 into 001a, 001b and 001c; and the owner decisions on this slice's escalations, **"Accepted changes, 31 December 2026 (slice 003, owner decisions on its escalations)"** at the top of `docs/brief.md`: semantic `SETTINGS_CHANGED` with both written values shown, `UNTIMED_INTERVALS`, `PARTIAL_INPUT` as a delta reason only, the `diff --summary` content, the section 5 and 6 updates (`--summary` and `--fields` for `diff`, `error.side`, the shared schema minor version) and the section 11 updates; constitution 1.3.0.

**Milestone and backlog**: M2; brief section 18, slice 003, tasks T15 to T18; `docs/plan.md` S003.

**Input**: "Specify slice 003 of Bloodpipe: T15 to T18 plus the accepted changes: `diff BASELINE CANDIDATE [--json] [--strict] [--summary] [--fields]` per section 7 (deltas, reasons, comparability including `SETTINGS_CHANGED`, `INPUT_BYTES_CHANGED`, `VERSION_CHANGED`, `SOURCE_CHANGED`, the unknown codes, partial suppression with exit 4), `diff --summary` with stage-covered time as the union of stage attempt intervals and time outside all stages, the new `analyse` fields (busy and idle time, ratios, the extra counters, richer finding evidence, `SHUFFLE_READ_TAIL`), and memory discipline for `diff` (finish and release the first store before the second; brief section 13). Inputs are whatever 001a reads. Stage matching across runs is not in 003 (slice 009)."

## Scope

Requirement IDs from the brief keep their brief numbering. Requirements this spec adds carry a prefix naming their brief section or source, continuing slice 001a's numbering where the prefix already exists (`CLI`, `TXT`, `LIM`, `PRV`, `CNT`), and new prefixes for this slice: `CMP` (brief section 7, comparison), `WT` (wall time, tool-survey capability C01), `TT` (task time, C03) and `FND` (finding evidence, C04 to C08).

The slice covers these brief IDs:

| Kind | In scope |
| --- | --- |
| Stories | US3 (diagnose a costly stage); US4 (compare two runs); US5 for FR-08 as it applies to `diff`, and AC-07's clause "a plain diff with a slower candidate still succeeds if both reports are complete". |
| Requirements | FR-04 and FR-05, extended by the tool-survey decision (FND-01 to FND-05, TT-01 to TT-03, CNT-02); WT-01 to WT-04; FR-06 and FR-07 (CMP-01 to CMP-12); FR-08 for `diff`; CLI-09 to CLI-15; TXT-04 to TXT-06; LIM-04 to LIM-07; PRV-04. |
| Acceptance | AC-05 (re-verified with the richer evidence) and AC-06. |
| Product criteria | SC-02, SC-03, SC-04, for the new fields and for `diff`. |
| Verification | V01, V03, V06 and V08 (brief section 18, slice 003 ship gate), plus the stage-attribution half of V13 for `diff` (no fabricated stage attribution on section 12's B against C). |
| Backlog | T15 (test winner selection and median, extended to the new order statistics), T16 (implement findings: the richer evidence and `SHUFFLE_READ_TAIL`), T17 (implement directional deltas), T18 (test inconclusive comparisons). |

### Permitted exclusions

The slice excludes the following, each with its basis:

| Excluded | Basis | Where it lands |
| --- | --- | --- |
| Matching stages across the two runs, and any per-stage delta. | Brief section 7 ("Do not match by name, ID, DAG position or duration in v1"); tool-survey decision, slice 009. | Slice 009. |
| `check`, its policy, `--comparable`, exit 5 and the metric limits. | Brief section 18; tool-survey decision on metric limits in `check`. | Slice 005. |
| Rolling, compressed and directory inputs, and ZIPs holding them, on either side of `diff`. | Brief section 18 slice 002; slice 003 reads what 001a reads (plain files and single-file ZIPs). | Slice 002, independently. |
| Executor core-time, idle core share, peak concurrent cores, tasks per core and `TINY_TASKS`. | Tool-survey decision, slice 007. | Slice 007. |
| SQL operator metrics. | Tool-survey decision, slice 008. | Slice 008. |
| Critical-path and ideal-parallelism estimates. | Tool-survey decision, slice 010 (a labelled model behind its own gate). | Slice 010. |
| A count of speculative attempts that won (`docs/research/existing-tools.md` recommendation 7, second half), and "average active tasks" (C02). | Not named in the accepted change of 30 December 2026 for slice 003, which lists busy and idle time, task-time ratios, richer evidence for the three findings and `SHUFFLE_READ_TAIL`. Recorded as a possible accepted change (plan, "Changes needed outside this feature"). | Owner decision. |
| The 27 further counters at stage scope, and deltas for counters and task-time ratios. | Brief section 6 keys `diff` deltas by `runtime_ms` and the metric keys; the tool survey's note to keep new fields small for agents (U0 run 2: help text was 80% of what agents read). The counters appear at application scope in each side's result. | Not planned. |
| Severity grades, cause labels ("key skew", "straggler"), savings estimates, and failing on any finding. | Tool-survey decision, Reject list; brief section 11. | Not planned. |
| SC-05 performance budgets and any performance claim. | Brief section 14; slice 004. This slice measures only the scratch and memory figures its own ceilings need. | Slice 004. |
| `tui`. | Brief section 18. | Slice 006. |

## Clarifications

### Session 2026-12-31

The specifying session answered these questions itself, as slice 001a's did, from the brief and its accepted changes, `docs/research/existing-tools.md` and its citations, `eval/results/U0-run2.md` and `U3.md`, `oracle/` (the reducer, `diffs/` and `OPEN-QUESTIONS.md`) and 001a's contracts. Each answer gives its source. **Escalated** marks a product decision for the owner: the stated default stands until the owner decides. **Oracle update** marks a reading the oracle does not yet implement; task OR1 changes it by hand before the affected golden test is trusted.

#### Findings and their evidence

- Q: Which tasks form the population of `SHUFFLE_READ_TAIL`, and how are Spark's thresholds read? → A: The winners (one successful timed attempt per task index, FR-05.1), because a winner is one partition, the unit Spark's skew rule judges, and a speculative or retried copy of a partition must not count twice. At least 10 winners are required (`docs/research/existing-tools.md` C06 and recommendation 5, which the accepted change adopts). The comparisons are strict, as Spark's documentation says "larger than" (`docs/sql-performance-tuning.md` at tag `v4.1.0`). Spark's default `256MB` is parsed with binary units (`JavaUtils.byteStringAs`, where `mb` is `ByteUnit.MiB`), so the threshold is 268,435,456 bytes. The median is brief section 11's (the mean of the two middle values), not Spark's internal upper-middle value: the accepted change adopts Spark's thresholds, and section 11 fixes how Bloodpipe computes a median. A stage with an untimed success, or with a winner that lacks either shuffle-read counter, is withheld, as `LONG_TASK_TAIL` is (FR-05.4). **Oracle update**: the reducer has no such finding.
- Q: How is the p95 in `LONG_TASK_TAIL` evidence defined? → A: The nearest-rank percentile, the ⌈0.95 × n⌉-th smallest winner duration (for n = 8, the 8th, the maximum), because it is an exact order statistic with no interpolation (`docs/research/existing-tools.md` C24: "exact order statistics yes"), and it is a value that occurred, unlike an interpolated one.
- Q: Which bytes form the "bytes ratio of the slowest task"? → A: `Input Metrics.Bytes Read` plus local and remote shuffle bytes read, per winner (C05's formula), with the median over the same winners. If any winner is unmeasured or lacks one of the three counters, the read fields are null rather than computed on a subset (brief section 11's null rule).
- Q: Which population do the spill tails use? → A: The measured attempts of the stage attempt that carry each counter, every outcome included, because spill is resource consumption (FR-05) and the `DISK_SPILL` total already covers them; its `measured_attempts` is that population's size.
- Q: How are failed and killed attempt costs summed? → A: Separately for failed and for killed attempts, never combined, so "how much did retries cost?" (C08) has an answer per outcome. Durations follow the timed rule of 001a; run time follows section 11 over the measured attempts of each set. An empty set gives null, as section 11 says "no observations means null".
- Q: Are the speculative winners or "average active tasks" in scope? → A: No. The accepted change for slice 003 lists busy and idle time, task-time ratios, richer evidence for the three findings and `SHUFFLE_READ_TAIL`; recommendation 7's "speculative winners in `tasks`" and C02's average active tasks are not in it. **Escalated** as optional additions: the default is to leave them out.

#### Wall time, task time and counters

- Q: Does the wall-time split include "job without task" and "no job"? → A: Yes. The accepted change adopts recommendation 1, which names `busy_ms`, `no_job_ms` and `job_without_task_ms`; `idle_ms` is their sum, and `stage_covered_ms` and `outside_stages_ms` are the stage-interval figures that `diff --summary` needs (001a `data-model.md`, Stage-covered time). Failed and killed attempts count as busy, because the question is whether the cluster was doing anything (C01).
- Q: What happens to a union when an interval is untimed? → A: The interval is left out, the union becomes a lower bound, and the untimed counts in `wall_time` say so. In `diff`, a wall-time delta built on such a side carries `UNTIMED_INTERVALS` (see the escalation below), as 001a's data model promised ("flags the figure as a lower bound in slice 003's diff").
- Q: Which ratios make up task time, and over what? → A: GC, fetch wait, shuffle write and CPU, each over executor run time, at application and stage scope, plus the summed scheduler delay (C03). They are shown separately and never as shares of a whole, because they overlap (GC happens inside run time). A ratio is defined only when every measured attempt in scope carried both counters, so its sample count is the scope's `samples.executor_run_ms`; no new sample field is needed.
- Q: How is the scheduler delay computed, given that Spark uses the wall clock in one branch? → A: Spark's formula (`AppStatusUtils.scala` at tag `v4.1.0`, `schedulerDelay` and `gettingResultTime`), with `Task Info.Getting Result Time` as the fetch start. Spark reads the current time only when the duration is 0, and then the delay is 0 whenever the clock is later than the fetch start; Bloodpipe gives 0 for a zero duration and never reads a clock (SC-03). `Getting Result Time` becomes an approved key of `SparkListenerTaskEnd`'s `Task Info`. **Oracle update**: the reducer neither reads nor validates it.
- Q: Are the 27 further counters exposed at stage scope? → A: No, at application scope only, with sample counts. Stage rows carry the task-time ratios, which use the counters that matter per stage. Stage-scope counters would add 54 fields to every stage row, and U0 run 2 showed agents paying for every field they read; `api` already answers per-stage counters with History Server semantics.
- Q: Does projecting the further counters change duplicate detection? → A: Yes. Brief section 10 says an exact repeat is one whose projected fields are equal; the further counters and `Getting Result Time` are now projected and stored, so a repeat that differs only in them is a `CONFLICTING_EVENT`, where 001a, which validated but did not store them, reported a duplicate. **Oracle update**: the reducer compares only the eight metrics.

#### Comparison

- Q: Which figures get a delta? → A: `runtime_ms`, the eight metric keys (brief section 6: "deltas keyed by runtime_ms and all metric keys"), and the six wall-time figures (recommendation 1: "their deltas in `diff`"). Counters and ratios do not: the counters are a separate object, not section 6 metrics, and the percentage change of a ratio is not a meaningful figure. Both sides' values stay visible in the two results.
- Q: How is a positive difference written (OQ-3)? → A: JSON keeps the oracle's reading: no plus sign, a leading `-` for a negative value (section 6 "exact base-10 strings ... signed differences"). Text mode writes `+3.00 s (+25.00%)` as AC-06 shows ("+3,000 ms and +25%"). A percentage that rounds to zero is `"0.00"`.
- Q: Does a partial side still report comparability and reasons? → A: Yes. Brief section 7 suppresses the differences, not the facts about the inputs, and `check` (section 7) asks for "all applicable reason codes". `PARTIAL_INPUT` stays a delta reason only, as brief section 7 and the oracle (`reduce.py` `diff`) have it: the status `inconclusive` and every delta's reason already say why, and putting it in `reasons` would need an accepted change.
- Q: How exactly are settings compared, given the owner's decision on E1? → A: Each allowlisted value already passed 001a's plain-value grammar, so it is a plain number, a size or a boolean, or null. A size is its integer part times Spark's binary unit (`b` 1; `k`, `kb` 2^10; `m`, `mb` 2^20; `g`, `gb` 2^30; `t`, `tb` 2^40; `p`, `pb` 2^50; case ignored), the same table `JavaUtils.byteStringAs` uses at tag `v4.1.0`, held exactly in `U128`; a boolean is `true` or `false` ignoring case; a plain number is its exact decimal value, so `16` equals `16.0`. A malformed size such as `4 g` or `4gib` is already null under 001a's grammar, so it never raises `SETTINGS_CHANGED`. `settings_changes` lists each raising setting with `before` and `after` exactly as written, in allowlist order, and is empty when none raises. **Oracle update**: the reducer has neither `SETTINGS_CHANGED` nor `settings_changes`.
- Q: Which side does an error belong to? → A: The error object gains `side` (`baseline`, `candidate`, or null for usage), an optional field under section 6's minor-version rule, because section 5's caller action ("obtain a supported export") needs to know which export. The fixed message is unchanged. An `analyse` error has no `side`.
- Q: What does `diff --summary` hold, and how is "at most about 1 KB" checked? → A: Comparability, reasons, the runtime, stage-covered and outside-stages deltas (accepted change after U0), the metric deltas whose `absolute` is non-zero or whose reason is `MISSING_METRIC`, and for each side its status, its three longest stage attempts with their finding codes, its finding count and its warning counts. This departs from the accepted change's list, which would give each side the whole `analyse --summary` content (coverage, runtime, job and task counts, totals, standout values); two such sides cannot fit "about 1 KB" (001a's single-side summary of B is already 879 bytes), so the brief is inconsistent with itself here. **Escalated** as E5: the default keeps each side to its status, longest stage attempts with finding codes, finding count and warning counts, and lets the metric deltas carry the comparison. Under `PARTIAL_INPUT` the metric deltas are omitted, since none was computed. The B against C example is 958 bytes (`contracts/examples/diff-summary-b-vs-c.json`, written by hand from brief section 12). "About 1 KB" is checked as SO-21 states: a hard ceiling of 6,144 bytes (two sides at the schema maxima can reach 4,806 bytes, above 001a's single-sided 4,096) and a median of at most 1,152 bytes over the oracle diff pairs. The allowance over 001a's 1,024-byte median is about one metric delta (100 bytes): most oracle pairs differ in no metric or one, landing between about 960 and 1,060 bytes, and `b-vs-r`, with two, near 1,150; U0 run 2's `diff --summary` reached 1,026 bytes with a shorter, array-based shape.
- Q: How does `diff --help` list each side's fields without repeating the whole `analyse` dictionary? → A: It lists `diff`'s own fields and one rule row saying that `result.baseline` and `result.candidate` hold exactly the full `analyse` result `bloodpipe analyse --help` lists; the contract test expands the rule against the schema. U0 run 2 found help text was about 80% of what agents read (`eval/results/U0-run2.md`), and the prototype's `diff --help` was half the size of its `analyse --help` by the same choice.
- Q: Are the stage rows in each side's result fixed at five? → A: Yes. Section 6 says "with five rows each" and section 5's `diff` synopsis has no `--top`, so `--top` is a usage error for `diff`.
- Q: What does "finish and release the first store" require? → A: The baseline is analysed to the end, frozen into a bounded result (five stage rows, at most 50 findings and 50 warning groups, the summary rows and the comparison inputs), and its task store and scratch directory are deleted before the candidate path is opened (brief section 13). Each side then has the whole 4 GiB scratch budget and every count ceiling in turn. A baseline that is fatal stops the run before the candidate is opened (section 5, "baseline before candidate").

#### Escalated to the owner, and decided

The owner decided all five on 31 December 2026 (brief, "Accepted changes, 31 December 2026 (slice 003, owner decisions on its escalations)"). Each item states the question, the proposed default and the decision this feature implements:

- **E1 · `SETTINGS_CHANGED` when one side's value is null.** Default: raise it only when both values are non-null and differ byte for byte, by analogy with `VERSION_CHANGED` ("different known Spark versions"); a null on either side raises nothing, and no new `SETTINGS_UNKNOWN` code is added because the brief names none. Byte comparison is conservative: `4g` against `4096m` is reported as changed although Spark reads both as 4 GiB, because converting sizes needs each property's default unit. Alternatives: treat null against a value as changed; or normalise sizes and booleans before comparing. The choice matters to slice 005, where `--comparable` "cannot override detected changes". **Decision (differs from the default)**: compare by meaning. Both values must be non-null; a null on either side never raises it. Two sizes compare as bytes in Spark's binary units (`4g` equals `4096m`, `512mb` equals `512m`); two booleans compare ignoring case (`true` equals `TRUE`); two plain numbers compare by exact decimal value (`0.5` equals `0.50`). This spec reads the decision as also covering two values of different kinds (a plain number against a size): they differ, because a bare number's unit depends on the property's default, which Bloodpipe does not read; the brief does not state this case, and the oracle records it as a reading (T007). The brief's "the delta shows both values as written" is realised as `settings_changes` in the full `diff` result, a list of each setting that raised it with both written values (CMP-07), because settings have no numeric delta in `deltas`; brief section 6's `diff` row should list this key.
- **E2 · Schema version shared with slice 002.** Default: this slice's documents carry `schema_version` `"1.1"`. Slice 002 is being specified in parallel and may also add optional fields. Whichever of 002 and 003 merges second takes the next minor version and republishes the schema with both sets of additions; the owner or orchestrator assigns the number at merge. **Decision**: as proposed.
- **E3 · The `UNTIMED_INTERVALS` delta reason.** Brief section 7 names `ZERO_BASELINE`, `MISSING_METRIC` and `PARTIAL_INPUT` and says "a defined difference with no caveat has null reason". Default: a wall-time delta whose union is a lower bound on either side carries `UNTIMED_INTERVALS`, keeping its numbers, so the caveat is visible (constitution IV). It arises only for complete logs holding an untimed stage attempt, task attempt or job. The brief's accepted change of 31 December 2026 records the code; the section 7 body is still to be updated (plan item 1). Alternative: no reason code, relying on the untimed counts inside each side's `wall_time`. **Decision**: accepted; the code joins section 7's reasons.
- **E4 · Speculative winners and average active tasks.** Default: out of scope (see Findings above). **Decision**: out of scope for slice 003.
- **E5 · What each side of `diff --summary` holds.** The accepted change after U0 lists, for `analyse --summary` and `diff --summary` alike, status, coverage, runtime, job and task counts, totals, the three longest stage attempts with their non-zero standout values, findings and warning counts, at "about 1 KB". Two sides of that content are about 1.8 KB before any delta. Default: each side holds its status, longest stage attempts with finding codes, finding count and warning counts (958 bytes for B against C). Alternative: each side holds the full `analyse --summary` result, and "about 1 KB" is dropped for `diff`. **Decision**: as proposed, with the hard limit of 6,144 bytes and the median target of 1,152.

The decisions are recorded as the dated accepted change above, which this spec's governing revision cites, so the constitution's "Accepted changes come first" is met and the implement gate no longer waits on them (tasks.md, Gate).

## User scenarios and testing *(mandatory)*

### User story 3: diagnose a costly stage (priority P1), brief US3

A data engineer has found the longest stage attempt with `analyse` and needs to know what made it costly without fetching every task. The report now says how much of the application's wall time had any task running, how task time divided between GC, shuffle fetch wait, shuffle write and CPU as separate ratios, the full task-counter totals, and for each finding the evidence a reviewer needs: how far the slowest task sits from the median and whether it also read more data, how spill was spread across tasks, how much time failed and killed attempts cost, and whether one task read an outsized share of shuffle data by Spark's own skew thresholds.

**Why this priority**: Brief FR-04 and FR-05 are P1, and the tool-survey decision places these capabilities in this slice. They are the cross-stage aggregates and interval unions that one Bloodpipe call answers where an agent would otherwise need a History Server call per stage (`docs/research/existing-tools.md`, section 4).

**Independent test**: Run `analyse --json` on the section 12 vectors and on the new oracle vectors of this slice, and compare every byte with the hand-written expectations under `oracle/vectors/`.

**Acceptance scenarios**:

1. **Given** section 12 baseline B, **When** I run `bloodpipe analyse B --json`, **Then** `LONG_TASK_TAIL` carries its section 11 evidence unchanged (`duration_samples` 8, `median_ms` `"1000"`, `max_ms` `"8000"`, `ratio` `"8.00"`, `slowest_task_id` `"7"`) followed by `drag_ms` `"7000"`, `p95_ms` `"8000"`, `slowest_read_bytes` `"100"`, `median_read_bytes` `"100"` and `read_ratio` `"1.00"` (AC-05, FND-01).
2. **Given** baseline B, **When** I analyse it, **Then** `DISK_SPILL` carries `disk_spill_bytes` `"4096"` and `measured_attempts` 8, followed by `memory_spill_bytes` `"0"`, `max_task_disk_spill_bytes` `"4096"`, `median_task_disk_spill_bytes` `"0"`, `max_task_memory_spill_bytes` `"0"` and `median_task_memory_spill_bytes` `"0"` (FND-02).
3. **Given** baseline B, **When** I analyse it, **Then** `wall_time` gives `stage_covered_ms` `"9000"`, `outside_stages_ms` `"3000"`, `busy_ms` `"8000"`, `idle_ms` `"4000"`, `job_without_task_ms` `"1000"` and `no_job_ms` `"3000"`, with no untimed intervals, and `busy_ms + job_without_task_ms + no_job_ms` equals `runtime_ms` (WT-01 to WT-03).
4. **Given** candidate C, **When** I analyse it, **Then** only `outside_stages_ms` (`"6000"`), `idle_ms` (`"7000"`) and `no_job_ms` (`"6000"`) differ from B's wall time, so the extra 3000 ms is visibly outside every stage and every task (brief section 12).
5. **Given** baseline B, **When** I analyse it, **Then** `task_time` at application scope and in the stage row gives `gc_ratio`, `fetch_wait_ratio`, `shuffle_write_ratio` and `cpu_ratio` all `"0.00"` and `scheduler_delay_ms` `"0"`, and `counters` gives `shuffle_remote_blocks_fetched` `"8"`, `shuffle_local_blocks_fetched` `"8"` and `shuffle_remote_bytes_read_to_disk` `"80"`, and every other counter `"0"`, each with 8 samples (TT-01, CNT-02).
6. **Given** a stage attempt with at least ten winning attempts, all measuring shuffle read, whose largest shuffle read is above both 5 times the median and 268,435,456 bytes (256 MiB), **When** I analyse it, **Then** a `SHUFFLE_READ_TAIL` finding names the stage attempt with `readers`, `median_shuffle_read_bytes`, `max_shuffle_read_bytes`, `ratio` and `largest_task_id`; at exactly 5 times the median, at exactly 268,435,456 bytes, or with nine winners, no finding appears (FND-04).
7. **Given** a stage attempt with failed and killed attempts, **When** I analyse it, **Then** `FAILED_ATTEMPTS` carries `failed_count` and `total_attempts` followed by `killed_count`, `failed_duration_ms`, `failed_executor_run_ms`, `killed_duration_ms` and `killed_executor_run_ms`, summed exactly over the distinct terminal attempts (FND-03).
8. **Given** the seven-task vector, **When** I analyse it, **Then** no `LONG_TASK_TAIL` appears, as in slice 001a (AC-05).
9. **Given** variant R, **When** I analyse it, **Then** the killed speculative attempt is included in the counters, the task-time sums and the task intervals behind `busy_ms`, and never in the duration population, the median, the p95 or the read-bytes median (AC-05, FR-05).
10. **Given** a log whose task ends carry non-zero `JVM GC Time`, `Fetch Wait Time`, `Shuffle Write Time` and `Executor CPU Time`, **When** I analyse it, **Then** each ratio equals the hand-calculated exact quotient rounded half away from zero to two places, nanosecond counters divided by 1,000,000 only inside the exact quotient, and the four ratios are never adjusted to sum to anything (TT-01, TT-02).
11. **Given** a Spark 3.5.10 log, which has no `Peak On Heap Execution Memory` or `Peak Off Heap Execution Memory`, **When** I analyse it, **Then** those two counters are null with 0 samples, and the report stays complete (CNT-02; brief section 11).

---

### User story 4: compare two runs (priority P1), brief US4

A pipeline author has two logs of the same pipeline and runs `bloodpipe diff BASELINE CANDIDATE`. They see, for runtime, every section 6 metric and the wall-time split, the baseline value, the candidate value, the signed difference and the percentage, with a reason whenever a figure is missing, undefined or a bound. They see whether the two runs can be compared at all: comparability starts unverified, and a changed input size, Spark version, source family or allowlisted setting marks it changed. Each run's own ranking and findings stand side by side, and nothing links a stage of one run to a stage of the other. If either log is incomplete, no difference is computed.

**Why this priority**: Brief US4 is P1 and the brief's first proof is a comparison of two logs from the same pipeline. Gate U0's task T04 showed agents attribute a slowdown correctly from stage-covered time and time outside stages (`eval/results/U0-run2.md`).

**Independent test**: Run `diff --json` on each pair in `oracle/diffs/` and compare every byte with the hand-written expectation; run the text and summary views and compare them with their hand-written goldens.

**Acceptance scenarios**:

1. **Given** baseline B and candidate C (AC-06), **When** I run `bloodpipe diff B C --json`, **Then** the status is `complete`, the exit code is 0, `deltas.runtime_ms` is `{"before":"12000","after":"15000","absolute":"3000","percent":"25.00","reason":null}`, every metric delta has `absolute` `"0"`, comparability is `unverified` with reasons `VERSION_UNKNOWN` and `WORKLOAD_UNVERIFIED`, and `outside_stages_ms` changes by `"3000"` (`"100.00"`) while `stage_covered_ms` and `busy_ms` change by `"0"`.
2. **Given** C as baseline and B as candidate, **When** I diff them, **Then** `deltas.runtime_ms.absolute` is `"-3000"` and `percent` is `"-20.00"`.
3. **Given** a baseline whose `memory_spill_bytes` is `"0"` and a candidate whose total is `"512"`, **When** I diff them, **Then** that delta is `{"before":"0","after":"512","absolute":"512","percent":null,"reason":"ZERO_BASELINE"}` (AC-06).
4. **Given** baseline B and variant M (AC-06), **When** I diff them, **Then** `deltas.shuffle_read_bytes` is `{"before":"800","after":null,"absolute":null,"percent":null,"reason":"MISSING_METRIC"}`, every other delta is defined, and the status is `complete`.
5. **Given** baseline B and a candidate whose last record is truncated (AC-06, T18), **When** I diff them, **Then** the status is `inconclusive`, the exit code is 4, every delta keeps its `before` and `after` with null `absolute` and `percent` and reason `PARTIAL_INPUT`, `reasons` holds only comparability codes, and the candidate's warnings appear with side `candidate`.
6. **Given** the same pair with `--strict`, **When** I diff them, **Then** the status is `error`, the error code is `TRUNCATED_RECORD` with side `candidate`, there is no result, and the exit code is 3.
7. **Given** two logs whose valid Spark versions differ, or whose measured `input_bytes` totals differ, or where an allowlisted setting has non-null values that differ in meaning on each side, **When** I diff them, **Then** comparability is `changed` and `reasons` holds `VERSION_CHANGED`, `INPUT_BYTES_CHANGED` or `SETTINGS_CHANGED` respectively, beside `WORKLOAD_UNVERIFIED`; the deltas are still computed and the status is still `complete`; for settings, `settings_changes` names each differing setting with both values as written (FR-07).
8. **Given** a pair where one side has no Spark version, or no measured `input_bytes` total, **When** I diff them, **Then** `reasons` holds `VERSION_UNKNOWN` or `INPUT_UNKNOWN`, and comparability is unchanged by it (brief section 7).
9. **Given** two logs that both contain a stage 7 attempt 0, **When** I diff them, **Then** the output carries each run's own top five stage rows inside `result.baseline` and `result.candidate`, and no field, line or delta relates a baseline stage to a candidate stage (AC-06; brief section 7).
10. **Given** B and C, **When** I run `diff --summary --json`, **Then** stdout is exactly `contracts/examples/diff-summary-b-vs-c.json`: comparability, reasons, the runtime, stage-covered and outside-stages changes, no metric deltas (all are zero), and for each side its status, its longest stage attempt with its finding codes, its finding count and its warning counts.
11. **Given** B and C in text mode, **When** I run `bloodpipe diff B C`, **Then** the text states the runtime change as `+3.00 s (+25.00%)`, the stage-covered change as `0 ms (0.00%)` and the outside-stages change as `+3.00 s (+100.00%)`, lists each run's stage attempts under its own heading with the fixed note that stage IDs are not matched across runs, and attributes nothing to stage 7 (brief section 12; V13).
12. **Given** a baseline that ends with `NO_USABLE_EVENTS`, **When** I diff it against any candidate, **Then** the status is `error` with that code and side `baseline`, exit 3, and the candidate is never opened; **Given** a partial baseline and a candidate that ends with `MULTIPLE_APPLICATIONS`, **Then** the error is the candidate's, exit 3, because a fatal failure takes precedence over a previously observed partial condition (brief section 5).
13. **Given** a slower but complete candidate, **When** I run a plain `diff`, **Then** the exit code is 0 (brief AC-07).
14. **Given** two logs whose `spark.executor.memory` is `4g` and `4096m`, whose `spark.driver.memory` is `512mb` and `512m`, or whose `spark.speculation` is `true` and `TRUE`, **When** I diff them, **Then** no `SETTINGS_CHANGED` is raised and `settings_changes` is empty; **Given** `4g` against a malformed `4 g` (null under 001a's grammar), **Then** nothing is raised either; **Given** `4g` against `8g`, **Then** `SETTINGS_CHANGED` is raised and `settings_changes` holds `{"setting":"spark.executor.memory","before":"4g","after":"8g"}` (CMP-07; brief accepted change of 31 December 2026).

---

### User story 5: use `diff` in an agent or CI job (priority P2), brief US5, FR-08 only

A coding agent runs `bloodpipe diff --json`, `--summary` or `--fields`, reads the help to find the fields it needs, and relies on the exit code and a versioned, deterministic document. FR-09 and `check` are not part of this slice.

**Why this priority**: The JSON contract and exit codes are what slice 005's `check` and the U1 evaluation consume.

**Independent test**: Validate every `diff` document and error the test suite produces against the published JSON Schema 2020-12; run each pair under different locales, time zones and terminal widths and compare bytes; check each exit code of the section 5 table that `diff` can produce; compare `diff --help` with `contracts/fields.md`.

**Acceptance scenarios**:

1. **Given** any oracle diff pair, **When** I run `diff --json` under `LC_ALL=C` and a UTF-8 locale, the time zones `UTC` and `Asia/Kolkata`, terminal widths 40 and 200, and with stdout redirected or on a terminal, **Then** every run's stdout is byte-identical (SC-03).
2. **Given** any `diff` document or error this slice can produce, **When** I validate it against the published schema, **Then** it validates, and the schema rejects a document with a missing envelope key, an unknown status or a `command` other than `analyse` or `diff`.
3. **Given** `diff --json` with one path, three paths, `--top 3`, `--summary --fields deltas`, `--fields nope` or `--fields deltas` without `--json`, **When** I run it, **Then** the exit code is 2 before any file is opened, with the `USAGE` envelope when `--json` is recognised.
4. **Given** `bloodpipe diff B C --json --fields reasons,comparability`, **When** I run it, **Then** `result` holds only `comparability` then `reasons`, in full-result order, in the normal envelope.
5. **Given** `bloodpipe diff --help`, **When** an agent reads it, **Then** it finds every field of the full and summary `diff` views with its type, unit and meaning, matching `contracts/fields.md` line for line, and the rule that each side's result has exactly the fields `bloodpipe analyse --help` lists.
6. **Given** two inputs that each need 60% of a lowered scratch budget, **When** I diff them, **Then** the diff completes, because the baseline's store and scratch directory are released before the candidate is opened (brief section 13; LIM-05).
7. **Given** a diff interrupted by SIGINT or SIGTERM during either side, **When** the signal arrives, **Then** no stdout document is written, no `bloodpipe-*` scratch directory remains, and the exit code is 130.

---

### Edge cases

- A diff of a log against itself gives every `absolute` `"0"`, every `percent` `"0.00"` or, for a zero baseline, null (with `ZERO_BASELINE`, or `UNTIMED_INTERVALS` for a wall-time key whose side has untimed intervals), comparability `unverified`, and exit 0.
- A diff of a plain log against a ZIP holding the same log gives the same `deltas`, comparability and reasons as diffing the plain log against itself.
- A side whose `runtime_ms` is null is already partial (001a), so its comparison is suppressed with `PARTIAL_INPUT`.
- A percentage that rounds to zero from a negative difference is written `"0.00"`, never `"-0.00"`.
- A wall-time figure built from intervals where some interval is untimed is inexact (a lower bound for the stage and task unions, an upper bound for `outside_stages_ms`, `idle_ms` and `no_job_ms`, and of unknown direction for `job_without_task_ms`): its delta keeps its numbers and carries `UNTIMED_INTERVALS` (CMP-04).
- A task interval or stage interval that starts before the application start or ends after the application end is clipped to the application window; an interval wholly outside it contributes nothing.
- Overlapping stage attempts, overlapping tasks and overlapping jobs are counted once in every union (AC-02).
- A failed or killed attempt counts towards `busy_ms`, the counters and the task-time ratios, never towards the duration population, the p95, the read-bytes median or `SHUFFLE_READ_TAIL` (FR-05).
- A stage attempt with an untimed successful attempt withholds `SHUFFLE_READ_TAIL`, as it already withholds `LONG_TASK_TAIL` (FR-05.4).
- A median of an even population of bytes can be a half byte; it is written with `.5`, as a half-millisecond median is.
- A `SHUFFLE_READ_TAIL` stage whose median shuffle read is 0 still fires when the largest read is above 268,435,456 bytes, as Spark's rule does; its `ratio` is null.
- A task end that repeats an earlier one except for one of the 27 further counters or `Getting Result Time` is a `CONFLICTING_EVENT`, not a `DUPLICATE_EVENT`, because those values are now projected (slice 001a compared only the stored fields).
- A `Getting Result Time` that is not a non-negative 64-bit integer makes the task end an invalid record.
- A scheduler delay whose formula is negative for an attempt counts as 0 for that attempt, as Spark's does; an attempt with zero duration contributes 0.
- An error on the baseline side stops the run before the candidate is opened; the error object says which side failed.

## Requirements *(mandatory)*

### Functional requirements

#### Command line (brief section 5)

- **CLI-09**: The binary MUST accept `bloodpipe diff --help` and `bloodpipe diff [--json] [--strict] [--summary | --fields NAMES] [--] BASELINE CANDIDATE`, with options before, between or after the two paths, and `--` ending option parsing. `diff` MUST no longer be listed as unavailable; `check` and `tui` stay unavailable (CLI-04).
- **CLI-10**: `diff` MUST take exactly two paths, the first being the baseline. A missing or third path, an unknown option, `--top` (the stage rows are fixed at five per side), a repeated option, `--summary` with `--fields`, and `--fields` without `--json` MUST exit 2.
- **CLI-11**: Bloodpipe MUST validate the whole `diff` command line before opening either file (brief section 5, "evaluate syntax before I/O").
- **CLI-12**: JSON mode MUST be recognised for `diff` errors when `--json` precedes any `--`; a usage error then prints the `USAGE` envelope with `command` `diff` and exit 2.
- **CLI-13**: `--summary` MUST replace the `diff` result with the summary view of `contracts/fields.md`, leave `warnings` empty with `warnings_omitted` counting every group, and keep the whole JSON document within 6,144 bytes.
- **CLI-14**: `--fields NAMES` MUST emit only the named top-level `diff` result keys (`baseline`, `candidate`, `comparability`, `reasons`, `settings_changes`, `deltas`) with their full values, in full-result order, in the normal envelope; unknown, repeated, empty or nested names MUST exit 2. `analyse --fields` MUST also accept this slice's new result keys.
- **CLI-15**: `diff --help` MUST list every field of the full and summary `diff` views with its path, type, unit and meaning, as `contracts/fields.md` does, and state that `result.baseline` and `result.candidate` each hold exactly the full `analyse` result that `bloodpipe analyse --help` lists. `analyse --help` MUST list this slice's new fields.

#### Comparison (brief section 7; FR-06, FR-07)

- **FR-06**: Bloodpipe MUST show directional deltas for the supported application figures and preserve both underlying values (brief FR-06).
- **FR-07**: Bloodpipe MUST expose uncertainty when input size, execution environment or stage identity differs (brief FR-07).
- **CMP-01**: The `diff` result MUST hold, in this order, `baseline` and `candidate` (each side's full `analyse` result with at most five stage rows), `comparability`, `reasons`, `settings_changes` and `deltas`.
- **CMP-02**: `deltas` MUST be keyed, in this order, by `runtime_ms`, the eight metric keys of brief section 6, and the six wall-time keys `stage_covered_ms`, `outside_stages_ms`, `busy_ms`, `idle_ms`, `job_without_task_ms` and `no_job_ms`. Each delta MUST hold `before`, `after`, `absolute`, `percent` and `reason`.
- **CMP-03**: `absolute` MUST be candidate minus baseline as an exact signed base-10 string, with a leading `-` when negative and no sign otherwise. With a positive baseline, `percent` MUST be 100 times `absolute` divided by the baseline, rounded half away from zero to two places, never `-0.00`. With a zero baseline, `percent` MUST be null.
- **CMP-04**: A delta's `reason` MUST be the first that applies of: `PARTIAL_INPUT` (either side partial; `absolute` and `percent` null), `MISSING_METRIC` (either operand null; `absolute` and `percent` null), `UNTIMED_INTERVALS` (a wall-time key where either side has an untimed stage attempt, task attempt or job that its union could not include; the numbers are kept), `ZERO_BASELINE` (baseline 0); otherwise null.
- **CMP-05**: `comparability` MUST start as `unverified` and become `changed` when `reasons` holds any of `INPUT_BYTES_CHANGED`, `VERSION_CHANGED`, `SOURCE_CHANGED` or `SETTINGS_CHANGED`.
- **CMP-06**: `reasons` MUST hold, sorted in byte order without repeats: `WORKLOAD_UNVERIFIED` always; `INPUT_BYTES_CHANGED` when both `metrics.input_bytes` are non-null and differ; `INPUT_UNKNOWN` when either is null; `VERSION_CHANGED` when both `source.spark_version` values are non-null and differ; `VERSION_UNKNOWN` when either is null; `SOURCE_CHANGED` when the `source.family` values differ; and `SETTINGS_CHANGED` per CMP-07. `PARTIAL_INPUT` is never in `reasons`; it appears only as a delta reason (CMP-04).
- **CMP-07**: `SETTINGS_CHANGED` MUST be raised when, for at least one of the eleven allowlisted settings, both sides' values are non-null and differ in meaning: two sizes compare as exact byte counts in Spark's binary units, two booleans ignoring case, two plain numbers by exact decimal value, and values of different kinds always differ. A setting that is null on either side MUST NOT raise it. The full result MUST list each raising setting in `settings_changes` with `setting`, `before` and `after`, the values exactly as written, in allowlist order (brief accepted change of 31 December 2026, E1).
- **CMP-08**: When either side is partial, the status MUST be `inconclusive` and the exit code 4; comparability and `reasons` MUST still be reported, and both results MUST still be shown.
- **CMP-09**: Stage IDs MUST NOT be matched across runs: no output may relate a baseline stage row or finding to a candidate one, and text mode MUST say so beside the two rankings.
- **CMP-10**: Bloodpipe MUST analyse the baseline completely before opening the candidate. A fatal error on the baseline MUST end the run with that error and side `baseline` without opening the candidate; a fatal error on the candidate MUST win over a partial baseline. With `--strict`, the first partial-marking defect of the baseline, in 001a's detection order, and otherwise of the candidate, MUST end the run with that defect's code and its side, exit 3.
- **CMP-11**: Every `diff` error MUST use the envelope with a null result, no warnings, and an error object holding `code`, the registry's fixed `message`, and `side` (`baseline` or `candidate` for an error raised while reading that input, null for a usage error or an internal error outside either side).
- **CMP-12**: The warnings of both sides MUST be grouped by side and code, with each group's first location within its own input, sorted by side (`baseline` before `candidate`) then code, the first 50 groups shown and `warnings_omitted` counting the rest.

#### Wall time (tool-survey capability C01)

- **WT-01**: The `analyse` result MUST carry `wall_time` with, in this order, `stage_covered_ms`, `outside_stages_ms`, `busy_ms`, `idle_ms`, `job_without_task_ms`, `no_job_ms`, `untimed_stage_attempts`, `untimed_task_attempts` and `untimed_jobs`.
- **WT-02**: Within the application window [application start, application end], `stage_covered_ms` MUST be the length of the union of every timed stage attempt's [submission, completion]; `busy_ms` the length of the union of every timed distinct terminal task attempt's [launch, finish], whatever its outcome; `job_without_task_ms` the length of the union of every timed job's [submission, completion] less the part covered by tasks; `outside_stages_ms`, `idle_ms` and `no_job_ms` the rest of `runtime_ms` outside the stage union, the task union, and the union of jobs and tasks respectively. Every interval MUST be clipped to the window, and every union computed exactly; no duration is ever summed.
- **WT-03**: The six millisecond values MUST be null when `runtime_ms` is null. `busy_ms + job_without_task_ms + no_job_ms` and `busy_ms + idle_ms` MUST each equal `runtime_ms`.
- **WT-04**: `untimed_stage_attempts`, `untimed_task_attempts` and `untimed_jobs` MUST count the stage attempts with a null `duration_ms`, the distinct terminal task attempts that are not timed, and the jobs without both a submission and a completion time no earlier than it, so a reader knows when a union is inexact.

#### Task time (tool-survey capability C03; FR-05)

- **TT-01**: The `analyse` result and every stage row MUST carry `task_time` with, in this order, `gc_ratio`, `fetch_wait_ratio`, `shuffle_write_ratio`, `cpu_ratio` and `scheduler_delay_ms`. Each ratio's denominator MUST be the same scope's `metrics.executor_run_ms`: `JVM GC Time`, `Fetch Wait Time`, `Shuffle Write Time` (nanoseconds) and `Executor CPU Time` (nanoseconds) summed over the measured attempts, the nanosecond sums divided by 1,000,000 inside the exact quotient, rounded half away from zero to two places once.
- **TT-02**: A ratio MUST be null unless its numerator and the denominator are both non-null under brief section 11's rule (every measured attempt in scope carried the counter, and at least one did) and the denominator is above 0. The ratios MUST NOT be scaled, normalised or presented as parts of a whole.
- **TT-03**: `scheduler_delay_ms` MUST be the exact sum, over measured attempts, of Spark's scheduler delay: the larger of 0 and duration minus `Executor Run Time`, `Executor Deserialize Time`, `Result Serialization Time` and the getting-result time, where the getting-result time is finish minus `Task Info.Getting Result Time` when that is above 0, and 0 otherwise; an attempt with zero duration contributes 0. It MUST be null unless every measured attempt in scope is timed and carries those three counters and `Getting Result Time`, and at least one is measured.

#### Counters (tool-survey capability C02; slice 001a CNT-01)

- **CNT-02**: The `analyse` result MUST carry `counters`, the 27 further `Task Metrics` counters that 001a projects (`data-model.md` Counters), at application scope only, each summed over measured attempts except the two peak memories, which are maxima, under brief section 11's null rule; and `counter_samples`, each counter's sample count. Their values MUST be exact, nanosecond counters included.

#### Finding evidence (tool-survey capabilities C04 to C08; FR-04)

- **FR-04**: Bloodpipe MUST rank timed attempts and attach quantified findings (brief FR-04): the three section 11 findings with their section 11 evidence first and this slice's evidence after it, plus `SHUFFLE_READ_TAIL`, sorted and capped as in 001a.
- **FND-01**: `LONG_TASK_TAIL` evidence MUST add, after `slowest_task_id`: `drag_ms` (maximum minus median, exact, possibly ending in `.5`), `p95_ms` (the nearest-rank 95th percentile of the winner durations: the ⌈0.95 × n⌉-th smallest), and, from each winner's read bytes (`Input Metrics.Bytes Read` plus local and remote shuffle bytes read), `slowest_read_bytes` (the slowest winner's), `median_read_bytes` (exact, possibly ending in `.5`) and `read_ratio` (`slowest_read_bytes / median_read_bytes`, two places). The three read fields MUST be null when any winner lacks one of the three counters or is unmeasured; `read_ratio` MUST also be null when the median is 0. No cause label may appear.
- **FND-02**: `DISK_SPILL` evidence MUST add, after `measured_attempts`: the stage attempt's `memory_spill_bytes` total, and over the measured attempts carrying each counter, `max_task_disk_spill_bytes`, `median_task_disk_spill_bytes`, `max_task_memory_spill_bytes` and `median_task_memory_spill_bytes`, medians exact and possibly ending in `.5`; the three memory fields MUST be null when the stage's memory spill total is null.
- **FND-03**: `FAILED_ATTEMPTS` evidence MUST add, after `total_attempts`: `killed_count`; `failed_duration_ms` and `killed_duration_ms`, the summed durations of the failed and of the killed distinct terminal attempts, null when the set is empty or any attempt in it is untimed; and `failed_executor_run_ms` and `killed_executor_run_ms`, the summed `Executor Run Time` over the measured attempts of each set, null when none is measured or a measured one lacks the counter. The trigger stays `failed_count` at least 1.
- **FND-04**: `SHUFFLE_READ_TAIL` MUST be raised for a stage attempt with no untimed success, at least 10 winners, every winner measuring shuffle read, and a largest winner shuffle read strictly greater than 5 times the exact median of the winners' shuffle reads and strictly greater than 268,435,456 bytes, Spark's `spark.sql.adaptive.skewJoin.skewedPartitionFactor` and `skewedPartitionThresholdInBytes` defaults. Its evidence MUST be `readers` (the winners), `median_shuffle_read_bytes`, `max_shuffle_read_bytes`, `ratio` (two places, null when the median is 0) and `largest_task_id` (ties to the lowest task ID).
- **FND-05**: The finding codes MUST sort in byte order (`DISK_SPILL`, `FAILED_ATTEMPTS`, `LONG_TASK_TAIL`, `SHUFFLE_READ_TAIL`) within a stage attempt, count towards the 50-finding cap, and appear in `--summary`'s per-stage codes and `finding_counts`.

#### Duration evidence (FR-05; T15)

- **FR-05**: Bloodpipe MUST keep workload resource consumption separate from the successful task duration distribution (brief FR-05): counters, task-time ratios, `busy_ms`, spill evidence and failed-attempt costs cover every distinct terminal attempt (or every measured one), while the median, the p95, the read-bytes median and `SHUFFLE_READ_TAIL` cover the winner population only.
- **FR-05.5**: Every median of this slice MUST follow brief section 11's definition (the mean of the two middle values for an even count), held exactly, and every maximum and p95 MUST come from the same population as its median.

#### JSON and exit codes (FR-08 for `diff`)

- **FR-08.8**: Every document this build emits, `analyse` and `diff`, MUST carry `schema_version` `"1.1"`, a minor version adding only optional fields to 1.0 (brief section 6); the project MUST publish the 1.1 schema beside the 1.0 one, covering both commands and every error variant, with fixtures.
- **FR-08.9**: `diff` MUST map outcomes to exit codes per brief section 5: 0 complete, 2 usage, 3 input unavailable, unsupported, ambiguous, strict rejection or no usable events on either side, 4 inconclusive, 6 resource ceiling or overflow on either side, 1 internal or output failure, 130 interrupt.
- **FR-08.10**: The same inputs, flags and build MUST produce byte-identical `diff` JSON regardless of terminal width, locale, time zone, or whether stdout is a terminal, and the document MUST be buffered until both sides are finished.

#### Text mode (brief section 5)

- **TXT-04**: `analyse` text mode MUST add the wall-time split after the wall time line, the application task-time line after the resource metrics, a task-time line in each stage block, and the new evidence in each finding's fixed sentence; the counters stay JSON-only.
- **TXT-05**: `diff` text mode MUST present, in order: the comparability line, its reasons, the settings that changed, each side's coverage line, the runtime, metric and wall-time deltas with signs (`+3.00 s (+25.00%)`), the baseline's stage attempts and the candidate's under separate headings with the note that stage IDs are not matched across runs, each side's findings, and each side's warnings.
- **TXT-06**: Text mode MUST follow 001a's TXT-02 and TXT-03 formats and emit no colour or other control sequence, and a positive difference MUST carry `+` in text only.

#### Resource limits and memory (brief section 13)

- **LIM-04**: Every new figure (unions, sums, medians, p95, ratios, deltas, signed intermediate values) MUST use checked arithmetic, and an overflow MUST end the run with `ARITHMETIC_OVERFLOW`, exit 6.
- **LIM-05**: For `diff`, Bloodpipe MUST finish the baseline, keep only its bounded frozen result, and release its store and remove its scratch directory before opening the candidate; at most one task store and one scratch directory MUST exist at any moment (brief section 13).
- **LIM-06**: Every ceiling of 001a (LIM-01) MUST apply to each side of a `diff` separately, and the 4 GiB scratch budget MUST apply to each side in turn.
- **LIM-07**: Every new sorted pass and in-memory structure MUST be bounded under LIM-01's ceilings, and the scratch high-water mark at 10 million task ends plus 10 million task starts, with counter values drawn from the FX1 4.1.4 plain capture, MUST be measured and stay within 4 GiB, or the slice MUST stop and record a decision against ADR 0004 before it ships.

#### Privacy (brief section 13)

- **PRV-04**: `diff` output MUST obey 001a's PRV-01 for both inputs: no path, file name or archive member name of either side, and only numbers, registry codes, fixed labels, validated Spark versions and allowlisted setting values.

### Key entities *(include if feature involves data)*

- **Comparison report**: the section 6 envelope with `command` `diff`, holding both sides' results, comparability, reasons, settings changes and deltas.
- **Delta**: one compared figure: before, after, signed absolute, percent and reason.
- **Comparability**: `unverified` or `changed`, with the sorted reason codes that set it.
- **Setting change**: one allowlisted setting whose values differ in meaning, with both values as written.
- **Frozen side**: the bounded result of one input kept while the other is read: its full result with five stage rows, its summary rows, its warning tally and its wall-time and comparability inputs.
- **Wall time**: the exact interval unions of one application and their untimed counts.
- **Task time**: separate ratios of GC, fetch wait, shuffle write and CPU time to executor run time, and the summed scheduler delay, at application and stage scope.
- **Counters**: the 27 further task counters with their sample counts.
- **Finding evidence**: the section 11 fields followed by this slice's quantified additions; a new finding, `SHUFFLE_READ_TAIL`.
- **Side summary**: one side of `diff --summary`: status, longest stage attempts with their finding codes, finding count and warning counts.

## Success criteria *(mandatory)*

### Measurable outcomes

- **SC-02**: Every new `analyse` field, every finding's evidence, and every `diff` delta, reason and comparability equals the hand-written value in `oracle/vectors/` or `oracle/diffs/` and the reference reducer's value on the FX1 plain captures, for 100% of fields.
- **SC-03**: For every oracle diff pair and every vector, the `analyse` and `diff` JSON is byte-identical across two locales, two time zones, two terminal widths, and terminal versus redirected stdout.
- **SC-04**: For every pair with a partial side, the status is `inconclusive`, never `complete`, every difference is null with `PARTIAL_INPUT`, and the exit code is 4.
- **SO-20**: On section 12's B against C, the JSON and text both put the 3,000 ms increase outside every stage (`outside_stages_ms` +3000, `stage_covered_ms` +0, `busy_ms` +0), and no output line or field links the increase to stage 7 (brief section 12; V13).
- **SO-21**: Every `diff --summary` document is at most 6,144 bytes, including constructed worst cases at the schema maxima for a complete and an inconclusive comparison; B against C is exactly the hand-written example; the median over the oracle diff pairs' non-error summaries is at most 1,152 bytes, and every size is recorded in the test output.
- **SO-22**: 100% of `analyse` and `diff` documents and error fixtures produced by the test suite validate against the published 1.1 schema; every field `analyse --help` and `diff --help` list exists in the schema and every schema field is listed.
- **SO-23**: A diff of two generated inputs that each need 60% of a lowered scratch budget completes with exit 0, and on two generated 100,000-attempt logs the peak resident memory of `diff` is at most the larger of the two `analyse` peaks plus 8 MiB.
- **SO-24**: The scratch high-water mark at the 10 million task-end and task-start ceilings is measured and recorded with its raw output, and is at most 4 GiB (LIM-07).
- **SO-04**: The full offline test suite passes on Apple Silicon macOS and Linux x86-64.

## Assumptions

- Slice 001a is implemented as specified in `specs/001-analyse-plain-log/` (103 of 104 tasks done, T097 running in CI); this slice extends its modules and keeps every 001a behaviour not named here.
- Slice 002 adds rolling and compressed inputs independently; once both land, `diff` accepts whatever `analyse` accepts, with no change to this specification.
- The oracle under `oracle/` is the only source of expected values; every new expectation is written by hand under task OR1 before the code that meets it, and `oracle/reduce.py` is extended to match the hand-written values (constitution IX).
- `docs/plan.md` S003 depends on S001 only; slice 001b's `api` is unaffected by this slice except that its build shares the root help and the 1.1 schema.
