# Tasks: work per unit of input (slice 011)

**Input**: [spec.md](./spec.md), [plan.md](./plan.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/](./contracts/).

**Rules**: Oracle and failing tests come before the code they test (constitution IX). `[P]` marks tasks on disjoint files that can run in parallel. Local checks run under `nice -n 10`, one heavy process at a time; the full `tests/run.py` runs in CI only. Each checkpoint names its verification command.

## Phase 1: set-up

- [x] T001 Confirm the branch holds `origin/main` (`git merge origin/main`), record the merge base in [memory.md](./memory.md), and build that commit's binary to `$TMPDIR/bloodpipe-011-main/bloodpipe` from a detached worktree under `$TMPDIR` (research R11). Verify: `$TMPDIR/bloodpipe-011-main/bloodpipe --version`.

## Phase 2: oracle and contracts (blocks every story)

- [x] T002 [P] Extend `oracle/reduce.py` with the `efficiency` section: six entries from the result's own totals with `fractions.Fraction`, the five reasons in data-model.md order, rounding half away from zero; `schema_version` 1.3 (EFF-01 to EFF-06).
- [x] T003 Extend `oracle/reduce.py`'s `diff` with `efficiency_deltas` from exact fractions (EFF-07 to EFF-10), and `oracle/check.py` with `SCHEMA_VERSION` 1.3 and two deliberate-failure self-tests: a wrong efficiency value, and a reducer that rounds before taking a delta.
- [x] T004 [P] Add the eight vectors of research R9 to `oracle/vectors/generate.py`, generate them, and describe each in `oracle/vectors/README.md`.
- [x] T005 Hand-write `expected.json` for the eight new vectors, each with `brief_states` and `hand_derived` arithmetic (spec US1 scenarios 1 to 6).
- [x] T006 Add `efficiency` by hand to the 17 full expectations, and `set` entries to every `same_as` vector whose section differs from its base (at least `input-bytes-b`, `input-bytes-missing` and vectors with no measured attempt).
- [x] T007 Add the six new pairs of research R9 to `oracle/diffs/`, and `efficiency_deltas` by hand to the 26 existing pairs, hand-checking `fx1-3.5-vs-4.1` from its two sides' counters.
- [x] T008 Run `python3 -I oracle/check.py` until it passes; resolve each disagreement from the spec by hand, never from the reducer. Record any reading the spec left open in `oracle/OPEN-QUESTIONS.md`; update `oracle/README.md`.
- [x] T009 [P] Write `schema/report-1.3.schema.json` per [contracts/schema-1.3.md](./contracts/schema-1.3.md), `schema/fixtures/1.3/` by hand from the oracle expectations, and `schema/README.md`; extend `tests/contract/test_schema.py` to check 1.3 is 1.2 plus exactly these changes, validate every document against 1.3, keep 1.0 to 1.2 fixtures on their own schemas, and reject broken efficiency entries (value and reason both set or both null, `-0.00`). Verify: `uv run --no-project --with jsonschema python3 -I oracle/check.py --schema`.
- [x] T010 [P] Teach `tests/contract/test_registry.py` to parse `specs/011-efficiency/contracts/registry.md` (the efficiency reasons table).
- [x] T011 [P] Teach `tests/contract/test_fields.py` slice 011's rows, their placement and the `<efficiency>` placeholder.
- [x] T012 [P] Extend `tests/golden/text/derive.py` with both text blocks from [contracts/text-output.md](./contracts/text-output.md); add the block by hand to every existing `analyse` and `diff` text golden; add `efficiency-e.txt`, `diff-efficiency-input-doubled.txt` and `diff-efficiency-partial.txt`. Verify: `python3 -I tests/golden/text/derive.py --check`.

**Checkpoint**: `oracle/check.py --schema` and `derive.py --check` pass; the Blood build still emits 1.2, so the golden suites fail as expected.

## Phase 3: user story 1, one run (P1)

- [x] T013 [P] [US1] Unit tests in `metrics/exact_tests.blood` for `Fraction`: rounding half away from zero, `0.00` for a positive tiny value, the largest bounded operands, signed differences and percentages, and overflow mapping to `ArithOverflow`.
- [x] T014 [US1] Implement `Fraction` and its operations in `metrics/exact.blood` on `uint.U256` (research R2). Verify: `nice -n 10 blood test`.
- [x] T015 [P] [US1] Unit tests in `metrics/efficiency_tests.blood` for `efficiency_of`: each reason, precedence, a defined zero, partial reports.
- [x] T016 [US1] Implement `metrics/efficiency.blood`: `EFFICIENCY_KEYS`, `EfficiencyEntry`, `efficiency_of(a: Analysis)`.
- [x] T017 [US1] Add `MISSING_INPUT`, `INCOMPLETE_INPUT`, `ZERO_INPUT`, `INCOMPLETE_METRIC` and `Effect.EfficiencyReason` to `report/registry.blood` and its tests.
- [x] T018 [US1] Emit `efficiency` in `render/json.blood` (`RESULT_KEYS`, `ALL_RESULT_KEYS`, `SCHEMA_VERSION` 1.3) and update `cli/args_tests.blood` and `render/json_tests.blood`.
- [x] T019 [US1] Print the `analyse` block in `render/text.blood`, with `render/text_tests.blood`.
- [x] T020 [US1] Add slice 011's `analyse` rows and the 1.3 `schema_version` row to `cli/fields.blood`.
- [x] T021 [US1] Verify: `blood --frozen build`, then `tests/golden/test_vectors.py`, `test_views.py`, `test_captures.py`, `contract/test_registry.py`, `contract/test_fields.py`, `contract/test_schema.py` and the text goldens for `analyse`.

