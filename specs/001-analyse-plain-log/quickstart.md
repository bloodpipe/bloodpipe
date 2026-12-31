# Quickstart and validation guide: analyse one plain Spark event log

**Feature**: [spec.md](./spec.md) · **Plan**: [plan.md](./plan.md)

This guide proves slice 001 end to end once it is implemented. Expected values come from `oracle/` and the brief, never from Bloodpipe; the contracts are in [contracts/](./contracts/).

## Prerequisites

You need the following on Apple Silicon macOS 15 or later, or Linux x86-64 with glibc 2.34 or later:

- Blood 0.0.26 under `~/.blood` (ADR 0001), with `~/.blood/bin` on `PATH` and `BLOOD_TOOLCHAIN_AUTO=0`.
- Python for the oracle and the end-to-end harness: 3.9 or later on Linux, 3.10 or later on macOS. The oracle alone runs on 3.8, but the pinned `jsonschema` dependencies of `tests/setup.sh` need 3.9, and on macOS the `pty` module of 3.9 never returns, so `tests/determinism/run.sh` hangs. The `python3` that Apple's Command Line Tools install is 3.9, so on macOS put a newer one first on `PATH`.
- For schema validation only: `jsonschema` installed by the opt-in setup script, which is the only step that uses the network.

```sh
export PATH="$HOME/.blood/bin:$PATH" BLOOD_TOOLCHAIN_AUTO=0
blood pkg fetch                   # uint 0.1.0, verified against package.lock
tests/setup.sh                    # opt-in: creates .venv with the pinned jsonschema
```

## Build and run the gates

To build and check the package, run from the repository root:

```sh
blood --frozen check
blood --frozen lint
blood --frozen test               # unit tests beside each module
blood --frozen build              # writes ./bloodpipe
python3 -I oracle/check.py        # the oracle agrees with its own expectations
python3 -I tests/run.py           # every end-to-end suite below, offline
```

`tests/run.py` exits 0 only if every suite passes. Each suite can also run alone, as listed below.

## Validation scenarios

### Inspect a run (US1)

To check the section 6 and section 12 results, run:

```sh
./bloodpipe analyse --json oracle/vectors/idle/events.jsonl
./bloodpipe analyse oracle/vectors/baseline-b/events.jsonl
python3 -I tests/golden/test_vectors.py
```

Expected outcomes:

- The idle report equals the brief's section 6 example in compact form with the accepted fields `settings` (all null), `tasks.speculative` (0) and `unmeasured_attempts` (0) added, exit 0.
- The baseline B text equals the worked example in [contracts/text-output.md](./contracts/text-output.md): `Wall time: 12.00 s`, `8 success`, `shuffle read: 800 B` (AC-01).
- `test_vectors.py` compares each US1 vector in `oracle/vectors/` byte for byte with its `expected.json` and checks the exit code, and compares text mode with the hand-written goldens in `tests/golden/text/`; the damaged vectors are checked by `tests/inputs/test_damaged.py` below.

To check the FX1 captures against the reference reducer, run:

```sh
python3 -I tests/golden/test_captures.py
```

It analyses `fixtures/spark/3.5.10/plain` and `fixtures/spark/4.1.4/plain`, compares each report with `python3 -I oracle/reduce.py analyse` on the same file, and checks job outcomes against the capture's `expected/job-status.json`. Both are complete, with `spark_version` `3.5.10` or `4.1.4`.

### Trust an imperfect export (US2)

```sh
python3 -I tests/inputs/test_damaged.py
./bloodpipe analyse fixtures/spark/3.5.10/abrupt-plain/events/local-1798568655026.inprogress; echo "exit $?"
```

Expected outcomes:

- Each damaged vector under `oracle/vectors/` gives the status, codes, first locations and exit code its hand-written `expected.json` states.
- The abrupt capture is `partial`, exit 4, and its warnings include `TRUNCATED_RECORD` at the last line and `IN_PROGRESS_INPUT` (AC-03); the full expectation is the reference reducer's report for the same file.
- `coverage.records` equals the number of nonblank lines in every case (SC-04).
- With `--strict`, the same inputs give `error` with the first defect's code and exit 3.

### Read a ZIP download (US2, owner decision of 30 December 2026)

```sh
python3 -I tests/inputs/test_zip.py
python3 -I tests/limits/test_zip_memory.py
```

Expected outcomes:

