# Research: work per unit of input (slice 011)

Each decision gives what was chosen, why, and what was rejected. Numbering starts at R1 for this slice.

## R1. Operands come from the frozen report, not from new projections

**Decision**: The six ratios are pure functions of the application-scope fields slice 003 already freezes: `Analysis.runtime`, `Analysis.metrics` (totals, samples and `measured`) and `Analysis.counters` (`executor_cpu_ns` total and samples). No event field, task-store column or spill-run field is added.

**Rationale**: The accepted change says "reusing slice 003's totals, attempt selection and coverage rules". Using the same fields makes every ratio checkable against numbers in the same document, and it keeps the replay path, the task store and their memory untouched.

**Rejected**: Accumulating separate numerators during replay. It would duplicate slice 003's null rules and open a way for the two to disagree.

## R2. Exact fractions in checked 128-bit and 256-bit arithmetic

**Decision**: A `Fraction` holds a numerator and a denominator as `Sum` (128-bit). The scale factor is folded into the numerator (`runtime_ms × 10^9`, `executor_run_ms × 10^9`, `executor_cpu_ns × 10^3`, or the byte total unscaled). Rounding to two places, the difference of two fractions and the percentage are computed in `uint.U256`, which the pinned `uint` package (ADR 0002) already provides, so no dependency is added.

**Bounds**: At the 10 million task-attempt ceiling each total is below 10^7 × 2^64 < 2^88, and `runtime_ms` is below 2^64. A scaled numerator is below 2^88 × 10^9 < 2^118, inside 128 bits. A cross product `a × d` is below 2^118 × 2^88 = 2^206, and the rounding step multiplies by at most 200 × 100 (percentage and half-up), below 2^221, inside 256 bits. Every step is still a checked operation, so a bound that does not hold ends the run with `ARITHMETIC_OVERFLOW`, exit 6 (brief section 11), never a wrap.

**Rejected**: Floating point (inexact, brief section 11); reducing fractions by their greatest common divisor first (it changes no result and adds work); a 512-bit type (not needed under the bounds).

## R3. Reason precedence: denominator, then numerator

**Decision**: `MISSING_INPUT` (`samples.input_bytes` is 0), `INCOMPLETE_INPUT` (above 0 and below `measured`), `ZERO_INPUT` (total exactly 0), then `MISSING_METRIC` (numerator's samples 0, or `runtime_ms` null), `INCOMPLETE_METRIC` (numerator's samples above 0 and below `measured`).

**Rationale**: The denominator is shared by all six fields, so a denominator problem shows the same reason on all six and a numerator problem shows on one. The accepted change lists missing, incomplete and zero denominators as separate cases, so each has a code. For the numerator, "missing" and "incomplete" mirror the denominator's codes; `MISSING_METRIC` already exists with the meaning "a value is unavailable" and is reused rather than duplicated.

