# Tasks: the replay pipeline and the listing scope (slice 014)

**Input**: `specs/014-replay-pipeline/` (spec, plan, research, data-model, contracts/pipeline.md, quickstart).

**Tests**: written before the code they gate (ADR 0012 item 9, RPL-12).

## Format: `[ID] [P?] [Story] Description`

`[P]` can run in parallel with other `[P]` tasks of the same phase (different files). Stories: US1 pipeline, US2 listing scope, US3 memory and signals, US4 calling thread.

## Phase 1: Foundation (no behaviour change)

- [X] T001 Add `.Scheduler` to `package.blood`'s caps; update the exact-caps assertions in `tests/policy/test_source_policy.py` and `tests/policy/test_serve_policy.py` (and any other policy suite that pins caps) to allow it and nothing else (RPL-10).
- [X] T002 Add `ShsLimits.replay_workers: u64 = 4` in `shs/limits.blood`, documented as a thread count and not a ceiling; add `LoadScope { Full, Listing }` and `LoadOptions.scope: LoadScope = .Full` and `AttemptBuild.NotReplayed` in `shs/catalogue.blood`; make every match on `AttemptBuild` handle it (RPL-09, LSC-02; data-model).
- [X] T003 Wire `std.tasks.Tasks`: `shs_load` and `ld_load` gain `needs { std.tasks.Tasks }`, and so does every caller up to `main` (`cli/api.blood`, `serve/run.blood` and what calls them); `main.blood` and `testhooks/main.blood` provide `std.tasks.PoolTasks` inside the existing guards; every test that loads provides `PoolTasks`; update `tests/policy/test_serve_policy.py`'s nesting assertion if it pins `main`'s `provide` layers (RPL-10).
- [X] T004 Split `rp_line` in `shs/replay.blood` into `rp_outcome(doc, bytes, listing) -> LineOut` (parse, decode, listing note; pure) and `rp_apply(st, w, item, listing, out)` (today's rules in today's order), keeping the long-document rule on the calling thread's document (research R5).
- [X] T005 Split `ListingCollector.offer` in `shs/listing.blood` into `listing_note(offset, doc, ev, stopped) -> ListingNote` (pure) and `ListingCollector.apply(note, file)`; `shs/listing_tests.blood` checks that applying each note gives what `offer` gave, including the first missing field (LSC-05).
- [X] T006 Run `blood test` on `shs/` and the `blood check`, `blood lint` gate: every existing test passes unchanged (checkpoint: no behaviour change).

## Phase 2: Tests first (US1, US3)

