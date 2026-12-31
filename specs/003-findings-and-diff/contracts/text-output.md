# Text output contract, slice 003

Slice 001a's text contract (`specs/001-analyse-plain-log/contracts/text-output.md`) stays canonical for value formats and the `analyse` layout; this file adds the lines this slice puts into `analyse` and the whole `diff` layout (spec TXT-04 to TXT-06). Text renders the same frozen model as JSON. It is plain ASCII with LF line endings and a final LF, prints no colour or control sequence, and prints no input text except the validated Spark version and allowlisted settings (001a TXT-03).

## Value formats added

The table extends 001a's value formats:

| Kind | Rule | Examples |
| --- | --- | --- |
| Half byte value below 1,024 | Whole bytes, or with `.5`, then ` B`. | `0 B`, `50.5 B` |
| Half byte value of 1,024 or more | As 001a's byte values, from the exact half value. | `1.50 KiB` for 1536.5 |
| Signed duration or byte value | `+` before a positive value, `-` before a negative one, nothing for zero, then 001a's format of the magnitude. | `+3.00 s`, `-3.00 s`, `0 ms`, `+100 B` |
| Signed percentage | The JSON `percent` text with `+` before a positive value, then `%`. | `+25.00%`, `-20.00%`, `0.00%` |
| Missing signed value | `n/a`. | `n/a` |

## `analyse` additions

Three places change in 001a's layout; everything else stays as 001a prints it.

**After the `Wall time:` line**, one line:

```text
Wall time split: stages <stage_covered>, outside stages <outside_stages>; tasks running <busy>, no task running <idle> (in a job <job_without_task>, no job <no_job>)
```

When `runtime_ms` is null the line is `Wall time split: n/a`. When any untimed count is above 0, the line ends with `; inexact, left out: ` and the non-zero counts joined with `, ` in the order `<n> untimed stage attempts`, `<n> untimed task attempts`, `<n> untimed jobs` (singular for 1).

**After the resource metrics block**, one blank line, then:

```text
Task time (each over executor run time, overlapping): GC <gc_ratio>, fetch wait <fetch_wait_ratio>, shuffle write <shuffle_write_ratio>, CPU <cpu_ratio>; scheduler delay <scheduler_delay>
```

**In each stage block**, after the metrics line:

```text
    task time: GC <gc_ratio>, fetch wait <fetch_wait_ratio>, shuffle write <shuffle_write_ratio>, CPU <cpu_ratio>; scheduler delay <scheduler_delay>
```

Ratios print as in JSON; null ratios print `n/a`. The counters are not printed in text mode; they are JSON-only (spec TXT-04).

**Finding sentences** replace 001a's:

- `DISK_SPILL`: `disk spill <bytes> (<exact> B) across <measured_attempts> measured attempts; largest per attempt <max_task_disk>, median <median_task_disk>; memory spill <memory_spill>, largest <max_task_memory>, median <median_task_memory>`.
- `FAILED_ATTEMPTS`: `<failed_count> failed of <total_attempts> task attempts, taking <failed_duration> (executor run time <failed_run>); <killed_count> killed, taking <killed_duration> (executor run time <killed_run>)`.
- `LONG_TASK_TAIL`: `slowest task <slowest_task_id> took <max>, <ratio> times the median <median>, across <duration_samples>; <drag> above the median, p95 <p95>; it read <slowest_read> against a median of <median_read> (ratio <read_ratio>)`.
- `SHUFFLE_READ_TAIL`: `task <largest_task_id> read <max_shuffle_read> of shuffle data, <ratio> times the median <median_shuffle_read>, across <readers> winners; Spark's skew thresholds are 5 times the median and 256.00 MiB`.

Every null value in a sentence prints `n/a`. No sentence names a cause.

## Worked example: baseline B, changed lines

Hand-derived from brief section 12 (wall time from the application window [100000, 112000], the stage interval [101000, 110000], the job interval [101000, 110000] and the task intervals [101000, 102000] seven times and [101000, 109000]). The full golden is 001a's worked example with these lines inserted or replaced:

```text
Wall time: 12.00 s
Wall time split: stages 9.00 s, outside stages 3.00 s; tasks running 8.00 s, no task running 4.00 s (in a job 1.00 s, no job 3.00 s)
```

