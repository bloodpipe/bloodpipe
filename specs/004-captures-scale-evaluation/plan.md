# Implementation plan: reference captures, scale suite, compatibility matrix and utility evaluation (slice 004)

**Feature directory**: `specs/004-captures-scale-evaluation` (on `main`) | **Date**: 2026-12-31 | **Spec**: [spec.md](./spec.md)

**Governing revision**: `docs/brief.md` revision 1.0 with every accepted change through 31 December 2026, including **"Accepted changes, 31 December 2026, later (owner decisions on the scope of the published comparison)"** (timings for `n100k`, `n1m` and `hot1m` only; 10M ceilings tested untimed; 5 to 10 warm repetitions under a stopping rule fixed in advance; community results after the first release), which supersede E4; and, among the earlier ones, the utility evaluation in place of pilots (SC-01, SC-06 and T22 replaced), the History Server direction with `docs/utility-gate-2.md`, the release channels, and **"Accepted change, 31 December 2026 (owner decision on the History Server comparison, sections 14 and utility gate 2)"**: the comparison runs last on an idle machine (one-minute load at most 1.0 per repetition) with the History Server native on the same host and disk; results read "on this machine, the History Server took X and Bloodpipe took Y"; the container baseline is superseded. Constitution 1.4.1 (principle X amended on 31 December 2026 for the stopping rule, interleaved pairs and the narrowed published scope). **Input**: brief section 17's plan prompt applied to slice 004: sections 14 to 16 and 18 (T19 to T22), the release checklist, and section 9's reference platforms.

## Summary

This slice adds no product behaviour. It produces and publishes the evidence that M2 and the first release need:

