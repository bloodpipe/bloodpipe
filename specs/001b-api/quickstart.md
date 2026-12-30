# Quickstart: validate `bloodpipe api`

This guide runs every check that proves slice 001b works. Each check names its oracle; none compares Bloodpipe with itself or with the prototype.

## Prerequisites

You need these on the machine:

- The pinned Blood toolchain (`BLOOD_VERSION`, 0.0.26) on `PATH`, as for 001a.
- Python 3.14 or later with the standard library, because `goldens/check.py` imports `compression.zstd` for the compressed golden files.
- `tests/setup.sh` run once (it installs the hash-pinned test dependencies into `.venv`).
- For the JVM ground truth only: Docker with FX1's Spark 4.1.4 image, from which `tests/jvm/jars.sh` copies the Jackson and Scala jars.
- For extra coverage only: the public corpus, fetched with `python3 -I fixtures/fetch.py fetch`, and the local goldens under `goldens/.local/`.

## Build

To build and run the unit tests, run these commands from the repository root:

```sh
blood check && blood lint
blood test
blood build -o bloodpipe
```

## Ask for an answer

To see `api` answer a committed FX1 capture, run:

```sh
./bloodpipe api fixtures/spark/4.1.4/plain/events/local-1798569272368 /applications
./bloodpipe api fixtures/spark/4.1.4/plain/events/local-1798569272368 '/applications/local-1798569272368/jobs?status=succeeded'
./bloodpipe api fixtures/spark/4.1.4/plain/events/local-1798569272368 /applications/local-1798569272368/logs > logs.zip
```

The first prints the History Server's application list, ending with `endTimeEpoch`, `lastUpdatedEpoch` and `startTimeEpoch` in that order, and exits 0. The last writes a ZIP; without the redirect, on a terminal, it refuses with `UNSAFE_TERMINAL_OUTPUT` and exits 2.

## Check against the History Server goldens (acceptance, SO-07)

The oracle is the pinned History Server 4.1.4, through the committed goldens; `goldens/check.py` applies `eval/parity/diff.py`'s comparison, which checks member order with N6 (commit `3c5b83c`). `tests/api/test_goldens.py` wraps the first command with the strict rules of task T050 (no `whitespace` notes, only the normalisations each golden lists):

```sh
python3 -I goldens/check.py --cmd './bloodpipe api {log} {endpoint}' 'eval-*' 'fx1-*-plain' 'fx1-*-abrupt-plain'
python3 -I tests/api/zipwrap.py --check 'eval-*' 'fx1-*-plain' 'fx1-*-abrupt-plain'
```

Expected: every response is exact or equal under a normalisation its golden lists, no `whitespace` note, `differ 0`, at least 95% exact, and exit 0. Acceptance (task T089) also needs the synthetic corner cases' goldens (owner item O4) and `python3 -I tests/api/test_cases.py` with no skipped case. The second command runs the same check on a single-file ZIP of each input, whose member has the staged name.

For extra coverage and the "loads more" criterion, with the fetched corpus and local goldens present:

```sh
python3 -I goldens/check.py --local --family fetched --cmd './bloodpipe api {log} {endpoint}'
```

Single-file fetched inputs must match; inputs the History Server does not list must show "implementation refuses"; directory inputs are outside this slice and refuse with `UNSUPPORTED_INPUT`.

## Check the formatters against the JVM

The oracle is Jackson 2.21.2 and Scala 2.13.17 running in the pinned containers:

```sh
tests/jvm/jars.sh && tests/jvm/run.sh
python3 -I tests/jackson/test_ground_truth.py
python3 -I tests/jackson/test_pow10.py
```

Expected: 0 mismatches for doubles, longs, dates, strings (including lone surrogates) and Scala orders, and `tools/gen_pow10.py` regenerates `jackson/pow10_table.blood` byte for byte.

## Check the ZIP writer

The oracles are Python's `zipfile` and, when installed, Info-ZIP `unzip -t`:

```sh
python3 -I tests/api/test_logs_zip.py            # small members, many members, non-ASCII names
BLOODPIPE_SCHEDULED=1 python3 -I tests/api/test_logs_zip.py --zip64   # a generated log above 4 GiB
```

Expected: every archive opens, ZIP64 records are present exactly when a size or offset reaches 2^32 - 1, CRCs verify, and each member's SHA-256 equals the input's.

## Check streams, terminals, ceilings and determinism

```sh
python3 -I tests/api/test_cli.py
python3 -I tests/api/test_terminal.py
python3 -I tests/api/test_streams.py
python3 -I tests/api/test_ceilings.py
tests/determinism/run_api.sh
python3 -I tests/privacy/test_api_canaries.py
tests/offline/run.sh
```

Expected: usage errors exit 2 before any read; terminal runs refuse unsafe bodies and ZIPs with exit 2 and write nothing; truncated streams exit with the failure's code; every ceiling gives exit 6 with no body; bodies are byte-identical across locales and time zones; no canary reaches stderr; everything passes with the network disabled and a read-only input directory.

## Run everything

```sh
python3 -I tests/run.py
```

On release, the same commands run on macOS arm64 and Linux x86-64 in CI.
