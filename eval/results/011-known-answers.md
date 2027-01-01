# Slice 011: known-answer set for work per unit of input

The brief's accepted change of 31 December 2026 ("Evaluation") asks each of slices 011 to 013 for a small known-answer set, scripted where possible, rather than a rerun of the agent evaluation. This is slice 011's. It is an internal check, not a published performance figure.

## Method

- **Inputs:** the 8 synthetic vectors and 6 pairs slice 011 added to `oracle/` (research R9), 4 earlier vectors that exercise the null reasons, and the FX1 Spark 3.5.10 against 4.1.4 plain captures (`oracle/diffs/fx1-3.5-vs-4.1.json`), the one real-log pair.
- **Expected values:** hand-written in each vector's `expected.json` and each pair's `diffs/*.json`, with the arithmetic in their `hand_derived` lists; the reference reducer (`oracle/reduce.py`, Python `fractions`) is checked against them by `oracle/check.py`. Nothing was taken from Bloodpipe.
- **Run:** `python3 -I eval/known_answers_011.py` with the build of this slice's implementation commit, on 1 January 2027, macOS arm64. A vector row matches when its `efficiency` section equals the expectation; a pair row matches when the whole `diff --json` envelope does.
- **No new captures:** the ratios are arithmetic over counters Bloodpipe already projects and checks on real logs, so the known answers test the arithmetic and the rules (spec, Permitted exclusions).

## Questions the set answers

| Question | Pair or vector | Answer |
| --- | --- | --- |
| Twice the input, the same work: does the report show the same work per byte as less? | `efficiency-input-doubled` | Every ratio falls by exactly 50.00%; `INPUT_BYTES_CHANGED` stays in `reasons` and comparability is `changed`. |
| The same input, twice the shuffle: is the extra work visible per byte? | `efficiency-more-shuffle` | Shuffle read per input byte 0.60 to 1.20 (+100.00%); every other ratio unchanged; no input reason. |
| Does a ratio hide an inconclusive comparison? | `efficiency-partial` | No: status `inconclusive`, exit 4, every ratio delta `PARTIAL_INPUT`. |
| A zero ratio in the baseline? | `efficiency-zero-baseline` | `ZERO_BASELINE`, the absolute change kept, no percentage. |
| A ratio undefined on one side? | `efficiency-missing`, `efficiency-input-vanishes` | `MISSING_METRIC`, the defined side's value kept. |
| Real logs with very different input counters? | `fx1-3.5-vs-4.1` | Every ratio rises about 53 to 60 times because Spark 4.1.4 reports about 53 times fewer input bytes for the same Parquet read; `INPUT_BYTES_CHANGED` and `VERSION_CHANGED` say so, and the input counter is read as observed reads, not dataset size. |

## Results

Every row matches its hand-written expectation (19 of 19).

| Vector | Values or reasons, in key order | Exit | Matches |
| --- | --- | --- | --- |
| `efficiency-e` | 6000.00, 7500.00, 3750.00, 0.60, 0.20, 0.00 | 0 | yes |
| `efficiency-e2` | 3000.00, 3750.00, 1875.00, 0.30, 0.10, 0.00 | 0 | yes |
| `efficiency-e3` | 6000.00, 7500.00, 3750.00, 1.20, 0.20, 0.00 | 0 | yes |
| `efficiency-no-cpu` | 6000.00, 7500.00, MISSING_METRIC, 0.60, 0.20, 0.00 | 0 | yes |
| `efficiency-cpu-incomplete` | 6000.00, 7500.00, INCOMPLETE_METRIC, 0.60, 0.20, 0.00 | 0 | yes |
| `efficiency-no-end` | MISSING_METRIC, 7500.00, 3750.00, 0.60, 0.20, 0.00 | 4 | yes |
| `efficiency-no-spill` | 6000.00, 7500.00, 3750.00, 0.60, 0.20, 0.00 | 0 | yes |
| `efficiency-extreme` | 2000000000000.00, 18446744073709551615000000000.00, 18446744073709551615000.00, 0.00, 0.00, 0.00 | 0 | yes |
| `baseline-b` | ZERO_INPUT, ZERO_INPUT, ZERO_INPUT, ZERO_INPUT, ZERO_INPUT, ZERO_INPUT | 0 | yes |
| `idle` | MISSING_INPUT, MISSING_INPUT, MISSING_INPUT, MISSING_INPUT, MISSING_INPUT, MISSING_INPUT | 0 | yes |
| `input-bytes-b` | 1500000000.00, 1875000000.00, 0.00, 0.10, 0.00, 0.51 | 0 | yes |
| `input-bytes-missing` | INCOMPLETE_INPUT, INCOMPLETE_INPUT, INCOMPLETE_INPUT, INCOMPLETE_INPUT, INCOMPLETE_INPUT, INCOMPLETE_INPUT | 0 | yes |

