---

description: "Task list for slice 006: terminal explorer"
---

# Tasks: terminal explorer (slice 006)

**Input**: Design documents from `specs/006-tui/`

**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/](./contracts/), [quickstart.md](./quickstart.md)

**Tests**: Required (brief section 17; constitution IX). Every test task comes before the code it covers and must fail when first run.

**Expected values**: From the hand-checked section 12 vectors (`oracle/vectors/*/expected.json`), the brief, and the worked examples in [contracts/screens.md](./contracts/screens.md). PTY screens are read by `tests/tui/vt.py`, not derived from Bloodpipe. Never copy Bloodpipe output into an expectation.

**Local load**: slice 004's rehearsal runs on this Mac. Run only the checks a task touches, under `nice -n 10`, one heavy process at a time; never the full `tests/run.py` or full goldens locally. Memory measurements at the ceilings (T028) run last, one at a time.

**Analysis** (`/speckit.analyze`, 2027-01-01): every spec requirement (TUI-01 to TUI-15, TRM-01 to TRM-10, TSF-01 to TSF-04, TMEM-01 to TMEM-03) maps to at least one task; four findings, all low, fixed in the same pass: TUI-10's reference to capped warning groups (the report keeps one group per code), no test for TRM-02's stderr notice (T022), no explicit check of TRM-04's mouse and title rule (T025), and a stale module comment in plan.md. No critical, high or medium finding remains.

**Organisation**: one user story, US6 (P3). Brief backlog: T26 is T002, T003 and T029; T27 is T010 to T021; T28 is T009 and T022 to T028.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel: a different file and no dependency on an unfinished task.
- **[Story]**: US6 where it applies.

---

## Phase 1: Setup

- [X] T001 Merge `origin/main` into `006-tui`; run `blood check` and `blood test` on the merged head to record the starting state.
- [X] T002 Add `tui`, `terminal` and `ui.tokens` to `package.blood` with their capabilities (`Dep { name: "tui", source: .Blood, caps: [.Env], allow_ffi: true }`, the same for `terminal`, `Dep { name: "ui.tokens", source: .Blood }`) and `ffi: Ffi {}` if the build needs it; `blood pkg lock`; check the lock pins commit `5e39bf1df33b` for every Blood package; `blood check`, `blood --frozen lint`, `blood build`; record the binary size before and after (TRM-10; research R1).
- [X] T003 [P] Draft `docs/decisions/0014-terminal-explorer.md`: the dependency decision (packages, commit, capabilities, no C source, transitive packages, licence, binary size from T002), T26's probe evidence (research R1), the terminal configuration (R7), and a memory section to fill in T029 (TRM-10).

**Checkpoint**: `blood check && blood --frozen lint && blood build` pass with the new dependencies.

---

## Phase 2: Foundational

### Registry and command line (tests first)

- [X] T004 [P] Registry contract: add `("006", "tui", specs/006-tui/contracts/registry.md)` to `FEATURES` in `tests/contract/test_registry.py` and `tui` to the commands its USAGE parser accepts; add the `tui` row to the `USAGE` table of `specs/003-findings-and-diff/contracts/registry.md`. Run the suite: it must fail on the missing `NOT_A_TERMINAL` and `tui` rows.
- [X] T005 Registry: append `NotATerminal` to `Code` and its `CodeInfo` row (effect `.Fatal`, exit 2, message from contracts/registry.md) to `report/registry.blood`; add `("tui", ...)` to `USAGE_MESSAGES`; check every fixed-size array sized by the code count (`report/warnings.blood` `N_CODES` and its `Tally` arrays) still holds, since `NOT_A_TERMINAL` never enters a tally; `report/registry_tests.blood` gains the row. `tests/contract/test_registry.py` passes (TRM-01).
- [X] T006 [P] Command line: tests in `cli/args_tests.blood` for `parse_tui_args` (`PATH`, `-- PATH`, `-- --help` as a PATH, `--help`, `-h`, `--help PATH` is usage, no PATH, two PATHs, unknown option) and for `parse_args` routing `tui` to `Parsed.Tui`; then implement `TuiArgs` and `parse_tui_args` in `cli/args.blood`, remove `tui` from `UNAVAILABLE_COMMANDS` (TUI-01, TUI-02).
- [X] T007 [P] Help: tests in `cli/run_tests.blood` that `bloodpipe --help` names `tui` and `tui --help` prints contracts/cli.md's usage text exactly; then add `tui_help()` and the root-help line in `cli/help.blood` (TUI-01, TUI-02).
- [X] T008 Make `run_side` in `cli/run.blood` `pub` and document that `tui` calls it; no behaviour change (`cli/run_tests.blood` unchanged and passing) (TUI-14; research R3).

