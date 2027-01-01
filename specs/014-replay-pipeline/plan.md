# Implementation plan: the replay pipeline and the listing scope (slice 014)

**Branch**: `api-perf` | **Date**: 2027-01-01 | **Spec**: [spec.md](./spec.md)

**Input**: `specs/014-replay-pipeline/spec.md`; ADR 0012; `spikes/pipeline/FINDINGS.md`.

## Summary

`load`'s full-scope replay becomes a pipeline: the calling thread reads and
cuts lines into batches of at most 1,024 lines or 1 MiB, `W` workers (default
up to 4) parse and decode them, and the calling thread applies the results in
line order with today's rules, which are factored so that one function
computes a line's outcome (used by workers and by the single-thread path)
and one applies it (used only by the calling thread). `api` loads listing
routes in a listing scope that parses only the listing's lines. After the
pipeline, the calling thread's own work is profiled and cut (story 4). Every
golden answer stays byte-identical at every worker count, and every ceiling
stays within the 1.5 GiB footprint budget.

## Technical context

**Language/version**: Blood 0.0.26 (`BLOOD_VERSION`), `std.tasks.PoolTasks`, `std.sync.Channel`, `std.sync.Atomic`.
**Primary dependencies**: none new; the package gains the `.Scheduler` capability.
**Storage**: the attempt store and scratch directory, unchanged.
**Testing**: `blood test` (unit, `shs/*_tests.blood`); Python suites under `tests/` (goldens through `api` and `serve`); `tests/api/measure_scale.py` for the ceilings.
**Target platform**: macOS 15+ arm64 (reference host for memory), Linux x86-64.
**Project type**: single native CLI.
**Performance goals**: gate 2's criterion 6 (Q04's first answer at most a tenth of the History Server's cold first answer); measured as a direction at n100k here, published in slice 004.
**Constraints**: byte-identical answers at every worker count; 1.5 GiB peak physical footprint at every ceiling; Blood's allocator never returns freed memory; local runs light and one at a time.
**Scale/scope**: inputs up to `max_input_bytes`; up to 10,000 PATHs; 1,000,000 loaded files.

## Constitution check

Constitution 1.4.0 (amended on this branch, `f9a19d0`, for this slice; spec Q6).

| Principle | Check | Status |
| --- | --- | --- |
| I. Offline operation | No network, no process start: workers run pure functions; `serve`'s guards unchanged. | Pass. |
| II. Privacy and hygiene | No new output; errors unchanged; generated test logs are synthetic. | Pass. |
| III. Exact counters | No counter changes; the same code decides every outcome. | Pass. |
| IV. Visible uncertainty | Unchanged. | Pass. |
| V. Bounded resource use | As amended in 1.4.0: one reader and one reducer per input in order, decoding on workers that decide nothing. Every growing structure the pipeline adds is bounded by `2W` batches (data-model "Growth"); every ceiling re-measured (MEM-01); no ceiling changes. | Pass, with MEM-01 as a gate. |
| VI. Determinism | RPL-08 and RPL-12: every answer byte-identical at `W` = 0, 1, 2 and the default, tested at unit and binary level, under two locales in the existing parity suite. | Pass, with tests. |
| VII. Native Blood builds | Pinned 0.0.26; `blood --frozen lint` in every CI package. | Pass. |
| VIII. Fixture-driven compatibility | Goldens decide; the listing scope compared with goldens for the four refused cases. | Pass. |
| IX. Independent oracles | History Server goldens; `W` = 0 is a consistency reference, never an oracle. | Pass. |
| X. Reproducible performance claims | No published figure: n100k direction only, labelled with its load average; slice 004 publishes. | Pass. |

Post-design re-check: unchanged; no exception needed.

## Project structure

### Documentation (this feature)

```text
specs/014-replay-pipeline/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/pipeline.md
├── checklists/requirements.md
└── tasks.md
```

### Source code

```text
shs/pipeline.blood          # new: Batch, BatchOut, Pipe, worker loop, W
shs/pipeline_tests.blood    # new: equivalence at W = 0, 1, 2, 4; signals mid-replay
shs/replay.blood            # rp_outcome / rp_apply; batching in replay_path; listing scope
shs/listing.blood           # listing_note and ListingCollector.apply (offer split)
shs/catalogue.blood         # LoadScope, AttemptBuild.NotReplayed, forks in ld_load
shs/limits.blood            # replay_workers
shs/engine.blood            # load_scope; NotReplayed guard
cli/api.blood, serve/run.blood, main.blood, testhooks/main.blood   # Tasks wiring
package.blood               # .Scheduler
shs/**/*_tests.blood        # PoolTasks around every load
tests/determinism/test_replay_workers.py   # new suite
tests/api/test_cases.py     # refused cases: listing routes compared with goldens
tests/run.py, .github/workflows/ci.yml     # the new suite in SUITES and SHARDS
docs/decisions/0012-replay-pipeline.md, 0009-api-ceilings.md, docs/shs-compatibility.md, docs/plan.md
```

## Phases

1. **Foundation**: capability, `replay_workers`, `LoadScope`, `NotReplayed`,
   `Tasks` wiring through every caller and test; split `rp_line` and `offer`
   with no behaviour change (all existing unit tests pass).
2. **Tests first**: equivalence and signal tests at `W` = 0, 1, 2, 4 (they
   pass trivially until the pipeline exists, because `W` is ignored; they
   are then the pipeline's gate).
3. **Pipeline**: batches, workers, markers, long lines, faults, signals.
4. **Listing scope**: `api` passes `load_scope`; replay's listing path;
   `test_cases.py` and the compatibility note.
5. **Binary-level determinism suite** and CI wiring.
6. **Story 4**: profile and cut the calling thread's work.
7. **Measurement**: n100k direction and pipeline peak; every ceiling at
   `--warm 2` when the host is quiet (after slice 004's rehearsal); ADR 0009
   and ADR 0012 updated.
8. **Close**: quickstart walk-through, plan and changelog, PR.

## Complexity tracking

No constitution exception. The amendment of principle V (1.4.0) brings the
constitution in line with the brief's accepted change of 1 January 2027.
