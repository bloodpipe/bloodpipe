# Implementation plan: findings and comparison (slice 003)

**Feature directory**: `specs/003-findings-and-diff` (on `main`) | **Date**: 2026-12-31 | **Spec**: [spec.md](./spec.md)

**Governing revision**: `docs/brief.md` revision 1.0 with every accepted change through 31 December 2026, including the revised report contract after U0 (`SETTINGS_CHANGED`, `diff --summary` with stage-covered time, `--fields`, self-describing help), the owner decisions on the tool survey for slice 003 (busy and idle wall time, task-time ratios, richer finding evidence, `SHUFFLE_READ_TAIL`) and slice 001 (the counter projection this slice exposes), and the owner decisions on this slice's escalations, **"Accepted changes, 31 December 2026 (slice 003, owner decisions on its escalations)"** at the top of `docs/brief.md`: semantic `SETTINGS_CHANGED` with both written values shown, `UNTIMED_INTERVALS`, `PARTIAL_INPUT` as a delta reason only, the `diff --summary` content, the section 5 and 6 updates (`--summary` and `--fields` for `diff`, `error.side`, the shared schema minor version) and the section 11 updates; constitution 1.3.0. **Input**: brief section 17's plan prompt applied to slice 003: "Apply sections 5, 6 and 9 through 15. Use the pinned Blood toolchain and M0 storage decision. Define the schema, reducer keys, safe reader, error registry, fixtures, offline test commands and platform checks. Record any inconsistency before implementation."

## Summary

Add `bloodpipe diff [--json] [--strict] [--summary | --fields NAMES] BASELINE CANDIDATE` and extend `analyse`. `diff` runs 001a's `analyse` pipeline on the baseline, freezes a bounded result, releases the task store and scratch directory, then does the same for the candidate, and compares the two frozen sides with pure functions: signed deltas for runtime, the eight section 6 metrics and six wall-time figures; comparability with section 7's reason codes and `SETTINGS_CHANGED` by meaning, listing each changed setting with both written values; suppression with `PARTIAL_INPUT` and exit 4 when either side is partial. `analyse` gains exact interval unions for stage-covered, busy, idle and job time, separate task-time ratios and the summed scheduler delay at application and stage scope, the 27 further counters with sample counts, richer evidence for `LONG_TASK_TAIL`, `DISK_SPILL` and `FAILED_ATTEMPTS`, and `SHUFFLE_READ_TAIL` at Spark's adaptive execution skew thresholds. The task store carries the further counters in a companion tail file per identity run (research R21) and gains five later sort orders (R22). Every document moves to schema 1.1. Expected values come from `oracle/` only, extended by hand under OR1.

## Technical context

**Language/Version**: Blood 0.0.26, pinned in `BLOOD_VERSION` (ADR 0001); `toolchain: "0.0.26"` in `package.blood`.

**Primary dependencies**: Blood `std` and `uint` 0.1.0 (ADR 0002), as in 001a. No new dependency (research R19).

**Storage**: 001a's sorted spill runs with a k-way merge in a private per-process scratch directory (ADR 0004), extended with companion tail files for identity-end runs and five later orders (research R21, R22). For `diff`, one store and one scratch directory at a time (research R20).

**Testing**: `blood test` for units beside each module; 001a's Python 3 standard-library harness under `tests/` for goldens against `oracle/`, schema validation (`jsonschema`, pinned in `tests/requirements.txt`), determinism, privacy, limits and offline runs; `oracle/check.py` for the oracle itself.

**Target platform**: Apple Silicon macOS 15 or later and Linux x86-64 (glibc 2.34 or later, x86-64-v3), per ADR 0001.

**Project type**: Single native command-line program (the root package `bloodpipe`).

**Performance goals**: None claimed (brief section 14; slice 004). The slice measures what its own ceilings need: the scratch high-water mark at the 10 million ceilings (SO-24) and the peak resident memory of `diff` against `analyse` (SO-23).

**Constraints**: Offline; read-only inputs; exact arithmetic with exit 6 on overflow; every section 13 ceiling per side; at most one store alive; byte-identical JSON; no raw input text in output; no stage matching across runs.

**Scale/scope**: Per side, up to 10 million task attempts, 100,000 stage attempts and 100,000 jobs; 4 GiB scratch per side in turn.

No item above is left as "NEEDS CLARIFICATION"; [research.md](./research.md) records each decision.

## Constitution check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Each row answers the principle's **Check** line from `.specify/memory/constitution.md` (version 1.3.0).