### PTY harness

- [X] T009 [P] `tests/tui/leader.py` (session leader, from research R1's probe), `tests/tui/ptysession.py` (session driver: size, keys, signals, resizes, byte capture, termios compare with `PENDIN` masked, optional `/usr/bin/time` wrapper) and `tests/tui/vt.py` (VT interpreter with the sequence allowlist, research R5), with `tests/tui/vt_selftest.py` checking the interpreter on hand-written byte strings: cursor moves, erase, SGR reverse and bold, scroll region, alternate screen, an OSC, BEL and a C1 rejected.

**Checkpoint**: `blood test cli/` and `python3 -I tests/contract/test_registry.py` and `python3 -I tests/tui/vt_selftest.py` pass.

---

## Phase 3: User story 6, explore a run locally (priority P3)

**Goal**: AC-08 and brief section 8.

**Independent test**: quickstart.md on section 12's B under a PTY.

### Model (tests first)

- [X] T010 [P] [US6] `explore/data_tests.blood`: orderings on a synthetic `Analysis` built in the test (rows with null and equal shuffle read and disk spill, ties broken by stage and attempt, nulls last), the identity duration order, the failure filter (failed outcome; succeeded with failed tasks; neither), widths for B (contracts/screens.md worked example) and at u64 maxima, and the occurrence sum (data-model.md ExploreData; TUI-04, TUI-05, TUI-06).
- [X] T011 [US6] `explore/data.blood`: `ExploreData.of` (research R9; TMEM-03).
- [X] T012 [P] [US6] `explore/state_tests.blood`: every row of contracts/screens.md's key table; selection kept across sort and filter; filter to empty and back; scrolling window rule and clamping after a resize; Esc restoring selection, `top`, sort and filter (AC-08); Enter on an empty list; `q` giving 0 and 4 by status; Ctrl-C giving 130; too-small ignoring all but `q` and Ctrl-C and keeping state (TUI-05 to TUI-11, TRM-08).
- [X] T013 [US6] `explore/state.blood`: `ViewState`, `Key`, `ViewState.apply` (data-model.md ViewState, Key).
- [X] T014 [P] [US6] `explore/screen_tests.blood`: exact lines from contracts/screens.md and the section 12 vectors: B's header, list line (the worked example) and detail lines at 80 × 24; C's wall time; R's nine terminal attempts and unchanged list; M's null shuffle read (`n/a`, sorted last under shuffle read); a partial report's header; the empty and filtered-empty lists; the warning view with groups from a vector that has warnings; the help view; the too-small screen at 79 × 24 and 80 × 23; wrapping of a finding sentence at 80 columns; every line exactly W characters of printable ASCII; and that a `spark_version` carrying ESC could not be drawn raw (TSF-01, TSF-04, TUI-03, TUI-04, TUI-08, TUI-10, TUI-12, TUI-13, TRM-08).
- [X] T015 [US6] `explore/screen.blood`: `screen(a, d, s, cols, rows) -> Vec<Line>` and the detail, warning and help lines, reusing `render/text.blood`'s formatters (making `pub` any private helper needed, with no behaviour change to `analyse`) (TUI-12, TUI-14).

### Adapter and command (tests first)

- [X] T016 [P] [US6] `explore/host_tests.blood`: through `tui.TestApp`: the mapping of key events (arrows, Page Up/Down, Home/End, Enter, Esc, letters, Ctrl-C, a release event, a paste, a mouse event) to `Key`; that drawing B at 80 × 24 puts the screen's lines on the grid (`TestApp.row`); that a line holding ESC, BEL or a C1 control reaches the grid sanitised (TSF-02); that no colour attribute is set on any cell (TUI-13).
- [X] T017 [US6] `explore/host.blood`: `explore_run(a, d) -> u8` with `tui.RunConfig` as research R7, `draw` and `on_event` closures over `ViewState`, the fault path (TRM-04, TRM-05, TRM-09, TSF-02).
- [X] T018 [P] [US6] `cli/tui_tests.blood` (or `cli/run_tests.blood`): with `std.sys.Stdio.Capture` and `set_tty`: USAGE before the terminal check; `NOT_A_TERMINAL` for stdout not a TTY, stdin not a TTY, `TERM` unset, empty and `dumb`, each with no stdout and no read of PATH (a missing PATH still gives `NOT_A_TERMINAL`); `analyse`'s error line and exit for a refused input with a TTY (TRM-01, TRM-03).
- [X] T019 [US6] `cli/tui.blood` `tui_main_watched` (contracts/cli.md order of work; research R4) and the `tui` dispatch in `main.blood`, providing `std.os.Libc`, `std.os.ExitCleanup`, `terminal.HostSys` and `terminal.TermWakeCtlSys` inside `main`'s guards (TUI-01, TRM-01 to TRM-03).
- [X] T020 [US6] Finish gate for the module set: `blood check`, `blood --frozen lint` in every CI package, `blood test`, `blood build`; `python3 -I tests/policy/test_source_policy.py` and `tests/policy/test_exception_boundary.py` pass.
- [X] T021 [US6] Manual walk of quickstart.md in a real terminal (Terminal.app) on macOS; record the result in research R1's follow-up note. Walked in Warp on 2 January 2027, by the owner's decision; research R1, "Follow-up: the manual walk (T021)".

### PTY suites (T28)

- [X] T022 [P] [US6] `tests/tui/test_cli.py`: usage and help; the fixed reading notice on stderr and nothing else before the screen (TRM-02); `NOT_A_TERMINAL` with stdout to a pipe, stdin from `/dev/null`, `TERM` unset and `dumb` (no stdout, exit 2); a refused input (`INPUT_NOT_FOUND`, a nested archive) with exit 3 and the terminal never switched (no alternate-screen sequence in the stream); `RESOURCE_LIMIT` exit 6 at 100,001 stage attempts with no scratch left and the screen never opened; an input marked in progress opening partial with `IN_PROGRESS_INPUT` in the warning view and `q` exiting 4. A full disk and an append during the read are shared with `analyse`'s V3 and V2 tests, because they exercise the same reading path and cannot be raced deterministically here (TSO-04; research R10).
- [X] T023 [P] [US6] `tests/tui/test_session.py`, the AC-08 walk and keys at 80 × 24 on B and on a generated 300-stage log with failures and nulls: header and list read through `vt.py`; Enter, detail, Esc with the same selected row; `s` three times and `f` twice with the header's text and row order checked against orderings computed in Python from the log; Page Down, End, Home; `w` and `?`; `q` exit 0 and 4 (a partial vector); restoration after each (TSO-01, TSO-02).
- [X] T024 [P] [US6] `tests/tui/test_privacy.py`: `tests/privacy/test_canaries.py`'s planted log (its `events()`, with Stage Name and Details and job properties) in plain, Zstandard, a rolling set and a ZIP, with canary names for files, directories and members; every view visited; the whole terminal stream passes `vt.py`'s allowlist and holds no canary, and stderr holds no canary and no control byte (TSF-01 to TSF-04; TSO-03).
- [X] T025 [US6] `tests/tui/test_session.py` signals and sizes: restoration (termios with `PENDIN` masked, alternate screen left, cursor shown, every mode set also reset) after `q`, the Ctrl-C key (exit 130), SIGINT, SIGTERM, SIGHUP and SIGQUIT (death by that signal); SIGINT while reading a large log (exit 130, `INTERRUPTED`, no scratch, no alternate-screen sequence); resize to 60 × 20 (the too-small text, `q` works) and back with the state kept; SIGTSTP then SIGCONT (restored while stopped, redrawn after); Ctrl-Z ignored; no session ever sets a mouse-reporting mode (1000, 1002, 1003, 1006) or writes a title, and none waits on a query reply, since the PTY never answers one (TSO-01, TSO-06; TRM-04 to TRM-09).
- [X] T026 [P] [US6] `tests/tui/test_determinism.py`: B and the 300-stage log give identical `vt.py` screens for each view under `LC_ALL=C`/`TZ=UTC` and `LC_ALL=de_DE.UTF-8`/`TZ=Asia/Kolkata` (TUI-15).
- [X] T027 [US6] `tests/offline/run.sh`: a `tui` session under the PTY driver on a read-only input with the network disabled (constitution I).
- [X] T028 [US6] `tests/tui/test_memory.py`: TMEM-01 at the 100,000 stage-attempt and 100,000 job ceilings and 100,000 task attempts (three runs each of `analyse --json` and `tui`, medians, allowance 32 MiB, cap 1.5 GiB) and TMEM-02 (10 against 10,000 keys at the stage ceiling, allowance 4 MiB); `--heavy` adds the 10,000,000 task-attempt and 10,000-segment ceilings. Run the default set locally once, niced, and `--heavy` once when the machine is quiet (TSO-05). Default set and `--heavy` run and recorded in ADR 0014 on 1 January 2027.

**Checkpoint**: every suite under `tests/tui/` passes locally on macOS, run one at a time.

---

## Phase 4: Polish and cross-cutting

- [X] T029 Complete ADR 0014 with the memory figures of T028 (raw output, host, load) and the binary size; `docs/blood-upstream.md` gains nothing unless T002 to T028 found a Blood issue (then record it with its test for a fix).
- [X] T030 [P] README: "Explore a run in the terminal" (keys, exit statuses, the terminal requirement); record `tui`'s V07 column cells (research R10) in `specs/006-tui/research.md` for slice 004's coverage table.
- [X] T031 Add the `tests/tui/` suites to `SUITES` in `tests/run.py` and to one shard of every split in `SHARDS` (estimated times from the local runs); `tests/run_tests.py` passes; check `ci.yml` needs no change (PTY available on both runners) or make it.
- [X] T032 Re-run `/speckit.analyze` over spec, plan and tasks against the code; fix drift.
- [X] T033 Finish gate: `blood check`, `blood --frozen lint` in every package CI lints, `blood test`, `blood build`; the touched suites locally; `git diff --cached` privacy review.
- [ ] T034 Open the pull request when the slice is ready for full CI; CI green on macOS arm64 and Linux x86-64 (re-run only failed jobs if a runner is dropped); report to the coordinator. Do not merge.

---

## Phase 5: The look (brief accepted changes of 2 January 2027)

**Goal**: the owner-approved colours, accents, header bar and loading screen, the banner wordmark as the logo, and the new tagline, with the tests the brief asks for; the README's stills and the brand refresh in the same pull request.

- [X] T035 [US6] Colour: `explore/palette.blood` and its tests (roles, hues at 4.5:1 on black and white, accents, depth, exact WCAG contrast); role spans on every line in `explore/screen.blood`; the header bar replaces the hyphens row; `--no-color`, `NO_COLOR` and the 16-colour fallback in `explore/host.blood` and `cli/args.blood`; the loading screen on the alternate screen in `cli/tui.blood` with `loading_signals`; `vt.py` parses colour and allowlists only the palette's SGR sequences (spec TUI-13, TUI-17, TRM-02, TRM-03; research R12, R13).
- [X] T036 [US6] Logo (c), the banner wordmark, with the tagline "Debug Spark jobs without standing up a History Server." on the loading and help screens; the one-line wordmark in Chinese, Japanese and Korean locales (`locale_is_cjk`, tested); `fit_line` and `vt.py` allow exactly the logo's three block characters (spec TUI-16; research R14).
- [X] T037 [US6] PTY suites for the look: header rows move down one and the reading notice becomes the loading screen (`test_cli.py`, `test_session.py`); only the palette's colours at each depth in every restoration check; 16 colours, `NO_COLOR`, `--no-color` and the CJK fallback under a PTY; SIGHUP while reading; the styling proof in `test_privacy.py` (TSF-05); determinism with colour and with `NO_COLOR` (TUI-15); the `MallocLargeCache` pass-through in `test_memory.py`; `TUI_LIBC` lines for `tui_prepare` and `explore_size`.
- [X] T038 [P] README stills and brand refresh: `docs/brand/tui-shots.py` renders the stage list, detail and failures stills as SVG on light and dark from the binary on the FX1 4.1.4 capture at 100 × 30, blocks as solid rectangles, every cell escaped; `tests/tui/test_shots.py` checks they are current and escaped, registered with the tui suites; the README shows them under the banner; the new tagline in `docs/brand/build_banner.py`, the rebuilt banners and social preview, the banner alt text, `docs/brand/README.md`, and the Homebrew `desc`.
- [X] T039 Amend spec (clarification session 2027-01-02; TUI-01, TUI-13, TUI-15, TUI-16, TUI-17, TRM-02, TRM-03, TSF-05, TSO-07, TSO-08), plan, research (R4, R7, R10, R12 to R14), data model, `contracts/cli.md` and `contracts/screens.md` (header bar, Loading, Logo, Colour); ADR 0014: colour, the logo and the ambiguous-width decision, the FFI lines, and the 10,000,000 task-attempt re-check.
- [X] T040 Finish gate for the look: merge `main`; `blood test .`; `blood --frozen lint` in the five packages; `tests/run.py --check-shards`; `tests/run_tests.py`; registry, exit-code and policy suites; every `tests/tui/` suite; a memory spot-check; then one push.

---

## Dependencies and execution order

- Phase 1 first (T002 before anything that imports `tui`). T003 in parallel.
- Phase 2: T004 before T005; T006, T007, T008 and T009 independent.
- Phase 3: each test task before its implementation (T010→T011, T012→T013, T014→T015, T016→T017, T018→T019). T013 needs T011; T015 needs T011 and T013; T017 needs T015; T019 needs T005 to T008 and T017. PTY suites (T022 to T028) need T019 and T009.
- Phase 4 after Phase 3; T034 last.
- Phase 5 after T033: T035 before T036 and T037; T038 needs T036; T039 with them; T040 last, before T034's CI run.
