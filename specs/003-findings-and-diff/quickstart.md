# Quickstart: findings and comparison (slice 003)

**Feature**: [spec.md](./spec.md) · **Plan**: [plan.md](./plan.md)

This guide checks the slice end to end once it is implemented. It assumes slice 001a's quickstart (`specs/001-analyse-plain-log/quickstart.md`) works: the pinned toolchain on `PATH`, `./bloodpipe` built, and `tests/setup.sh` run once for `jsonschema`. Every command runs offline from the repository root.

## Build and run the suites

```sh
blood --frozen check && blood --frozen lint && blood --frozen test && blood --frozen build
python3 -I oracle/check.py
python3 -I tests/run.py
```

`oracle/check.py` must pass before any golden is trusted; it checks the reducer against every hand-written vector and diff pair.

## Analyse: the new fields

```sh
./bloodpipe analyse oracle/vectors/baseline-b/events.jsonl --json --fields wall_time,task_time
```

Expected `result`: `wall_time` with `stage_covered_ms` `"9000"`, `outside_stages_ms` `"3000"`, `busy_ms` `"8000"`, `idle_ms` `"4000"`, `job_without_task_ms` `"1000"`, `no_job_ms` `"3000"` and three untimed counts of 0; `task_time` with four ratios `"0.00"` and `scheduler_delay_ms` `"0"` (spec US3 scenarios 3 and 5).

```sh
./bloodpipe analyse oracle/vectors/baseline-b/events.jsonl --json --fields findings
```

Expected: `DISK_SPILL` then `LONG_TASK_TAIL`, each with 001a's evidence followed by this slice's (spec US3 scenarios 1 and 2).

## Diff: section 12's B against C

```sh
./bloodpipe diff oracle/vectors/baseline-b/events.jsonl oracle/vectors/candidate-c/events.jsonl
echo "exit $?"
```

Expected: the text worked example in [contracts/text-output.md](./contracts/text-output.md), exit 0. The 3,000 ms increase is outside every stage (`outside all stages: 3.00 s -> 6.00 s, +3.00 s (+100.00%)`), and stage 7 is not named as its cause.

```sh
./bloodpipe diff --summary --json oracle/vectors/baseline-b/events.jsonl oracle/vectors/candidate-c/events.jsonl | cmp - specs/003-findings-and-diff/contracts/examples/diff-summary-b-vs-c.json && echo same
```

Expected: `same` (958 bytes).

```sh
python3 -I tests/golden/test_diffs.py
```

Expected: a pass line for every pair in `oracle/diffs/`, in tolerant and strict mode and in each view, every summary size printed, and a median of at most 1,152 bytes.

## Diff: inconclusive and strict

```sh
./bloodpipe diff --json oracle/vectors/baseline-b/events.jsonl oracle/vectors/truncated-last/events.jsonl; echo "exit $?"
./bloodpipe diff --json --strict oracle/vectors/baseline-b/events.jsonl oracle/vectors/truncated-last/events.jsonl; echo "exit $?"
```

Expected: first `inconclusive` with every delta's reason `PARTIAL_INPUT`, `reasons` holding only comparability codes, a `TRUNCATED_RECORD` warning with side `candidate`, exit 4; then the error envelope of `contracts/examples/diff-strict-candidate-truncated-record.json`, exit 3.

## Diff: comparability

```sh
./bloodpipe diff --json --fields comparability,reasons oracle/vectors/tested-version/events.jsonl oracle/vectors/untested-version/events.jsonl
```

Expected: `"comparability":"changed"` with `VERSION_CHANGED` and `WORKLOAD_UNVERIFIED` among the reasons.

## Help

```sh
./bloodpipe diff --help
```

Expected: the synopsis, options, exit codes, reason meanings, the stage-ID note and every `diff` row of [contracts/fields.md](./contracts/fields.md) in order. `tests/contract/test_fields.py` checks this against the schema.

## Memory discipline

```sh
python3 -I tests/limits/test_diff_memory.py
```

Expected: a pass line recording the peak resident memory of `analyse` on each of two generated 100,000-attempt logs and of `diff` on the pair, with `diff` at most the larger `analyse` peak plus 8 MiB (SO-23), and no `bloodpipe-*` directory left under the test `TMPDIR`.

## Platforms

The same commands run in CI on macOS arm64 and Linux x86-64 (`.github/workflows/ci.yml`, through `tests/run.py`).

## Platform checks

On 31 December 2026, commit `c04ced1` on `003-diff` passed both checks on macOS 15 arm64 and Ubuntu 24.04 x86-64:

| Check | Run | What it ran |
| --- | --- | --- |
| CI (task T067) | `52929292797` | `blood --frozen check`, `lint`, `test` and `build`, and `python3 -I tests/run.py`, all 17 suites. |
| Quickstart walkthrough (task T068) | `52929286014` | `.github/workflows/quickstart.yml`, which walks slice 001a's quickstart and every step of this one with its stated outcome. |

The walkthrough first failed on macOS in `tests/limits/test_diff_memory.py`: on macOS 15 the resident set counts pages the allocator has freed, so the test now compares the peak footprint there (`oracle/OPEN-QUESTIONS.md`, OQ-36). This guide gained the `tests/golden/test_diffs.py` command, so every suite of `tests/run.py` is shown in one of the two quickstarts.

