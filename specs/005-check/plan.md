# Implementation plan: `check`, the regression policy (slice 005)

**Feature directory**: `specs/005-check` (branch `005-check`) | **Date**: 2027-01-01 | **Spec**: [spec.md](./spec.md)

**Governing revision**: `docs/brief.md` revision 1.0 with every accepted change through 1 January 2027 (`965b237`), including the tool-survey decision on metric limits in `check`, slice 003's decisions of 31 December 2026, the slice 011 to 013 decisions, and "features before measurement"; constitution 1.3.0. **Input**: brief section 17's plan prompt applied to slice 005: "Apply sections 5, 6 and 9 through 15. Use the pinned Blood toolchain and M0 storage decision. Define the schema, reducer keys, safe reader, error registry, fixtures, offline test commands and platform checks. Record any inconsistency before implementation."

## Summary

Add `bloodpipe check [--json] [--strict] [--summary | --fields NAMES] [--comparable] LIMIT... BASELINE CANDIDATE`. `check` runs slice 003's `diff` pipeline unchanged (baseline analysed, frozen and its store released before the candidate is opened), then evaluates a policy with a pure function on the two frozen sides: global eligibility first (both complete, `--comparable` asserted, no detected change, a positive baseline runtime, a successful job and no failed job in each run), then each given limit on its figure's delta, with exact integer comparison, then one aggregation rule (breach, else inconclusive, else pass). Five limits exist: the brief's runtime percentage, and the opt-in stage-covered percentage, disk-spill percentage, disk-spill bytes and failed-attempts count. The document is `diff`'s result plus `policy`, in the full, `--summary` and `--fields` views, under schema 1.3, with exit 0, 5 or 4 for pass, breach or inconclusive. The slice also ships a POSIX CI script, a GitHub Actions example and an OpenCode recipe, each tested. Expected values come from `oracle/` only: new hand-written `oracle/checks/` expectations and a `check` command in `oracle/reduce.py`.

## Technical context

**Language/Version**: Blood 0.0.26, pinned in `BLOOD_VERSION` (ADR 0001).

**Primary dependencies**: Blood `std` and `uint` 0.1.0 (ADR 0002), as before. No new dependency (research R1).

**Storage**: Unchanged: slice 001a's sorted spill runs (ADR 0004), one store and one scratch directory at a time, exactly as `diff` (slice 003 research R20). The policy holds no task data.

**Testing**: `blood test` for the policy, parser and renderers; the Python harness under `tests/` for goldens against `oracle/checks/`, schema validation (1.4), fields, registry, exit codes, determinism, privacy, offline runs, memory (footprint) and the recipes; `oracle/check.py` for the oracle itself.

**Target platform**: Apple Silicon macOS 15 or later and Linux x86-64 (glibc 2.34 or later), per ADR 0001. The CI script targets POSIX `sh` (`dash` and macOS `/bin/sh`).

**Project type**: Single native command-line program (the root package `bloodpipe`) plus shell and YAML recipes under `recipes/`.

**Performance goals**: None claimed (brief section 14; slice 004). The slice's memory budget (SO-55) is an untimed engineering measurement of physical footprint.

**Constraints**: Offline; read-only inputs; exact arithmetic with exit 6 on overflow; every section 13 ceiling per side; at most one store alive; byte-identical JSON; no raw input text or argument text in output; no stage matching; the verdict never inferred from numbers (section 7).

**Scale/scope**: Per side, up to 10 million task attempts (unchanged from `diff`). The policy itself: at most five limits and nine reason codes.

No item above is left as "NEEDS CLARIFICATION"; [research.md](./research.md) records each decision.

## Constitution check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Each row answers the principle's **Check** line from `.specify/memory/constitution.md` (version 1.3.0).

