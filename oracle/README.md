# Test oracle

This directory is the independent side of Bloodpipe's tests (brief section 15,
constitution principle IX). It holds hand-written Spark listener logs, the
expected results for each one, and a small reference reducer that is not
written in Blood. Bloodpipe's golden tests compare against these; nothing here
is ever produced by Bloodpipe.

## The rule

Expectations come from the brief, never from Bloodpipe:

- Every `expected.json` is written by hand from `docs/brief.md`. Its
  `brief_states` list names the values the brief gives, and its `hand_derived`
  list explains every other value, with the arithmetic.
- The reference reducer is checked against those hand-written values. It never
  writes or updates them.
- Do not copy Bloodpipe output into this directory, and do not regenerate an
  expectation from the reducer. When Bloodpipe and the oracle disagree, work
  out the right answer from the brief by hand.
- Where the brief is ambiguous, the choice is recorded in
  [`OPEN-QUESTIONS.md`](OPEN-QUESTIONS.md) rather than made silently.

## Run it

You need Python 3.8 or later and nothing else; the oracle uses only the
standard library and needs no network:

```sh
python3 -I oracle/check.py
```

`check.py` runs the reducer on every vector, compares the whole envelope with
the expectation (key order included), runs the two diffs, and exits 0 only if
everything matches.

To see the reducer's output for one log:

```sh
python3 -I oracle/reduce.py analyse oracle/vectors/baseline-b/events.jsonl
python3 -I oracle/reduce.py diff oracle/vectors/baseline-b/events.jsonl oracle/vectors/candidate-c/events.jsonl
```

To rebuild the logs after changing a vector's design, run
`python3 -I oracle/vectors/generate.py` and review the diff of every
`events.jsonl` before committing it. The generator lays out events only; it
computes no expectations.

## Contents

The directory holds these files:

| Path | Purpose |
| --- | --- |
| `vectors/<name>/events.jsonl` | A synthetic Spark listener log, one JSON object per line. |
| `vectors/<name>/expected.json` | Hand-written expected `analyse` envelope, in full or as changes to another vector. |
| `vectors/generate.py` | Writes every `events.jsonl`; committed so its output can be reviewed. |
| `vectors/README.md` | The vectors, what each one tests, and where each number comes from. |
| `diffs/<name>.json` | Hand-written expected `diff` deltas for two vectors. |
| `reduce.py` | The reference reducer: brief sections 10 and 11, plus section 7 deltas. |
| `check.py` | Cross-checks the reducer against every expectation. |
| `OPEN-QUESTIONS.md` | Ambiguities in the brief and the reading chosen for now. |

## What the reducer covers

`reduce.py` implements, for one plain JSON Lines file:

- Inventory basics: UTF-8, LF or CRLF, a leading BOM, blank lines, and a final
  record without a newline.
- Record classification into used, ignored, unknown, and invalid, with
  duplicate keys and non-finite numbers rejected and integers kept exact.
- Application runtime, job outcomes, stage-attempt outcomes and durations, and
  task outcomes keyed by stage, stage attempt, and task ID.
- The section 11 metric dictionary at application and stage scope, with sample
  counts and null semantics.
- Winner selection per task index, the exact median (whole or half
  milliseconds, held as a `Fraction`), the maximum, and ratios rounded half
  away from zero to two places using exact arithmetic.
- The three findings, ranking, `--top`, the caps of 50 findings and 50 warning
  groups, and duplicate and conflict detection.
- Section 7 deltas, comparability, and reason codes for a diff.

It does not cover rolled or compressed inputs, vendor formats, resource
limits, `check` policy, or text rendering. Later parts of task OR1 extend it to
follow slice 001's spec.

## Spark field names

The vectors use the field names and object shapes that Spark writes. The
source is `core/src/main/scala/org/apache/spark/util/JsonProtocol.scala` at tag
`v4.1.0` (1,705 lines, SHA-256
`22fde30273539eaf7f1a16caeb2c33c08e4d23d3acdb6108e92189b9d305c520`). The lines
relied on are:

| Lines | What they fix |
| --- | --- |
| 92 to 139 | `writeSparkEventToJson`: the `Event` names dispatched. |
| 142 to 156 | `SparkListenerStageSubmitted`: `Stage Info`, with empty `Accumulables`. |
| 158 to 167 | `SparkListenerStageCompleted`: `Stage Info`. |
| 169 to 181 | `SparkListenerTaskStart`: top-level `Stage ID`, `Stage Attempt ID`, `Task Info`. |
| 196 to 216 | `SparkListenerTaskEnd`: `Stage ID`, `Stage Attempt ID`, `Task Type`, `Task End Reason`, `Task Info`, `Task Executor Metrics`, and `Task Metrics` (omitted when null). |
| 218 to 243 | `SparkListenerJobStart`: `Job ID`, `Submission Time`, `Stage Infos`, `Stage IDs`. |
| 245 to 253 | `SparkListenerJobEnd`: `Job ID`, `Completion Time`, `Job Result`. |
| 302 to 315 | `SparkListenerApplicationStart`: `App Name`, optional `App ID`, `Timestamp`, `User`, optional `App Attempt ID`. |
| 317 to 325 | `SparkListenerApplicationEnd`: `Timestamp`, optional `ExitCode`. |
| 362 to 367 | `SparkListenerLogStart`: `Spark Version`. |
| 428 to 462 | Stage info: `Stage ID`, `Stage Attempt ID`, optional `Submission Time`, `Completion Time`, and `Failure Reason`. |
| 464 to 494 | Task info: `Task ID`, `Index`, `Attempt`, `Partition ID`, `Launch Time`, `Speculative`, `Finish Time`, `Failed`, `Killed`. |
| 586 to 681 | Task metrics: `Executor Run Time`, `Peak Execution Memory`, `JVM GC Time`, `Memory Bytes Spilled`, `Disk Bytes Spilled`, and the `Shuffle Read Metrics` (`Remote Bytes Read`, `Remote Bytes Read To Disk`, `Local Bytes Read`, `Push Based Shuffle`), `Shuffle Write Metrics` (`Shuffle Bytes Written`), and `Input Metrics` (`Bytes Read`) objects. |
| 684 to 690 | Task executor metrics: every `ExecutorMetricType` name. |
| 692 to 730 | Task end reason: `Reason`, and for `TaskKilled` the `Kill Reason` and `Accumulator Updates`. |
| 740 to 751 | Job result: `Result` of `JobSucceeded` or `JobFailed`. |
| 1340 to 1344 | Spark's own reader requires `Remote Bytes Read` but defaults a missing `Local Bytes Read` to 0; see `OPEN-QUESTIONS.md` OQ-5. |
| 1412 to 1422 | The task end reason names Spark reads back. |

The names in `Task Executor Metrics` come from `metricGetters` in
`core/src/main/scala/org/apache/spark/metrics/ExecutorMetricType.scala` at
`v4.1.0`, lines 203 to 216 (SHA-256
`fd1c78742d5890806e554eae6280e0a72b9feef63432d00be62992affee533fd`). Bloodpipe
does not read them.

No code was copied from Spark or from any other Spark log parser.
