---

description: "Task list for slice 004: reference captures, scale suite, compatibility matrix and utility evaluation"
---

# Tasks: reference captures, scale suite, compatibility matrix and utility evaluation (slice 004)

**Input**: Design documents from `specs/004-captures-scale-evaluation/`

**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/](./contracts/), [quickstart.md](./quickstart.md)

**Tests**: Required where code is written. Every harness script gets a self-test that fails before the code that satisfies it, run offline on small inputs, and the task that writes it registers it in `tests/run.py`; every product defect found gets a regression test that fails before its fix (constitution IX; spec REF-07, SEC-02). Measuring tasks have a verification command instead.

**Expected values**: Never from Bloodpipe. Captures: the driver's own `expected/`. V09 and `api`: the pinned History Servers' goldens. Scale cases: the generator's `expected.json` and the native History Server's validated answers. Evaluation: `eval/ground-truth.frozen.json`.

**Gate**: `/speckit.implement` may start once this feature's analyse pass reports no critical, high or medium finding (met on 31 December 2026; after the revision for the owner's later decisions of the same day, the analyse round's findings are resolved as recorded in the plan, and the owner's two decisions on them recorded in the brief, 7ed398d); the owner decided E1 to E4 on 31 December 2026 (brief, accepted changes on slice 004). Measuring tasks also wait for 001b and 002 to merge (T001); the V07 review and the binary freeze also wait for 001c (T001), and the gate before agent runs is T044.

**Run order**: research R51. The final idle session (T061) is the slice's last task; nothing measures, builds, tests or runs an agent after the dry run in T060, and T061 itself only runs the unattended script and generates the published files from its raw data.

**Organisation**: Grouped by the spec's user stories: US1 (reference captures and V09), US2 (scale suite), US3 (native History Server comparison, final), US4 (compatibility matrix, limitations, build), US5 (utility evaluation), US6 (Linux secondary). The V07 review is cross-cutting. US3's measurement is deliberately the last phase, although its tooling is foundational.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel: a different file and no dependency on an unfinished task.
- **[Story]**: The user story the task serves.
- Every task names its files and requirement IDs and, where it writes a record from `data-model.md`, the `Entity.field` it implements.

---

## Phase 1: Setup

**Purpose**: Confirm the merged base and the shared reporting hook.

- [X] T001 Check that slices 001b and 002 have merged to `main` (`git merge-base --is-ancestor origin/001b-api main` and the same for `002-rolling`), and that 001c (`serve`) has merged too; record the result and commit in this file's checkpoint. Phase 4 and T039 wait for all three because the frozen binary must contain `serve`; until all required merges pass, no task may run `./bloodpipe` or edit a file that 001b or 002 own, and a task that needs either waits (spec Depends on). Harness self-tests, recaptures, goldens capture and the matrix tooling may proceed meanwhile.
- [X] T002 [P] Confirm `.gitignore` covers `bench/.out/`, `eval/.out/`, `fixtures/.work/`, `fixtures/generated/` and `goldens/.local/`, adding any missing line (constitution II).
- [X] T003 [P] Write `tests/contract/test_report.py`: runs `tests/run.py --report OUT` on a two-suite subset and requires `OUT` to list each suite ID, `pass` or `fail`, the commit, the platform and the date; it fails before T004 (PUB-01 source; research R52).
- [X] T004 Add `--report PATH` to `tests/run.py`, writing that JSON after the run; T003 passes.
- [X] T005 Pin the macOS reference host: first write `bench/host_tests.py`, which feeds fixed `sysctl`, `sw_vers` and `system_profiler` outputs (including a host name, user name and serial number) to the pinning code and requires the output to hold exactly the allowlisted hardware and OS fields of `data-model.md` `HostRecord` and none of the private values; it fails before the code exists. Then add `python3 -I bench/run.py host --pin bench/hosts/macos-reference.json` until the test passes, run it on the host the owner names (default the M2 `Mac14,2`), review the file for private values and commit it (HST-06).

**Checkpoint**: `python3 -I tests/contract/test_report.py && python3 -I bench/run.py host`

T001 checked on 31 December 2026: none of 001b, 002 and 001c is on `main` yet, so every task that runs `./bloodpipe`, edits their files or needs their code waits. Checked again on 1 January 2027: 001b and 002 are on `main` (a055f90 and later) and merged into this branch; 001c is not, so T026 to T028, T039 and T044 to T046 still wait.

---

## Phase 2: Foundational (blocks US1 to US3 and US6)

**Purpose**: The idle gate, the native History Server and the format-2 results that every measuring task uses.

### Idle-machine gate

