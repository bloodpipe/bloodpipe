---

description: "Task list for slice 005: check, the regression policy"
---

# Tasks: `check`, the regression policy (slice 005)

**Input**: Design documents from `specs/005-check/`

**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/](./contracts/), [quickstart.md](./quickstart.md)

**Tests**: Required. Brief section 17 asks for "failing tests before feature code", and constitution principle IX requires it. Every test task comes before the code it covers and must fail when first run.

**Expected values**: Only from `oracle/` (hand-written `expected.json`, `oracle/diffs/*.json` and the new `oracle/checks/*.json`, and `oracle/reduce.py`, which is checked against them) and from the brief, through the hand-written examples in `contracts/`. Never copy Bloodpipe output into an expectation (constitution IX). Tasks marked OR1 continue task OR1 in `docs/plan.md`.

**Local load**: Never run the full `tests/run.py` or all goldens locally. Run only the suites a task touches, under `nice -n 10`, one heavy process at a time (slice 004's rehearsal shares the machine). CI runs the full suite once, on the pull request.

**Gate**: `/speckit.implement` may start once the analyse pass reports no critical, high or medium finding. The owner decided escalations E1 and E2 on 1 January 2027, both as proposed.

**Organisation**: One user story (US5, P2), plus the recipes (T25), which depend on the working command. Requirement IDs are the spec's.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel: a different file and no dependency on an unfinished task.
- **[Story]**: The user story the task serves.

---

## Phase 1: Setup

- [X] T001 Extend `tests/lib/harness.py`: run `./bloodpipe check` with two paths and options, capturing stdout bytes, stderr bytes and the exit code; load a check expectation from `oracle/checks/<name>.json` through `oracle/check.py`'s loader (research R11).
- [X] T002 [P] Register `tests/golden/test_checks.py`, `tests/limits/test_check_memory.py` and `tests/recipes/test_recipes.py` in `tests/run.py` `SUITES` (after `golden/test_diffs.py`, `limits/test_diff_memory.py` and `policy/test_source_policy.py` respectively) and in one shard of every split in `SHARDS` (the goldens and recipe suites in the macOS shard holding `golden/test_diffs.py`, the memory suite beside `limits/test_diff_memory.py`); `python3 -I tests/run.py --check-shards` passes.
- [X] T003 [P] Add `recipes/**` to `.github/workflows/ci.yml`'s gated `paths`, so a change to `recipes/opencode-check.md`, which the recipe test reads, runs CI (AGENTS.md).

**Checkpoint**: `python3 -I tests/run.py --check-shards`

---

## Phase 2: Foundational

**Purpose**: Oracle, registry, schema 1.3 (renumbered 1.4 after slice 011 merged first; see research R12) and status. The user story depends on these.

### Oracle (OR1)

- [X] T004 [OR1] Add vectors to `oracle/vectors/generate.py` (`slice_005`) and commit their inputs: `candidate-spill` (B with task 7 disk spill 8192), `missing-disk-spill` (B with task 2 lacking `Disk Bytes Spilled`) and `zero-runtime` (start and end at the same instant, no job). Existing vectors cover the rest: `wall-time-untimed` (a failed task attempt in successful jobs, no disk spill, untimed intervals) and `fx1` 3.5.10 and 4.1.4 (a failed job). Four new diff pairs carry them: `b-vs-candidate-spill`, `b-vs-missing-disk-spill`, `wall-time-untimed-vs-b` and `zero-runtime-vs-b`.
- [X] T005 [OR1] Write each new vector's `expected.json` by hand from brief sections 11 and 12 and slice 003's rules, with `brief_states` and `hand_derived` lists (`same_as` `baseline-b` with `set` where possible).
- [X] T006 [OR1] Write `oracle/checks/*.json` by hand (research R11; 23 pairs, each naming a hand-checked diff pair with `diff` and giving the status and policy by hand, as `oracle/check.py` documents), the exit code, `strict` where relevant and `views`, covering: `b-vs-c-10` (breach, exit 5; views `--summary` as `contracts/examples/check-summary-b-vs-c.json`, `--fields policy`, text); `b-vs-c-25` (pass, exit 0); `b-vs-c-24.99` (breach); `b-vs-c-not-asserted` (inconclusive, `COMPARABLE_NOT_ASSERTED`); `b-vs-truncated` (inconclusive, `PARTIAL_INPUT`; strict `TRUNCATED_RECORD` candidate); `b-vs-failed-job` (`FAILED_JOB`); `idle-vs-b` (`NO_SUCCESSFUL_JOB`); `zero-runtime-vs-b` (`ZERO_BASELINE`, `NO_SUCCESSFUL_JOB` absent because the job succeeded); `input-changed`, `version-changed`, `settings-changed` (each with its changing reason, from the existing diff pairs); `version-unknown` (not blocking); `b-vs-spill-pct-50` (disk spill +100.00% breaches 50 while the unchanged runtime passes); `b-vs-spill-bytes-4096` (pass at equality); `no-spill-vs-b-pct` (`ZERO_BASELINE` inconclusive); `no-spill-vs-b-bytes-0` (breach alongside the inconclusive percentage: POL-13); `b-vs-failed-retry-0` (breach with `ZERO_BASELINE` reason); `b-vs-missing-disk-spill` (`MISSING_METRIC`); `untimed-intervals-stage-covered` (`UNTIMED_INTERVALS`); `b-vs-c-stage-covered-0` (pass while runtime breaches); `b-vs-b-all-limits` (pass); `empty-vs-b` (error `NO_USABLE_EVENTS` baseline); `truncated-vs-two-applications` (candidate error wins); and the usage views of spec US5 scenario 13.
- [X] T007 [OR1] Add `check` to `oracle/reduce.py`, reusing its `diff` and implementing POL-01 to POL-15 independently of the Blood code (exact integers with Python `int`; parsing the limit grammars with a regular expression).
- [X] T008 [OR1] Extend `oracle/check.py`: load `oracle/checks/`, expand `$diff`, compare the reducer's check with every expectation and exit code, and add deliberate-failure self-tests that must be detected (equality treated as a breach, rounded `percent` compared, a global reason that fails to suppress a breach, an inconclusive limit outranked by pass, `PARTIAL_INPUT` left out of `policy.reasons`); add `contracts/examples/` of this slice to the example check; `oracle/README.md` documents `checks/`. **Checkpoint**: `python3 -I oracle/check.py`.

### Registry, status and schema

- [X] T009 [P] Extend `tests/contract/test_registry.py` to parse `specs/005-check/contracts/registry.md` (policy reasons with effect `PolicyReason`, status `breach`, the `check` `USAGE` message); it fails until T011.
- [X] T010 [P] Write `schema/report-1.3.schema.json` per [contracts/schema-1.3.md](./contracts/schema-1.3.md) and `schema/fixtures/1.3/` from the oracle and contract examples; extend `tests/contract/test_schema.py` to require 1.3 to differ from 1.2 in exactly the listed places, validate the 1.3 fixtures, every 1.2 fixture with `schema_version` 1.3, and every `check` document the goldens produce; update `schema/README.md`.
- [X] T011 Add to `report/registry.blood`: `COMPARABLE_NOT_ASSERTED`, `NO_SUCCESSFUL_JOB`, `FAILED_JOB` with effect `PolicyReason` and their messages; `Status.Breach` named `breach` with `exit_for_status` 5; the `check` `USAGE` message in `usage_message`; unit tests in `report/registry_tests.blood` first.
- [X] T012 Move every document to schema 1.3: `SCHEMA_VERSION` in `render/json.blood`, `oracle/reduce.py` and `oracle/check.py`; the `schema_version` of every oracle expectation that states it; `FIELD_ROWS`' envelope rows in `cli/fields.blood` and the help's `schema` mentions, per [contracts/fields.md](./contracts/fields.md) "Envelope changes"; `tests/contract/test_fields.py` reads that section. **Checkpoint**: `nice -n 10 blood test`, `python3 -I oracle/check.py`, `python3 -I tests/contract/test_registry.py`, `python3 -I tests/contract/test_fields.py`.

---

## Phase 3: User story 5, use `check` in an agent or CI job (P2)

**Goal**: `check` with the runtime and metric limits, exact verdicts and exit codes, in every view.

**Independent test**: `python3 -I tests/golden/test_checks.py` and `nice -n 10 blood test`.

### Tests first

- [X] T013 [P] [US5] `compare/policy_tests.blood`: eligibility (each POL-05 condition alone and all together, sorted, unknowns excluded); per-limit rules (POL-07 to POL-09) including AC-07's 25.00 against 10.00, 25.00 and 24.99; equality and one-above in the last place at small values and at 2^64 - 1; a decrease; zero baseline for each kind; aggregation (POL-13) over every combination of two verdicts; overflow with `Sum.max_value()` failing `ArithOverflow`; `tasks.failed` deltas.
- [X] T014 [P] [US5] `cli/args_tests.blood`: every accepted and refused value of [contracts/cli.md](./contracts/cli.md)'s grammars; repeats; `--comparable=yes`; `--top`; path counts; `--summary` with `--fields`; `--fields` without `--json`; `--fields policy`; `--help` alone; JSON-mode recognition; the E1 rule; `check` no longer unavailable.
- [X] T015 [P] [US5] `render/check_tests.blood`: the `policy` object bytes of spec scenario 1, a `null` `max_runtime_increase_pct` path, limit texts of [contracts/text-output.md](./contracts/text-output.md), and the text block of both worked examples.
- [X] T016 [P] [US5] `tests/golden/test_checks.py`: run every `oracle/checks/` pair and view, compare bytes and exit codes, and the two text goldens `tests/golden/text/check-b-vs-c.txt` and `check-summary-not-asserted.txt`, written by hand from the contract's worked examples plus slice 003's goldens (documented in `tests/golden/text/README.md`); check every `--summary` size against 8,192 bytes, including a constructed worst case (all five limits, every global reason) (SO-50, SO-53).
- [X] T017 [P] [US5] `tests/cli/test_exit_codes.py`: `check` exits 0, 2, 3, 4, 5, 6 (a lowered ceiling), 130 (SIGINT) and 1 (`OUTPUT_FAILED` on a closed stdout), each with its stream contract; no `bloodpipe-*` directory remains.
- [X] T018 [P] [US5] `tests/contract/test_fields.py`: `check --help`'s field rows equal [contracts/fields.md](./contracts/fields.md)'s `check` sections with the `<diff result path>` and `<diff summary result path>` expansions, and match the 1.3 schema's `check` branch (SO-52).

### Implementation

- [X] T019 [US5] `compare/policy.blood`: `LimitDef`, `LIMIT_DEFS`, `Verdict`, `Blocks`, `LimitResult`, `Policy`, `CheckResult`, `eligibility`, `evaluate_limit`, `aggregate`, `evaluate_policy` (data-model.md; research R4, R5). Pure; no file system access. T013 passes.
- [X] T020 [US5] `cli/args.blood`: `CommandKind.Check`, `CheckHelp`; `CommandLine.comparable` and `limits`; `parse_check` with the grammars; `Parsed.Usage.check`; remove `check` from `UNAVAILABLE_COMMANDS`. T014 passes.
- [X] T021 [US5] `render/diff.blood`: extract the body writers of the full and summary results from `diff_json` and `diff_summary_json` (`JsonOut.diff_body`, `JsonOut.diff_summary_body`) and give `diff_error_envelope` the command name, with `diff`'s output byte-identical (`python3 -I tests/golden/test_diffs.py` still passes).
- [X] T022 [US5] `render/check.blood`: `check_json` (full and `--fields`, `policy` at bit `DIFF_KEYS.len()`), `check_summary_json`, `check_text`, `check_summary_text`, and the `check` error envelope. T015 passes.
- [X] T023 [US5] `cli/run.blood`: split `diff_sides` into `compare_pair` and rendering; `run_check_watched` evaluates the policy after both sides, maps an overflow to `ARITHMETIC_OVERFLOW` with side null, and the status to the exit (POL-11); dispatch from `run_watched` and `main.blood`; `cli/run_tests.blood` covers the side order and scratch log for `check`.
- [X] T024 [US5] `cli/help.blood` and `cli/fields.blood`: `CHECK_SYNOPSIS`, `check_help()` per [contracts/cli.md](./contracts/cli.md) "Help text", `CHECK_FIELD_ROWS`, the root help listing `check` and exit 5. T018 passes.
- [X] T025 [US5] Run T016, T017, T009 and T010's suites; fix until green. **Checkpoint**: `nice -n 10 blood test`; `python3 -I tests/golden/test_checks.py`; `python3 -I tests/golden/test_diffs.py`; `python3 -I tests/cli/test_exit_codes.py`; `.venv/bin/python -I tests/contract/test_schema.py`.

### Cross-cutting checks

- [X] T026 [P] [US5] `tests/determinism/run.sh`: the `b-vs-c-10`, `b-vs-c-not-asserted` and `b-vs-truncated` checks under two locales, two time zones, two widths and a terminal (SC-03).
- [X] T027 [P] [US5] `tests/privacy/test_canaries.py`: `check` runs with canaries in both inputs and in the paths, in text and JSON, for pass, breach, inconclusive and error; no canary and no argument text other than the validated limits appears (PRV-05).
- [X] T028 [P] [US5] `tests/offline/run.sh`: a `check` on two read-only inputs under the network sandbox.
- [X] T029 [US5] `tests/limits/test_check_memory.py`: slice 003's method with `check --comparable --max-runtime-increase-pct 10` and every metric limit on the two 100,000-attempt logs; the median peak footprint (macOS) or resident set (Linux) is at most the larger `analyse` median plus 8 MiB and at most 192 MiB (SO-55). Run it once locally under `nice -n 10`.

**Checkpoint**: the suites above, one at a time, under `nice -n 10`.

---

## Phase 4: Recipes (T25)

- [X] T030 [P] [US5] `tests/recipes/test_recipes.py` first: a stub program exiting 0, 1, 2, 3, 4, 5, 6, 130 and 143, and exiting 0 with an empty or a cut document, under `recipes/check-gate.sh` in advisory and enforce modes (REC-01, REC-02; SO-54); the real binary on B against C (breach) and B against B (pass); the script's job-summary line under a fake `GITHUB_STEP_SUMMARY`; `recipes/github-actions-check.yml` parses as YAML with the standard library's absence handled (a minimal structural check: `jobs`, the script step, no `upload` of a log outside `actions/upload-artifact`); `recipes/opencode-check.md`'s fenced command sequence runs on B and C with the breach and no stage attribution (SO-20 property), and its text states each REC-04 rule.
- [X] T031 [US5] `recipes/check-gate.sh` (research R10): POSIX `sh`, `set -u`, no `bash`-isms, checked with `sh -n` and, where installed, `dash -n`.
- [X] T032 [P] [US5] `recipes/github-actions-check.yml` (REC-03).
- [X] T033 [P] [US5] `recipes/opencode-check.md` (REC-04).
- [X] T034 [US5] README section "Gate a regression in CI or an agent" pointing to the recipes, with the exit table for `check`; `CHANGELOG.md` Unreleased entry. **Checkpoint**: `python3 -I tests/recipes/test_recipes.py`.

---

## Phase 5: Polish and finish gate

- [X] T035 Record the 100,000-attempt figures from T029 in [research.md](./research.md) R9 with host and commit.
- [x] T036 (follow-up PR, owner decision of 1 January 2027: not part of #15's push, so the slice does not wait for a quiet host) Measure the 1,000,000-attempt pair once on the macOS reference host with `--warm 2` and the memory test's method under `nice -n 10`, when no other heavy process runs; record raw output in R9 (SO-55). If the budget is missed, stop and report before the PR.
- [X] T037 Walk through [quickstart.md](./quickstart.md) on macOS arm64.
- [X] T038 Finish gate: `blood check`, `blood --frozen lint` in every package CI lints, `nice -n 10 blood test`, `blood build`; `python3 -I tests/run.py --check-shards`. Done: locally, `blood test .` (653 of 653), lint in all five CI packages and `--check-shards` on the merged tree `a14428e`; in CI, PR #15's run 53205792691 on `a14428e` (19 jobs passed, 1 skipped: the scheduled-only job), the commit merged as `1276b65`.
- [X] T039 Review `git diff --cached` for public-repository hygiene before each commit; report S005's status in the PR description for the owner to carry into `docs/plan.md` (owner decision of 1 January 2027: agents do not edit its status rows).
- [X] T040 Open the pull request when the slice is ready for full CI; CI runs the full suite on macOS and Linux (SO-04). Re-run only failed jobs if a runner is dropped. Do not merge. Done: PR #15, merged by the coordinator on 2 January 2027 as `1276b65` after run 53205792691 passed on its final head `a14428e`.

---

## Dependencies

- Phase 1, then Phase 2 (T004 to T008 in order; T009 to T012 after T008 for the expectations).
- Phase 3 tests (T013 to T018) before implementation (T019 to T024); T021 before T022; T019, T020, T022 before T023.
- Phase 4 after T023 (the script test needs the real binary); T030 before T031 to T033.
- Phase 5 after Phase 4.

## Parallel opportunities

T002 and T003; T009 and T010; T013 to T018; T026 to T028; T032 and T033.

## Requirement coverage

| Requirement | Tasks |
| --- | --- |
| CHK-01 to CHK-03 | T014, T017, T020 |
| CHK-04 to CHK-06 | T006, T016, T021, T022 |
| CHK-07 | T018, T024 |
| CHK-08 | T017, T023, T029 |
| CHK-09 | T010, T012 |
| CHK-10 | T026 |
| CHK-11 | T015, T016, T022 |
| FR-08, FR-09 | T006, T016, T019 |
| POL-01 to POL-15 | T006, T007, T013, T019 |
| REC-01 to REC-05 | T030 to T034 |
| LIM-08 | T013, T029 |
| PRV-05 | T027 |
| SO-50 to SO-55, SC-03, SC-04 | T008, T016, T010, T030, T029, T036, T026 |
| AC-07, V06, V13 | T006, T013, T016, T030 |
