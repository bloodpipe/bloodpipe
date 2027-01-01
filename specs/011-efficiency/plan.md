# Implementation plan: work per unit of input (slice 011)

**Feature directory**: `specs/011-efficiency` (branch `011-efficiency`) | **Date**: 2027-01-01 | **Spec**: [spec.md](./spec.md)

**Governing revision**: `docs/brief.md` revision 1.0 with every accepted change through 1 January 2027, in particular the slice 011 bullet of "Accepted changes, 31 December 2026 (owner decisions on the development handoff …)" and "Accepted change, 1 January 2027 (owner decision on features before measurement)"; constitution 1.3.0. **Input**: brief section 17's plan prompt applied to slice 011: "Apply sections 5, 6 and 9 through 15. Use the pinned Blood toolchain and M0 storage decision. Define the schema, reducer keys, safe reader, error registry, fixtures, offline test commands and platform checks. Record any inconsistency before implementation."

## Summary

Add an `efficiency` section to the full `analyse` result and an `efficiency_deltas` object to the full `diff` result. Six ratios (three per decimal GB of observed input, three per input byte) are pure functions of application totals slice 003 already freezes; each is an exact fraction rounded once to two places, or null with one of five registry reasons. `diff` compares the two sides' exact fractions with slice 003's delta rules and changes nothing in comparability, reasons or status. Text mode gains one block per command, help gains the new rows, `--fields` accepts the new keys, and every document moves to schema 1.3 (1.4 if slice 005 merges first). The oracle's reducer and every hand-written expectation are extended first.

## Technical context

**Language/Version**: Blood 0.0.26, pinned in `BLOOD_VERSION` (ADR 0001).

**Primary dependencies**: Blood `std` and `uint` (ADR 0002), which already provides `uint.U256`. No new dependency.

**Storage**: None new. The task store, spill runs and scratch directory are untouched (ADR 0004).

**Testing**: `blood test` for units beside each module; `oracle/check.py`; the golden, view, diff, registry, fields and schema suites under `tests/`; `tests/golden/text/derive.py --check`; one footprint measurement (research R11). Locally only the touched suites, under `nice -n 10`, one heavy process at a time; the full `tests/run.py` in CI.

**Target platform**: Apple Silicon macOS 15 or later and Linux x86-64, per ADR 0001.

**Project type**: Single native command-line program.

**Performance goals**: None claimed. Memory budget EFF-15: at most 1 MiB of extra median peak physical footprint over `main` at 100,000 attempts per side.

**Constraints**: Exact arithmetic with exit 6 on overflow; byte-identical JSON; no input text in the new fields; no ratio changes a verdict.

**Scale/scope**: Six values per side, independent of input size.

No item is left as "NEEDS CLARIFICATION"; [research.md](./research.md) records each decision.