- [X] T006 [P] Write `bench/idle_tests.py`: the denylist against fixed process-name lists (each class of [contracts/idle-gate.md](./contracts/idle-gate.md) refused, `--allow-pid` honoured, arguments never printed), the load parser against fixed `sysctl -n vm.loadavg` and `/proc/loadavg` strings, a Linux process list with `dockerd` and `containerd` running (refused), mixed-case names and interpreter-hosted agents (`node`, `bun`, `deno`, a `python` outside the harness's tree) refused, the harness's own tree ignored, and the gate with a fake clock and load source (above 1.0 rejected and retried after 60 s, 1.0 accepted, 30 rejections give `incomplete`); `--rehearsal` records without refusing and marks `session: rehearsal`; it fails before T007 (HST-02 to HST-04).
- [X] T007 Implement `bench/idle.py` (`preflight`, `gate`, `--rehearsal`, `--self-test`, and the 10-minute dry-run sampler), writing `data-model.md` `IdleRecord.preflight`, `IdleRecord.load_1m`, `IdleRecord.rejections` and `IdleRecord.accepted`; register `bench/idle_tests.py` in `tests/run.py`; T006 passes (HST-02 to HST-05; research R43).

### Native History Server: download, checksum, pin

- [X] T008 [P] Write `bench/shs-native/fetch_tests.py`, offline: a fake archive set served from a temporary directory; `fetch` refuses on a wrong SHA-512, a wrong SHA-256, a bad signature or a key fingerprint other than the lock's, and on archive members with absolute paths, `..` or links leaving the tree; `BLOODPIPE_OFFLINE=1` refuses any URL; it fails before T009 (SHC-01).
- [X] T009 Implement `bench/shs-native/fetch.py` (`fetch`, `verify`, `lock`) per [contracts/native-shs.md](./contracts/native-shs.md) "Install": Spark 4.1.4 `spark-4.1.4-bin-hadoop3.tgz` with SHA-512 and `gpg --verify` against `KEYS`, and Temurin 21.0.12.1 for `mac-aarch64` and `linux-x64` with SHA-256, extracting into a new empty `bench/.out/shs-native/<platform>/`; T008 passes (SHC-01; research R40).
- [X] T010 Run `fetch.py lock` on the macOS host (network, opt-in), check each digest by hand against Apache's `.sha512` and Adoptium's `.sha256.txt`, and the key fingerprint against `KEYS`; record the launcher's command for `mac-aarch64` (research R41) and the pinned configuration in `bench/shs-native/lock.json` (`data-model.md` `NativeShsLock.spark`, `NativeShsLock.jdk`, `NativeShsLock.command`, `NativeShsLock.config`); commit the lock (SHC-01, SHC-02).

### Native History Server: configuration, launch and measurement

- [X] T011 [P] Write `bench/run_tests.py` for the native arm against a stub History Server (a Python loopback server answering canned Q01 to Q10, with switches for slow listing, HTTP 500, early exit, a non-loopback listener and a wrong answer): per-run fresh `SPARK_CONF_DIR`, history, local and store directories with the pinned `spark-defaults.conf`; timings for listed, first answer and all ten answers; warm passes; peak RSS parsed from `/usr/bin/time` on both platforms and from process-group samples; failure kept with a scrubbed log tail and excluded; an in-memory failure triggering the `disk` configuration; `non_loopback_listener` stopping the run, with only listener addresses and ports recorded; and `scrub()` replacing the OS user name, host names (including a runner's `runner` and `fv-az*`), home, repository and temporary paths in a log tail and JVM command line that hold each of them ([contracts/native-shs.md](./contracts/native-shs.md) "Private values"); it fails before T012 (SHC-02, SHC-04 to SHC-06; constitution II).
- [X] T012 Implement `bench/run.py shs --native [--config memory|disk]` per [contracts/native-shs.md](./contracts/native-shs.md) "Configuration", "Launch", "Measurement" and "Failure": run the lock's command directly under `/usr/bin/time` in its own process group, check listeners with `lsof`, poll over loopback, stop with SIGTERM; T011 passes (SHC-02, SHC-04 to SHC-06; research R41, R42).
- [X] T013 [P] Add to `bench/run_tests.py`, then implement in `bench/run.py`: results `format` 2 per [contracts/bench-results.md](./contracts/bench-results.md) (`host`, `host_record`, `host_match`, `binary` provenance with a refusal of a non-release build, `native_lock` digest, `session`, `repetitions[].idle`, `repetitions[].state`), the idle gate before every repetition of every arm, the host-record match before every repetition (a mismatch gives `failed` with `host_mismatch`), and `--resume PROGRESS` that skips completed repetitions (`data-model.md` `BenchmarkRun.state`, `HostRecord`; HST-01, HST-06, HST-08, SCL-10).
- [X] T014 Add hard-link staging to `bench/run.py`: each case and variant is linked into a fresh directory on the generated case's volume, both arms read that path, and a cross-volume link refuses the run; test in `bench/run_tests.py` first (SHC-03).
- [X] T015 Update `bench/README.md`: the native History Server method, the idle gate, the final session and its resumption, format 2; keep the container method as a superseded section; and add a superseded notice at the top of `bench/results/shs-baseline.md` linking `bench/results/native.md` (SHC-10; plan item 7).
- [X] T016 Rehearse on the `smoke` case with `--rehearsal`: `bench/run.py shs smoke --native --reps 2 --rehearsal`, then `--config disk --reps 1 --rehearsal`; every repetition `validated` with an idle record; nothing published (SHC-02 to SHC-06).

**Checkpoint**: `python3 -I bench/idle.py --self-test && python3 -I bench/shs-native/fetch_tests.py && python3 -I bench/run_tests.py && python3 -I bench/shs-native/fetch.py verify && python3 -I bench/run.py shs smoke --native --reps 2`

---

## Phase 3: User story 1, reference captures and V09 (priority P1)

**Goal**: The captures regenerate on both versions, and `analyse` agrees with the History Server of each log's version (T19, V09).

**Independent test**: `fixtures/reproduction.json` marks every case reproduced and `tests/golden/test_v09.py` passes for both golden sets.

- [X] T017 [P] [US1] Write `fixtures/capture/reproduce_tests.py`: a committed case compared with an untouched copy of itself passes every check; copies with a changed result row, a changed job outcome, a missing segment, an altered decoded byte, or a planted host name each fail the matching check; timing-dependent event types are excluded with their reasons; it fails before T018 (REF-01; research R46).
- [X] T018 [US1] Implement `fixtures/capture/reproduce.py VERSION CASE...|all`, running `capture.sh` into `fixtures/.work/reproduce/` and writing `data-model.md` `ReproductionRecord.checks`, `ReproductionRecord.timing_dependent_types` and `ReproductionRecord.outcome` to `fixtures/reproduction.json`; T017 passes (REF-01, REF-08).
- [X] T019 [US1] Run the reproduction for `4.1.4 all` and `3.5.10 all`, one container at a time, review and commit `fixtures/reproduction.json`; a `not_reproduced` case is investigated and either fixed in the recipe (then rerun) or left recorded, lapsing its matrix rows (REF-01, SO-30).
- [X] T020 [P] [US1] Extend `goldens/capture.py` with `--image 3.5.10` and the V09 request subset (per attempt `/jobs` and bare `/stages`, the paths slice 002's `test_v09.py` matches; research R45), writing `goldens/shs-3.5.10/` and its `index.json`; document both in `goldens/README.md` (REF-02).
- [X] T021 [US1] Capture `goldens/shs-3.5.10/` for every 3.5.10 FX1 capture, `fixtures/generated/3.5.10/plain-rolling` (local) and `eval-3.5.10-base-35`; run `scan.py` on them; commit the committable ones under `goldens/README.md`'s rules (REF-02).
- [X] T022 [US1] Add the `zstd-l21` case for 4.1.4 to `fixtures/capture/` (`spark.io.compression.zstd.level=21`, written to `fixtures/generated/4.1.4/zstd-l21/`), capture it, check it with `scan.py`, add it to `goldens/golden_inputs.py` as a local input, and capture its History Server 4.1.4 golden into `goldens/.local/shs-4.1.4/` (REF-05; research R47).
- [X] T023 [US1] After 002 merges and T022, add `--goldens DIR` (repeatable) to `tests/golden/test_v09.py` so each input is reconciled against the History Server of its own version per [contracts/v09-reconciliation.md](./contracts/v09-reconciliation.md); include the recaptures from T019 and `zstd-l21` from T022 through `goldens/.local/`; run it and write `eval/results/004-v09.md` (`data-model.md` `Reconciliation`) with every difference's reason or `blocked` (REF-03, SC-02).
- [X] T024 [US1] Run `goldens/check.py --cmd './bloodpipe api {log} {endpoint}'` with and without `--local` over every input, and, with the corpus fetched, the Databricks and EMR samples through `analyse` and `api` against their approved order manifests and reference-reducer assertions (slice 002 VEN-07); write `eval/results/004-parity.md` with exact, normalised, differing and refused counts per input (REF-04, REF-06, V10).
- [X] T025 [US1] For each defect found by T019 to T024: write a regression test that fails in the owning slice's test suite, fix the owning module, and rerun the finding task; record each in `eval/results/004-parity.md` or `004-v09.md` (REF-07).

**Checkpoint**: `python3 -I fixtures/capture/reproduce_tests.py && python3 -I tests/golden/test_v09.py --goldens goldens/shs-4.1.4 --goldens goldens/shs-3.5.10 && python3 -I goldens/check.py --cmd './bloodpipe api {log} {endpoint}'`

---

## Phase 4: V07 review (cross-cutting)

**Goal**: V07 holds for every command and input form before anything is measured or published.

- [X] T026 Write `tests/privacy/v07-coverage.md`: for `analyse`, `diff`, `api` and `serve` against plain, Zstandard, LZ4, Snappy, LZF, gzip, rolling, Databricks, EMR and ZIP inputs, name the test covering fake secrets and ANSI controls in each untrusted text field, disk full, symlink change and interrupt, or mark the cell a gap (SEC-01).
- [X] T027 For each gap in T026, write the test in `tests/privacy/`, `tests/limits/` or `tests/inputs/`, register it in `tests/run.py`, and confirm it fails where behaviour is missing (SEC-02).
- [X] T028 Fix each failure from T027 in its owning module and rerun `python3 -I tests/run.py`; update the coverage table to name every test (SEC-02, SO-37).

  Done 1 January 2027: the V07 tests found three reading-layer defects, fixed in pull request #13 with failing-first tests (see tests/privacy/v07-coverage.md); its CI run 53190758617 on `b32c0e7` passed on every job, both platforms. The pull request carries product code, so a build after it merges differs from the 0.1.1 freeze; the post-S014 freeze includes it.

**Checkpoint**: `python3 -I tests/run.py` and no `gap` left in `tests/privacy/v07-coverage.md`.

---

## Phase 5: User story 2, scale suite tooling and rehearsal (priority P1)

**Goal**: Every case and variant runs and validates end to end, unpublished, so the final session can run unattended (T20, V11).

**Independent test**: the rehearsal produces validated runs for every cell and `hot10m-over` exits 6.

- [X] T029 [P] [US2] Write `bench/gen/generate_tests.py`: at a reduced scale with the same code paths, the normal and hot shapes produce exactly the requested terminal attempts and task starts, the over shape exactly one more; the free-space guard refuses when space is short; `--one-variant` writes one variant; the `zstd21` variant decodes to the plain stream; it fails before T030 (SCL-01, SCL-02).
- [X] T030 [US2] Implement `n10m`, `hot10m`, `hot10m-over` (plain only), the `zstd21` variant of `n100k`, the free-space guard and `--one-variant` in `bench/gen/generate.py`, with the free-space guard sized from the variant being generated, asserting the exact counts and a decoded size under 64 GiB before writing the manifest; T029 passes (SCL-01, SCL-02; research R44, R47).
- [X] T031 [P] [US2] Add to `bench/run_tests.py` (failing first): the `bloodpipe` arm refuses a non-release binary; `api` runs Q04 first then the other nine and validates against the reference answers; `analyse` validates against `expected.json`; `hot10m-over` expects exit 6, `RESOURCE_LIMIT` and an empty scratch directory; every validated output is byte-identical across the cell's repetitions, and a difference fails the cell (SC-03); `--mode diff` records peak RSS for a case pair (SCL-03 to SCL-05, SCL-08, SCL-09).
- [X] T032 [US2] Implement T031's behaviour in `bench/run.py`; T031 passes.
- [X] T033 [P] [US2] Write `bench/report_tests.py` (failing first) on fixed format-2 runs: only `validated` repetitions with `host_match` and an accepted idle record are summarised; `data-model.md` `CellSummary.budget`, `CellSummary.criterion_6`, `CellSummary.criterion_7` and `CellSummary.full_protocol` follow [contracts/bench-results.md](./contracts/bench-results.md) exactly, including the boundary cases (a ratio of exactly one tenth or one quarter passes, a disk-store cell gets no ratio verdict); the README block follows [contracts/readme-performance.md](./contracts/readme-performance.md), never contains a forbidden phrase, and has no Linux section when `bench/results/linux.md` is absent; `--scripted` builds `eval/results/004-scripted.md` from fixed `eval-scripted` raw files and ignores rehearsal ones; `--check` detects a hand edit in each output (SCL-07, SHC-07, PUB-06, PUB-07).
- [X] T034 [US2] Implement `bench/report.py --final`, `--linux`, `--scripted`, `--readme README.md` and `--check`; T033 passes (research R52).
- [X] T035 [US2] Add the lightweight parser arm: extend `bench/shs-native/fetch.py` with the pinned `spark_log_parser` commit and wheel digests (`data-model.md` `NativeShsLock.references`), add `bench/run.py ref-parser --probe` and its measured mode, test both in `bench/run_tests.py` first, then run the probe on `n100k` and record whether the arm is measured or excluded, with the reason (SHC-08; research R48).
- [X] T036 [US2] Write `bench/final.sh` per research R51: preflight, lock verification and manifest checks; the timed cases only (`n100k`, `n1m`, `hot1m`, small to large; revised 31 December 2026 with the owner's decisions on the scope of the published comparison), per case plain then Zstandard then rolling (then `zstd21` for `n100k`), per variant the native History Server's memory store and Bloodpipe `api` as one interleaved pair (`bench/run.py pair`; after an in-memory failure, the disk store if free space allows, then `api` on its own), Bloodpipe `analyse`, the reference parser, and `diff` pairs (`n100k` with `n1m`, `n1m` with `hot1m`); the small real captures; `fixtures/generated/4.1.4/zstd-l21` through `analyse` and `api` (REF-05); the scripted `eval/run.py` arms (after T040); generation and deletion of each variant around its cells; a free-space check before each History Server disk-store run against the store size measured in T037; the host-record match before every repetition, stopping on a mismatch; a progress file for `--resume`; `--dry-run` per [contracts/idle-gate.md](./contracts/idle-gate.md); every cell with one first run and 5 to 10 warm repetitions under the stopping rule (T062). Write `bench/final_tests.sh` first, against stub arms and a stub generator, checking the order, the pair, the absence of any 5M or 10M cell, resumption after a kill, deletion of each variant, the disk-store space check and the stop on a host mismatch; it fails before `final.sh` exists (SHC-09, HST-05, HST-06).
- [X] T037 [US2] Rehearse `bench/final.sh --rehearsal` end to end on macOS: every timed case and variant validates, the native History Server's reference answers are saved for every cell, each cell's stopping record is written, the disk store's size at 1M is measured for T036's space check, and the measured durations refine the estimate in research R51; then run the untimed ceiling checks once each, never published as timings: `n10m` and `hot10m` (Zstandard) through `analyse` and `api` complete or end with a documented `RESOURCE_LIMIT` with scratch under 4 GiB, and `hot10m-over` (plain) ends with exit 6, `RESOURCE_LIMIT` and no scratch left, recording each outcome and scratch high-water mark as a test result; keep everything under `bench/.out/` and publish nothing (SCL-02 to SCL-09, SO-33).

  Progress note (1 January 2027): the rehearsal with the frozen 0.1.1 binary validated every cell up to hot1m Zstandard (92 runs), then stopped when the host switched to battery (host-record check) and is held while S014 measures on this host; it resumes with `--resume` on the owner's word. `hot10m-over` keeps its pre-freeze result (exit 6, `RESOURCE_LIMIT`, no scratch left, scratch peak 2,416 MiB): its plain log needs about 48 GB, which would take free space below the 40 GiB floor. It reruns at the post-S014 freeze if space allows.

  Ceiling checks on the frozen 0.1.1 binary, 1 January 2027 ([eval/results/004-ceilings.md](../../eval/results/004-ceilings.md)): `analyse` completes on `n10m` (scratch 3,423 MiB) and `hot10m` (3,360 MiB); `api` completes on `n10m` (1,986 MiB) but ends with `RESOURCE_LIMIT` on `hot10m` at the 4 GiB scratch budget, which misses ADR 0009's target of 10 million within 4 GiB. Found on 0.1.1; fix in progress (S014 agent, the store and replay's owner). The rehearsal's hot1m rolling pair is recorded complete by hand (the battery-refused repetition kept with its reason); its remaining cells (hot1m rolling `analyse`, the diff pairs, the captures and the scripted arms) wait for the host after slices 005 and 006.

  Rehearsal finished 1 January 2027 22:28Z (`bench/.out/rehearsal-4.log`, session rehearsal-20270101T174107Z, 81 steps): every timed cell (n100k in four variants, n1m and hot1m in three) and both diff pairs validated, with stopping records and the History Server's reference answers saved. Not yet tickable: two capture cells fail the harness's own validation (bench/run.py `run_capture`: `analyse` of `fx1-4.1.4-zstd-rolling-compacted` is correctly partial with `COMPACTED_SOURCE`, but the check requires complete; `api` on `fx1-4.1.4-zstd-l21` answers the golden's 404 request with exit 2, which the check compares as `exit 2` rather than mapping it to 404), no disk-store cell ran (no in-memory failure at 1M, so T036's disk-space figure is still unmeasured), and R51's estimate is not yet refined from these durations. The scripted arms' T01, T03 (`sparkdoctor-skewed`) and T02 (`sparkdoctor-memory-spill`) losses are input facts: those SparkDoctor logs are not valid Spark logs (task ends without a reason or attempt: 10 `INVALID_RECORD`; no `User`, so the History Server never lists them).

  Completed 2 January 2027: the two capture cells pass after the harness fixes (`bench/run.py` `run_capture` now checks `analyse` against the status the reference reducer gives the capture, and reads `api`'s exit code through goldens/check.py's spec001 map; failing-first tests in `bench/run_tests.py`): `fx1-4.1.4-zstd-rolling-compacted` `analyse` 3 of 3 validated (partial, as the reducer finds it; `runs/20270102T080952Z-...`), `fx1-4.1.4-zstd-l21` `api` 3 of 3 validated (`runs/20270102T081002Z-...`). The disk-store cell at n1m plain (first run only, for T036's space check): validated, store 978,276,182 bytes (0.91 GiB), first answer 177 s (`runs/20270102T081057Z-shs-native-n1m-plain-disk`). T037 ticked; R51's refined estimate follows.
- [X] T038 [US2] From the rehearsal, compare the scratch high-water marks at 10M with ADR 0004's budget and 001a's and 003's recorded figures, and the level-21 peak RSS with ADR 0003's estimate; if either breaks its budget, write the next free ADR under `docs/decisions/` with the measurement before release (SCL-08, REF-05; constitution V).

- [X] T062 [US2] The stopping rule and interleaved pairs (brief, accepted changes of 31 December 2026 on the scope of the published comparison; the owner's instruction to interleave; research R53; [contracts/stopping-rule.md](./contracts/stopping-rule.md)): first write `bench/stopping_tests.py` on synthetic timing series (a clear pass and a clear miss stop at 5; nothing stops before 5; a series straddling a budget, a ratio straddling a tenth, and a peak within the 10% margin each run 10; a median exactly at the budget passes; both criteria must decide before a stop; a peak over budget decides at once; SO-23 per run; a pending cell runs 10; a cell with no verdict, whose median is published, runs 10; a rehearsal's lower maximum, recorded; nearest-rank percentiles; the same series gives the same decision), failing before `bench/stopping.py` exists; then implement it; add `bench/run.py pair` (the History Server's first run, `api`'s first run, then warm pairs in alternating order, the rule applied to the pair after each warm pair from the 5th, exit 4 when the History Server's in-memory first run fails), tested first in `bench/run_tests.py` (order, stop at 5 with both criteria decided, the shared record, exit 4 with no `api` cell); apply the rule to every other cell (`analyse` against section 14's budgets, `diff` against SO-23; a cell with no verdict, including every cell on an unpinned Linux host, runs 10); make `bench/report.py` count a cell as full protocol only under the contract's conditions and print each cell's warm repetitions and reason; register the self-test in `tests/run.py` (SCL-03, SCL-05, SHC-07, SO-38).
- [X] T063 [US2] Narrow the harness to the published scope: `bench/final.sh` runs `n100k`, `n1m` and `hot1m` only and drops the 10M `diff` pair; `bench/report.py --final` and `--linux` refuse a timing file for `n5m`, `n10m`, `hot10m` or `hot10m-over`, the README block and `bench/results/native.md` lose their 5M and 10M section and state that the ceilings are tested, not timed; `bench/linux_job.sh` and `.github/workflows/bench-linux.yml` keep groups 1 and 2 only; each change tested first in its self-test (SCL-07, SCL-08, HST-07, PUB-06).

**Checkpoint**: `python3 -I bench/stopping.py --self-test && python3 -I bench/gen/generate_tests.py && python3 -I bench/run_tests.py && python3 -I bench/report_tests.py && bench/final.sh --dry-run`

---

## Phase 6: User story 5, utility evaluation (priority P1)

**Goal**: The real binary's `api` and `analyse` arms against fresh `jq` and native `shs` arms, scored and published (T22 as replaced).

**Independent test**: `eval/results/T22.md` gives gate 2's criteria 3 to 5 and the SC-01 and SC-06 verdicts with every run.

- [X] T039 [US5] Freeze the measured binary: build `./bloodpipe` in release mode from the pinned toolchain at the current `main`, record the commit it was built from, its SHA-256, build command and `blood --version` in `eval/agent/binary.json`; every later measurement uses this binary, and any product change after this task reruns the evaluation and the final session's affected cells (SCL-10; [contracts/evaluation.md](./contracts/evaluation.md) "Arms").

  Progress note (1 January 2027): per the owner's decision (main `d6c3bbd`, and the instruction of 1 January 2027), the frozen binary is exactly release 0.1.1's published build for this host's target, made by the release workflow with `blood --frozen build --release --lto full`, not a local rebuild (the runner's SDK and compiler differ from this host's). `bench/freeze.py` (self-test `bench/freeze_tests.py`) downloads the tarball and SHA256SUMS, checks the tarball's digest against SHA256SUMS and the binary's `--version`, and writes the binary and `eval/agent/binary.json` with the tag, its commit, the tarball digest and the release run. Frozen on 1 January 2027 after the release was published (run 53165579500): binary SHA-256 `34bd6e61494a42ba4eb80fd0db2f74fbd5c5f1d50f5e764e55c4d144c219db93`, tarball `707e9c92757000cb3a22fb7d465a364471e730a4089e49b9a4d511caee9204aa` as SHA256SUMS lists it, `gh attestation verify` passes, commit `9803c5a`. `./bloodpipe` is a copy of it for the evaluation arms.

  Re-run after S014 (owner decision of 1 January 2027, main `965b237`): `bench/freeze.py` runs again on the post-S014 release's tag, and `eval/agent/binary.json` then records that build; 0.1.1's freeze stands for the rehearsal (T037) and T057.
- [X] T040 [US5] First write `eval/run_tests.py` (failing first) against the stub History Server of T011: under `--shs native` no Docker is required or called; the idle gate runs before every recipe run and its record is written; results go to a format-2 raw file (arm `eval-scripted`), under `eval/.out/` for `--rehearsal` runs and under `eval/results/raw/scripted-<stamp>.json` only for final-session runs. Then update `eval/run.py` and `eval/baselines/bloodpipe/T01.sh` to `T14.sh` for the shipped CLI (the recipes predate `--summary`, `--fields` and 003's fields), add `--shs native` and the gate, until the tests pass; run `eval/run.py --tools jq,shs,bloodpipe --tasks T01,T04 --shs native --rehearsal` as a smoke check whose timings are not published (EVL-11, SHC-09).
- [X] T041 [P] [US5] Write `eval/agent/check_helper_tests.py` (failing first): a helper whose body differs by one byte from `bloodpipe api`'s, or whose status differs, fails; then implement `eval/baselines/api-blood/api` (GET on a per-directory `bloodpipe serve` on loopback, the same shape as `eval/baselines/shs/shs`) and `eval/agent/check_helper.py`; the tests pass (EVL-02; research R50; E2).
- [X] T042 [P] [US5] Write `eval/agent/setup_t22_tests.py` (failing first): the plan has 572 runs (E3) with the instance rule; runs 1 to 3 use U0's instances; every arm's prompt comes from U0's template and the four arms' prompts are byte-identical to each other outside the tool section; the arm order rotates by repetition; inputs are staged read-only at opaque paths; a changed input digest refuses; then implement `eval/agent/setup_t22.py`; the tests pass (EVL-01, EVL-03, EVL-04).
- [X] T043 [US5] Write `eval/agent/score_t22_tests.py` on synthetic run records (failing first): gate 2's criteria 3 to 5 on runs 1 to 3 (boundaries at 1.2 times tokens and one extra call), SC-01's rule including "within one instance counts as equal" and strict median comparisons, SC-06 on the second workload's instances only, voids applied to every arm; then implement `eval/agent/score_t22.py`, writing `data-model.md` `EvaluationRun` records; the tests pass (EVL-06 to EVL-08, EVL-10).
- [X] T044 [US5] Gate before any agent run: confirm 001c has merged (E2) and that the binary frozen in T039 contains `serve`; record the decisions E2 and E3 (as accepted in the brief) and the model name in `eval/agent/plan.json`'s header; no run starts without them (EVL-02, EVL-12).

  Re-run after S014 (owner decision of 1 January 2027, main `965b237`): the gate was recorded against release 0.1.1's frozen binary; it is recorded again, in `eval/agent/plan.json`'s header, against the post-S014 release before T045 starts.
- [ ] T045 [US5] Run `eval/agent/check_helper.py` on every helper directory, start the native History Servers for the `shs` arm, recording each server's cold start, then run all sessions one at a time, for each task and repetition the four arms in the rotating order, on one model, with no other evaluation or benchmark running; measure each session with `proto/agent/measure.py` read-only (EVL-02, EVL-04, EVL-05).

  Deferred (owner decision of 1 January 2027, main `965b237`): this task moves to after S014 merges and measures the release that includes S014, not 0.1.1.
- [ ] T046 [US5] Score with `eval/agent/score_t22.py`, record compliance per run, void any task whose ground truth proves wrong for every arm with its reason, and publish `eval/results/T22.md` and `eval/results/T22-runs.json` with the outcome against `docs/utility-gate-2.md` "Outcomes" and `eval/AGENT.md` "Verdict rule", every task and every loss; an agent-criteria failure is reported for the owner, never tuned (EVL-06 to EVL-10, EVL-12, SC-01, SC-06, SO-35, V13).

  Deferred (owner decision of 1 January 2027, main `965b237`): this task moves to after S014 merges and measures the release that includes S014, not 0.1.1.

Progress note (31 December 2026): T040's harness part is done (`--shs native`, the idle gate before every recipe run, format-2 raw output, `eval/run_tests.py` as a local suite, and the smoke check on the `jq` and `shs` arms as a rehearsal). The Bloodpipe recipes' update for the shipped CLI and the `bloodpipe` arm of the smoke check wait for 001b and 002 to merge, so T040 stays open.

**Checkpoint**: `python3 -I eval/agent/check_helper_tests.py && python3 -I eval/agent/setup_t22_tests.py && python3 -I eval/agent/score_t22_tests.py && test -s eval/results/T22.md`

---

## Phase 7: User story 4, compatibility matrix, limitations and build instructions (priority P1)

**Goal**: A generated, test-backed matrix, a limitations page and build instructions walked through on both platforms (T21).

**Independent test**: `tools/compat/matrix.py --check` passes in CI and `docs/build.md`'s walkthrough passes on both platforms.

- [X] T047 [P] [US4] Write `tools/compat/rows.json`: every input kind (Spark 3.5.10 and 4.1.4; single file, rolling, compacted, gapped, truncated; plain, Zstandard, LZ4, Snappy, LZF, gzip, level 21; Spark, Databricks Classic, EMR; ZIP) against `analyse`, `diff`, `api` and `serve`, each with its fixture IDs and test IDs, and the unsupported kinds with the refusal codes from 001a's and 002's registries (`data-model.md` `CompatibilityRow`, with each row's expected `CompatibilityRow.result` among `supported`, `partial` and `refused`; PUB-01, PUB-02).
- [X] T048 [P] [US4] Write `tools/compat/matrix_tests.py` (failing first) on fixed sources: a `local` row passing from the local report and turning `untested` when a product source changes after its commit; a missing base commit giving exit 2 with a clear error, never lapsed rows; the four result rules of [contracts/compatibility-matrix.md](./contracts/compatibility-matrix.md) in order, a missing or failed test giving `untested`, a non-reproduced capture giving `untested`, a single-platform pass printed as such, and `--check` exiting 1 on a one-byte difference in the rows and 0 when only the header's commit or date differs, with two platform reports merged by test ID (PUB-02, PUB-03).
- [X] T049 [US4] Implement `tools/compat/matrix.py` and `--check`, computing `data-model.md` `CompatibilityRow.result` (`supported`, `partial`, `refused` or `untested`) by the contract's rules; T048 passes (PUB-01, PUB-03; research R52).
- [ ] T050 [US4] On the macOS reference host with the corpus fetched and the generated fixtures present, run `tests/run.py --local --report tests/report-local.json` (adding `--local` to `tests/run.py` for the suites that need local-only fixtures, with its case in `tests/contract/test_report.py`), review it for private values and commit it; then generate `docs/compatibility.md` from both CI platforms' `tests/report.json` at `HEAD` (product sources unchanged since the frozen commit), `tests/report-local.json`, `fixtures/reproduction.json` and both golden indexes; review every `untested` row's cause; commit (PUB-01, SO-34, V10).
- [ ] T051 [US4] Add the drift check to `.github/workflows/ci.yml` as a job that runs after both platform jobs, downloads each one's `tests/report.json` artefact (each platform job gains `tests/run.py --report` and the upload), and checks out with `fetch-depth: 0` so the local report's commit is present, and runs `tools/compat/matrix.py --check` on both reports (with the committed local report); and adds a pinned `actions/setup-python` step with Python 3.14 to both platform jobs if 001b's merge has not already, because this slice's `bench/` self-tests run in `tests/run.py` and need it, after confirming with the release-pipeline owner that the edit does not collide with `.github/workflows/release.yml` (PUB-03).
- [X] T052 [P] [US4] Write `docs/build.md` for macOS arm64 and Linux x86-64 (pinned toolchain install with its checksum, locked packages, native dependency notices from ADRs 0001 to 0003 and 0010, release build command and flags, offline test command, uninstall), and `.github/workflows/build-docs.yml` (manual dispatch and on changes to `docs/build.md`) that runs exactly the commands the guide shows on `macos-15` and `ubuntu-24.04`; dispatch it and confirm both pass (PUB-05, SO-36).

  Progress note (1 January 2027): build-docs run 53143112608 at `a00c411` passed on `ubuntu-24.04` and `macos-15`. The earlier macOS failures were the stub History Server's reverse DNS lookup at bind, fixed in `a00c411`. `bench/run_tests.py` still took 1,444 s in the macOS walk, against a few minutes locally, which is worth trimming later.
- [ ] T053 [P] [US4] Write `docs/limitations.md` with sources: unsupported codecs, layouts and vendors and their refusal codes; partial cases; `api`'s normalisations and the inputs the History Server cannot load; the ceilings with the outcomes of T037's untimed ceiling checks as test results, never as performance figures, and the budget misses seen in the rehearsal (labelled as rehearsal until T061 replaces them); and the evaluation's losses from T046 (PUB-04).
- [X] T054 [US4] Edit `README.md`: replace the Performance section's target table (derived from the superseded container baseline) with the `<!-- performance:begin -->` and `<!-- performance:end -->` markers holding one sentence that measurements are pending, and add links to `docs/compatibility.md`, `docs/limitations.md`, `docs/build.md` and `eval/results/T22.md` (PUB-06, PUB-08, SHC-10).

**Checkpoint**: `python3 -I tools/compat/matrix_tests.py && python3 -I tests/run.py --report tests/report.json && python3 -I tools/compat/matrix.py --check`

---

## Phase 8: User story 6, Linux x86-64 secondary figures (priority P3)

**Goal**: Secondary Linux figures with their variance characterised, measured away from the macOS host (E1).

**Independent test**: `bench/results/linux.md` shows three runners' medians and the between-runner spread for every cell that fits.

- [ ] T055 [US6] First write `bench/linux_job_tests.sh` (failing first): with stubbed `df`, `systemctl`, `ps` and arms, `bench/linux_job.sh GROUP` maps each group to its cases (groups 1 and 2: `n100k`, `n1m` and `hot1m`; no 5M or 10M group, revised 31 December 2026), refuses when free space is below the variant's size, stops `docker`, `containerd` and `walinuxagent` and records it, exits with a clear error when the frozen commit is absent from the clone, ends without measuring when a fixed census still shows a denylisted name (for example `waagent` running as `python3`) after the stops, after verifying no product source differs between `HEAD` and the commit in `eval/agent/binary.json`, builds that commit in a separate `git worktree` under `bench/.out/` (so the harness at `HEAD` is never replaced), and never generates a 5M or 10M case. Then write `bench/linux_job.sh` and `.github/workflows/bench-linux.yml` per research R49 (manual dispatch, `ubuntu-24.04`, read-only permissions, 360-minute jobs, pinned `actions/setup-python` with Python 3.14, freeing preinstalled toolchains, release build, native History Server from the lock, the job script, artefact upload); on its first dispatch, which runs at `HEAD`, check out with `fetch-depth: 0` so the frozen commit is present, print the runner's process census by name, record how any persistent denylisted process is handled in research R49, and record the launcher's `linux-x64` command into `bench/shs-native/lock.json` from the job's output and commit it (HST-07, SHC-01).
- [ ] T056 [US6] Dispatch (this task may stay open without blocking Phases 9 and 10) the workflow three times on separate days at `HEAD` (the job builds the frozen commit, as T055 tests); download the artefacts into `bench/results/raw/linux/`, review them for private values, and generate `bench/results/linux.md` with `bench/report.py --linux` (per-runner CPU model, medians, between-runner spread; secondary heading, labelled as not from pinned hardware) (HST-07, PUB-07, PUB-09).

  Deferred (owner decision of 1 January 2027, after main `965b237`): the Linux runs build the commit frozen in `eval/agent/binary.json`, so they run on the post-S014 freeze, with T058 to T061, and the macOS and Linux figures come from the same build. The slice pull request puts `bench-linux.yml` on main, so it can be dispatched then.

Progress note (31 December 2026): `bench/linux_job_tests.sh`, `bench/linux_job.sh` and `.github/workflows/bench-linux.yml` are written (revised on 31 December 2026 to groups 1 and 2 only: no 5M or 10M cell on Linux) and the self-test passes; T055's first dispatch, which records the `linux-x64` launcher command, waits for the binary freeze (T039), so T055 stays open. Rechecked on 1 January 2027: the self-test passes, and GitHub refuses a dispatch (HTTP 404) because `bench-linux.yml` is not yet on the default branch; manual dispatch needs it there, so the first dispatch also waits for this branch to merge.

**Checkpoint**: `python3 -I bench/report.py --linux bench/results/raw/linux/*/results.json --check`

---

## Phase 9: Acceptance before the final session

**Purpose**: Everything except the final measurement is done, checked and committed; from the end of this phase nothing builds, tests or runs an agent on the macOS host.

- [ ] T057 Run the finish gate on both platforms in CI at `HEAD` (checked out with `fetch-depth: 0`), and check that no product source has changed since the commit frozen in T039 (`git diff --stat <commit in eval/agent/binary.json> HEAD -- ':!bench' ':!eval' ':!tools' ':!docs' ':!specs' ':!goldens' ':!fixtures' ':!tests' ':!README.md' ':!.github'` is empty; otherwise T039's rule applies): `blood check`, `blood lint`, `blood test`, `blood build`, `python3 -I tests/run.py --report tests/report.json` (which includes `tests/offline/run.sh` and `tests/determinism/run.sh`), the matrix drift job, and every self-test of this slice, each registered in `tests/run.py` by the task that writes it: `tests/contract/test_report.py`, `bench/host_tests.py`, `bench/idle_tests.py`, `bench/stopping_tests.py`, `bench/shs-native/fetch_tests.py`, `bench/run_tests.py`, `bench/report_tests.py`, `bench/gen/generate_tests.py`, `bench/final_tests.sh`, `bench/linux_job_tests.sh`, `fixtures/capture/reproduce_tests.py`, `tools/compat/matrix_tests.py`, `eval/run_tests.py`, `eval/agent/check_helper_tests.py`, `eval/agent/setup_t22_tests.py` and `eval/agent/score_t22_tests.py` (constitution VII).
- [ ] T058 Review every file this slice adds under `bench/results/`, `eval/results/`, `fixtures/`, `goldens/`, `docs/` and `tests/` with `git diff --cached` for host names, user names, home paths, application names, SQL text and credentials before each commit (PUB-09; `AGENTS.md`).

  Deferred (owner decision of 1 January 2027, main `965b237`): this task moves to after S014 merges and measures the release that includes S014, not 0.1.1.
- [ ] T059 Confirm the session plan follows the owner's decisions on the scope of the published comparison (the timed cases only, one first run and 5 to 10 warm repetitions under the stopping rule committed in T062 and unchanged since, split across idle sessions as needed) and that the macOS host record from T005 still matches the machine (`bench/run.py host` against `bench/hosts/macos-reference.json`); regenerate nothing after this point except under T061 (HST-06; research R53).

  Deferred (owner decision of 1 January 2027, main `965b237`): this task moves to after S014 merges and measures the release that includes S014, not 0.1.1.

  Progress note (1 January 2027): checked early, not ticked. `bench/final.py`'s cases are the timed cases only (`n100k` with four variants, `n1m` and `hot1m` with three), under the stopping rule in `bench/stopping.py`, unchanged since 40bf70b; `bench/run.py host` matched all 16 fields of `bench/hosts/macos-reference.json`. The task stays open because the binary freeze (T039, after the 0.1.1 tag) and T037's remaining timing come after it; it is rechecked and ticked immediately before T061.
- [ ] T060 Dry run on the reference host: the owner closes agent sessions, stops Docker and Colima and background builds, turns off automatic macOS updates for the session's duration, then runs `bench/final.sh --dry-run`; it must report preflight `ok`, the lock verified, every case's manifest present, and the idle load distribution; if the median load is above 1.0, the owner removes the cause and repeats before T061 (HST-03, HST-05; research R43).

  Deferred (owner decision of 1 January 2027, main `965b237`): this task moves to after S014 merges and measures the release that includes S014, not 0.1.1.

**Checkpoint**: CI green on both platforms for T057, and `bench/final.sh --dry-run` reports `ok`.

---

## Phase 10: User story 3, the native History Server comparison on an idle machine (priority P1, final)

**Goal**: The published measurements: section 14's budgets and gate 2's criteria 6 and 7, with the History Server native on the same host and disk, every repetition at a one-minute load of at most 1.0.

**Independent test**: `bench/results/native.md` and the README block are generated from raw results whose every repetition has an accepted idle record and a matching host.

- [ ] T061 [US3] **Final task of the slice.** The owner starts `bench/final.sh` (resuming with `--resume` across idle sessions as needed) with no agent, build, test or container running, using the binary frozen in T039 and the lock from T010. When every cell is complete or recorded incomplete: copy the raw results into `bench/results/raw/` (format 2); run `bench/report.py --final --readme README.md` to write `bench/results/native.md` and the README's Performance block ("on this machine, the History Server took X and Bloodpipe took Y", with the host, verdicts, misses and links), then `--check`; copy the scripted `eval/run.py` arms' final-session raw files into `eval/results/raw/` and run `bench/report.py --scripted` (then `--check`) to write `eval/results/004-scripted.md`; replace the rehearsal figures in `docs/limitations.md` with the final misses and limits; review every new file under T058's rules; commit. No figure may come from a rejected or incomplete repetition, a rehearsal, or another host (SHC-01 to SHC-10, SCL-03 to SCL-09, HST-01 to HST-04, HST-08, PUB-04, PUB-06, PUB-07, SC-05, SO-31 to SO-33).

  Deferred (owner decision of 1 January 2027, main `965b237`): this task moves to after S014 merges and measures the release that includes S014, not 0.1.1.

**Checkpoint**: `python3 -I bench/report.py --final --readme README.md --check && python3 -I bench/report_tests.py`

---

## Phase 11: After the first release, community results

**Purpose**: results from other machines on a page of their own (research R54; PUB-10). These tasks follow the first release and do not block T061 or the slice's close.

- [ ] T064 After the first release and after T065's approval, add `bench/report.py --community` and `--community --check`, tested first in `bench/report_tests.py` on fixed submissions: a submitter pins their own host with `python3 -I bench/run.py host --pin bench/hosts/community/<host-id>.json`, runs `bench/final.sh --rehearsal`'s cells with `BLOODPIPE_HOST_PIN` set to that file and `--session community-<id>` (so the host check matches their machine, not the reference host), and submits the format-2 raw files under `bench/results/community/raw/<host-id>/` with that host record; only validated, full-protocol cells with accepted idle records are summarised, grouped by host with each host record; the page `bench/results/community.md` states every figure "on that machine", never compares hosts, and is never mixed into the README's Performance block or `bench/results/native.md`; until T065's approval the page holds only the method and no invitation; `--check` detects a hand edit; add a CI step running `--community --check`; document the submission steps in `bench/README.md`, and test one community host end to end with a fixed host record (PUB-10, PUB-07, PUB-09).
- [X] T065 **Owner gate, before T064's invitation.** Draft the public call for community results (where it is posted, what it asks for, the privacy review it requires) in the gitignored `bench/.out/community-call-draft.md` and send it to the owner; nothing about it is committed, published or posted, and no invitation appears on any page, until the owner approves the draft in writing; record the approval and the posting in `docs/plan.md` (PUB-10). Drafted on 1 January 2027 in `bench/.out/community-call-draft.md`, awaiting the owner's approval; the approval and the posting stay open.

**Checkpoint**: `python3 -I bench/report.py --community --check` and the owner's recorded approval before any posting.

---

## Dependencies and execution order

### Phase dependencies

- **Phase 1** has no dependency; T001 gates every task that needs merged 001b or 002 code.
- **Phase 2** depends on Phase 1 and blocks Phases 3, 5, 8 and 10.
- **Phase 3 (US1)** needs Phase 2 only for T016's rehearsed harness where it measures (the level-21 RSS is measured in Phase 5); T022 precedes T023, which needs 002 merged.
- **Phase 4 (V07)** needs 001b and 002 merged, and 001c (E2); it precedes T039 so the frozen binary includes its fixes.
- **Phase 5 (US2)** needs Phase 2; T036 includes the scripted eval arms from T040.
- **Phase 6 (US5)** needs T025 and T028 done (defects fixed before the binary freezes) and, 001c merged, then T039; T044 is an owner gate.
- **Phase 7 (US4)** T047 to T049 need nothing merged; T050 needs T019, T022, T023, T024 and T039; T053 needs T046 and T037.
- **Phase 8 (US6)** needs Phase 2, T030, T032 and T039; it runs on GitHub's hosts, so it may overlap Phases 6 and 7.
- **Phase 9** needs every earlier phase except T056, which may stay open (it waits on a brief edit and on GitHub's hosts); the macOS comparison never waits for the Linux figures.
- **Phase 10 (US3)** needs Phase 9 and is the last task of the slice.
- **Phase 11** follows the first release (REL1), after T061; T065 comes first and waits on the owner's approval; T064's invitation waits for T065.

### Parallel opportunities

- Phase 1: T002, T003 and T005 together.
- Phase 2: T006, T008 and T011 together; then T007, T009 and T012 in their files.
- Phase 3: T017 and T020 together.
- Phase 5: T029, T031 and T033 together.
- Phase 6: T041 and T042 together.
- Phase 7: T047, T048, T052 and T053 together.

### Example: Phase 2 in parallel

```text
Task: "Write bench/idle_tests.py (T006)"
Task: "Write bench/shs-native/fetch_tests.py (T008)"
Task: "Write bench/run_tests.py for the native arm (T011)"
```

## Implementation strategy

1. Phases 1 and 2 first: without the idle gate, the native History Server and format-2 results, no later measurement is publishable.
2. US1 and the V07 review next, because a defect found there changes the binary, and the binary freezes at T039.
3. US2's rehearsal proves the final session can run unattended and refines its duration (research R51).
4. US5's agent runs and US4's documents follow; US6 runs on GitHub's hosts in parallel.
5. Phase 9 closes everything and checks the machine is idle.
6. T061 runs last. Nothing else runs on the host while it measures.
