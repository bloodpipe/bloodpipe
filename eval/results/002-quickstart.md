# Slice 002 quickstart run

Task T077: `specs/002-rolling-and-compressed/quickstart.md`, run end to end on macOS arm64 (Apple M2), Blood 0.0.26, Python 3.15.3, branch `002-rolling`, 31 December 2026. The `api` steps ran after phase 5 (commit `cbaa728`, with 001b merged); the full goldens comparison over every `fx1-*` input runs in CI, as the standing rule for long runs requires, and this record is completed with its result.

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
| `./bloodpipe api fixtures/spark/4.1.4/zstd-rolling/events/eventlog_v2_local-1798569004930 /applications` | The History Server's body for `/applications`, equal to the golden after N1 and N6. | As expected: exit 0, and equal to `goldens/shs-4.1.4/fx1-4.1.4-zstd-rolling`'s `/applications` after N1 and N6 exactly, the normalisations the golden lists for that response (eval/parity/diff.py's comparison). |

## Check against the History Server goldens

Every `fx1-*` golden through `api`, in [CI run 53027302218](https://github.com/haemodynamics/bloodpipe/actions/runs/53027302218) (`goldens-002` job): every FX1 capture, 0 differing; with the set goldens, 56,327 responses, 0 differing (`eval/results/002-parity.md`). Earlier, a local run was stopped after 8 inputs (every Spark 3.5.10 capture before `zstd-rolling`: plain, Zstandard, LZ4, Snappy, LZF and the three abrupt ones), with 21,600 responses, 0 differing. The same command on the `set-*` goldens: 1,197 responses (FX2 with an index repeated before its compacted file), 0 differing; of the 14 inputs the History Server does not list, `api` refuses 10 with a named cause and lists nothing for the 4 that SHS-09 answers as the History Server does.

## Check AC-04

`python3 -I tests/inputs/test_equivalence.py`: 4,375 of 4,375 checks passed.

## Vendor samples

`python3 -I tests/inputs/test_vendor.py`, with the Sync Computing corpus fetched and `fixtures/vendor/databricks-rollover-order.json` approved: 99 of 99 checks passed, the approved order included.
