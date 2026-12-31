# Text output contract, slice 001

Brief section 5 ("Text mode presents coverage first, then wall time and outcomes, resource metrics, stage rows, findings and warnings") and the accepted changes of 30 December 2026, as clarified in [spec.md](../spec.md) (TXT-01 to TXT-03). Text mode renders the same frozen report as JSON mode; it adds no value JSON lacks and drops none that the sections below name.

The text is plain ASCII with LF line endings and a final LF. It contains no colour, cursor or other control sequence, and no value taken from input text except the Spark version and the allowlisted settings, which appear only after passing the grammars of spec RP-08 and of `data-model.md` Settings (ASCII letters, digits, `.` and `-`): otherwise only numbers, registry codes and the fixed labels below. It does not depend on terminal width, locale or time zone.

## Value formats

The table defines how each kind of value is printed:

| Kind | Rule | Examples |
| --- | --- | --- |
| Missing value | `n/a`. | `n/a` |
| Count | Decimal integer, no separators. | `0`, `22` |
| Duration below 1,000 ms | Milliseconds, whole or with `.5`, then ` ms`. | `0 ms`, `850 ms`, `999.5 ms` |
| Duration of 1,000 ms or more | Seconds with two decimals, rounded half away from zero, then ` s`. | `1.00 s`, `12.00 s`, `1.01 s` for 1005 ms |
| Bytes below 1,024 | Whole bytes, then ` B`. | `0 B`, `800 B` |
| Bytes of 1,024 or more | The largest IEC unit (KiB, MiB, GiB, TiB, PiB, EiB, ZiB, YiB) whose size does not exceed the value, two decimals, rounded half away from zero. | `4.00 KiB` for 4096, `1.50 MiB` for 1572864 |
| Ratio | As in JSON. | `8.00` |
| Stage attempt | `stage S attempt A`. | `stage 7 attempt 0` |
| Plural | `1 sample`, `N samples`; the same for `occurrence`, `record` is always written as `records`. | `8 samples` |

All arithmetic is exact integer arithmetic, as in JSON mode.

## Layout

Sections are separated by one blank line and appear in this order. `<…>` marks a value.

```text
Coverage: <status>, <records> records, <ignored> ignored, <invalid> invalid, <unknown> unknown
Source: <family>, Spark version <version or n/a>, <segments> segment(s)[, compacted]
Wall time: <runtime>
Jobs: <succeeded> succeeded, <failed> failed, <unresolved> unresolved
Tasks: <success> success, <failed> failed, <killed> killed, <other> other; <speculative> speculative; <unmeasured> without metrics

Resource metrics:
  executor run time: <duration> (<samples>)
  JVM GC time: <duration> (<samples>)
  input: <bytes> (<samples>)
  shuffle read: <bytes> (<samples>)
  shuffle write: <bytes> (<samples>)
  disk spill: <bytes> (<samples>)
  memory spill: <bytes> (<samples>)
  max task peak execution memory: <bytes> (<samples>)

Settings:
  spark.memory.fraction: <value or n/a>
  ... one line per allowlisted setting, in data-model.md order

Stage attempts: <shown> shown of <stage_count>, longest first
  <stage attempt>: <outcome>, <duration>
    tasks: <success> success, <failed> failed, <killed> killed, <other> other; <speculative> speculative; <unmeasured> without metrics
    durations: median <median>, max <max> (<duration_samples>)
    executor run time <duration>, shuffle read <bytes>, shuffle write <bytes>, disk spill <bytes>, memory spill <bytes>
    slowest: task <id> <duration>[ (speculative)], ...

Findings: <count>
  <stage attempt>, <code>: <sentence>

Warnings: <group count>
  <code>: <count> (first at line <line>)
```

Rules for the variable parts:

- `<status>` is `complete` or `partial`.
- `<outcome>` is `succeeded`, `FAILED` or `unresolved`; the capitals make a failed attempt visible without colour (brief FR-01).
- A stage block's `slowest:` line is omitted when the stage has no winners; `slowest: none` is never printed.
- With no stage rows, the section is the single line `Stage attempts: none`. With no findings, `Findings: none`; with no warnings, `Warnings: none`.
- When rows, findings or warning groups were omitted, the section ends with `  and <n> more stage attempts`, `  and <n> more findings` or `  and <n> more warning groups`.
- From slice 002 (`specs/002-rolling-and-compressed/contracts/cli.md`), `<family>` is `spark`, `databricks_classic` or `emr`; `segment` is singular for 1; `, compacted` appears only when `source.compacted` is true. A warning first found in segment 1 shows ` (first at line <line>)`; one first found in a later segment shows ` (first at segment <segment>, line <line>)`; a code about a whole segment shows ` (segment <segment>)` and no line.
- A warning without a location omits ` (first at line <line>)`; a warning's count is written `1 occurrence` or `<n> occurrences`.
- Finding sentences are fixed:
  - `LONG_TASK_TAIL`: `slowest task <slowest_task_id> took <max>, <ratio> times the median <median>, across <duration_samples>`.
  - `DISK_SPILL`: `disk spill <bytes> (<exact> B) across <measured_attempts> measured attempts`.
  - `FAILED_ATTEMPTS`: `<failed_count> failed of <total_attempts> task attempts`.

## Worked example: baseline B

Hand-derived from brief section 12 and the rules above. It is the text golden for `oracle/vectors/baseline-b/events.jsonl` (spec US1 scenario 2, AC-01):