- [X] T007 [US1] Write `shs/pipeline_tests.blood`: a helper that loads a log at a given `replay_workers` and renders a fingerprint of the result (each `PathOutcome`; for each attempt its listing, build kind and explanation; and the bytes of a fixed set of answers: applications, jobs, stages, stage attempts with tasks, executors, environment, SQL list, RDDs), or the `LoadError`; and a generator of unit logs from the committed vector `oracle/vectors/baseline-b/events.jsonl` padded with task ends so that chosen lines fall at the first line, the last line of batch 1 (line 1,024), the first line of batch 2, a batch cut by bytes (1 MiB), and the last line (RPL-12).
- [X] T008 [US1] In `shs/pipeline_tests.blood`, for each outcome (not JSON; too deep; arithmetic overflow; a decoding stop followed by listing lines and by a too-deep line; a blank line; an oversized line; a not-JSON line as a file's last line in a rolling set, in progress and not; a corrupt boundary after batches in flight) at each position of T007, require the same fingerprint at `W` = 0, 1, 2 and 4 (RPL-02, RPL-03, RPL-06, RSO-02).
- [X] T009 [US1] In `shs/pipeline_tests.blood`: lines of exactly 1,048,576 and 1,048,577 bytes between ordinary lines; an input of one line; an empty input; a rolling set of many one-line files spanning batches; a catalogue of three PATHs; each with the same fingerprint at every `W`; and the pipe's high-water marks (batches in flight, early results held) never exceed `2W` over a log of many batches (RPL-04, RPL-05, RPL-11, MEM-04).
- [X] T010 [US3] In `shs/pipeline_tests.blood`: a generated log of about 24 MiB, SIGINT and SIGTERM injected through `std.sys.Signals.Test` from the reader's per-line hook (research R11) at a line after the first poll, at each `W`: `INTERRUPTED` with the signal's kind, `input_index` 0, no open watcher, no scratch directory (RPL-07, RSO-02).

## Phase 3: The pipeline (US1)

- [X] T011 [US1] Write `shs/pipeline.blood`: `Batch`, `BatchEntry`, `BatchOut`, `Pipe` (channels, stop flag, counts, reorder map, the batch being filled), `pl_workers(limits, width) -> u64` with unit tests (width 1 gives 0, width 3 gives 2, `replay_workers` 0 gives 0), the high-water marks T009 reads, and the worker loop (reuses one `JDoc`; after the stop flag, answers empty results) (data-model; research R2, R3, R6).
- [X] T012 [US1] In `ld_load`, fork `W` workers once inside a `scope` around the loop over PATHs, pass the pipe to `replay_path`, and after the loop close the work channel and join every worker, on success and on every failure (RPL-01, RPL-10, RPL-11; research R7).
- [X] T013 [US1] In `replay_path`, when `W` > 0: cut lines into batches (at most 1,024 lines, 1 MiB), put markers for file starts and corrupt boundaries in read order, keep at most `2W` in flight by applying results before reading on, apply results in sequence order through `rp_apply`, send a line above 1 MiB through the long-line path after draining, stop sending after a fault, and drain every result still in flight at the end of the PATH (RPL-02 to RPL-06; research R4, R5, R6).
- [X] T014 [US1] Signals: the SIGTERM poll stays in the reader's callback; on a signal or any fault set the stop flag; make T010 pass (RPL-07).
- [X] T015 [US1] Run T007 to T010 and the existing `shs/` tests at the host's default; all pass (checkpoint: pipeline correct).

## Phase 4: The listing scope (US2)

- [X] T016 [P] [US2] Add `load_scope(r: Request) -> LoadScope` in `shs/engine.blood` per `contracts/engine.md`, with unit tests for every listing route, a `/logs` route of each form, a full route and an unmatched target (LSC-01).
- [X] T017 [US2] In `replay_path`, the `Listing` scope: on the calling thread, `rp_outcome` only for lines `listing_line` accepts, only the listing part of `rp_apply`, no listeners, no store, `AttemptBuild.NotReplayed`; unit tests in `shs/replay_tests.blood`: a log whose only other lines are too deep, overflow or are not JSON is listed and answers the listing routes as a full load would; a depth or overflow fault on a listing line refuses; an oversized line refuses (LSC-02, LSC-03).
- [X] T018 [US2] In `shs_answer`, a `NotReplayed` attempt reached by any route other than the listing routes answers `Answer.internal_error()`; unit test (LSC-04).
- [X] T019 [US2] `cli/api.blood` loads with `load_scope(request)`; `serve` keeps `Full` (LSC-01).
- [X] T020 [US2] `tests/api/test_cases.py`: for the four refused cases, compare every listing-route response with its golden under the strict rules and require the refusal for every other route (RSO-05); run it for those four cases locally.

## Phase 5: Binary-level determinism (US1)

- [X] T021 [US1] Write `tests/determinism/test_replay_workers.py` (research R9): for `--shard K/3`, `BLOOD_THREADS` = K; every committed golden input `serve` loads, through `tests/serve/harness.py`'s `parity`; every other committed golden input through `api` (first 50 requests, same status, stdout, stderr and exit as at `BLOOD_THREADS=1`); one full-scope request per input through `api` compared with its golden; prints each part's time.
- [X] T022 [US1] Add the suite to `tests/run.py` `SUITES` and `SPLITTABLE`, and its three parts to every split in `SHARDS`, balanced by estimate; run `tests/run_tests.py` and `tests/api/shard_tests.py`; run one part locally on a subset (RSO-01).

## Phase 6: The calling thread (US4)

- [X] T023 [US4] Profile n100k's full load (`sample`, 1 kHz) at the default `W` and record the calling thread's phases and shares in ADR 0012 (CAL-01).
- [X] T024 [US4] Cut the calling thread's work where the profile shows it (candidates: the status listener's small allocations, the SQL aggregation's sort), one change at a time, each measured on n100k and checked byte-identical on the goldens it touches; record each in ADR 0012 (CAL-02, CAL-03).

## Phase 7: Measurement (US3)

- [X] T025 [US3] n100k on this host, one run at a time, `nice -n 10`, with the load average recorded: Q04's first answer at `BLOOD_THREADS=1` and at the default, and each run's peak physical footprint; record the direction (and the ratio to the History Server's recorded cold first answer) and the pipeline's own peak in ADR 0012 (MEM-02, RSO-04). Scaling figures only on a quiet host. (Done on 1 January 2027 on a busy host, labelled as such; the scaling figures follow with T026.)
- [X] T026 [US3] After the implementation is final and slice 004's rehearsal has finished (check `pgrep -f bench/final.sh` and `uptime`): `tests/api/measure_scale.py --warm 2` at every ceiling at the default `W`, alone, `nice -n 10`; update ADR 0009's figures; if a margin is below 20% of the budget, shrink the in-flight batch count first (MEM-01, MEM-03, RSO-03). In the same window: Q04 at 256 KiB against 1 MiB batches (Q9's 5% check), scaling with `W`, and gate 2's criterion 7 ratio at n100k and n1m against the History Server's recorded footprints.

- [X] T029 [US3] Memory at small sizes (clarification Q9): measure the footprint by `W` on n100k; read the radix sort's keys in place; batches of 256 KiB or 256 lines with the 1 MiB long-line threshold kept; tests follow the constants; record in ADR 0012 (MEM-02, MEM-04).

## Phase 8: Close

- [X] T027 Amend ADR 0012 (implemented: what was built, the measurements, where it differs in mechanism from the text); update `docs/shs-compatibility.md` if wording changed, `docs/plan.md` S014, and `CHANGELOG.md`'s unreleased section.
- [ ] T028 Finish gate: `blood check`, `blood --frozen lint` in every package CI lints, `blood test` on the touched modules, `blood build`; walk through `quickstart.md`; `git diff --cached` privacy check; open the PR when ready for full CI, and tick from its CI run.

## Dependencies

Phase 1 before everything. Phase 2 before Phase 3. Phase 4 after T004 and T005 (it reuses `rp_outcome` and the note) and can follow Phase 3. Phase 5 after Phases 3 and 4. Phase 6 after Phase 3. Phase 7 after Phases 3 and 6; T026 last, on the final code. Phase 8 last.
