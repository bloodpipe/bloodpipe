# Slice 002 quickstart run

Task T077: `specs/002-rolling-and-compressed/quickstart.md`, run end to end on macOS arm64 (Apple M2), Blood 0.0.26, Python 3.15.3, branch `002-rolling`, 31 December 2026. The steps that need `api` (phase 5, after slice 001b merges) are recorded as pending, and this record is completed when they run.

## Build and run the suites

| Step | Result |
| --- | --- |
| `blood build -o bloodpipe` | Built. |
| `python3 -I oracle/check.py` | 526 runs across 215 vectors and 26 diff pairs; 0 failing. |
| `python3 -I tests/run.py` | 24 suites; 0 failing. `tests/api/test_sets.py` and `tests/serve/test_sets.py` do not exist yet (phase 5, tasks T060 and T064). |

## Try it on the FX1 captures

| Command | Quickstart expects | Result |
| --- | --- | --- |
| `./bloodpipe analyse fixtures/spark/4.1.4/zstd-rolling/events/eventlog_v2_local-1798569004930` | `Source: spark, Spark version 4.1.4, 7 segments` and status `complete`. | As expected: `Coverage: complete, 4178 records, 290 ignored, 0 invalid, 0 unknown`, then `Source: spark, Spark version 4.1.4, 7 segments`; exit 0. |
| `./bloodpipe analyse --json fixtures/spark/4.1.4/abrupt-zstd/events/local-1798569592996.zstd.inprogress` | `partial` (exit 4) with `TRUNCATED_STREAM` at segment 1 and `IN_PROGRESS_INPUT`. | As expected: `partial`, exit 4, `TRUNCATED_STREAM` at segment 1 and `IN_PROGRESS_INPUT`, with the other warnings an abrupt end gives (`TRUNCATED_RECORD` at segment 1, line 739; `MISSING_APPLICATION_END`; `UNMATCHED_TASK_START`; `UNRESOLVED_JOB`; `UNRESOLVED_STAGE`). |
| `./bloodpipe api fixtures/spark/4.1.4/zstd-rolling/events/eventlog_v2_local-1798569004930 /applications` | The History Server's body for `/applications`. | Pending (phase 5): this build prints `bloodpipe: 'api' is not available in this build.` and exits 2. |

## Check against the History Server goldens

Pending (phase 5): `goldens/check.py --cmd 'bloodpipe api {log} {endpoint}'` needs `api`.

## Check AC-04

`python3 -I tests/inputs/test_equivalence.py`: 4,375 of 4,375 checks passed.

## Vendor samples

`python3 -I tests/inputs/test_vendor.py`, with the Sync Computing corpus fetched and `fixtures/vendor/databricks-rollover-order.json` approved: 99 of 99 checks passed, the approved order included.