**Rejected**: One code for every null (loses the accepted change's distinction); reusing `INPUT_UNKNOWN` (a comparison reason about two runs, not one).

## R4. Two decimal places, with the exact operands in the same document

**Decision**: Values are brief section 6 ratio strings, rounded once, half away from zero, to two places. A small positive ratio can print `"0.00"`; the operands it came from are the report fields named in R1, and all comparisons use the exact fractions.

**Rationale**: Section 6 fixes ratio precision. Emitting the numerator and denominator again, or a second precise value, would add twelve strings to every report for a case the existing fields already answer, against U0 run 2's evidence that agents pay for every field (`eval/results/U0-run2.md`).

**Rejected**: More decimal places (breaks the ratio type); per-GB units for spill (departs from the accepted change's "bytes per input byte").

## R5. Computed at render and compare time, never stored

**Decision**: `efficiency_of(a: Analysis)` returns six entries, each holding an optional `Fraction` and an optional reason, computed when a view needs them. `diff` computes both sides' entries from the two `FrozenSide.result` values it already keeps.

**Rationale**: A `FrozenSide` already holds every operand, so its size is unchanged (slice 003 LIM-05) and nothing new stays alive between passes. The work is a few dozen integer operations per document.

**Memory**: No allocation grows with the input. The entries are fixed-size values; the only heap use is the output text, as for every other field. Because Blood's allocator never returns freed memory (`docs/blood-upstream.md`), the point that matters is that nothing is allocated per event or per task, which holds by construction.

## R6. Schema 1.3, and coordination with slice 005

**Decision**: `schema/report-1.3.schema.json` is 1.2 plus this slice's additions ([contracts/schema-1.3.md](./contracts/schema-1.3.md)); 1.2 stays published unchanged. If slice 005 merges first with 1.3, this slice renumbers to 1.4 and applies its additions on top of 005's, by the rule slices 002 and 003 used (`schema/README.md`, escalation E2).

**Rationale**: Section 6 allows a minor version to add optional fields; constitution VI requires republishing beside the earlier file.

## R7. Deltas of ratios use exact fractions

**Decision**: For baseline `a/b` and candidate `c/d`: `absolute` is `(c·b − a·d) / (b·d)` rounded to two places with its sign; `percent` is `100 × (c·b − a·d) / (a·d)` rounded to two places, defined only when `a > 0`. `before` and `after` are the two rounded values. Reasons in order: `PARTIAL_INPUT`, `MISSING_METRIC`, `ZERO_BASELINE`.

**Rationale**: Section 7 and constitution III forbid comparing rounded display values. Slice 003's `delta_of` already orders the same reasons; `UNTIMED_INTERVALS` does not apply, because no ratio is an interval union.

**Consequence**: A pair can show `"0.00"` to `"0.00"` with `percent` `"-50.00"` (disk spill in the doubled-input pair). This is correct and is stated in help.

## R8. Text wording avoids "dataset size"

**Decision**: The `analyse` block heading is `Work per unit of input (input is bytes read, retries included, not dataset size; GB is 10^9 bytes):`; rows read `wall time: 6000.00 ms per input GB`, `shuffle read: 0.60 bytes per input byte`, or `n/a (ZERO_INPUT)`. The `diff` block heading is `Work per unit of input (candidate minus baseline):`, with slice 003's change-line format and these units. Exact text is in [contracts/text-output.md](./contracts/text-output.md).

**Rationale**: Brief section 11 defines `input_bytes` as "observed reads, including retries, no inference about unique dataset size", and the accepted change repeats it.

## R9. Oracle and goldens

**Decision**: `oracle/reduce.py` computes the section and the deltas with Python's `fractions.Fraction`, sharing no code with Bloodpipe. Every `expected.json` and `diffs/*.json` is extended by hand: 17 full expectations gain an `efficiency` object; `same_as` vectors inherit it and set only what differs; 26 existing pairs gain `efficiency_deltas`. Because most vectors read zero input bytes, most entries are `ZERO_INPUT`, with `MISSING_INPUT` for vectors with no measured attempt. `tests/golden/text/derive.py` gains the two text blocks from the same contract.

New vectors, all synthetic, written by `oracle/vectors/generate.py`:

| Vector | Built from | Tests |
| --- | --- | --- |
| `efficiency-e` | Section 12's B with input, shuffle and CPU counters (spec US1 scenario 1). | Every field defined, a positive value rounding to `"0.00"`. |
| `efficiency-e2` | E with every task's `Bytes Read` doubled. | Doubled input, same work. |
| `efficiency-e3` | E with every task's shuffle read doubled. | Same input, more shuffle. |
| `efficiency-no-cpu` | E without `Executor CPU Time` on any task. | `MISSING_METRIC` on one field. |
| `efficiency-cpu-incomplete` | E without `Executor CPU Time` on task 3. | `INCOMPLETE_METRIC`. |
| `efficiency-no-end` | E without the application end. | Partial report; `MISSING_METRIC` on wall time only. |
| `efficiency-no-spill` | E with every task's disk spill 0. | A defined `"0.00"` from a zero numerator; `ZERO_BASELINE` in a pair. |
| `efficiency-extreme` | One task: input 1 byte, `Executor Run Time` and `Executor CPU Time` 2^64 − 1, application 2^64 − 1 ms long less its start. | Largest values, full digits, no overflow. |

New pairs: `efficiency-input-doubled` (E, E2), `efficiency-more-shuffle` (E, E3), `efficiency-partial` (E, no end), `efficiency-zero-baseline` (no spill, E), `efficiency-missing` (E, no CPU), `efficiency-input-vanishes` (E, B: a defined baseline against `ZERO_INPUT`).

**Rationale**: Constitution IX; `oracle/README.md`'s rule that expectations are hand-written and the reducer is checked against them.

## R10. Real logs without new captures

**Decision**: `tests/golden/test_captures.py` already compares Bloodpipe's `analyse` on the FX1 Spark 3.5.10 and 4.1.4 captures with the reference reducer, and `oracle/diffs/fx1-3.5-vs-4.1.json` compares them. Extending the reducer extends both to the new section on real logs. The `fx1-3.5-vs-4.1` pair's `efficiency_deltas` are hand-checked from its two sides' counters, as that file's other values were.

**Rationale**: The ratios are arithmetic over counters Bloodpipe already projects and validates on real logs; new captures would test Spark, not this slice. The FX1 pair also shows the 3.5 against 4.1 input-bytes difference the plan's question log recorded, with `VERSION_CHANGED` and `INPUT_BYTES_CHANGED` kept.

## R11. The memory budget and how it is measured

**Decision**: Build `main` at the merge base and this branch, both with the release profile `tests/run.py` uses, into separate paths. Run slice 003's memory workload (`tests/limits/test_diff_memory.py`'s two 100,000-attempt logs) under `/usr/bin/time -l`, under `nice -n 10`, one process at a time, interleaving the builds (`main`, branch, `main`, branch) in every round and recording the load average before each run, and compare median peak physical footprint. Nine rounds, because at the load of slice 004's rehearsal a single `diff` sample moves by about 1.3 MiB (coordinator's instruction of 1 January 2027; `measure_footprint.py`). Pass: each median at most 1 MiB above `main`'s, and `test_diff_memory.py` passes. Raw output, host, load average and commits go to [memory.md](./memory.md).

**Rationale**: The slice's budget is stated as physical footprint because the allocator keeps freed pages (`docs/blood-upstream.md`; oracle OQ-36). 100,000 attempts per side is enough to expose any per-task or per-event allocation, costs a few seconds per run, and keeps the Mac's load light while slice 004's rehearsal is scheduled. A larger case would show the same constant.

**Rejected**: A new permanent CI test comparing against `main` (it would need two builds in every run for a constant that cannot change without a per-task structure, which review catches).

## R12. Help, fields and the `check` boundary

**Decision**: `analyse --help` and `diff --help` gain rows for every new path, with units `ms per GB` and `bytes per byte`, the source fields, and the note that input bytes are observed reads. `--fields efficiency` and `--fields efficiency_deltas` select the new keys. This slice adds nothing to `check`.

**Field names for slice 013**: `efficiency.shuffle_read_bytes_per_input_byte` and `efficiency.executor_cpu_ms_per_input_gb`, with the internal `Fraction` for exact policy comparison.