| Principle | Check line | Answer | Result |
| --- | --- | --- | --- |
| I. Offline operation | No network, process-spawning or remote-storage dependency other than `serve`'s loopback listener; an offline run with the network disabled and a read-only input directory. | No new dependency or capability. `tests/offline/run.sh` gains `check` runs on two read-only inputs under the network sandbox. The recipes run the binary; the binary spawns nothing. The GitHub Actions example uses only the CI system's own artefact store and never uploads a log elsewhere (REC-03). | Pass |
| II. Input privacy | Every decoded field and emitted text field named; V07 canaries for each untrusted text field touched; fixtures synthetic or manifested. | No new decoded field. Emitted text: numbers, registry codes, fixed labels, the validated limit values (POL-01 grammars, so no argument text beyond digits and one dot) and `diff`'s existing output. Usage messages name the option, never a value or path (PRV-05). `tests/privacy/test_canaries.py` gains `check` runs with canaries planted in both inputs and in a path, in text and JSON, pass, breach, inconclusive and error. New inputs are synthetic oracle vectors. The OpenCode recipe forbids uploading a log (section 7). | Pass |
| III. Exact measured counters | Every metric maps to a section 11 row; section 12 vectors and V06 cases are tests. | The limited figures are `runtime_ms`, `disk_spill_bytes` (section 11), `stage_covered_ms` (slice 003 WT-02) and `tasks.failed` (section 11's outcome classes). Comparison is exact in hundredths of a percentage point by cross-multiplication in checked 128-bit arithmetic, never on a rounded value (POL-08, research R4). Tests: section 12 B against C (AC-07 breach, equality, just over), zero baseline, equality and last-place tests at 2^64 - 1, overflow to exit 6 in unit tests. | Pass |
| IV. Visible uncertainty | Each new failure mode has a registry code, status, exit and test; nothing turns unknown into zero. | New codes `COMPARABLE_NOT_ASSERTED`, `NO_SUCCESSFUL_JOB`, `FAILED_JOB` with effect `PolicyReason`; new status `breach` (exit 5) ([contracts/registry.md](./contracts/registry.md)). Missing evidence never passes (POL-06, POL-07, POL-13); every unmet condition is listed (POL-05); `--comparable` is never inferred (POL-04). | Pass |
| V. Bounded resource use | Every growing structure has a ceiling and a test that reaches it; graceful exit 6. | No structure grows with the input (LIM-08, research R6): five limit results, nine reasons, one document bounded by `diff`'s. `diff`'s release of the first store is reused unchanged and tested again through `check` (memory test SO-55). No ceiling changes. | Pass |
| VI. Deterministic versioned outputs | Schema validation and stdout snapshots under two locales and time zones; published-field changes state major or minor. | Schema 1.4 is a minor change over slice 011's 1.3: `command` `check`, status `breach`, `policy`, three codes ([contracts/schema-1.4.md](./contracts/schema-1.4.md)); 1.0 to 1.3 stay published. `tests/contract/test_schema.py` validates every `check` document; `tests/determinism/run.sh` gains check pairs. No clock is read. | Pass |
| VII. Native Blood builds | Pinned toolchain and every new dependency with its record; tasks end with the finish gate on both platforms. | Blood 0.0.26; no new dependency. The final phase runs `blood check`, `lint` in every CI package, `test`, `build` locally, and the full suite in CI on macOS arm64 and Linux x86-64. | Pass |
| VIII. Fixture-driven compatibility | Every input variant has a named fixture with a manifest entry and expected outcome; the spec lists what stays unsupported. | `check` reads exactly what `diff` reads, every variant already fixtured; the policy is tested on synthetic oracle vectors. Unsupported: spec, Permitted exclusions. | Pass |
| IX. Independent test oracles | Each expected output names its oracle. | JSON goldens name `oracle/checks/<name>.json`, written by hand from the brief and this spec over a named hand-checked diff pair; `oracle/reduce.py check` is checked against them and never writes them. Text goldens name [contracts/text-output.md](./contracts/text-output.md)'s worked example. The recipe test's expectations come from section 5's exit table. Oracle tasks precede the code they test. | Pass |
| X. Reproducible performance claims | Any performance statement links to its raw measurement. | No performance claim. The footprint figures (SO-55) are recorded with raw output and host in [research.md](./research.md) R9 and in the memory test's output, labelled engineering measurements. | Pass |

**Gate result (pre-research)**: pass, with no exception.

**Re-check after Phase 1 design**: pass. The design adds no dependency, capability, network use or growing structure. Escalations E1 and E2 change only the command-line surface, not any principle.

## Brief inconsistencies recorded before implementation

Brief section 17 asks the plan to record these. Items 1 and 2 were escalations, decided by the owner on 1 January 2027 as proposed; the rest need no brief change beyond what the accepted changes already say, though the owner may wish to fold items 3 to 5 into the brief body when the escalations are decided.

1. **Section 5's `check` synopsis and the metric limits (escalation E1).** The synopsis shows `--max-runtime-increase-pct N` as required; the accepted change adds metric limits "alongside the runtime limit". The default keeps it required. Slice 013's normalised policies would then never reach `pass` across a changed input while the runtime limit stays inconclusive; 013 can lift the requirement by its own accepted change.
2. **Section 5's `check` synopsis and the views (escalation E2).** The synopsis has no `--strict`, `--summary` or `--fields`; `diff` gained them by accepted change. Default: `check` accepts them with `diff`'s meanings.
3. **Section 6's `check` row.** "Policy is runtime-only in v1" is lifted by the accepted change. `policy` keeps `max_runtime_increase_pct`, `comparable` and `verdict` as section 6 lists them, and adds `reasons` and `limits` (POL-10).
4. **`PARTIAL_INPUT` "never in `reasons`".** The accepted change of 31 December 2026 refers to `diff`'s `result.reasons`; `policy.reasons` is a separate list, where `PARTIAL_INPUT` names the unmet completeness condition (research R3). `result.reasons` is unchanged.
5. **Section 7's "positive baseline time".** Read as the baseline `runtime_ms`, a global condition; a zero baseline of a limited metric is a per-limit condition (research R3).
6. **Section 18's dependency "Slices 005 and 006 require 004".** Superseded by "features before measurement" (1 January 2027); this slice depends on 001a to 003, all merged.
7. **Brief section 1's CI maintainer wants "exact exit semantics and evidence of missing data".** Met by POL-05 listing every unmet condition and each limit carrying its reason.

## Project structure

### Documentation (this feature)

```text
specs/005-check/
├── spec.md
├── plan.md            # This file
├── research.md        # Phase 0 decisions R1 to R12
├── data-model.md      # Phase 1 entities
├── quickstart.md      # Phase 1 walkthrough
├── contracts/
│   ├── cli.md         # Synopsis, parsing rules, order of work, help
│   ├── registry.md    # New codes and the new status
│   ├── fields.md      # check --help's field dictionary
│   ├── schema-1.4.md  # Changes from 1.3
│   ├── text-output.md # Text layout and worked example
│   └── examples/      # Hand-written documents
├── checklists/
│   └── requirements.md
└── tasks.md           # Phase 2 (/speckit.tasks)
```

### Source code (repository root)

```text
cli/
├── args.blood         # CommandKind Check and CheckHelp; parse_check; limit grammars
├── args_tests.blood
├── run.blood          # run_check: diff's side pipeline, then the policy
├── run_tests.blood
├── help.blood         # check_help; root help lists check
└── fields.blood       # CHECK_FIELD_ROWS and check_fields_help
compare/
├── policy.blood       # New: limit table, eligibility, evaluation, aggregation (pure)
└── policy_tests.blood # New
render/
├── check.blood        # New: check JSON (full, fields, summary), text, error envelope
├── check_tests.blood  # New
├── diff.blood         # Body writers split from the envelope so check reuses them
└── json.blood         # SCHEMA_VERSION 1.4
report/
└── registry.blood     # Three codes, effect PolicyReason, status Breach (exit 5)
schema/
└── report-1.4.schema.json
oracle/
├── reduce.py          # check command
├── check.py           # loads oracle/checks/
├── checks/            # New: hand-written check expectations
└── vectors/           # New vectors: spill, no-spill, failed retry, failed job, missing disk spill, zero runtime
recipes/
├── check-gate.sh      # New: POSIX CI script (REC-01, REC-02)
├── github-actions-check.yml  # New (REC-03)
└── opencode-check.md  # New (REC-04)
tests/
├── golden/test_checks.py      # New
├── limits/test_check_memory.py  # New (SO-55)
├── recipes/test_recipes.py    # New (REC-05, SO-54)
└── (existing suites gain check cases: cli, contract, determinism, offline, privacy)
```

**Structure decision**: The policy is a new pure module in `compare/` (brief section 9: "compare: pure delta and policy functions with no filesystem access"). Rendering gets its own `render/check.blood` so slice 011's edits to `render/diff.blood` and this slice's meet only at the extracted body writers. The recipes live in `recipes/` at the root, not `docs/`, so CI (which skips `docs/**` and Markdown) runs the recipe test when the script changes.

## Complexity tracking

No constitution exception is needed; the table is empty.

| Violation | Why needed | Simpler alternative rejected because |
| --- | --- | --- |
| None. | | |

## Coordination with slices 011 and 013

- **Slice 011** adds an `efficiency` section to `analyse` and `diff`, possibly new `DIFF_KEYS` and delta keys. `check` renders `diff`'s keys by iterating `DIFF_KEYS` and puts `policy` at index `DIFF_KEYS.len()`, so 011's keys appear in `check` with no edit here (CHK-04). The expected merge conflicts are the schema version (both slices bump 1.2 to 1.3; the second to merge renumbers), `FIELD_ROWS`' `schema_version` row, and the oracle expectations' `schema_version`.
- **Slice 006** (`tui`) edits the CLI dispatch in `cli/args.blood` and `cli/run.blood` and adds `NOT_A_TERMINAL` to `report/registry.blood`; whichever of 005 and 006 merges second resolves the dispatch and the registry array. ADRs: 0013 is slice 004's, 0014 slice 006's, 0015 this slice's (none is planned; the memory record goes in research R9), 0016 slice 011's.
- **Slice 011's contract** (`specs/011-efficiency/spec.md` at `7ef7db3`): `result.efficiency` in `analyse`, `result.efficiency_deltas` after `deltas` in `diff`, codes `MISSING_INPUT`, `INCOMPLETE_INPUT`, `ZERO_INPUT`, `INCOMPLETE_METRIC`, schema 1.3. Whichever merges second renumbers the schema, resolves the registry and adds the other's fields to its schema, fixtures and help.
- **Slice 013** adds rows to the limit table (`LIMIT_DEFS` in `compare/policy.blood`), each with its flag under POL-14 and, for normalised limits, an eligibility exception for input changes under `--allow-input-change`. Eligibility is computed as a list of reasons, each tagged with the class of limit it blocks, so 013 can let a normalised limit through `INPUT_BYTES_CHANGED` without touching aggregation (research R5). Limits name their figure by path within a side's result, so 013's `efficiency.shuffle_read_bytes_per_input_byte` and `efficiency.executor_cpu_ms_per_input_gb` fit `limit_result` unchanged, and the limit values are strings that can hold 011's two-place ratios.
