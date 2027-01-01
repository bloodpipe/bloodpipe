# Quickstart: work per unit of input (slice 011)

These steps check the slice by hand on macOS arm64 or Linux x86-64, offline, from the repository root, after `blood --frozen build` has written `./bloodpipe`.

## See the section in one run

```sh
./bloodpipe analyse --json --fields efficiency oracle/vectors/efficiency-e/events.jsonl
```

Expect every value defined: wall `6000.00`, executor run `7500.00`, executor CPU `3750.00` ms per input GB; shuffle read `0.60`, shuffle write `0.20`, disk spill `0.00` bytes per input byte, each with a null reason.

```sh
./bloodpipe analyse --json --fields efficiency oracle/vectors/baseline-b/events.jsonl
```

Expect every value null with `ZERO_INPUT`: section 12's B reads no input bytes.

## Compare two runs of different sizes

```sh
./bloodpipe diff --json oracle/vectors/efficiency-e/events.jsonl oracle/vectors/efficiency-e2/events.jsonl
```

Expect status `complete` and exit 0; `reasons` holding `INPUT_BYTES_CHANGED`, comparability `changed`; every `efficiency_deltas` entry at `-50.00` per cent, and disk spill `0.00` to `0.00` with percent `-50.00`.

```sh
./bloodpipe diff oracle/vectors/efficiency-e/events.jsonl oracle/vectors/efficiency-no-end/events.jsonl; echo "exit $?"
```

Expect `Comparison: inconclusive`, every efficiency change line ending `PARTIAL_INPUT)`, and exit 4.

## Run the slice's checks

```sh
python3 -I oracle/check.py
nice -n 10 python3 -I tests/golden/test_vectors.py
nice -n 10 python3 -I tests/golden/test_diffs.py
nice -n 10 python3 -I tests/golden/test_views.py
nice -n 10 python3 -I tests/contract/test_registry.py
nice -n 10 python3 -I tests/contract/test_fields.py
nice -n 10 .venv/bin/python -I tests/contract/test_schema.py
python3 -I tests/golden/text/derive.py --check
```

The full `tests/run.py` runs in CI only.
