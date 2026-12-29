# Vectors

Each folder holds one synthetic Spark listener log (`events.jsonl`) and its
hand-written expected `analyse` envelope (`expected.json`). The logs are
synthetic: the application name, user, host, and IDs are placeholders, so the
folder is safe for a public repository.

## The vectors

The vectors and their sources in the brief are:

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

The diffs in `oracle/diffs/` are:

| File | Brief source | What it tests |
| --- | --- | --- |
| `b-vs-c.json` | Section 12; AC-06; section 7. | +3000 ms and 25.00% runtime; zero-baseline metrics. |
| `b-vs-m.json` | Section 12, M; section 7. | A null shuffle delta with `MISSING_METRIC`. |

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
  listed in each `expected.json`.

The section 12 stage reads shuffle data but has no parent shuffle-map stage,
because the brief describes exactly one stage. Spark would normally show a
parent stage, perhaps skipped; the vectors do not model that.
