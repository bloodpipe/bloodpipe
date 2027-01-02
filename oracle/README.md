# Test oracle

This directory is the independent side of Bloodpipe's tests (brief section 15,
constitution principle IX). It holds hand-written Spark listener logs, the
expected results for each one, and a small reference reducer that is not
written in Blood. Bloodpipe's golden tests compare against these; nothing here
is ever produced by Bloodpipe.

## The rule

Expectations come from the brief and the slices' specs, never from Bloodpipe:

- Every `expected.json` and every `diffs/<name>.json` is written by hand from
  `docs/brief.md`, `specs/001-analyse-plain-log/` and
  `specs/003-findings-and-diff/`. The one exception is
  `diffs/fx1-3.5-vs-4.1.json`, which task T007 allows to come from the reducer
  on the FX1 captures, with its comparison hand-checked. Its `brief_states` list names the rules and
  values the brief or spec gives, and its `hand_derived` list explains every
  other value, with the arithmetic.
- The reference reducer is checked against those hand-written values. It never
  writes or updates them. Error messages are not typed into expectations at
  all: `check.py` reads them from both slices' `contracts/registry.md`.
- Do not copy Bloodpipe output into this directory, and do not regenerate an
  expectation from the reducer. When Bloodpipe and the oracle disagree, work
  out the right answer from the brief and spec by hand.
- Where the spec leaves a reading open, the choice is recorded in
  [`OPEN-QUESTIONS.md`](OPEN-QUESTIONS.md) rather than made silently.

## Run it

You need Python 3.8 or later and nothing else. The oracle uses only the
standard library and needs no network:

```sh
python3 -I oracle/check.py
```

To also validate every expectation against `schema/report-1.3.schema.json`
(1.1 was published by slice 003's task T061, renumbered 1.2 by slice 002 and
extended to 1.3 by slice 011; this needs `jsonschema`, fetched once by
`uv`):

```sh
uv run --no-project --with jsonschema python3 -I oracle/check.py --schema
```

`check.py` does these steps in order, and exits 0 only if all pass:

1. It writes the two generated inputs that are too large to commit
   (`oversized-line`, about 32 MiB, and `too-many-jobs`, about 6 MiB) if they
   are missing. It then confirms that every committed input equals
   `vectors/generate.py`'s output.
2. It checks the exact-arithmetic helpers on hand-computed cases.
3. It checks every error example in both slices' `contracts/examples/`
   against the reducer's error envelope and the registries' messages. 001a's
   examples are schema 1.0; only their `schema_version` changes in 1.1.
4. It runs deliberate-failure self-tests: a wrong value, a key-order change, a
   reducer that counts duplicates twice, a changed registry message, a wrong
   diff delta, a reducer that ignores a partial side, and one that reports the
   candidate's error over a fatal baseline must each be detected.
5. For every vector, it runs the reducer in tolerant mode, with `--strict`, and
   in every view the vector lists (`--summary`, `--fields`, `--top`, usage
   errors). It compares each whole envelope with the expectation, key order
   included.
6. For every pair in `diffs/`, it runs the reducer's `diff` in tolerant mode,
   with `--strict`, and in every view the pair lists, and compares the whole
   envelope (key order included), the exit code, and for a view naming a
   contract example, the bytes. It prints every `--summary` size and checks
   SO-21 (each at most 6,144 bytes, median at most 1,152).

`tests/golden/test_diffs.py` imports `check.py` and calls `diff_names()` and
`diff_runs(name)`, which give each run's arguments (after the word `diff`),
its whole expected envelope (None for a text-mode usage error) and its exit
code.

Slice 005 adds `check` pairs under `checks/`. Each names a hand-checked diff
pair and the policy flags, and gives by hand only what `check` adds: the
status and the `policy` object (spec POL-01 to POL-15). `check.py` builds the
whole envelope from the diff pair's envelope, runs the reducer's `check` in
tolerant mode, with `--strict` and in every listed view, compares envelopes,
exit codes (0, 2, 3, 4 or 5) and, for the contract examples, bytes, checks
every `--summary` size against 8,192 bytes, and runs deliberate-failure
self-tests on the policy (equality treated as a breach, a comparison on the
rounded percentage, an unasserted comparison that still gets a verdict, an
inconclusive limit outranked by pass, `PARTIAL_INPUT` left out of the
reasons). `tests/golden/test_checks.py` calls `check_names()` and
`check_runs(name)`.

