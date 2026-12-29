# Open questions

These are places where the brief (revision 1.0) does not fix a value that the
oracle needs. For each one the oracle takes the most literal reading for now,
and the vectors and reducer follow it. Resolve them in `/speckit.clarify` for
slice 001 (or slice 003 for the diff questions), then update the affected
`expected.json` by hand.

## Exercised by the current vectors

### OQ-1: how a half-millisecond median is written

Section 11 allows half milliseconds; section 6 says durations are exact base-10
strings and that only ratios and percentages take two decimal places. The
options are:

- `"1000.5"`, the shortest exact decimal.
- `"1000.50"`, matching the two-place format of ratios.
- A pair of fields, such as whole milliseconds and a half flag.

**Chosen**: `"1000.5"`; a whole median stays `"1000"`. Used by
`half-ms-median`. Already listed in `docs/plan.md`.

### OQ-2: whether variant D is partial

Section 10 says exact repeats "count once and emit `DUPLICATE_EVENT`", and that
only conflicting terminal records mark partial. Section 12 says D gives "the
same results as R plus one duplicate warning". The options are:

- Complete, with one warning.
- Partial, because a duplicate is an integrity defect under section 10's
  definition of a complete report.

**Chosen**: complete. Both sentences read that way; the second option would
also block `check` on any log with a repeated line.

### OQ-3: the sign of a positive difference

Section 6 says signed differences are exact base-10 strings; AC-06 and section
12 write "+3,000 ms" and "+25.00%". The options are:

- `"3000"` and `"25.00"`, with the sign shown only when negative.
- `"+3000"` and `"+25.00"`.

**Chosen**: no plus sign in JSON. Text mode can add one. Used by `b-vs-c`.

### OQ-4: variant D's coverage counts

"The same results as R" cannot include `coverage.records`, which counts
physical records, so D has 25 records to R's 24. The repeat could also be
counted as `ignored`. The options are:

- `records` 25, `ignored` 0: the repeat is a recognised, used event type.
- `records` 25, `ignored` 1: the repeat's payload goes unused.

**Chosen**: `records` 25, `ignored` 0. Section 6 defines `ignored` by event
type ("recognised unused events"), and the section 10 event table lists which
types those are.

### OQ-5: whether a missing counter is a defect

Variant M drops one `Remote Bytes Read`. Section 11 says missing optional
metrics do not invalidate wall time, and section 12 expects a null shuffle
delta in a diff, which only exists if M is complete. Spark's own reader
(`JsonProtocol.scala` v4.1.0, line 1340) treats `Remote Bytes Read` as
required, so Spark 4.1.0 itself would not write or read variant M. The options
are:

- Complete, no warning: the null total and the reduced sample count are the
  only signals.
- Complete with an informational warning such as `MISSING_METRIC`.
- Invalid record, because Spark requires the field.

**Chosen**: complete, no warning. Section 12 rules out the third option.

### OQ-6: identifiers as strings

Section 6 says identifiers are exact base-10 strings and counts are integers.
It does not list which fields are identifiers. **Chosen**: `stage_id`,
`attempt_id`, `task_id`, `index`, `attempt`, and `slowest_task_id` are strings;
`duration_samples`, `measured_attempts`, `failed_count`, and `total_attempts`
are integers. The alternative is to treat `index` and `attempt` as integers,
since they are positions rather than identities.

### OQ-7: which attempts `slowest_tasks` lists

Section 6 says "successful timed attempts"; section 11 says maxima come from
the winner population. They differ only when a task index has two successful
attempts. **Chosen**: winners only, so `slowest_tasks[0]` agrees with `max_ms`.
No current vector has two successes for one index; V03 needs one.

### OQ-8: counters the brief does not mention

Section 12 gives no value for GC time, input bytes, shuffle write, memory
spill, or peak execution memory. **Chosen**: the vectors write a measured 0,
as Spark writes every counter on every task end, so those totals are `"0"`
with full sample counts. The alternative, leaving them out, would make them
null with zero samples and test nothing else.

## Not yet exercised

These affect the reducer but no current vector. Each needs a vector once the
answer is settled.

### OQ-9: task end reasons outside the brief's list

Section 11 names `Success`, `TaskKilled`, `ExceptionFailure`, `FetchFailed`,
`ExecutorLostFailure`, `TaskCommitDenied`, and `Resubmitted`. Spark also writes
`TaskResultLost` and `UnknownReason` (`JsonProtocol.scala` lines 1412 to 1422).
**Chosen**: `TaskResultLost` is failed; `UnknownReason` is other, without a
warning, because it is a known Spark reason. Any other string is other, warns
`UNKNOWN_TASK_END_REASON`, and marks partial, per section 11. `docs/plan.md`
already asks whether that partial status should block `check`.

### OQ-10: the warning and error code registry

Section 10 asks for one finite registry, but the brief names few codes:
`DUPLICATE_EVENT`, `COMPACTED_SOURCE`, `AMBIGUOUS_ORDER`, `NO_USABLE_EVENTS`,
and `RESOURCE_LIMIT`. The reducer uses these provisional names for the rest:

- Warnings: `INVALID_RECORD`, `CONFLICTING_EVENT`, `UNKNOWN_TASK_END_REASON`,
  `UNCLASSIFIED_JOB_RESULT`, `MISSING_APPLICATION_START`,
  `MISSING_APPLICATION_END`, `CONTRADICTORY_ENDPOINTS`,
  `CONTRADICTORY_VERSION`, `UNRESOLVED_JOB`, `UNRESOLVED_STAGE`,
  `UNMATCHED_TASK_START`, and `UNTIMED_SUCCESS`.
- Errors: `MULTIPLE_APPLICATIONS`, `AMBIGUOUS_APPLICATION`, and
  `INVALID_UTF8`.

Conditions detected only at end of input carry a null segment and line.

### OQ-11: validating `spark_version`

Section 6 requires "a validated numeric version with optional safe suffix".
The grammar is not given. The reducer passes the string through unvalidated;
every current vector has a null version.

### OQ-12: a terminal attempt with no `Task Metrics`

Spark omits `Task Metrics` when it is null (`JsonProtocol.scala` line 211).
Section 11 says such an attempt still counts, and that a counter absent from
any terminal attempt makes the full aggregate null. Read literally, one killed
task without metrics nulls every total for its stage and the application.
**Chosen**: the literal reading. The alternative is to exclude attempts with
no metrics object from the aggregate while still counting them. V03 needs a
vector for this.

### OQ-13: task starts

Section 10 gives `SparkListenerTaskStart` an action, so the reducer counts it
as used, not ignored. Section 10 also says "unmatched observed starts" mark
partial; the reducer applies that to a task start with no task end.

### OQ-14: the diff shape

Section 6 says a diff result holds both analysis results with five rows each,
plus comparability, reasons, and deltas. The reducer emits only status,
comparability, reasons, and deltas, which is what the brief's numbers test.
The rest follows slice 003's spec.