```text
  max task peak execution memory: 0 B (8 samples)

Task time (each over executor run time, overlapping): GC 0.00, fetch wait 0.00, shuffle write 0.00, CPU 0.00; scheduler delay 0 ms
```

```text
    executor run time 15.00 s, shuffle read 800 B, shuffle write 0 B, disk spill 4.00 KiB, memory spill 0 B
    task time: GC 0.00, fetch wait 0.00, shuffle write 0.00, CPU 0.00; scheduler delay 0 ms
```

```text
Findings: 2
  stage 7 attempt 0, DISK_SPILL: disk spill 4.00 KiB (4096 B) across 8 measured attempts; largest per attempt 4.00 KiB, median 0 B; memory spill 0 B, largest 0 B, median 0 B
  stage 7 attempt 0, LONG_TASK_TAIL: slowest task 7 took 8.00 s, 8.00 times the median 1.00 s, across 8 samples; 7.00 s above the median, p95 8.00 s; it read 100 B against a median of 100 B (ratio 1.00)
```

## `diff` layout

Sections are separated by one blank line and appear in this order. `<…>` marks a value.

```text
Comparison: <status>, comparability <comparability>
Reasons: <code>, <code>, ...
Settings changed: <setting> <before> -> <after>; ... or none
Baseline: <coverage status>, <records> records, <ignored> ignored, <invalid> invalid, <unknown> unknown, Spark version <version or n/a>
Candidate: <coverage status>, <records> records, <ignored> ignored, <invalid> invalid, <unknown> unknown, Spark version <version or n/a>

Changes (candidate minus baseline):
  wall time: <before> -> <after>, <absolute> (<percent>[, <reason>])
  executor run time: ...
  JVM GC time: ...
  input: ...
  shuffle read: ...
  shuffle write: ...
  disk spill: ...
  memory spill: ...
  max task peak execution memory: ...
  stage-covered time: ...
  outside all stages: ...
  tasks running: ...
  no task running: ...
  in a job with no task: ...
  no job: ...

Baseline stage attempts: <shown> shown of <stage_count>, longest first
  <stage attempt>: <outcome>, <duration>
Candidate stage attempts: <shown> shown of <stage_count>, longest first
  <stage attempt>: <outcome>, <duration>
Stage IDs are local to each run and are never matched across runs.

Baseline findings: <count>
  <stage attempt>, <code>
Candidate findings: <count>
  <stage attempt>, <code>

Baseline warnings: <group count>
  <code>: <count> (first at line <line>)
Candidate warnings: <group count>
  <code>: <count> (first at line <line>)
```

Rules for the variable parts:

- `<status>` is `complete` or `inconclusive`; `<coverage status>` is each side's `complete` or `partial`.
- The change lines follow the key order of data-model.md `Delta`, with the labels above. Each prints the two operands in their unit (`n/a` for null), the signed `absolute`, and in parentheses the signed `percent` (`n/a` when null) followed by `, <reason>` when the reason is not null.
- `<outcome>` is `succeeded`, `FAILED` or `unresolved`, as in 001a.
- With no stage rows, a side's section is `Baseline stage attempts: none`; with no findings, `Baseline findings: none`; with no warnings, `Baseline warnings: none`; the same for the candidate. Omitted rows, findings and groups end their section with 001a's `and <n> more ...` line.
- `Settings changed:` joins each `settings_changes` entry as `<setting> <before> -> <after>` with `; `, values exactly as written (they passed 001a's grammar, so they are plain ASCII).
- The stage-ID note is always printed, after both rankings (spec CMP-09).

## Worked example: B against C

Hand-derived from brief section 12 and the rules above; it is the text golden for `diff baseline-b candidate-c` (spec US4 scenario 11, SO-20):

```text
Comparison: complete, comparability unverified
Reasons: VERSION_UNKNOWN, WORKLOAD_UNVERIFIED
Settings changed: none
Baseline: complete, 22 records, 0 ignored, 0 invalid, 0 unknown, Spark version n/a
Candidate: complete, 22 records, 0 ignored, 0 invalid, 0 unknown, Spark version n/a

Changes (candidate minus baseline):
  wall time: 12.00 s -> 15.00 s, +3.00 s (+25.00%)
  executor run time: 15.00 s -> 15.00 s, 0 ms (0.00%)
  JVM GC time: 0 ms -> 0 ms, 0 ms (n/a, ZERO_BASELINE)
  input: 0 B -> 0 B, 0 B (n/a, ZERO_BASELINE)
  shuffle read: 800 B -> 800 B, 0 B (0.00%)
  shuffle write: 0 B -> 0 B, 0 B (n/a, ZERO_BASELINE)
  disk spill: 4.00 KiB -> 4.00 KiB, 0 B (0.00%)
  memory spill: 0 B -> 0 B, 0 B (n/a, ZERO_BASELINE)
  max task peak execution memory: 0 B -> 0 B, 0 B (n/a, ZERO_BASELINE)
  stage-covered time: 9.00 s -> 9.00 s, 0 ms (0.00%)
  outside all stages: 3.00 s -> 6.00 s, +3.00 s (+100.00%)
  tasks running: 8.00 s -> 8.00 s, 0 ms (0.00%)
  no task running: 4.00 s -> 7.00 s, +3.00 s (+75.00%)
  in a job with no task: 1.00 s -> 1.00 s, 0 ms (0.00%)
  no job: 3.00 s -> 6.00 s, +3.00 s (+100.00%)

Baseline stage attempts: 1 shown of 1, longest first
  stage 7 attempt 0: succeeded, 9.00 s
Candidate stage attempts: 1 shown of 1, longest first
  stage 7 attempt 0: succeeded, 9.00 s
Stage IDs are local to each run and are never matched across runs.

Baseline findings: 2
  stage 7 attempt 0, DISK_SPILL
  stage 7 attempt 0, LONG_TASK_TAIL
Candidate findings: 2
  stage 7 attempt 0, DISK_SPILL
  stage 7 attempt 0, LONG_TASK_TAIL

Baseline warnings: none
Candidate warnings: none
```

The derivation of each change: runtime 15000 - 12000 = 3000, 3000 / 12000 = 25.00%; stage-covered 9000 on both sides; outside stages 12000 - 9000 = 3000 and 15000 - 9000 = 6000, +100.00%; tasks running 8000 on both sides (the union of [101000, 102000] and [101000, 109000]); no task running 4000 and 7000, 3000 / 4000 = 75.00%; in a job with no task 9000 - 8000 = 1000 on both sides; no job 12000 - 9000 = 3000 and 15000 - 9000 = 6000.

## `diff` summary layout (`--summary`)

```text
Comparison: <status>, comparability <comparability>
Reasons: <code>, <code>, ...
Wall time: <before> -> <after>, <absolute> (<percent>[, <reason>])
Stage-covered time: <before> -> <after>, <absolute> (<percent>[, <reason>])
Outside all stages: <before> -> <after>, <absolute> (<percent>[, <reason>])
Metric changes: <label> <before> -> <after>, <absolute> (<percent>[, <reason>]); ... or none
Baseline: <status>; longest: <stage attempt> <outcome> <duration>[ (<codes>)], ...; <finding_count> findings; warnings <code> <n>, ... or none
Candidate: <status>; longest: <stage attempt> <outcome> <duration>[ (<codes>)], ...; <finding_count> findings; warnings <code> <n>, ... or none
```

## Worked example: B against C summary

Hand-derived; it matches `examples/diff-summary-b-vs-c.json`:

```text
Comparison: complete, comparability unverified
Reasons: VERSION_UNKNOWN, WORKLOAD_UNVERIFIED
Wall time: 12.00 s -> 15.00 s, +3.00 s (+25.00%)
Stage-covered time: 9.00 s -> 9.00 s, 0 ms (0.00%)
Outside all stages: 3.00 s -> 6.00 s, +3.00 s (+100.00%)
Metric changes: none
Baseline: complete; longest: stage 7 attempt 0 succeeded 9.00 s (DISK_SPILL, LONG_TASK_TAIL); 2 findings; warnings none
Candidate: complete; longest: stage 7 attempt 0 succeeded 9.00 s (DISK_SPILL, LONG_TASK_TAIL); 2 findings; warnings none
```