| Pair | Efficiency deltas, in key order | Reasons | Status and exit | Matches |
| --- | --- | --- | --- | --- |
| `efficiency-input-doubled` | 6000.00 to 3000.00, -3000.00 (-50.00%); 7500.00 to 3750.00, -3750.00 (-50.00%); 3750.00 to 1875.00, -1875.00 (-50.00%); 0.60 to 0.30, -0.30 (-50.00%); 0.20 to 0.10, -0.10 (-50.00%); 0.00 to 0.00, 0.00 (-50.00%) | INPUT_BYTES_CHANGED, VERSION_UNKNOWN, WORKLOAD_UNVERIFIED | complete, exit 0 | yes |
| `efficiency-more-shuffle` | 6000.00 to 6000.00, 0.00 (0.00%); 7500.00 to 7500.00, 0.00 (0.00%); 3750.00 to 3750.00, 0.00 (0.00%); 0.60 to 1.20, 0.60 (100.00%); 0.20 to 0.20, 0.00 (0.00%); 0.00 to 0.00, 0.00 (0.00%) | VERSION_UNKNOWN, WORKLOAD_UNVERIFIED | complete, exit 0 | yes |
| `efficiency-partial` | PARTIAL_INPUT; PARTIAL_INPUT; PARTIAL_INPUT; PARTIAL_INPUT; PARTIAL_INPUT; PARTIAL_INPUT | VERSION_UNKNOWN, WORKLOAD_UNVERIFIED | inconclusive, exit 4 | yes |
| `efficiency-zero-baseline` | 6000.00 to 6000.00, 0.00 (0.00%); 7500.00 to 7500.00, 0.00 (0.00%); 3750.00 to 3750.00, 0.00 (0.00%); 0.60 to 0.60, 0.00 (0.00%); 0.20 to 0.20, 0.00 (0.00%); 0.00 to 0.00, 0.00 (ZERO_BASELINE) | VERSION_UNKNOWN, WORKLOAD_UNVERIFIED | complete, exit 0 | yes |
| `efficiency-missing` | 6000.00 to 6000.00, 0.00 (0.00%); 7500.00 to 7500.00, 0.00 (0.00%); MISSING_METRIC; 0.60 to 0.60, 0.00 (0.00%); 0.20 to 0.20, 0.00 (0.00%); 0.00 to 0.00, 0.00 (0.00%) | VERSION_UNKNOWN, WORKLOAD_UNVERIFIED | complete, exit 0 | yes |
| `efficiency-input-vanishes` | MISSING_METRIC; MISSING_METRIC; MISSING_METRIC; MISSING_METRIC; MISSING_METRIC; MISSING_METRIC | INPUT_BYTES_CHANGED, VERSION_UNKNOWN, WORKLOAD_UNVERIFIED | complete, exit 0 | yes |
| `fx1-3.5-vs-4.1` | 85177933.73 to 5068634969.33, 4983457035.60 (5850.64%); 122717785.71 to 7310966257.67, 7188248471.96 (5857.54%); 39544252.37 to 2283501708.72, 2243957456.34 (5674.55%); 28.56 to 1525.00, 1496.44 (5239.93%); 15.63 to 834.81, 819.17 (5239.93%); 0.00 to 0.00, 0.00 (ZERO_BASELINE) | INPUT_BYTES_CHANGED, VERSION_CHANGED, WORKLOAD_UNVERIFIED | complete, exit 0 | yes |
