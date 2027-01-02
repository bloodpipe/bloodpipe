# Implementation plan: terminal explorer (slice 006)

**Feature directory**: `specs/006-tui` (branch `006-tui`) | **Date**: 2027-01-01 | **Spec**: [spec.md](./spec.md)

**Governing revision**: `docs/brief.md` revision 1.0 with every accepted change through 1 January 2027, including "features before measurement", which makes this slice active; constitution 1.3.0. **Input**: brief section 17's plan prompt applied to slice 006: apply sections 5, 8 and 13, use the pinned toolchain, define the screens, keys, registry addition, fixtures, offline test commands and platform checks, and record any inconsistency before implementation.

## Summary

Add `bloodpipe tui [--] PATH`. It checks that standard input and output are terminals, reads the log with the same code `analyse` uses (`run_side`, under `main`'s signal watchers), closes the watchers, builds three stage orderings and their failure-filtered subsets once, and then runs a keyboard explorer on Blood's first-party `tui` package: a fixed header, a stage-attempt list sortable by duration, shuffle read or disk spill, a detail view with evidence, metrics and the retained slowest tasks, a warning list and help. The screen is computed by pure functions as lines of ASCII text from the frozen `Analysis`, the orderings and the view state, so almost every behaviour is tested with `blood test` and no terminal; `tui` only draws those lines. PTY tests in Python, with a small VT interpreter as an independent screen oracle and an allowlist of the sequences the explorer may write, cover what needs a real terminal: restoration on every exit path, resize, stop and continue, refusal off a terminal, and that no log text reaches the terminal. Memory is checked against `analyse` on the same input at the ceilings.

## Technical context

**Language/Version**: Blood 0.0.26, pinned in `BLOOD_VERSION` (ADR 0001).

**Primary dependencies**: Blood `std`, `uint`, `lz4`, `snappy` (as before); new: `tui`, `terminal` and `ui.tokens` 0.1.0 from the toolchain tag `v0.0.26` (commit `5e39bf1df33b`, the commit already locked for the other packages), with their pure transitive dependencies `ui.doc`, `fuzzy` and `ansi`. No C source (research R1). Decision record: ADR 0014.

**Storage**: none new. `analyse`'s scratch directory exists only while the log is read and is removed before the terminal is touched.

**Testing**: `blood test` for the pure model (orderings, keys, screens) and for the `tui` adapter through `tui.TestApp`; Python 3 standard library under `tests/tui/` for PTY tests (`os.openpty`, `termios`, `fcntl`, `select`, a session-leader helper), with `tests/tui/vt.py` as the screen oracle.

**Target platform**: Apple Silicon macOS 15 or later and Linux x86-64 (glibc 2.34 or later), per ADR 0001. PTY suites run on both in CI.

**Project type**: single native command-line program.

**Performance goals**: none claimed. Memory: TMEM-01 and TMEM-02.

**Constraints**: offline; read-only input; no log text on the terminal; the terminal restored on every catchable path; draws only visible rows; no per-key allocation growth.

**Scale/scope**: up to 100,000 stage attempts (section 13), each with at most five retained tasks and four findings.

## Constitution check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Each row answers the principle's **Check** line (constitution 1.3.0).

| Principle | Check line | Answer | Result |
| --- | --- | --- | --- |
| I. Offline operation | No network, process-spawning or remote-storage dependency; offline test with the network disabled and a read-only input directory. | `tui`, `terminal` and `ui.tokens` open no socket and start no process (their capabilities are `Env` and FFI for the terminal host; research R1). `main`'s `InboundOnly` and `NoSpawn` guards wrap `tui` as every command. Implementation found that the terminal host needs `std.os.Libc`, so the root manifest gains `ffi: Ffi {}` with no symbols, and `tests/policy/test_serve_policy.py`'s no-FFI rule is narrowed to exactly that use, with planted violations (ADR 0014). `tests/offline/run.sh` gains a `tui` run under a PTY on a read-only input with the network disabled (T027). | Pass |
| II. Input privacy | Every decoded and emitted text field named; V07 canaries for each untrusted field touched; fixtures synthetic or manifested. | Nothing new is decoded. Emitted text: fixed labels, registry code names, integers formatted by `render/text.blood`, and the validated Spark version ([contracts/screens.md](./contracts/screens.md)); every drawn line passes `terminal` sanitisation (TSF-02). `tests/tui/test_privacy.py` plants the canary and ESC, BEL, CSI and OSC in every field `tests/privacy/test_canaries.py` plants, in plain, Zstandard, rolling and ZIP forms and in file names, visits every view, and checks the terminal stream and stderr (T024). New inputs are synthetic. | Pass |
| III. Exact measured counters | Every metric maps to section 11; section 12 vectors are tests. | No new metric. Values come from `Analysis` through `analyse`'s formatters. The screen tests use section 12's B, C, R, D and M with values from the hand-checked vectors (T014). | Pass |
| IV. Visible uncertainty | Each new failure mode has a code, status, exit and test; nothing turns unknown into zero. | One new code, `NOT_A_TERMINAL`, exit 2 ([contracts/registry.md](./contracts/registry.md)), tested (T022). Partial status is on every view's header; null values show `n/a` and sort last (TUI-05). | Pass |
| V. Bounded resource use | Every growing structure has a ceiling and a test that reaches it. | Research R6 lists each structure: six orderings of at most 100,000 indices, the visible lines, the detail lines of one stage attempt. Each is bounded by `max_stage_attempts`; tested at the ceiling (T028). No ceiling changes. | Pass |
| VI. Deterministic versioned outputs | Schema validation; snapshots under two locales and time zones; field changes major or minor. | No JSON document changes; the registry gains one code (a minor change, constitution VI). Screen snapshots at 80 × 24 under two locales and time zones (T026). No clock is read by the model; `tui`'s frame clock affects no drawn value. | Pass |
| VII. Native Blood builds | Pinned toolchain, every new dependency with its record; finish gate on both platforms. | Blood 0.0.26; `tui`, `terminal`, `ui.tokens` recorded in ADR 0014 (T003). Finish gate and CI on macOS arm64 and Linux x86-64 (T034). | Pass |
| VIII. Fixture-driven compatibility | Every input variant has a fixture and expected outcome. | `tui` reads what `analyse` reads through the same code; each form is fixtured already. The PTY tests open plain, Zstandard, rolling and ZIP forms (T024). | Pass |
| IX. Independent test oracles | Each expected output names its oracle. | Screen values name the section 12 vectors (`oracle/vectors/*/expected.json`) and the hand derivations in [contracts/screens.md](./contracts/screens.md); PTY screens are read by `tests/tui/vt.py`, written in Python, not derived from Bloodpipe. Tests precede the code they test. | Pass |
| X. Reproducible performance claims | Performance statements link to raw measurements. | No performance claim. Memory figures (TSO-05) are recorded with their raw output and host in ADR 0014. | Pass |

**Gate result (pre-research)**: pass, no exception.

**Re-check after Phase 1 design**: pass. The design adds three first-party Blood packages (recorded in ADR 0014), no capability, no network use and no unbounded structure.

## Brief inconsistencies recorded before implementation

1. **Section 5's exit table and signals on screen.** The table gives 130 for a user interrupt; a SIGINT or SIGTERM sent while the explorer is on screen ends the process by that signal after the terminal is restored, so a shell reports 130 or 143 but `waitpid` reports a signal, not an exit status. This is the conventional behaviour of interactive programs and lets a calling script stop too. The Ctrl-C key exits 130 itself. Accepted by the owner with the spec's other choices on 1 January 2027; no brief change is needed because section 5's "caller action" (discard incomplete output) is unchanged.
2. **Section 8's key list.** It lists the keys to provide; this slice adds `w` (warnings) and the usual list keys (Page Up, Page Down, Home, End, `g`, `G`). The section does not close the list. Accepted with the spec.
3. **"Nulls always sort last"** is read as "after every value whatever the direction", since every sort is descending.
4. **Section 5's "disable colour when redirected or `NO_COLOR` is set"** was first met by using no colour at all. Since the accepted change of 2 January 2027 the explorer uses colour and meets the rule directly: a redirected stream is refused before anything is drawn (TRM-01), and `NO_COLOR` or `--no-color` gives no colour (TUI-17).

## Project structure

### Documentation (this feature)

```text
specs/006-tui/
├── spec.md
├── plan.md              # this file
├── research.md          # R1 to R11
├── data-model.md        # ExploreData, ViewState, Key, Line
├── quickstart.md        # walk-through on section 12's B
├── contracts/
│   ├── cli.md           # command line, exits, stderr lines
│   ├── screens.md       # every view, line by line, with worked examples
│   └── registry.md      # NOT_A_TERMINAL; codes used as defined elsewhere
├── checklists/requirements.md
└── tasks.md
```

### Source code (repository root)

```text
package.blood, package.lock     # tui, terminal, ui.tokens deps (T002)
main.blood                      # dispatch `tui` (T019)
cli/args.blood                  # parse_tui_args, TuiArgs (with --no-color, T035); `tui` leaves UNAVAILABLE_COMMANDS (T006)
cli/help.blood                  # tui_help; root help names tui (T007)
cli/run.blood                   # run_side becomes pub (T008)
cli/tui.blood                   # tui_prepare, tui_main_watched: parse, terminal check, loading screen, read, preflight, run (T019, T035)
report/registry.blood           # NOT_A_TERMINAL row; `tui` USAGE row (T005)
explore/data.blood              # ExploreData: orderings, filtered orderings, column widths (T011)
explore/state.blood             # ViewState, Key, key handling (T013)
explore/screen.blood            # header bar, list, detail, warnings, help, loading, too-small: Vec<Line> with role spans; LOGO (T015, T035, T036)
explore/palette.blood           # roles, hues, accents, depth, contrast (T035)
explore/host.blood              # the adapter: terminal.Event -> Key, Lines -> tui.View, colour caps, loading screen, tui.run (T017, T035)
explore/*_tests.blood           # unit tests beside each (T010, T012, T014, T016, T018)
tests/tui/ptysession.py, leader.py     # PTY driver and session leader (T009)
tests/tui/vt.py, vt_selftest.py # VT interpreter, sequence allowlist and its self-test (T009)
tests/tui/tuilib.py             # sessions, the 300-stage generator and its Python orders, restoration checks
tests/tui/test_cli.py           # usage, help, non-TTY refusal, errors before the screen (T022)
tests/tui/test_session.py       # AC-08 walk, keys, resize, stop/continue, signals, restoration (T023, T025)
tests/tui/test_privacy.py       # V07 for tui (T024)
tests/tui/test_determinism.py   # locales and time zones, with colour and NO_COLOR (T026, T037)
tests/tui/test_shots.py         # the README stills are current and escaped (T038)
docs/brand/tui-shots.py         # renders the README stills from the binary (T038)
tests/tui/test_memory.py        # TMEM-01, TMEM-02 (T028)
tests/contract/test_registry.py # FEATURES gains 006 (T004)
tests/run.py, .github/workflows/ci.yml  # suites and shards (T031)
docs/decisions/0014-terminal-explorer.md (T003, T029)
```

**Structure decision**: a new directory `explore/` in namespace `bloodpipe` (not `tui/`, which would read as Blood's package). `cli/tui.blood` is the only command module; `explore/` uses no name from `shs/`, keeping 001b's boundary test true.

## Complexity tracking

No constitution exception. One narrowed policy: `serve`'s no-FFI source policy admits `std.os.Libc` on the five lines that hand it to the terminal host or read the terminal's size for the loading screen (`TUI_LIBC` in `tests/policy/test_serve_policy.py`; ADR 0014). One addition to watch: the first third-party-looking dependency set (`tui`, `terminal`, `ui.tokens`, `ui.doc`, `fuzzy`, `ansi`), all first-party Blood packages at the pinned tag, recorded in ADR 0014 with the binary size change.

## Changes needed outside this feature

- `docs/plan.md` S006 row: status and task counts (coordinator).
- `tests/privacy/v07-coverage.md` (slice 004, branch `004-evaluation`): a `tui` column; this slice writes the cells in research R10 for slice 004 to absorb when either merges second.
- README: a short `tui` section (R11), and the explorer's stills under the banner (T038).