| Principle | Check line | Answer | Result |
| --- | --- | --- | --- |
| I. Offline operation | No network, process-spawning or remote-storage dependency other than `serve`'s loopback listener; an offline run with the network disabled and a read-only input directory. | No new dependency or capability (research R19). `tests/offline/run.sh` gains `diff` runs on two read-only inputs under the network sandbox (T064). `serve` is not part of this feature. | Pass |
| II. Input privacy | Every decoded field and emitted text field named; V07 canaries for each untrusted text field touched; fixtures synthetic or manifested. | One new decoded field, `Task Info.Getting Result Time`, a number ([data-model.md](./data-model.md#approved-keys-addition)); the 27 counters were already decoded by 001a and are numbers. Emitted text: numbers, registry codes, fixed labels and messages, validated versions and allowlisted settings only; no path or member name of either side ([contracts/registry.md](./contracts/registry.md), [contracts/text-output.md](./contracts/text-output.md)). `tests/privacy/test_canaries.py` gains `diff` runs with canaries planted in both inputs, in text and JSON, success and error (T062). New inputs are synthetic oracle vectors. | Pass |
| III. Exact measured counters | Every metric maps to a section 11 row; section 12 vectors and V06 cases are tests. | The eight metrics and their deltas map to section 11. The counters map one to one onto `Task Metrics` fields under section 11's null rule ([data-model.md](./data-model.md#counters)); the ratios, unions and order statistics are defined exactly (research R22, R23). Tests: section 12 B, C, R, D, M, seven tasks; V06 zero baseline (`zero-baseline`), empty samples (idle), half values (half medians in bytes and drag), u64 maxima in every new path, overflow to exit 6. Findings stay observations; no cause label (FND-01, registry). | Pass |
| IV. Visible uncertainty | Each new failure mode has a registry code, status, exit and test; nothing turns unknown into zero. | New codes: seven comparison reasons, four delta reasons, `SHUFFLE_READ_TAIL`, each with its effect and test ([contracts/registry.md](./contracts/registry.md)). Null stays distinct from zero in every new figure; bounds are marked (`untimed_*`, `UNTIMED_INTERVALS`); partial inputs suppress comparison with exit 4; comparability starts unverified; stage IDs are never matched (CMP-09). | Pass |
| V. Bounded resource use | Every growing structure has a ceiling and a test that reaches it; graceful exit 6. | Research R30 lists each new structure, its bound and its test; `diff` releases the first store before the second (LIM-05, research R20), tested by a lowered scratch budget that only a released store can meet (T046). The store's complexity stays O(n log k) time and O(n) scratch (ADR 0004); the high-water mark is measured (T024). No ceiling changes. | Pass |
| VI. Deterministic versioned outputs | Schema validation and stdout snapshots under two locales and time zones; published-field changes state major or minor. | Schema 1.1 is a minor change adding optional fields ([contracts/schema-1.1.md](./contracts/schema-1.1.md)); 1.0 stays published. `tests/contract/test_schema.py` validates every document; `tests/determinism/run.sh` gains the diff pairs (T063). No clock is read (research R31). | Pass |
| VII. Native Blood builds | Pinned toolchain and every new dependency with its record; tasks end with the finish gate on both platforms. | Blood 0.0.26; no new dependency. The final phase runs `blood check`, `lint`, `test`, `build` and `tests/run.py` on macOS arm64 and Linux x86-64 in CI (T067). | Pass |
| VIII. Fixture-driven compatibility | Every input variant has a named fixture with a manifest entry and expected outcome; the spec lists what stays unsupported. | `diff` reads exactly 001a's input variants, each already fixtured; new behaviour is tested on synthetic oracle vectors and on the FX1 3.5.10 and 4.1.4 plain captures (reference reducer). Unsupported: spec, Permitted exclusions. | Pass |
| IX. Independent test oracles | Each expected output names its oracle. | JSON goldens name `oracle/vectors/<name>/expected.json` or `oracle/diffs/<name>.json`; capture goldens name `oracle/reduce.py`; text goldens name [contracts/text-output.md](./contracts/text-output.md)'s worked examples or derivations beside them. OR1 tasks come before the code they test (research R29). | Pass |
| X. Reproducible performance claims | Any performance statement links to its raw measurement. | No performance claim. The scratch and memory figures (SO-23, SO-24) are recorded with their raw output and host in `store/spill.blood`'s header and `tests/limits/` output. | Pass |

**Gate result (pre-research)**: pass, with no exception. Re-checked against constitution 1.3.0 (31 December 2026), whose principle VI change lets a minor schema release add registry codes and values an existing field already implies; schema 1.1's additions fit it.

**Re-check after Phase 1 design**: pass. The design adds no dependency, capability, network use or unbounded structure. One item needs watching rather than an exception: the scratch high-water mark with counter tails (research R21; the slice stops before shipping if it exceeds 4 GiB). Escalation E3 (`UNTIMED_INTERVALS`) is now an accepted change.

## Brief inconsistencies recorded before implementation

Brief section 17 asks the plan to record these. Items 1, 2, 6 and 11 were escalations (E3, E1, E2, E5); the owner decided them in the brief's "Accepted changes, 31 December 2026 (slice 003, owner decisions on its escalations)", which also records the section 5, 6 and 11 updates of items 3 to 5. E1 was decided differently from the proposed default (settings compare by meaning), and this plan applies it. Items 7 to 10 need no brief change.

1. **Section 7's delta reasons.** Section 7 names `ZERO_BASELINE`, `MISSING_METRIC` and `PARTIAL_INPUT`; this slice adds `UNTIMED_INTERVALS` for wall-time deltas that are bounds (escalation E3).
2. **`SETTINGS_CHANGED` with a null value.** The accepted change after U0 said only that `diff` adds `SETTINGS_CHANGED`; the null and spelling cases were escalation E1, now decided: by meaning, never on a null. The decision's "the delta shows both values as written" is realised as a new result key, `settings_changes`, because settings have no delta in `deltas`; brief section 6's `diff` row does not list it yet.
3. **Section 6's `diff` table.** It keys deltas by `runtime_ms` and the metric keys; the accepted tool-survey change adds wall-time deltas (recommendation 1), the error object gains `side` for `diff`, and the result gains `settings_changes` (item 2). The accepted change of 31 December records the first two; section 6's table should list all three.
4. **Section 11's finding table.** It lists three findings and their section 11 evidence; the accepted change adds evidence and `SHUFFLE_READ_TAIL` without listing the keys. Data-model.md is the list until section 11 is updated.
5. **Section 5's synopsis.** `diff` is shown without `--summary` and `--fields`, which the accepted change after U0 adds.
6. **Schema version.** Section 6's example shows `"1.0"`. This slice emits `"1.1"`; slice 002 may claim the same number (escalation E2).
7. **Section 18, T15 and T16.** 001a implemented the three findings and winner selection (001a spec Clarifications); this slice keeps T15 and T16 for the extensions (new order statistics, richer evidence, `SHUFFLE_READ_TAIL`).
8. **Duplicate detection.** 001a compared only the stored fields, so a task end repeated with a different further counter was a duplicate there and is a conflict here. Section 10's rule ("exact repeated projected ... records") makes this slice's reading the correct one.
9. **Scratch at the ceilings.** Section 13 says the ceilings' "combination does not guarantee every possible workload fits". With counter tails, a log near 10 million task ends with very large counter values can reach the 4 GiB budget first and end with `RESOURCE_LIMIT`; T024 measures the realistic case.
10. **001a's "lower bound" note.** 001a's data model promised that slice 003's diff flags stage-covered time as a lower bound when a stage attempt is untimed; `UNTIMED_INTERVALS` and the `untimed_*` counts realise it.
11. **`diff --summary` content.** The accepted change after U0 gives `diff --summary` the whole analyse summary content per side and "about 1 KB" together, which cannot both hold for two sides; escalation E5.

## Project structure

### Documentation (this feature)

```text
specs/003-findings-and-diff/
├── plan.md                  # This file
├── spec.md                  # Behaviour, with Clarifications and escalations
├── research.md              # Phase 0 decisions (R19 to R31)
├── data-model.md            # Phase 1: entities, counters, evidence, deltas, frozen side
├── quickstart.md            # Phase 1: validation guide
├── contracts/
│   ├── cli.md               # diff synopsis, parsing, views, streams, precedence, help
│   ├── fields.md            # New analyse fields and the diff field dictionary
│   ├── registry.md          # Comparison and delta reasons, SHUFFLE_READ_TAIL, diff errors
│   ├── schema-1.1.md        # The schema changes from 1.0
│   ├── text-output.md       # analyse additions, diff layout, worked examples
│   └── examples/            # Hand-written diff envelopes
├── checklists/
│   └── requirements.md      # Spec quality checklist
└── tasks.md                 # Phase 2 (/speckit.tasks)
```

### Source code (repository root)

001a's layout stays; this slice adds the `compare/` module that brief section 9 names, and touches these files:

```text
cli/
├── args.blood               # diff command line (CLI-09 to CLI-12); analyse --fields additions
├── run.blood                # run_diff: baseline, freeze, release, candidate, compare, render
├── fields.blood             # new analyse rows and the diff rows (contracts/fields.md)
└── help.blood               # root help with diff; diff --help
compare/                     # new: pure functions, no file system access (brief section 9)
├── delta.blood              # Delta (CMP-02 to CMP-04)
├── settings.blood           # setting values by meaning and setting changes (CMP-07)
├── comparability.blood      # reasons and comparability (CMP-05 to CMP-07)
└── diff.blood               # DiffResult and diff warnings from two FrozenSide values
metrics/
├── exact.blood              # Signed, signed percentages
├── intervals.blood          # new: exact interval unions and the job-and-task sweep
├── order.blood              # new: medians, p95 and zero-padded spill ranks from sorted streams
├── task_time.blood          # new: TaskTimeAggregate and the scheduler delay
└── aggregate.blood          # counters, AttemptCost, StageAgg additions
spark/
└── project.blood            # Getting Result Time; counters kept in the projection
store/
├── record.blood             # TaskRecord additions; tail encoding; the five later orders
└── spill.blood              # companion tail files, tail buffer limit, new orders, open-run bound
replay/
└── finalise.blood           # new passes: wall time, task time, costs, order statistics
report/
├── model.blood              # new fields, FrozenSide
├── freeze.blood             # new: FrozenSide from a finished analysis
├── findings.blood           # evidence additions, SHUFFLE_READ_TAIL
├── registry.blood           # new codes, the diff USAGE message
└── limits.blood             # new Limits fields
render/
├── json.blood               # new fields; diff envelope; error side
├── views.blood              # diff summary and selection; analyse fields additions
└── text.blood               # analyse additions; diff layouts
schema/
├── report-1.1.schema.json   # contracts/schema-1.1.md applied to 1.0
└── fixtures/                # 1.1 fixtures beside the 1.0 ones
tests/
├── golden/test_diffs.py     # new: every oracle diff pair, views and text goldens
├── golden/test_vectors.py   # the new vectors and fields
├── golden/text/             # new text goldens with derivations
├── contract/                # schema 1.1, registry additions, fields and help for diff
├── cli/test_exit_codes.py   # diff exit codes
├── limits/test_diff_memory.py  # new: SO-23
├── privacy/test_canaries.py # diff runs
├── determinism/run.sh       # diff pairs
└── offline/run.sh           # diff runs
oracle/                      # OR1: reducer, vectors, diffs, check.py, OPEN-QUESTIONS.md
```

**Structure decision**: one Blood package with module folders, as in 001a. `compare/` is pure, so its unit tests need no file system and the comparison can be checked against hand-built frozen sides.

## Complexity tracking

No constitution principle is violated, so no exception record is needed. The table records the design choices that sit near a principle, for reviewers:

| Item | Why needed | Simpler alternative rejected because |
| --- | --- | --- |
| Companion tail files for identity-end runs (principle V). | Exact sums of the 27 counters per distinct attempt need them in identity order; fixed-width storage exceeds the 4 GiB budget at the ceilings (research R21). | Fixed-width fields: about 5.0 GB high-water mark at the ceilings. Hash-based duplicate detection: a collision breaks exactness. |
| Five later sort orders (principle V). | Exact medians and unions over populations up to 10 million (research R22). | Approximate quantiles break principle III; per-stage in-memory buffers are unbounded for one hot stage. |
| `UNTIMED_INTERVALS` (principle IV). | A bound shown as an exact difference would hide uncertainty. | No reason code: the caveat would sit only inside each side's `wall_time`. Accepted by the owner (E3). |

## Changes needed outside this feature

This feature edits nothing outside `specs/003-findings-and-diff/`. These changes belong to others:

- **Brief (`docs/brief.md`)**: the owner's accepted change of 31 December 2026 records E1 to E5 and the section 5, 6, 7 and 11 updates. One documentation edit remains, for the owner: brief section 6's `diff` row should list `settings_changes`, which realises E1's "the delta shows both values as written" (inconsistency items 2 and 3). It changes no behaviour this slice implements.
- **Constitution**: no change needed.
- **`docs/plan.md`, orchestrator**: S003 row status ("specified; tasks ready; implement may start").
- **Slice 002, coordination**: the schema minor version (E2); new registry codes from both slices in one registry; the root help listing.
- **Slice 001b, coordination**: the root help lists `diff`; `api` is otherwise untouched (the reading layer and its contract do not change).
- **CI workflow owner**: `tests/run.py` gains the new suites; the workflow needs no change if it runs `tests/run.py`.