- Every ZIP vector built by `oracle/vectors/generate.py` (Deflate and Stored, root and one folder, with `__MACOSX/` and `.DS_Store` entries, ZIP64, data descriptors) gives a JSON report byte-identical to the plain vector's.
- The History Server `/logs` ZIPs captured from the FX1 3.5.10 image (`fixtures/spark/3.5.10/shs-zip/`, rebuilt by `fixtures/capture/shs-zip.sh`) give the reference reducer's report; so do the Sync Computing `emr.zip` and `databricks.zip` when the opt-in public corpus has been fetched (`fixtures/fetch.py`), and the suite says so when it has not.
- Two attempts give `AMBIGUOUS_ARCHIVE`; unsafe names `UNSAFE_ARCHIVE_MEMBER`; a nested archive `NESTED_ARCHIVE`; a rolling layout `UNSUPPORTED_LAYOUT`; encryption or another method `UNSUPPORTED_ARCHIVE`; a damaged central directory `CORRUPT_ARCHIVE`, all exit 3; damaged member data after valid records `CORRUPT_ARCHIVE_DATA`, exit 4; a declared size above 64 GiB `RESOURCE_LIMIT`, exit 6.
- A member of at least 4 GiB at more than 100 to 1 (the test builds a 4.3 GB member at about 229 to 1) decodes with peak resident memory under 32 MiB, and no member bytes are extracted to disk.

### Use the output in an agent or CI job (US5)

```sh
.venv/bin/python -I tests/contract/test_schema.py   # needs the .venv from tests/setup.sh
python3 -I tests/contract/test_registry.py
python3 -I tests/contract/test_fields.py
python3 -I tests/golden/test_views.py
python3 -I tests/cli/test_exit_codes.py
tests/determinism/run.sh
```

Expected outcomes:

- Every report, every file in `schema/fixtures/` and every file in [contracts/examples/](./contracts/examples/) validates against the published `schema/report-1.0.schema.json`, a copy of [contracts/report.schema.json](./contracts/report.schema.json); documents with a missing key or an unknown status do not. Each error code's real output equals its fixture.
- Every emitted code is in [contracts/registry.md](./contracts/registry.md).
- `analyse --help` lists every field of [contracts/fields.md](./contracts/fields.md), and the list matches the schema's leaf paths.
- `analyse --summary --json` on baseline B equals [contracts/examples/summary-baseline-b.json](./contracts/examples/summary-baseline-b.json), every summary is at most 4,096 bytes, and their median over the non-error summaries of the vectors is at most 1,024 bytes, with the FX1 capture and real-log sizes printed separately; `--fields` returns only the named keys in full-report order.
- Each exit code in [contracts/cli.md](./contracts/cli.md) is produced by its case, and no run exits 101.
- Every vector's JSON is byte-identical across locales, time zones, `COLUMNS` and a pseudo-terminal (SC-03).

### Privacy, limits and offline operation

```sh
python3 -I tests/privacy/test_canaries.py
python3 -I tests/limits/test_ceilings.py
tests/offline/run.sh
python3 -I tests/policy/test_source_policy.py
```

Expected outcomes:

- No canary string or control byte planted in an input text field appears in stdout or stderr (V07).
- The job and stage-attempt ceilings end the run with `RESOURCE_LIMIT`, exit 6, and leave no `bloodpipe-*` directory under `TMPDIR`; the input, store, scratch and ZIP ceilings end with exit 6, the error envelope and no leftover directory through `run()` with lowered limits (`cli/run_tests.blood`).
- The vectors pass with the network disabled and a read-only input directory (constitution principle I).
- No source file outside `spikes/` uses `@overflow(wrap)`, a network API, or a process-spawning API.

## Platform checks

Run the whole guide on both targets before the slice ships (constitution principle VII). CI runs `blood check`, `lint`, `test` and `build` and `tests/run.py` on `macos-15` and `ubuntu-24.04`.

The finish gate passed on both targets in GitHub Actions run 52861179595, on 30 December 2026, for commit `4f50a05`, with all 15 suites of `tests/run.py`.

The manual workflow `.github/workflows/quickstart.yml` walks through this guide step by step, asserting each stated outcome. It passed on `macos-15` under Python 3.10 and on `ubuntu-24.04` under Python 3.9 in GitHub Actions run 52872696925, on 31 December 2026, for commit `28e2f4a` (T097).

## Known limits of this slice

- Only one plain event file is read, given directly or inside a ZIP. Spark 4.1.4 writes Zstandard rolling logs by default, so a 4.1.4 log is readable here only if `spark.eventLog.compress=false` and `spark.eventLog.rolling.enabled=false` were set, or after it has been decompressed. Compressed files, directories, and ZIPs of rolling or compressed logs are refused with exit 3 (slice 002). To download a single attempt from a History Server, use `/api/v1/applications/<app-id>/<attempt-id>/logs`; without the attempt ID, an application with several attempts gives `AMBIGUOUS_ARCHIVE`.
- Settings are limited to the eleven allowlisted keys; other configuration is never read.
- Compatibility is claimed only for plain logs from Spark 3.5.10 and 4.1.4 (FX1). Other versions are analysed by the same rules without a claim.
- No performance figure is published by this slice (slice 004).
- After an abrupt kill (SIGKILL or power loss) a `bloodpipe-<random>` directory can remain under `TMPDIR` or `/tmp`. Check that you own it before removing it; Bloodpipe never removes other files.