1. **Reference captures (T19, V09):** recapture every FX1 case on both pinned Spark images and check them structurally against the committed captures; capture History Server 3.5.10 goldens and reconcile `analyse` against the History Server of each log's own version; rerun `api` against the 4.1.4 goldens and the vendor samples; add a level-21 Zstandard capture for ADR 0003's open memory question.
2. **Scale suite (T20, V11, SC-05):** time and publish only `n100k`, `n1m` and `hot1m` (every variant) and the small real captures; add the two 10M shapes and an over-ceiling case to the generator for untimed ceiling checks only; extend `bench/run.py` with a native History Server arm, the idle gate, release-build provenance, resumable sessions and the stopping rule (one first run, then 5 to 10 warm repetitions; R53); rehearse everything unpublished; measure Linux on GitHub-hosted runners as secondary figures.
3. **Publication (T21):** generate `docs/compatibility.md` from manifests, goldens and a test report, with a CI drift check; write `docs/limitations.md` and `docs/build.md`; define the README's Performance block as report-script output only.
4. **Utility evaluation (T22 as replaced):** rerun the U1 tasks with four fresh arms (`jq`, native `shs`, the real binary's `api` and `analyse`) and score gate 2's criteria 3 to 5 and the replaced SC-01 and SC-06, publishing every run.
5. **After the first release:** a community results page, validated by `bench/report.py --check` and kept apart from the headline comparison, with its public call drafted for the owner's approval (R54).
6. **Final idle session, last:** one unattended script, started by the owner with nothing else running, measures Bloodpipe's budgets and the native History Server comparison on the macOS reference host; only report generation follows it.

## Technical context

**Language/Version**: Blood 0.0.26 for the product (pinned in `BLOOD_VERSION`; unchanged by this slice except regression fixes). Harness code is Python 3 standard library, as `bench/` and `eval/` already are: Python 3.14 or later for `bench/` (`compression.zstd`), the existing floors for `tests/` and `eval/`.

**Primary dependencies**: none new in the product. Harness-only: Apache Spark 4.1.4 binary distribution and Eclipse Temurin 21.0.12.1 (native History Server, locked by digest, R40); `gpg` for the signature check at fetch time; `spark_log_parser` at a pinned commit as a non-claim reference arm (R48); Docker with FX1's pinned images for recaptures and goldens only (R45, R46). A JVM in the harness only is permitted by brief section 9 and constitution VII.

**Storage**: generated logs and runs in the gitignored `bench/.out/`; reproductions in `fixtures/.work/`; committed raw results under `bench/results/raw/` and `eval/results/`.

**Testing**: the slice's own checks are scripts with self-tests on small inputs (`bench/run.py` against the `smoke` case, `bench/idle.py --self-test`, `tools/compat/matrix.py --check`, `fixtures/capture/reproduce.py` on one case, `eval/agent/check_helper.py`), plus `tests/run.py` for the product and any regression test a found defect needs.

**Target platform**: macOS arm64 reference host (pinned in `bench/hosts/macos-reference.json`, HST-06); Linux x86-64 GitHub-hosted `ubuntu-24.04` runners, secondary (E1).

**Project type**: Single native command-line program plus its verification harness.

**Performance goals**: none set by this plan. Section 14's budgets and gate 2's criteria 6 and 7 are judged, not targeted; misses narrow claims (SC-05).

**Constraints**: offline test runs; fetches opt-in and digest-locked; the idle gate for every published macOS figure; no figure from a rejected repetition; no comparison across hosts, cases, variants or configurations; public-repository review of every raw result (PUB-09).

**Scale/scope**: timed cases from 2,000 to 1,000,000 task attempts (about 6 GiB decoded); untimed ceiling checks up to 10,000,001 task attempts and about 64 GB decoded; 572 agent sessions (E3); an estimated 8 to 12 hours of idle macOS host time for the final session (research R51, revised with the narrowed scope and the stopping rule).

No item above is left as "NEEDS CLARIFICATION"; [research.md](./research.md) records each decision.

## Constitution check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Each row answers the principle's **Check** line from `.specify/memory/constitution.md` (version 1.4.1).

| Principle | Check line | Answer | Result |
| --- | --- | --- | --- |
| I. Offline operation | No network, process-spawning or remote-storage dependency other than `serve`'s loopback listener; an offline run with the network disabled and a read-only input directory. | The product gains nothing. Network use is confined to opt-in fetch scripts (`bench/shs-native/fetch.py`, the reference parser fetch, `fixtures/fetch.py`), never run by a test. `tests/offline/run.sh` is rerun unchanged in the acceptance task (T057). The `api` helper's `serve` binds loopback only (001c's tests cover non-loopback refusal). | Pass |
| II. Input privacy | Every decoded field and emitted text field named; V07 canaries; fixtures synthetic or manifested. | No new decoded or emitted field. V07 is reviewed across every command and input form, with gaps closed (SEC-01, SEC-02; T026 to T028). New inputs: recaptures (local, gitignored, scanned), generated cases (synthetic), the level-21 capture (local), 3.5.10 goldens (committed only under `goldens/README.md`'s rules). Raw results record command names and hardware facts only; `bench/run.py`'s `scrub()` is extended to replace the OS user name, host names and temporary paths that a native run exposes ([contracts/native-shs.md](./contracts/native-shs.md) "Private values", tested in T011), and T058 reviews every raw file (PUB-09). | Pass |
| III. Exact measured counters | Every metric maps to a section 11 row or a `docs/shs-compatibility.md` derivation; section 12 and V06 cases are tests. | No new metric. V09 reconciles `analyse`'s section 11 metrics with the History Server's stage totals ([contracts/v09-reconciliation.md](./contracts/v09-reconciliation.md)); `api` stays checked by goldens. Measurements (times, RSS, scratch) are harness figures, not report metrics. | Pass |
| IV. Visible uncertainty | Each new failure mode has a registry code, status, exit and test; nothing turns unknown into zero. | No new product failure mode. The harness keeps failed and rejected runs with their reasons and never fills a cell from them (HST-04, SHC-06); `hot10m-over` checks the existing `RESOURCE_LIMIT`. The compatibility matrix prints untested, never supported, when a test did not pass (PUB-02). | Pass |
| V. Bounded resource use | Every growing structure has a ceiling and a test that reaches it; graceful exit 6. | No new product structure. The 10M shapes and `hot10m-over` reach section 13's task-attempt ceiling on real-size inputs in untimed checks (SCL-01, SCL-08); scratch high-water marks are compared with ADR 0004's budget, and the level-21 capture with ADR 0003's window estimate. A ceiling change would be a new ADR (none planned). | Pass |
| VI. Deterministic versioned outputs | Schema validation or golden byte comparison; snapshots under two locales and time zones. | Unchanged product outputs; SC-03 is additionally checked at scale by comparing every repetition's validated output (T031). The acceptance task reruns `tests/determinism/run.sh` (T057). | Pass |
| VII. Native Blood builds | Pinned toolchain and every new dependency with its record; tasks end with the finish gate on both platforms. | Blood 0.0.26, no new product dependency. The benchmarked binary is the release build with its provenance recorded (SCL-10). The finish gate runs on both platforms in T057; `docs/build.md` is walked through by CI on both (PUB-05, T052). Harness-only JVM and parser are recorded in `bench/shs-native/lock.json`, not ADRs, because they are not product dependencies. | Pass |
| VIII. Fixture-driven compatibility | Every input variant has a named fixture with a manifest entry and expected outcome; the spec lists what stays unsupported. | This slice turns the rule into a generated artefact: every matrix row cites its fixture, digest, test and run, and lapses to untested when the test does not pass (PUB-01 to PUB-03). Reproduction proves the captures still regenerate (REF-01). Unsupported inputs are listed with their refusal codes. | Pass |
| IX. Independent test oracles | Each expected output names its oracle. | V09 expectations come from the pinned History Servers (4.1.4 and 3.5.10); reproduction expectations from the driver's own `expected/`; scale validation from the generator's `expected.json` and the History Server's validated answers; evaluation ground truth from `eval/ground-truth.frozen.json`. Bloodpipe's output never supplies an expectation. | Pass |
| X. Reproducible performance claims | Any performance statement links to its raw measurement and host record. | Every published figure is produced by `bench/report.py` from committed raw results and links its host record and method (PUB-06, PUB-07); the README's block is script-written between markers (R52). The section 14 protocol is followed for the published cases with one first run and 5 to 10 warm repetitions under a stopping rule fixed before the final session ([contracts/stopping-rule.md](./contracts/stopping-rule.md); every cell reports its count and reason), plus the accepted change's idle gate and native History Server. | Pass |

**Gate result (pre-research)**: pass, with no exception.

**Re-check after Phase 1 design**: pass. The design adds harness tooling and documents only. Two items need watching rather than an exception: the host's idle load may rarely drop to 1.0 (research R43; cells end incomplete rather than the threshold moving), and the level-21 measurement may call for a decision against ADR 0003 (R47).

## Brief inconsistencies recorded before implementation

Brief section 17 asks the plan to record these. Items 1 to 4 are resolved: the owner's accepted changes on slice 004 (31 December 2026) settle items 1 to 3, and this slice's commit applies item 4's wording change.

1. **Section 18, slice 004 row.** "T22 pilot the two-minute task" is replaced by the accepted change of 29 December 2026; the row should read "T22 run the utility evaluation and publish every result". **Resolved**: the brief's row now names the utility evaluation.
2. **Section 14, reference hosts.** Section 14 names a Linux x86-64 reference host on equal footing and asks to "pin specific models before first publication". The owner's instruction for this slice makes Linux figures secondary, but no accepted change records it yet (the accepted change of 31 December 2026 is silent on Linux). Section 14 should say so, and should say whether GitHub-hosted runners (E1) satisfy "pin specific models" for secondary figures. **Resolved**: the accepted changes on slice 004 make Linux secondary and say the runners do not count as pinned; Linux figures are labelled so.
3. **Section 14, History Server paragraph.** It says "measure cold launch ... include child process memory and disclose persistent caches", which the native method meets; it does not mention the idle gate or the native requirement, which live only in the accepted change. **Resolved**: the accepted changes on slice 004 make the native, idle-machine comparison section 14's publication method.
4. **`docs/utility-gate-2.md`, "What is compared", and `eval/AGENT.md`'s arm table.** Both name the History Server in a container ("the pinned container from `eval/run.py`"); this slice serves the `shs` arm natively. Changing either after a run starts needs an accepted change; no run has started, and the owner's accepted change on slice 004 makes the History Server arm native. **Resolved**: both files' arm descriptions now say native, with no criterion changed.
5. **`eval/AGENT.md` and gate 2 run counts.** `eval/AGENT.md` fixes ten repetitions for SC-01; gate 2 fixes U0's three. Both are met by ten runs whose first three use U0's instances (spec Clarifications); no edit needed.
6. **Section 13 and the 10M shapes.** Section 13's "10 million distinct task attempts" is enforced by 001a as separate counts of task ends and task starts, repeats included (001a plan item 6). The 10M cases are built to sit exactly at both counts; no edit needed.
7. **`bench/README.md`.** Its History Server method describes the container arm, which becomes the superseded record; T015 updates it for the native arm and keeps the container method documented as history.
8. **Section 14's 5M row and "ten warm repetitions".** The brief's section 14 still lists the 5M stress row and "one cold run and ten warm repetitions"; the accepted changes of 31 December 2026 (later) supersede both. Section 14's text should be edited to match at the next brief revision (section 17), and constitution principle X has been amended (1.4.0, wording aligned in 1.4.1) to match.

## Project structure

### Documentation (this feature)

```text
specs/004-captures-scale-evaluation/
├── plan.md                         # This file
├── spec.md                         # Behaviour, with Clarifications, the owner's decisions E1 to E4 and their later revision
├── research.md                     # Phase 0 decisions (R40 to R54)
├── data-model.md                   # Records the harness writes and reads
├── quickstart.md                   # How to run and check each part
├── contracts/
│   ├── native-shs.md               # Lock file, launch and configuration of the native History Server
│   ├── idle-gate.md                # Preflight denylist, load gate, records
│   ├── bench-results.md            # results.json additions and cell verdicts
│   ├── v09-reconciliation.md       # Fields compared per History Server version
│   ├── compatibility-matrix.md     # Row grammar and lapse rules
│   ├── readme-performance.md       # What the README may say, from which data
│   └── evaluation.md               # Arms, prompts, run plan and scoring
├── checklists/
│   └── requirements.md
└── tasks.md                        # Phase 2 (/speckit.tasks)
```

### Source code (repository root)

```text
bench/
├── gen/generate.py                 # + n10m, hot10m, hot10m-over, zstd21 variant, free-space guard
├── run.py                          # + shs --native, idle gate, provenance, --resume, ref-parser arm
├── report.py                       # + --final, --linux, README block
├── idle.py, idle_tests.py          # new: preflight, load gate, --rehearsal (R43)
├── stopping.py, stopping_tests.py  # new: the stopping rule (R53)
├── final.sh, final_tests.sh        # new: the unattended final session (R51)
├── linux_job.sh, linux_job_tests.sh   # new: one Linux job group (R49)
├── host_tests.py, run_tests.py, report_tests.py   # new self-tests
├── shs-native/
│   ├── fetch.py                    # new: opt-in fetch and verify (R40)
│   └── lock.json                   # new: committed digests, key fingerprint, launcher command
├── hosts/
│   └── macos-reference.json        # new: pinned host record (HST-06)
└── results/
    ├── shs-baseline.md             # marked superseded (SHC-10)
    ├── native.md                   # new: generated macOS tables
    ├── linux.md                    # new: generated secondary tables
    └── raw/                        # + every raw result behind a table
fixtures/capture/reproduce.py       # new (R46)
fixtures/reproduction.json          # new, committed outcomes
goldens/capture.py                  # + --image 3.5.10, request subset (R45)
goldens/shs-3.5.10/                 # new goldens and index
tests/golden/test_v09.py            # + --goldens (from slice 002)
tests/run.py                        # + --report, --local; tests/report-local.json (committed outcomes)
tests/privacy/, tests/limits/, tests/inputs/   # V07 gap tests (SEC-02)
tools/compat/matrix.py              # new (R52)
eval/agent/                         # new: setup_t22.py, score_t22.py, check_helper.py
eval/baselines/api-blood/api        # new helper over bloodpipe serve (R50)
eval/baselines/shs/                 # + native server start (R50)
eval/run.py, eval/run_tests.py      # + bloodpipe and native shs arms, idle gate, format-2 raw output (EVL-11)
eval/results/004-v09.md, 004-parity.md, 004-scripted.md, T22.md, T22-runs.json, raw/   # new results
docs/compatibility.md, docs/limitations.md, docs/build.md   # new
.github/workflows/bench-linux.yml   # new, manual dispatch (R49)
.github/workflows/ci.yml            # + matrix drift check (PUB-03); edited only after REL1 agrees
.github/workflows/build-docs.yml    # new: walks docs/build.md on both platforms (PUB-05)
README.md                           # Performance block between markers
```

**Structure decision**: harness code stays where its predecessors live (`bench/`, `eval/`, `goldens/`, `fixtures/`); new tooling with no predecessor goes to `tools/compat/`. No product module changes except regression fixes in their owning modules.

## Run order

The tasks follow research R51's order; the final idle session is the last measuring work, and only its report generation follows. See [tasks.md](./tasks.md).

## Changes needed outside this feature

These are for the owner or the owning agent; this slice does not edit them:

1. **Brief**: done (accepted changes on slice 004, 31 December 2026).
2. **`docs/utility-gate-2.md` and `eval/AGENT.md`**: done (History Server arm described as native).
3. **`docs/plan.md`**: done for S004's dependencies (001b, 001c and the last-run comparison). R1's benchmark section is produced by this slice; REL1's first release waits for T061.
4. **Release pipeline (REL1)**: the CI drift check (PUB-03) and the build-docs walkthrough (PUB-05) add workflow files; REL1's agent owns `.github/workflows/release.yml` and should confirm no overlap. The release notes should link `docs/compatibility.md` and `docs/limitations.md`.
5. **Slice 002**: `tests/golden/test_v09.py` gains `--goldens`; done after 002 merges, so 002's file is not edited on its branch.

## Complexity tracking

No constitution exception is needed. The table records the heavier choices and the simpler options rejected:

| Choice | Why needed | Simpler alternative rejected because |
| --- | --- | --- |
| Native History Server with a digest lock and signature check. | The accepted change requires it; the lock makes the comparator reproducible. | The container arm is the superseded record; Homebrew is unpinned. |
| A resumable final session of about 8 to 12 hours. | Every published cell under a per-repetition idle gate, with 5 to 10 warm repetitions decided by a rule fixed in advance. | A fixed 10 everywhere costs about 2 hours more and decides nothing more; fewer than 5 leaves too little for a bootstrap interval. |
| 572 agent sessions with fresh baselines. | `eval/AGENT.md`'s ten repetitions and one batch for wall time (E3). | Reusing U0's baselines mixes batches; three runs leave SC-01 undecided. |
| A generated compatibility matrix with a CI drift check. | Constitution VIII's lapse rule needs the matrix tied to tests. | A hand-written matrix drifts silently. |