**Checkpoint**: every `analyse` expectation matches byte for byte.

## Phase 4: user story 2, two runs (P1)

- [x] T022 [P] [US2] Unit tests in `compare/efficiency_tests.blood`: each delta reason and its precedence, exact percentages from rounded-zero operands, sign rules.
- [x] T023 [US2] Implement `compare/efficiency.blood` and add `efficiency_deltas` to `DiffResult` in `compare/diff.blood`; extend `compare/diff_tests.blood` to assert comparability, reasons and status are unchanged.
- [x] T024 [US2] Emit `efficiency_deltas` in `render/diff.blood` (`DIFF_KEYS`, `ALL_DIFF_KEYS`) and print the `diff` text block.
- [x] T025 [US2] Add slice 011's `diff` rows to `cli/fields.blood`.
- [x] T026 [US2] Verify: `tests/golden/test_diffs.py`, the `diff` text goldens, `contract/test_fields.py` and `contract/test_schema.py`.

**Checkpoint**: every pair matches byte for byte; `diff --summary` unchanged (SC-E5).

## Phase 5: user story 3, agents and CI (P2)

- [x] T027 [US3] Confirm `tests/determinism/run.sh` covers the new vectors and pairs: it already runs every oracle vector and pair, so no edit was needed; run alone, 14,736 runs byte-identical.
- [x] T028 [US3] Add `--fields efficiency` and `--fields efficiency_deltas` views to the oracle expectations (T005, T007) and confirm `cli/args.blood` accepts them through `RESULT_KEYS` and `DIFF_KEYS`.
- [x] T029 [US3] Confirm `tests/privacy/test_canaries.py` and `tests/offline/run.sh` pass unchanged with the new output (run each alone).

## Phase 6: memory and known answers

- [x] T030 Measure EFF-15 per research R11 with `$TMPDIR/bloodpipe-011-main/bloodpipe` and the branch build; record raw output, host, load average and commits in [memory.md](./memory.md); run `tests/limits/test_diff_memory.py`.
- [x] T031 Write `eval/results/011-known-answers.md`: the known-answer set (vectors, pairs, FX1 captures), the value each must give and the real binary's result for each.

## Phase 7: polish and finish gate

- [x] T032 [P] Add the section to `CHANGELOG.md` (unreleased) and to the README's JSON contract if it lists result fields.
- [x] T033 Finish gate: `blood check`, `blood --frozen lint` in every package `ci.yml` lints, `blood test`, `blood build`.
- [x] T034 Review `git diff --cached` for the public-repository rules; push the branch; open the pull request when every task above is done; let CI run the full suite once.
- [x] T035 Tick this file. `docs/plan.md`'s S011 row is the coordinator's (owner decision, 1 January 2027: agents do not edit status rows, to avoid merge conflicts); this slice leaves it untouched.

## Dependencies

- Phase 2 blocks Phases 3 to 5. Within it, T002 and T003 precede T008; T004 precedes T005; T005 and T006 precede T007.
- T013 precedes T014; T015 precedes T016; T014 precedes T016 and T023.
- Phase 3 precedes Phase 4 (the diff renders each side's section).
- T030 needs T001 and Phase 4.

## Analysis (`/speckit.analyze`, 1 January 2027)

Coverage: every EFF requirement maps to at least one task (EFF-01 to EFF-06: T002, T005, T006, T013 to T021; EFF-07 to EFF-10: T003, T007, T022 to T026; EFF-11: T009; EFF-12: T010, T017; EFF-13: T011, T020, T025, T028; EFF-14: T012, T019, T024; EFF-15: T001, T030; EFF-16: T029). Every success criterion has a verifying task (SC-E1: T008, T021, T026; SC-E2: T004, T007, T031; SC-E3: T009, T027; SC-E4: T030; SC-E5: T026).

Constitution: no conflict with a MUST rule. Oracle tasks (T002 to T012) precede the code they test (IX); no new growing structure (V); schema change is minor and republished (VI).

Findings, all resolved in the artefacts above:

1. The spec's "optional fields" wording against 1.3's `required` keys: consistent with slice 003's precedent (optional across versions, required within 1.3); stated in the spec's Clarifications.
2. `MISSING_METRIC`'s fixed message names "at least one run" in an `analyse` context: kept, recorded as plan inconsistency 2.
3. No new test suite is added, so `tests/run.py`'s `SUITES` and `SHARDS` need no change.