```text
Coverage: complete, 22 records, 0 ignored, 0 invalid, 0 unknown
Source: spark, Spark version n/a, 1 segment
Wall time: 12.00 s
Jobs: 1 succeeded, 0 failed, 0 unresolved
Tasks: 8 success, 0 failed, 0 killed, 0 other; 0 speculative; 0 without metrics

Resource metrics:
  executor run time: 15.00 s (8 samples)
  JVM GC time: 0 ms (8 samples)
  input: 0 B (8 samples)
  shuffle read: 800 B (8 samples)
  shuffle write: 0 B (8 samples)
  disk spill: 4.00 KiB (8 samples)
  memory spill: 0 B (8 samples)
  max task peak execution memory: 0 B (8 samples)

Settings:
  spark.memory.fraction: n/a
  spark.memory.storageFraction: n/a
  spark.sql.shuffle.partitions: n/a
  spark.default.parallelism: n/a
  spark.executor.memory: n/a
  spark.executor.cores: n/a
  spark.executor.instances: n/a
  spark.driver.memory: n/a
  spark.speculation: n/a
  spark.sql.adaptive.enabled: n/a
  spark.dynamicAllocation.enabled: n/a

Stage attempts: 1 shown of 1, longest first
  stage 7 attempt 0: succeeded, 9.00 s
    tasks: 8 success, 0 failed, 0 killed, 0 other; 0 speculative; 0 without metrics
    durations: median 1.00 s, max 8.00 s (8 samples)
    executor run time 15.00 s, shuffle read 800 B, shuffle write 0 B, disk spill 4.00 KiB, memory spill 0 B
    slowest: task 7 8.00 s, task 0 1.00 s, task 1 1.00 s, task 2 1.00 s, task 3 1.00 s

Findings: 2
  stage 7 attempt 0, DISK_SPILL: disk spill 4.00 KiB (4096 B) across 8 measured attempts
  stage 7 attempt 0, LONG_TASK_TAIL: slowest task 7 took 8.00 s, 8.00 times the median 1.00 s, across 8 samples

Warnings: none
```

## Worked example: the section 6 idle report

```text
Coverage: complete, 2 records, 0 ignored, 0 invalid, 0 unknown
Source: spark, Spark version n/a, 1 segment
Wall time: 1.00 s
Jobs: 0 succeeded, 0 failed, 0 unresolved
Tasks: 0 success, 0 failed, 0 killed, 0 other; 0 speculative; 0 without metrics

Resource metrics:
  executor run time: n/a (0 samples)
  JVM GC time: n/a (0 samples)
  input: n/a (0 samples)
  shuffle read: n/a (0 samples)
  shuffle write: n/a (0 samples)
  disk spill: n/a (0 samples)
  memory spill: n/a (0 samples)
  max task peak execution memory: n/a (0 samples)

Settings:
  spark.memory.fraction: n/a
  spark.memory.storageFraction: n/a
  spark.sql.shuffle.partitions: n/a
  spark.default.parallelism: n/a
  spark.executor.memory: n/a
  spark.executor.cores: n/a
  spark.executor.instances: n/a
  spark.driver.memory: n/a
  spark.speculation: n/a
  spark.sql.adaptive.enabled: n/a
  spark.dynamicAllocation.enabled: n/a

Stage attempts: none

Findings: none

Warnings: none
```

## Summary layout (`--summary`)

The summary prints the same values as the JSON summary view, in this order:

```text
Coverage: <status>, <records> records, <ignored> ignored, <invalid> invalid, <unknown> unknown
Wall time: <runtime>
Jobs: <succeeded> succeeded, <failed> failed, <unresolved> unresolved
Tasks: <success> success, <failed> failed, <killed> killed, <other> other; <speculative> speculative; <unmeasured> without metrics
Totals: executor run time <duration>, JVM GC time <duration>, input <bytes>, shuffle read <bytes>, shuffle write <bytes>, disk spill <bytes>, memory spill <bytes>, max task peak execution memory <bytes>
Longest stage attempts (<shown> of <stage_count>):
  <stage attempt>: <outcome>, <duration>[, <standout label> <value>]...[; <finding codes>]
Findings: <code> <n>, ... or none
Warnings: <code> <n>, ... or none
```

Standout labels are `input`, `shuffle read`, `shuffle write`, `disk spill`, `memory spill` (bytes) and `failed`, `killed`, `speculative` (counts), only for non-zero values, in that order. Finding codes for a stage are joined with `, ` in code order. Totals keep `n/a` for nulls.

## Worked example: baseline B summary

Hand-derived from brief section 12 and the summary rules; it matches `examples/summary-baseline-b.json`:

```text
Coverage: complete, 22 records, 0 ignored, 0 invalid, 0 unknown
Wall time: 12.00 s
Jobs: 1 succeeded, 0 failed, 0 unresolved
Tasks: 8 success, 0 failed, 0 killed, 0 other; 0 speculative; 0 without metrics
Totals: executor run time 15.00 s, JVM GC time 0 ms, input 0 B, shuffle read 800 B, shuffle write 0 B, disk spill 4.00 KiB, memory spill 0 B, max task peak execution memory 0 B
Longest stage attempts (1 of 1):
  stage 7 attempt 0: succeeded, 9.00 s, shuffle read 800 B, disk spill 4.00 KiB; DISK_SPILL, LONG_TASK_TAIL
Findings: DISK_SPILL 1, LONG_TASK_TAIL 1
Warnings: none
```
