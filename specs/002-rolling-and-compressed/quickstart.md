# Quickstart: validate slice 002

This guide shows how to check slice 002 end to end once it is implemented. Every expected value comes from `oracle/` (for `analyse`) or `goldens/shs-4.1.4/` (for `api`); never from Bloodpipe.

## Prerequisites

- The pinned Blood toolchain on `PATH` (`~/.blood/bin`, version in `BLOOD_VERSION`).
- Python 3.14 or later for the test harness and the oracle (its `compression.zstd` reads the FX1 Zstandard captures), as CI pins it.
- For the vendor tests only: the public corpus, fetched once with `python3 -I fixtures/fetch.py fetch sync-computing-logs` (network, opt-in).

## Build and run the suites

```sh
blood build -o bloodpipe
python3 -I oracle/check.py
python3 -I tests/run.py
```

`blood test` runs the codec and inventory unit tests. `tests/run.py` runs the suites tasks.md T008 lists (`tests/inputs/test_rolling.py`, `test_codecs.py`, `test_equivalence.py`, `test_vendor.py`, `tests/golden/test_v09.py`, `tests/limits/test_inventory_limits.py`, `test_codec_limits.py`, `tests/api/test_sets.py`, `tests/serve/test_sets.py`) with 001a's and 001b's, including the extended `tests/golden/test_captures.py` and `tests/api/test_goldens.py`. The vendor suite skips, with its reason, when the corpus is not fetched.

## Try it on the FX1 captures

```sh
./bloodpipe analyse fixtures/spark/4.1.4/zstd-rolling/events/eventlog_v2_local-1798569004930
./bloodpipe analyse --json fixtures/spark/4.1.4/abrupt-zstd/events/local-1798569592996.zstd.inprogress
./bloodpipe api fixtures/spark/4.1.4/zstd-rolling/events/eventlog_v2_local-1798569004930 /applications
```

Expected:

- The first report shows `Source: spark, Spark version 4.1.4, 7 segments` and status `complete`.
- The second is `partial` (exit 4) with `TRUNCATED_STREAM` at segment 1 and `IN_PROGRESS_INPUT`.
- The third prints the History Server's body for `/applications`, equal to the golden after N1 and N6.

## Check against the History Server goldens

```sh
python3 -I goldens/check.py --cmd 'bloodpipe api {log} {endpoint}' 'fx1-*'
```

Every FX1 input, the rolling, Zstandard, LZ4, Snappy, LZF and abrupt ones included, must report `differ 0`. A codec whose framing gate failed is listed in the plan's gate record, and its inputs are expected to be refused with `UNSUPPORTED_CODEC` instead.

## Check AC-04

```sh
python3 -I tests/inputs/test_equivalence.py
```

It analyses every oracle vector in every generated form and requires identical `result` members except `source` (spec EQ-01).

## Vendor samples

```sh
python3 -I tests/inputs/test_vendor.py
```

It checks the Databricks order against `fixtures/vendor/databricks-rollover-order.json`, the families, and the refusals of the bad sets (spec story 9).