To see the reducer's output for one log, use the same options as `bloodpipe
analyse --json`:

```sh
python3 -I oracle/reduce.py analyse oracle/vectors/baseline-b/events.jsonl
python3 -I oracle/reduce.py analyse --summary oracle/vectors/baseline-b/events.jsonl
python3 -I oracle/reduce.py analyse --strict --fields tasks,runtime_ms oracle/vectors/variant-d/events.jsonl
python3 -I oracle/reduce.py diff --json oracle/vectors/baseline-b/events.jsonl oracle/vectors/candidate-c/events.jsonl
python3 -I oracle/reduce.py diff --json --summary oracle/vectors/baseline-b/events.jsonl oracle/vectors/candidate-c/events.jsonl
python3 -I oracle/reduce.py check --json --comparable --max-runtime-increase-pct 10 oracle/vectors/baseline-b/events.jsonl oracle/vectors/candidate-c/events.jsonl
```

To rebuild the inputs after changing a vector's design, run
`python3 -I oracle/vectors/generate.py` and review the diff of every input
before committing it. The generator lays out events and archives only; it
computes no expectations.

## Contents

The directory holds these files:

| Path | Purpose |
| --- | --- |
| `vectors/<name>/events.jsonl` | A synthetic Spark listener log, one JSON object per line. Some vectors use another name (`events.zip`, `events.jsonl.inprogress`, `events.zst`) because the name is what they test. |
| `vectors/<name>/expected.json` | The hand-written expectation: a full envelope, changes to another vector's, or an error code; plus `strict` and `views`. `check.py`'s docstring defines the format. |
| `vectors/generate.py` | Writes every input, including the ZIP archives; committed so its output can be reviewed. |
| `vectors/README.md` | The vectors, what each one tests, and where each number comes from. |
| `diffs/<name>.json` | A hand-written `diff` envelope for two vectors, with `--strict` and views (slice 003). |
| `checks/<name>.json` | A hand-written `check` status and policy over a named diff pair, with `--strict` and views (slice 005). |
| `reduce.py` | The reference reducer. |
| `check.py` | Cross-checks the reducer against every expectation. |
| `OPEN-QUESTIONS.md` | Questions the spec closed, readings still open, and observations. |
| `.gitignore` | The two generated inputs too large to commit. |

## What the reducer covers

`reduce.py` implements slice 001a's `analyse` contract and slice 003's
additions and `diff`, for plain JSON Lines files or ZIP archives holding one.
Every document carries `schema_version` `"1.3"`:

- **Input.** It refuses `-`, URLs, missing paths, non-regular files and inputs
  above 64 GiB. It applies research R4's sniffing (codec signatures and
  suffixes, JSON arrays, pretty-printed documents) and marks a `.inprogress`
  name.
- **ZIP.** Its own central-directory parser covers ZIP64, data descriptors
  and comments. It applies `data-model.md` `ArchiveMember`'s rules for ignored
  members, unsafe names, symbolic links, unsupported features, layout, nesting
  and the decoded-size ceiling. A verification pass decodes the member with
  `zlib`, one compressed byte at a time, before replay.
- **Lines.** LF and CRLF, a byte order mark at byte 0 only, blank lines of
  spaces, tabs and CR only, the 16 MiB line ceiling, and `TRUNCATED_RECORD`
  for an unterminated final line that does not parse.
- **Records.** Per-line UTF-8, depth 128, lone surrogates, duplicate approved
  keys, exact unsigned 64-bit counters (no `-0`, fractions, exponents or
  values above 2^64 - 1), and type checks on every approved key, including
  the 27 further `Task Metrics` counters (spec CNT-01) and, since slice 003,
  `Task Info.Getting Result Time` on task ends. Duplicate detection compares
  every projected field, the 27 counters and `Getting Result Time` included.
- **Replay.** Used, ignored and unknown events, metadata that is not usable on
  its own, application identity rules, duplicates and conflicts, legacy attempt
  IDs (held until end of input, then accepted or quarantined), the settings
  allowlist, version validation, `UNTESTED_VERSION`, and the job, stage and
  task-record ceilings.
- **Results.** Outcomes with `tasks.speculative`, the section 11 metric
  dictionary over measured attempts with `unmeasured_attempts`, winner
  selection, exact medians, ranking, `--top`, the findings and both caps.
- **Slice 003 analyse additions.** `wall_time` (exact unions clipped to the
  application window, with untimed counts), `task_time` at both scopes
  (Spark's scheduler delay with the zero-duration rule), `counters` and
  `counter_samples`, the richer evidence of the three findings (nearest-rank
  p95, medians of two middle values, spill tails over every measured attempt,
  failed and killed costs) and `SHUFFLE_READ_TAIL`.
- **Slice 011 additions.** `efficiency`: six ratios of the result's own
  totals over its measured input bytes, held as exact `Fraction`s and rounded
  once, or null with `MISSING_INPUT`, `INCOMPLETE_INPUT`, `ZERO_INPUT`,
  `MISSING_METRIC` or `INCOMPLETE_METRIC`; and in `diff`,
  `efficiency_deltas` from the two sides' exact fractions.
- **Output.** Warning groups and first locations, `--strict` in registry
  detection order, the `--summary` and `--fields` views, command-line usage
  errors, and the registry's fixed messages.
- **Diff.** Slice 003's `DiffResult` with both sides at five stage rows, the
  15 deltas with `UNTIMED_INTERVALS`, comparability and reasons with
  `SETTINGS_CHANGED` by meaning and `settings_changes`, warnings by side,
  `error.side`, `--strict`, the order of work and precedence of
  `contracts/cli.md`, `--summary`, `--fields` and usage errors.

It does not cover rolled or compressed members, vendor formats, `check`
policy, help text, or text rendering. `INPUT_CHANGED` cannot arise from a static input;
Blood unit tests cover it.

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
| 255 to 268 | `SparkListenerEnvironmentUpdate`: `JVM Information`, `Spark Properties`, `Hadoop Properties`, `System Properties`, `Metrics Properties`, `Classpath Entries`, each a map of strings. |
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

No code was copied from Spark, from any other Spark log parser, or from a ZIP
library.
