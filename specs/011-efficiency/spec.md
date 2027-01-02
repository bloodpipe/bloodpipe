# Feature specification: work per unit of input (slice 011)

**Feature directory**: `specs/011-efficiency` (branch `011-efficiency`)

**Created**: 2027-01-01

**Status**: Specified, clarified, planned and implemented (tasks.md: 35 of 35); the pull request runs the full suite once in CI. The coordinator accepted the self-answered clarifications on 1 January 2027.

**Governing revision**: `docs/brief.md` revision 1.0 with every accepted change through 1 January 2027, in particular **"Accepted changes, 31 December 2026 (owner decisions on the development handoff "Bloodpipe development updates": slices 011 to 013)"**, whose first bullet defines this slice, and **"Accepted change, 1 January 2027 (owner decision on features before measurement)"**, which makes it active now. Slice 003's contracts (`specs/003-findings-and-diff/`) and slice 002's schema 1.2 are the base this slice extends. Constitution 1.3.0.

**Milestone and backlog**: no brief section 18 row; `docs/plan.md` S011. Slice 013 (`check` policies on two of these ratios) depends on it.

**Input**: "Slice 011, work per unit of input: a versioned `efficiency` section in full `analyse` and `diff` reports, reusing slice 003's totals, attempt selection and coverage rules, with absolute metrics kept alongside. Fields: `wall_ms_per_input_gb`, `executor_run_ms_per_input_gb`, `executor_cpu_ms_per_input_gb` (from the task CPU counter, never run time), and shuffle read, shuffle write and disk spill bytes per input byte. Decimal GB; exact numerator and denominator held internally with checked arithmetic; null with a reason for a missing, incomplete or zero denominator; a zero baseline ratio shows the absolute delta without a percentage. Input counters are observed reads, never "dataset size". Every comparability warning, including `INPUT_BYTES_CHANGED`, is kept, and a ratio never overrides an inconclusive verdict." The slice also carries a memory budget measured as physical footprint (`docs/plan.md`, coordination note of 1 January 2027).

## Scope

Requirement IDs from the brief keep their brief numbering. Requirements this spec adds use the prefix `EFF`, and continue slice 003's prefixes where they extend them (`CMP`, `TXT`, `CLI`, `LIM`).

| Kind | In scope |
| --- | --- |
| Stories | US1 (inspect a run) and US4 (compare two runs) for the new section; US5 for FR-08 as it applies to the new fields. |
| Requirements | FR-05 (workload resource consumption, normalised by observed input), FR-06 and FR-07 (directional deltas and visible uncertainty for the ratios), FR-08 (versioned JSON). EFF-01 to EFF-16. |
| Acceptance | AC-06's rules (signed difference, zero baseline, partial suppression) applied to ratios. |
| Product criteria | SC-02 (exact values against hand-checked vectors), SC-03 (byte stability), SC-04 (no value without its evidence). |
| Verification | V01, V06, V08, and the comparison half of V13 (no ratio hides a changed-input or inconclusive comparison). |
| Evaluation | The accepted change's "small known-answer set" for changed input volume, scripted. |

### Permitted exclusions

| Excluded | Basis | Where it lands |
| --- | --- | --- |
| Core-hours or core-time per TB, and any cost figure. | Accepted change: "not added without a separate owner decision, because it sits next to the rejected cost accounting". | Owner decision. |
| Per-record ratios and output ratios (per output byte or row). | Accepted change: they "wait for verified counters". | Not planned. |
| Efficiency at stage scope, and in stage rows. | The accepted change defines one section of the report; a stage's input is not the run's input, and slice 003 kept further counters out of stage rows for size (its clarification on stage-scope counters). | Not planned. |
| Efficiency in `analyse --summary` and `diff --summary`. | Accepted change: "in full `analyse` and `diff` reports". The summaries have byte ceilings (slice 003 SO-21). | Not planned. |
| `check` policies on the ratios, and `--allow-input-change`. | Accepted change, slice 013. | Slice 013. |
| The ratios in the terminal explorer. | Slice 006 renders the frozen model; it may show the section later without a contract change. | Slice 006. |
| `api` and `serve`. | They answer the History Server's documents, which have no such section. | Not applicable. |
| New Spark captures. | The known-answer set is synthetic and hand-checked; the FX1 captures already on disk are used as real-log smoke inputs. Running pinned containers is not needed to test arithmetic on counters Bloodpipe already projects. | Not planned. |