## Constitution check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check line | Answer | Result |
| --- | --- | --- | --- |
| I. Offline operation | No network, process-spawning or remote-storage dependency; offline run. | No dependency, capability or I/O added. `tests/offline/run.sh` already runs `analyse` and `diff` with the network disabled; their output now includes the section. | Pass |
| II. Input privacy | Every decoded and emitted field named; canaries; fixtures synthetic or manifested. | No field is decoded. Emitted: ratio strings and registry codes only (EFF-16). `tests/privacy/test_canaries.py` runs `analyse` and `diff` in both modes over planted canaries, so it covers the new output unchanged. New vectors are synthetic. | Pass |
| III. Exact measured counters | Every metric maps to a section 11 row; section 12 and V06 cases are tests. | Each ratio is a quotient of section 11 totals (or slice 003's `executor_cpu_ns`) with a stated scale ([data-model.md](./data-model.md)); fractions are exact with checked U128 and U256 arithmetic (research R2). Tests: vectors derived from section 12's B; V06's zero baseline, empty samples and very large integers (`efficiency-extreme`); overflow to exit 6 in unit tests. | Pass |
| IV. Visible uncertainty | Each new failure mode has a code, status, exit and test; nothing turns unknown into zero. | Five reasons, four new, each with a vector; a null value always carries its reason; no ratio changes status, exit or reasons (EFF-06, EFF-10); `PARTIAL_INPUT` suppresses ratio deltas with exit 4. | Pass |
| V. Bounded resource use | Every growing structure has a ceiling and test. | No growing structure (data-model.md, "Growing structures"). `FrozenSide` is unchanged. Footprint measured against `main` (research R11). | Pass |
| VI. Deterministic versioned outputs | Schema validation and snapshots under two locales and time zones; major or minor stated. | Minor change, 1.3 ([contracts/schema-1.3.md](./contracts/schema-1.3.md)); 1.0 to 1.2 stay published. `tests/contract/test_schema.py` validates every document; `tests/determinism/run.sh` gains the doubled-input pair. No clock is read. | Pass |
| VII. Native Blood builds | Pinned toolchain; finish gate on both platforms. | Blood 0.0.26; `blood check`, `lint` (every package CI lints), `test` and `build` locally; both platforms in CI. | Pass |
| VIII. Fixture-driven compatibility | Every input variant fixtured; unsupported listed. | No input variant added. The FX1 captures carry the section through the reference reducer (research R10). Exclusions in the spec. | Pass |
| IX. Independent test oracles | Each expected output names its oracle. | JSON expectations are hand-written in `oracle/`; `oracle/reduce.py` is extended independently with Python's `fractions`; text goldens come from [contracts/text-output.md](./contracts/text-output.md) through `derive.py`, checked against hand-written examples. Oracle tasks precede code tasks. | Pass |
| X. Reproducible performance claims | Performance statements link to raw measurements. | No performance claim. The footprint comparison is an internal engineering measurement, recorded with raw output and host in `memory.md`. | Pass |

**Gate result (pre-research)**: pass, no exception.

**Re-check after Phase 1 design**: pass. The design adds no dependency, capability or stored structure.

## Brief inconsistencies recorded before implementation

1. **Section 6's JSON v1 example and `diff` row** list neither `efficiency` nor `efficiency_deltas`. The accepted change adds them; section 6's table should name them when the brief is next revised.
2. **`MISSING_METRIC` in two places.** It was a delta reason only; it now also explains a null efficiency value. Its fixed message ("A value is unavailable for at least one run.") reads naturally in `diff` and adequately in `analyse`; changing the message would change slice 003's contract, so it stays.
3. **Schema version collision with slice 005.** Both slices add a minor version; slice 003's "whichever lands second takes the next minor" resolves it (research R6). Recorded here so the coordinator can order the merges.
4. **Section 6's ratio precision** makes small per-byte ratios print `0.00` (research R4). The exact operands are in the same document, and no comparison uses the rounded text, so no brief change is needed.

## Project structure

### Documentation (this feature)

```text
specs/011-efficiency/
├── spec.md              # Behaviour and clarifications
├── plan.md              # This file
├── research.md          # Decisions R1 to R12
├── data-model.md        # Fraction, EfficiencyEntry, EfficiencyDelta, registry additions
├── quickstart.md        # Hand checks
├── memory.md            # EFF-15 measurements (written in implementation)
├── contracts/
│   ├── fields.md        # Help and dictionary rows
│   ├── registry.md      # Efficiency reasons
│   ├── schema-1.3.md    # Schema changes from 1.2
│   └── text-output.md   # Text blocks
├── checklists/requirements.md
└── tasks.md
```

### Source code (repository root)

```text
metrics/exact.blood            # + Fraction: round_2dp, diff_2dp, percent_2dp (U256)
metrics/exact_tests.blood      # + fraction cases, bounds and overflow
metrics/efficiency.blood       # new: EFFICIENCY_KEYS, EfficiencyEntry, efficiency_of(Analysis)
metrics/efficiency_tests.blood # new
compare/efficiency.blood       # new: EfficiencyDelta, efficiency_deltas(b, c, partial)
compare/efficiency_tests.blood # new
compare/diff.blood             # DiffResult gains efficiency_deltas
report/registry.blood          # four codes, Effect.EfficiencyReason
render/json.blood              # RESULT_KEYS gains "efficiency"; SCHEMA_VERSION 1.3
render/diff.blood              # DIFF_KEYS gains "efficiency_deltas"; text block
render/text.blood              # analyse text block
cli/fields.blood               # help rows for both commands; schema_version row
cli/args.blood                 # --fields accepts the new keys (via RESULT_KEYS / DIFF_KEYS)
schema/report-1.3.schema.json  # new; schema/README.md; schema/fixtures/1.3/
oracle/reduce.py, oracle/check.py, oracle/vectors/generate.py, oracle/vectors/*/expected.json, oracle/diffs/*.json
tests/golden/text/derive.py and new text goldens; tests/contract/test_fields.py, test_schema.py, test_registry.py
tests/determinism/run.sh       # + the doubled-input pair
```

**Structure decision**: The ratio logic sits in `metrics/` beside the other exact figures, the delta logic in `compare/` beside `delta.blood`, following slice 003's split between computation and comparison; renderers only format.

## Phase 0 and Phase 1 outputs

- [research.md](./research.md): R1 to R12.
- [data-model.md](./data-model.md), [contracts/](./contracts/), [quickstart.md](./quickstart.md).

## Traceability

| Accepted-change clause | Where |
| --- | --- |
| Versioned `efficiency` section in full `analyse` and `diff` | EFF-01, EFF-07, EFF-11; schema-1.3.md. |
| Reusing slice 003's totals, attempt selection and coverage rules | EFF-03, EFF-06; research R1. |
| Absolute metrics kept alongside | EFF-06, EFF-10: no existing field changes. |
| The six fields; CPU from the CPU counter, never run time | EFF-01, EFF-03; data-model.md keys. |
| Decimal GB | EFF-03. |
| Exact numerator and denominator internally, checked arithmetic | EFF-04, EFF-08; research R2. |
| Null with a reason for a missing, incomplete or zero denominator | EFF-05; registry.md. |
| Zero baseline ratio: absolute delta, no percentage | EFF-09. |
| Input counters are observed reads, never "dataset size" | EFF-14; text-output.md; fields.md. |
| Every comparability warning kept; a ratio never overrides an inconclusive verdict | EFF-10; pairs `efficiency-input-doubled`, `efficiency-partial`. |
| No core-hours per TB; no per-record or output ratios | Spec, Permitted exclusions. |
| Small known-answer set, scripted | Research R9; the new vectors and pairs, run by `oracle/check.py` and `tests/golden/`. |
| Memory budget as physical footprint | EFF-15; research R11; memory.md. |

## Complexity tracking

No constitution exception.