## Clarifications

### Session 2027-01-01

The specifying session answered these from the brief and its accepted changes, slice 003's contracts and data model, `oracle/` and the code on `main`. **Escalated** marks a product or scope choice for the owner; none was needed.

- Q: Which totals are the numerators and the denominator? → A: The application-scope totals slice 003 already reports, unchanged: `runtime_ms`; `metrics.executor_run_ms`; `counters.executor_cpu_ns` (`Task Metrics.Executor CPU Time`, nanoseconds, never `Executor Run Time`); `metrics.shuffle_read_bytes`, `metrics.shuffle_write_bytes` and `metrics.disk_spill_bytes`; over `metrics.input_bytes` (`Input Metrics.Bytes Read`). "Reusing slice 003's totals, attempt selection and coverage rules" means the ratio's operands are exactly those report fields, so an engineer can check each ratio against fields in the same document, and every distinct terminal attempt's counters count, retries and killed speculative copies included (brief section 11, "observed reads, including retries").
- Q: What is a decimal GB, and what are the exact formulas? → A: 10^9 bytes. With `I` the input total in bytes: `wall_ms_per_input_gb = runtime_ms × 10^9 / I`; `executor_run_ms_per_input_gb = executor_run_ms × 10^9 / I`; `executor_cpu_ms_per_input_gb = executor_cpu_ns × 10^3 / I` (nanoseconds to milliseconds is ÷ 10^6, bytes to GB is × 10^9); `shuffle_read_bytes_per_input_byte = shuffle_read_bytes / I`, and the same for shuffle write and disk spill. Each quotient is held as an exact fraction and rounded once, half away from zero, to two places (brief section 6's ratio type).
- Q: How is a value shown that rounds to `"0.00"` although its numerator is positive (for example 4,096 spill bytes over 2 GB)? → A: As `"0.00"`, because section 6 fixes ratios at two places. The exact operands are the report fields named above, so nothing is lost, and every comparison (deltas here, policies in slice 013) uses the exact fractions, never the rounded text. A second, more precise representation would duplicate fields the agent-cost evidence says to keep few (`eval/results/U0-run2.md`).
- Q: What shape does each field take? → A: An object `{"value", "reason"}`: `value` is the ratio string or null; `reason` is null when `value` is defined and a registry code when it is null. The accepted change requires "null with a reason", and a bare null cannot carry one.
- Q: Which reasons exist, and in which order are they tested? → A: The denominator first, because it governs all six fields alike; then the numerator. `MISSING_INPUT` when `metrics.input_bytes` has no samples (no measured attempt carried `Bytes Read`, including when no attempt was measured); `INCOMPLETE_INPUT` when some but not all measured attempts carried it; `ZERO_INPUT` when its total is a measured zero; then `MISSING_METRIC` when the numerator has no samples, or `runtime_ms` is null; `INCOMPLETE_METRIC` when some but not all measured attempts carried the numerator's counter. `MISSING_METRIC` is slice 003's existing code with its existing meaning ("a value is unavailable"); the other four are new registry codes. The accepted change names missing, incomplete and zero denominators as three cases, so each has its own code.
- Q: Does a partial `analyse` report carry the section? → A: Yes, computed as its totals are, because slice 003's coverage rules show totals on a partial report and mark the whole report `partial`. The ratios add no status of their own.
- Q: What does `diff` add? → A: Each side's result carries its own `efficiency` (it is the full `analyse` result), and `result.efficiency_deltas` holds one delta per field with slice 003's delta shape and rules applied to exact fractions: `absolute` is `after - before` rounded to two places; `percent` is `100 × (after - before) / before` rounded to two places; `PARTIAL_INPUT` when either side is partial; `MISSING_METRIC` when either value is null; `ZERO_BASELINE` when the baseline fraction is exactly zero, which keeps `absolute` and sets `percent` to null. `before` and `after` are the sides' rounded values. A baseline that rounds to `"0.00"` but is not zero still gets a percentage.
- Q: Does any ratio change comparability, reasons or status? → A: No. `comparability`, `reasons` (including `INPUT_BYTES_CHANGED` and `INPUT_UNKNOWN`) and the status are computed exactly as slice 003 computes them, and the ratios are computed alongside. A changed input is the case the ratios exist for, so their deltas are computed under `INPUT_BYTES_CHANGED` and the reason stays in `reasons`. A partial side keeps the diff `inconclusive` with exit 4.
- Q: Why is a zero-input ratio null rather than a zero-baseline delta? → A: Division by a zero denominator is undefined, so the value itself is null (`ZERO_INPUT`), and its delta has `MISSING_METRIC`. `ZERO_BASELINE` in `efficiency_deltas` means a zero numerator over a positive input, which is a defined ratio of zero.
- Q: Which schema version? → A: The next minor after 1.2, provisionally 1.3, as a new file `schema/report-1.3.schema.json` beside the earlier ones, with 1.2 unchanged. Slice 005 (`check`) is built in parallel and also needs a minor version; slice 003's rule applies ("whichever lands second takes the next minor"), so if slice 005 merges first this slice becomes 1.4, applied on top of 005's (see "Coordination with slice 005").
- Q: Where does the section sit in the document? → A: Last in `analyse`'s result, after `counter_samples`; `efficiency_deltas` directly after `deltas` in `diff`'s result. Both are new required properties of 1.3's closed objects, which section 6's minor-version rule allows ("Minor releases may add optional fields": optional across versions, because a 1.2 document validates against 1.2), as slice 003 did for `wall_time`.
- Q: Are `--fields efficiency` and `--fields efficiency_deltas` accepted? → A: Yes. `--fields` selects any top-level result field (accepted change after U0), so both become selectable with no new flag.
- Q: What does text mode show? → A: A block after the task-time line in `analyse`, and a block after the changes in `diff`, each row with its unit and `n/a (CODE)` for a null value, worded so that no line calls input bytes a dataset size (brief section 11, input_bytes scope).
- Q: How is the memory budget defined, given that the allocator never returns memory (`docs/blood-upstream.md`)? → A: The section is six fixed-size values derived once from the frozen totals after finalisation: no structure grows with the input, nothing is buffered per task, and no allocation is repeated per event. The budget: at slice 003's memory workload (100,000 terminal attempts per side, `tests/limits/test_diff_memory.py`), the median peak physical footprint of `analyse --json` and of `diff --json` on macOS arm64 is at most 1 MiB above the same build of `main` at this slice's merge base, and slice 003's `diff` allowance (at most the larger `analyse` peak plus 8 MiB) still holds. Footprint, not resident set size, because the allocator keeps freed pages (oracle OQ-36).
- Q: Does the slice need new Spark captures for its known-answer set? → A: No. The accepted change asks for "a small known-answer set (… changed input volume …), scripted where possible". Synthetic vectors with hand-computed ratios test every rule, including doubled input with doubled work, and the existing FX1 captures serve as real-log smoke inputs checked against their own counters. See Permitted exclusions.

#### Coordination with slice 005

Slice 005 adds `check`, whose result is brief section 6's "same as diff plus policy". Three points touch it, and the coordinator settles their order at merge:

1. **Schema version.** Both slices add a minor version; the second to merge renumbers to the next one and applies its changes on top.
2. **`check`'s result.** If `check` reuses `diff`'s result object, `efficiency` (in each side) and `efficiency_deltas` appear in `check` documents once both slices have merged; whichever merges second adds them to `check`'s schema definition, fixtures and help. This slice adds no policy and changes no verdict.
3. **Registry.** Both slices add codes to `report/registry.blood` and their own `contracts/registry.md`; the second to merge resolves the array size and row order.

The field names slice 013 will reference are `efficiency.shuffle_read_bytes_per_input_byte` and `efficiency.executor_cpu_ms_per_input_gb`, and internally the exact fractions this slice exposes for them.

## User scenarios and testing *(mandatory)*

### User story 1: see work per unit of input in one run (priority P1), brief US1 and FR-05

An engineer or agent runs `analyse` on a log and reads how much wall time, executor time, CPU time, shuffle and spill the run spent per unit of input it read, next to the absolute totals, so that two runs of different sizes can be compared on a common scale.

**Why this priority**: The accepted change defines the section as the slice's purpose; everything in `diff` builds on it.

**Independent test**: Run `analyse --json` on the new oracle vectors and on every existing vector, and compare each document byte for byte with the hand-written expectation.

**Acceptance scenarios**:

1. **Given** vector E (brief section 12's baseline B, with every task reading 250,000,000 input bytes, 90,000,000 local and 60,000,000 remote shuffle bytes, writing 50,000,000 shuffle bytes, and spending 500,000,000 ns of executor CPU per 1,000 ms of run time), **when** I run `analyse --json`, **then** `efficiency` is: wall `"6000.00"`, executor run `"7500.00"`, executor CPU `"3750.00"`, shuffle read `"0.60"`, shuffle write `"0.20"`, disk spill `"0.00"`, each with reason null; `metrics` and `counters` are unchanged in meaning.
2. **Given** baseline B (input bytes a measured zero), **then** all six values are null with reason `ZERO_INPUT`.
3. **Given** the idle report (no measured attempt), **then** all six are null with `MISSING_INPUT`.
4. **Given** a log where seven of eight measured attempts carry `Bytes Read`, **then** all six are null with `INCOMPLETE_INPUT`.
5. **Given** vector E with `Executor CPU Time` absent from every task, **then** only `executor_cpu_ms_per_input_gb` is null, with `MISSING_METRIC`; with it absent from one task, `INCOMPLETE_METRIC`.
6. **Given** vector E without its application end, **then** the report is `partial`, `wall_ms_per_input_gb` is null with `MISSING_METRIC`, and the other five are defined.
7. **Given** any input, **when** I run `analyse` in text mode, **then** the efficiency block shows each value with its unit, or `n/a (CODE)`.

### User story 2: compare work per unit of input across runs (priority P1), brief US4

An engineer compares a baseline and a candidate that read different amounts of input, and sees whether the candidate did more or less work per input byte, while the report still says the inputs differ.

**Why this priority**: The brief's first proof asks whether a change "reduced work or merely moved it"; absolute deltas cannot answer that when input volume changed.

**Independent test**: Run `diff --json` on each pair in `oracle/diffs/`, including the new known-answer pairs, and compare each document byte for byte with the hand-written expectation.

**Acceptance scenarios**:

1. **Given** E and E2 (E with twice the input and the same work), **when** I run `diff --json`, **then** `reasons` includes `INPUT_BYTES_CHANGED`, comparability is `changed`, the status is `complete` with exit 0, the absolute `input_bytes` delta is `"2000000000"` (`+100.00%`), and `efficiency_deltas` gives wall `"6000.00"` to `"3000.00"`, absolute `"-3000.00"`, percent `"-50.00"`, and `-50.00%` for every other field; disk spill shows `"0.00"` to `"0.00"`, absolute `"0.00"` and percent `"-50.00"`, because the percentage is computed from exact fractions.
2. **Given** E and E3 (E with twice the shuffle read at the same input), **then** `shuffle_read_bytes_per_input_byte` goes from `"0.60"` to `"1.20"`, `"0.60"`, `"100.00"`, and `INPUT_BYTES_CHANGED` is absent.
3. **Given** a pair where either side is partial, **then** the status is `inconclusive`, exit 4, and every efficiency delta has `PARTIAL_INPUT` with `absolute` and `percent` null.
4. **Given** a baseline whose disk spill is a measured zero over positive input and a candidate with spill, **then** the spill delta has `ZERO_BASELINE`, the absolute value, and a null percent.
5. **Given** B against C (both with zero input), **then** every efficiency delta has `MISSING_METRIC` with null operands, and every slice 003 field is unchanged.
6. **Given** any pair, **when** I run `diff` in text mode, **then** an efficiency block lists each change in the style of slice 003's changes, and `diff --summary` is byte-identical to slice 003's.

### User story 3: rely on the new fields in an agent or CI job (priority P2), brief US5, FR-08

**Why this priority**: Slice 013 builds `check` policies on two of the ratios, and agents read fields through `--fields` and `--help`.

**Independent test**: Validate every document against `schema/report-1.3.schema.json`; run the new pairs under two locales and time zones and compare bytes; compare `analyse --help` and `diff --help` with `contracts/fields.md`.

**Acceptance scenarios**:

1. **Given** any `analyse` or `diff` document, **then** it validates against 1.3, and a 1.2 document still validates against 1.2.
2. **Given** `--fields efficiency` (or `efficiency_deltas` for `diff`), **then** only that field is emitted, in the normal envelope.
3. **Given** `analyse --help` and `diff --help`, **then** each lists every new field with its unit and source fields.

### Edge cases

- Overflow: every operand fits 2^88 at the 10 million attempt ceiling; each fraction, cross product and rounding step is computed in checked 256-bit arithmetic, so no real input overflows. A checked overflow would still end the run with `ARITHMETIC_OVERFLOW`, exit 6, as every other figure does.
- A numerator of zero over positive input is a defined `"0.00"`, never null.
- `runtime_ms` is null only when the application start or end is missing; `wall_ms_per_input_gb` is then null with `MISSING_METRIC`.
- Attempts without `Task Metrics` are in neither operand, as in every total (accepted change of 30 December 2026); `unmeasured_attempts` already reports them.
- Spark 3.5 reports Parquet input very differently from 4.1 (`docs/plan.md`, question on input bytes); the ratios therefore inherit `VERSION_CHANGED` and `INPUT_BYTES_CHANGED` unchanged, and help text says the denominator is observed reads.
- A value larger than any realistic one (for example one input byte and 2^64 ms) prints in full, with no exponent.

## Requirements *(mandatory)*

### Functional requirements

#### The section (FR-05)

- **EFF-01**: `analyse`'s full result MUST carry `efficiency`, after `counter_samples`, with six fields in this order: `wall_ms_per_input_gb`, `executor_run_ms_per_input_gb`, `executor_cpu_ms_per_input_gb`, `shuffle_read_bytes_per_input_byte`, `shuffle_write_bytes_per_input_byte`, `disk_spill_bytes_per_input_byte`.
- **EFF-02**: Each field MUST be `{"value": ratio|null, "reason": code|null}`, with `value` null exactly when `reason` is not.
- **EFF-03**: The operands MUST be the application-scope report fields named in Clarifications, with the formulas given there and a decimal GB of 10^9 bytes. The CPU field MUST use `Executor CPU Time`, never `Executor Run Time`.
- **EFF-04**: Each value MUST be computed from exact integers with checked arithmetic and rounded once, half away from zero, to two places, with no exponent and no sign.
- **EFF-05**: A null value MUST carry the first applicable reason of `MISSING_INPUT`, `INCOMPLETE_INPUT`, `ZERO_INPUT`, `MISSING_METRIC`, `INCOMPLETE_METRIC`, under the conditions in Clarifications.
- **EFF-06**: The section MUST appear on complete and partial reports alike and MUST NOT change status, warnings, exit code or any existing field.

#### Comparison (FR-06, FR-07; extends CMP)

- **EFF-07**: `diff`'s full result MUST carry `efficiency_deltas` after `deltas`, keyed by the six fields in EFF-01's order, each `{"before", "after", "absolute", "percent", "reason"}`.
- **EFF-08**: `before` and `after` MUST be the sides' rounded values; `absolute` and `percent` MUST be computed from the exact fractions and rounded once, with a leading `-` only when the rounded value is not zero.
- **EFF-09**: The reason MUST be the first of `PARTIAL_INPUT` (either side partial; `before` and `after` kept), `MISSING_METRIC` (either value null), `ZERO_BASELINE` (baseline fraction exactly zero; `absolute` kept, `percent` null); otherwise null.
- **EFF-10**: `comparability`, `reasons`, `settings_changes`, `deltas` and the status MUST be computed exactly as slice 003 computes them. No ratio removes, adds or suppresses a reason, and a partial side keeps the diff `inconclusive` with exit 4.

#### Contract (FR-08)

- **EFF-11**: The documents MUST declare the next schema minor version (1.3 unless slice 005 merges first), published as a new schema file beside the earlier ones with fixtures, and the earlier files MUST stay unchanged.
- **EFF-12**: The five reason codes MUST be registry codes with fixed meanings, listed in this slice's `contracts/registry.md` and `report/registry.blood`.
- **EFF-13**: `--fields` MUST accept `efficiency` for `analyse` and `diff` sides' shape, and `efficiency_deltas` for `diff`; `analyse --help` and `diff --help` MUST list every new field with its unit.
- **EFF-14** (TXT): Text mode MUST show the section in `analyse` and the deltas in `diff`, in the wording of `contracts/text-output.md`; the summaries MUST be unchanged.

#### Resource use (brief section 13)

- **EFF-15** (LIM): The section MUST be derived after finalisation from the frozen totals, with no structure that grows with the input. At slice 003's 100,000-attempt memory workload, the median peak physical footprint of `analyse --json` and `diff --json` on macOS arm64 MUST be at most 1 MiB above `main` at the merge base, and slice 003's `diff` allowance MUST still hold.

#### Privacy (brief section 13)

- **EFF-16**: The new fields MUST carry only numbers and registry codes; no text from the input reaches them.

### Key entities

- **Fraction**: an exact non-negative numerator and positive denominator, both integers, from which a value is rounded once.
- **EfficiencyEntry**: a value (ratio string or null) and a reason (code or null), plus the fraction it came from, held internally for deltas and for slice 013.
- **EfficiencyDelta**: slice 003's `Delta` shape over two EfficiencyEntries, with absolute and percent from exact fractions.

## Success criteria *(mandatory)*

### Measurable outcomes

- **SC-E1**: Every oracle vector and pair, including the new known-answer set, matches its hand-written expectation byte for byte (SC-02).
- **SC-E2**: The known-answer set covers each of EFF-05's five reasons, a defined zero, each of EFF-09's three delta reasons, doubled input with unchanged work, unchanged input with changed work, and `INPUT_BYTES_CHANGED` kept with the ratios computed.
- **SC-E3**: Every document the tests produce validates against its declared schema version, and the new pairs produce identical bytes under two locales and two time zones (SC-03).
- **SC-E4**: EFF-15's footprint comparison holds, with every measurement and the host recorded in this directory.
- **SC-E5**: `diff --summary` and `analyse --summary` output is byte-identical to `main`'s for every oracle input.

## Assumptions

- Slice 003's totals are correct and unchanged; this slice neither changes nor re-derives them.
- The oracle's reference reducer (`oracle/reduce.py`) computes the section independently with Python's `fractions`, and every expectation is written by hand from this spec, as `oracle/README.md` requires.
- Slice 006's terminal explorer needs no change: it reads the frozen model, and the section is an addition to it.
