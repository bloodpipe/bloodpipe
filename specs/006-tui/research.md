# Research: terminal explorer (slice 006)

## R1: Blood 0.0.26's terminal support (T26)

**Question.** Can the pinned toolchain draw a full-screen keyboard explorer, follow resizes, and restore the terminal on every catchable exit path, or does a Blood limitation block a requirement of brief section 8?

**Answer.** It can; nothing is escalated.

**What Blood provides at tag `v0.0.26`** (commit `5e39bf1df33b`, the commit the project's lock file already pins for `uint`, `lz4` and `snappy`):

| Package | Role for the explorer | C sources | Capabilities |
| --- | --- | --- | --- |
| `tui` | Retained-frame layout and drawing, key decoding and routing, a headless test driver (`tui.TestApp`). | 0 | `Env`, FFI allowed (no symbols of its own). |
| `terminal` | The host: raw mode, alternate screen, SIGWINCH, a wake pipe, the diff encoder and the sanitiser (`terminal.has_term_hazard`, `terminal.sanitize`, `terminal.push_sanitized`). | 0 | `Env`, FFI allowed (Windows `kernel32` symbols only; POSIX goes through `std/rt/term_exit`). |
| `ui.tokens`, `ui.doc`, `fuzzy`, `ansi` | Transitive, pure. | 0 | None. |
| `pty`, `vt` | Test-only candidates: a PTY driver and a headless terminal emulator. | `pty` has 1 | Test dependencies only, never in the product binary. |

POSIX restoration lives in the standard library (`std/rt/term_exit/`): before it changes a mode, the host publishes the inverse, and async-signal-safe handlers for SIGINT, SIGTERM, SIGHUP and SIGQUIT restore the snapshot, reset the handler to the default and re-raise the signal, so the process ends by that signal. It also handles SIGTSTP and SIGCONT (restore while stopped, re-enter on continue) and abnormal exits.

**Probe.** A throwaway package (outside the repository) holding `tui`'s README counter program, built with Blood 0.0.26:

- `blood check`, `blood lint` (0 findings), `blood test` (the headless `TestApp` test passed) and `blood build` passed. The manifest needs `Dep`s for `tui`, `terminal` and `ui.tokens`, each with its capabilities; a `Grant` for `terminal` is refused once it is a direct dependency. The README's example omits the `terminal` and `ui.tokens` dependencies, which `blood check` reports as `undeclared_dep`.
- Under a real PTY, driven by a Python harness with a separate session leader (on macOS the PTY slave is revoked when the session leader exits, so the harness cannot be the session leader itself), at 80 × 24:

| Exit path | Exit | Raw mode while running | Termios afterwards | Alternate screen left | Cursor shown last |
| --- | --- | --- | --- | --- | --- |
| `q` | 0 | yes | restored except `PENDIN` | yes | yes |
| Ctrl-C key | 0 (the program's own choice) | yes | restored except `PENDIN` | yes | yes |
| SIGINT | by SIGINT | yes | restored | yes | yes |
| SIGTERM | by SIGTERM | yes | restored | yes | yes |
| SIGHUP | by SIGHUP | yes | restored | yes | yes |
| SIGQUIT | by SIGQUIT | yes | restored | yes | yes |
| resize to 100 × 30, then 60 × 20, then `q` | 0 | yes | restored except `PENDIN` | yes | yes |
| Ctrl-Z key, SIGCONT, `q` | 0 (Ctrl-Z is a key in raw mode; no stop) | yes | restored except `PENDIN` | yes | yes |

`PENDIN` (`0x20000000` in `c_lflag` on macOS) is set by the BSD tty driver itself whenever `ICANON` is switched back on, and is cleared by the next read; it is kernel state, not something a program sets or should restore. The PTY tests therefore compare termios with `PENDIN` masked, and say so.

**Consequences for the design.**

- Bloodpipe's `main` opens two signal watchers before anything else (`source/reading.blood` `open_signals`). The explorer reads the log under them, exactly as `analyse` does, then closes them before opening the terminal host, so the host's handlers own SIGINT and SIGTERM while the explorer is on screen. This is verified by the PTY tests for both phases.
- `tui.RunConfig` defaults enable mouse reporting and capability probes and accept a window title; the explorer sets `mouse: false`, `title: ""` and, subject to the plan's check of what the probes are needed for, `probes: false`, so it neither captures the mouse (the terminal's own selection keeps working) nor waits for a terminal's reply.
- Blood's sanitiser is available for TSF-02 without writing one.
- Python's standard library (`pty`, `termios`, `fcntl`, `os.openpty`) is enough for the PTY tests; `pty` and `vt` stay unused unless the plan finds a need.

**Follow-up: the manual walk (T021).** The coordinator agent walked
quickstart.md on 2 January 2027. By the owner's decision the terminal was
Warp, not the Terminal.app that T021 names, driven through Cua Driver on a
virtual display. The binary was the release build of `3dc0c4d`
(`--release --lto full`, SHA-256
`793dcd77c63e962300a0173dd4333e766dd8e1c31f4849683aa405d31fe6dfd1`), in
colour, on `oracle/vectors/baseline-b`. Steps 1 to 5 all matched:

1. The header read as quickstart.md gives it.
2. The one row showed stage 7, `9.00 s`, `800 B`, `4.00 KiB` and `DS LTT`.
3. Enter opened the detail view: median `1.00 s`, p95 `8.00 s`, max
   `8.00 s`, 8 samples, both findings, and task 7 first among the slowest
   tasks.
4. Esc returned to the list with the row selected; `s`, `s` and `f` named
   "disk spill" and "with failures" in the header.
5. `q` restored the terminal and exited 0, with nothing left on the
   terminal.

Beyond the quickstart:

- `?` showed the help screen with the logo.
- Resizing to 63 × 25 showed the too-small message, and resizing back
  restored the view with its state.
- Ctrl-C exited 130, with the terminal restored and no process left.

An earlier walk on `3daaa8e`, before the colour work, passed the same five
steps in monochrome but left `bloodpipe: reading the input...` on the
terminal after exit. The loading screen (R13) replaced that notice, and the
colour walk confirmed nothing remains.

## R2: Architecture: a pure screen model and a thin adapter

**Decision.** The explorer is four modules in a new directory `explore/` (namespace `bloodpipe`):

- `explore/data.blood` builds `ExploreData` once from the frozen `Analysis`: the orderings, the filtered orderings and the column widths.
- `explore/state.blood` holds `ViewState` and applies a `Key` to it. Pure; no terminal type appears.
- `explore/screen.blood` computes a frame as a list of `Line`s (ASCII text padded to the terminal width, plus a style: plain, bold or reverse) from `Analysis`, `ExploreData`, `ViewState` and the size. Pure.
- `explore/host.blood` is the only module that names `tui` or `terminal`: it maps `terminal.Event` to `Key`, draws each `Line` with `View.text_untrusted`, and runs `tui.run`.

**Why.** Every value, layout and key rule is then tested by `blood test` with exact strings, with no terminal and no clock; the PTY tests only prove what needs a real terminal. Padding lines to the width in pure code makes the selected row's reverse video span the whole row and makes the frame independent of `tui`'s layout engine. **Rejected:** building the screen from `tui`'s boxes and tables (`tui.kit.table_*`): richer, but the screen would then be testable only through `tui.TestApp`'s rendered grid, and column widths would depend on `tui`'s layout rules.

## R3: Reusing the engine

**Decision.** `cli/tui.blood` calls `run_side` (`cli/run.blood`, made `pub`), the function `analyse` and `diff` use: the reading layer, replay, finalisation and the scratch clean-up on every path. It gets the whole `Analysis`: every stage row ranked (`report/rank.blood`), every finding before the 50-row cap, every warning group. Nothing is re-parsed and no JSON is produced.

**Why.** Brief section 8 and the request to reuse the engine; constitution VI's "one frozen model". **Rejected:** a `freeze`-style bounded copy, as `diff` keeps: the explorer needs every row, and `Analysis` is already bounded by the stage-attempt ceiling.

## R4: Phases, signals and exit status

**Decision.** Three phases:

1. **Before I/O**: parse the arguments (USAGE, help), then check the terminal (`NOT_A_TERMINAL`). `main`'s two signal watchers are open; nothing needs cleaning.
2. **Reading**: the loading screen is drawn on the alternate screen (R13), and a watcher for SIGINT, SIGTERM, SIGHUP and SIGQUIT (`loading_signals` in `cli/tui.blood`) is handed to `run_side`; any of the four ends with `INTERRUPTED`, exit 130, after the scratch directory is removed and the alternate screen is left. Any fatal code leaves the loading screen, then gives `analyse`'s stderr line and exit. Then the watchers are closed, so their handlers are removed before the terminal host installs its own.
3. **On screen**: Blood's terminal host owns the signals. `q` exits with `exit_for_status` of the report; the Ctrl-C key exits 130; an external SIGINT, SIGTERM, SIGHUP or SIGQUIT restores the terminal and ends the process by that signal; SIGTSTP restores and SIGCONT re-enters. A failure of the host (`tui.run` returning non-zero) restores the terminal and exits 1 with `INTERNAL_ERROR` on stderr.

The first implementation wrote a fixed stderr notice, `bloodpipe: reading the input...`, at the start of phase 2. The loading screen replaced it on 2 January 2027 (R13).

## R5: Testing under a PTY

**Decision.** Python standard library only. `tests/tui/leader.py` is the session leader: it makes the PTY its controlling terminal, starts Bloodpipe as the foreground process group, and reports the child's PID, any stop, and the exit or signal with the termios state after it (on macOS the PTY slave is revoked when the session leader exits, so the test process cannot be the leader). `tests/tui/ptysession.py` drives a session: size, keys, signals, resizes, and collects every byte the program wrote.

`tests/tui/vt.py` is a small VT interpreter, written for these tests and independent of Bloodpipe and Blood. It applies the bytes to a grid of cells and answers the screen's text and each cell's reverse attribute, so a test can read "row 6 is selected and shows stage 7". It is also the safety check: it accepts only an allowlist of sequences (printable ASCII, CR, LF, BS, CSI cursor and erase sequences, SGR, the private modes the host sets and resets, scroll region and scroll, and the host's own queries) and fails the test on any other byte or sequence, so an unexpected OSC, DCS, BEL or C1 control from any source is a failure. The one OSC allowed is the fixed `ESC ] 8 ; ; ESC \`, the empty hyperlink reset Blood's terminal host writes when it restores the terminal (found by the first PTY run; it carries no text). The same run showed the host writing two queries at start even with probes off (`CSI ? u` for the Kitty keyboard flags and `CSI c`, primary device attributes); the PTY never answers them, and the explorer draws and takes keys regardless, which is TRM-09's evidence.

**Rejected:** Blood's `pty` and `vt` packages, which would make the oracle Blood code (constitution IX prefers an oracle outside the product's toolchain) and would need a process-spawning test program (tests/policy forbids spawning APIs outside `serve/` and `testhooks/`); `pyte`, a new third-party test dependency for a small subset.

## R6: Memory

**Decision.** The explorer adds to `analyse`'s own retained memory only:

| Structure | Size at the 100,000 stage-attempt ceiling | Built |
| --- | --- | --- |
| Three orderings, `Vec<u32>` of row indices. | 1.2 MB. | Once, at start. |
| Three failure-filtered orderings. | At most 1.2 MB. | Once, at start. |
| Column widths. | A few words. | Once, by formatting every row once and keeping only lengths. |
| One frame of `Line`s. | Terminal rows × columns bytes, reused by the allocator each frame. | Per frame. |
| One stage attempt's detail lines. | A few kilobytes. | When the detail view is drawn. |
| `tui`'s runtime: cell grid, encoder and input buffers. | Proportional to the terminal size. | Once; reused. |

Because Blood's allocator reuses freed blocks of similar sizes but never returns memory (`docs/blood-upstream.md`), the design keeps every per-frame and per-key allocation the same size class from frame to frame and never builds a structure proportional to the number of stage attempts after start. Selection is kept by row index, so changing the sort or filter searches an existing ordering rather than building one.

**Measurement.** `tests/tui/test_memory.py` measures, under a PTY, `/usr/bin/time -l` (macOS peak memory footprint; `-v` maximum resident set on Linux) for `analyse --json` and for `tui` (opened, drawn, quit) on the same input, three times each, medians compared (TMEM-01), at the 100,000 stage-attempt and 100,000 job ceilings and on 100,000 task attempts; and the 10-key against the 10,000-key session at the stage ceiling (TMEM-02). The 10,000,000 task-attempt ceiling and the 10,000-segment ceiling are measured once by hand with the same script (`--heavy`) and recorded in ADR 0014, because each takes minutes and gigabytes of scratch; the explorer adds nothing per task or per segment, so the relative figure is the point.

## R7: Terminal configuration

**Decision.** `tui.RunConfig { alt_screen: true, mouse: false, title: "", probes: false, kitty: true }`. Mouse reporting off keeps the terminal's own text selection (TUI-13 clarification). No title, because a title is an OSC sequence and would put a string on the terminal the explorer does not show. Probes off, because the colour depth comes from `TERM`, `COLORTERM` and `NO_COLOR` (R12) and the explorer needs no capability reply (TRM-09). The Kitty keyboard protocol stays on: a terminal that lacks it ignores the request, and one that has it reports Esc unambiguously. The implementation confirms each choice under the PTY tests and records any change here.

## R8: Refusing off a terminal

**Decision.** Before reading, `cli/tui.blood` refuses with `NOT_A_TERMINAL`, exit 2, unless `std.sys.Stdio.is_tty(0)` and `std.sys.Stdio.is_tty(1)` both hold and `TERM` is set, non-empty and not `dumb`. Stderr gets `bloodpipe: NOT_A_TERMINAL: tui needs an interactive terminal; use 'bloodpipe analyse PATH' for text or JSON.` and stdout nothing. A redirected stderr does not refuse: the explorer never writes to stderr while on screen.

## R9: Orderings, nulls and the filter

**Decision.** Duration order is `Analysis.stages`' own order (`report/rank.blood`: duration descending, untimed last, then stage and attempt ascending), so its ordering is the identity. Shuffle read and disk spill orderings sort row indices by the stage's `Metrics.value` descending, nulls after every value, then stage ID and attempt ID ascending; a stable sort is not relied on because every key is total. "With failures" keeps rows whose outcome is `Failed` or whose `tasks.failed` is above zero. Findings for a row are found by binary search in `Analysis.findings`, which is sorted by stage ID, attempt ID and code (`report/rank.blood` `cmp_findings`), and only for visible rows.

## R10: V07 coverage for `tui`

**Decision.** Slice 004's coverage table (`tests/privacy/v07-coverage.md`, branch `004-evaluation`, not yet on `main`) gains a `tui` column when the second of the two slices merges. The cells, by threat:

| Threat | Forms | Test |
| --- | --- | --- |
| Secrets and controls in every untrusted text field and in names | plain, Zstandard, rolling, ZIP | `tests/tui/test_privacy.py` |
| Secrets and controls, other codecs and vendor forms | LZ4, Snappy, LZF, gzip, Databricks, EMR | Shared: the reading path is `analyse`'s (`run_side`), covered by C2 and V1; the screen draws no input text whatever the form (TSF-01, tested by `explore/screen_tests.blood`). |
| Resource ceiling (the disk-full cell's outcome) | plain | `tests/tui/test_cli.py`: 100,001 stage attempts end with `RESOURCE_LIMIT`, exit 6, the screen never opened and no scratch left. A full disk itself is shared with `analyse` (V3, `tests/limits/test_v07_disk_full.py` on slice 004's branch): `tui` reads through `run_side`, whose scratch failures are `analyse`'s. |
| Symlink change, input changed | plain | Shared with `analyse` (V2): the same reading path marks the report partial. `tests/tui/test_cli.py` covers how the explorer shows a partial input (an `.inprogress` name: `Coverage: partial`, `IN_PROGRESS_INPUT` in the warning view, `q` exits 4), deterministically, rather than racing an append. |
| Interrupt | plain | `tests/tui/test_session.py`: SIGINT and SIGHUP while reading (exit 130, the explorer never opened, the loading screen left, only the `INTERRUPTED` line on the terminal, no scratch, termios untouched); SIGINT, SIGTERM, SIGHUP and SIGQUIT on screen (restored, then death by the signal); the Ctrl-C key (exit 130). Other forms shared with `analyse` (V4). |

## R11: Documentation

**Decision.** `tui --help` lists the keys; root help names `tui`; the README gains a short "Explore a run in the terminal" section with the keys and the exit statuses. `docs/plan.md`'s S006 row is the coordinator's.

## R12: Colour (accepted change of 2 January 2027)

**Decision.** Screens give each piece of Bloodpipe's own text a role (`Plain`, `Dim`, `Good`, `Bad`, `Warn`, `Finding`, `Key`, `Brand`); `explore/palette.blood` maps a role, the line's style, the colour depth and the open view to colours. The depth comes from Blood's `terminal.caps_for_env` over `TERM` and `COLORTERM`, and is none under `NO_COLOR` or `--no-color`: true colour and 256 colours use the same true-colour values (the encoder maps them to the cube), and 16 colours use an ANSI stand-in for each hue. The `tui` package's theme is replaced with a default `tui.Theme { depth }`, so the explorer paints no background except the header bar.

**Hues.** The brand crimson `#d0142c` has a contrast below 4.5:1 on black, and the explorer does not ask the terminal for its background, so each text hue is the brand hue with its lightness moved until it reaches 4.5:1 on both black and white, checked by `explore/palette_tests.blood` with exact integer WCAG 2.2 luminance:

| Role | Colour | 16-colour stand-in |
| --- | --- | --- |
| Brand and Bad | `#e81631` | ANSI 1 |
| Good | `#278743` | ANSI 2 |
| Warn | `#a46900` | ANSI 3 |
| Finding | `#8a5cd6` | ANSI 5 |
| Key in the help view | `#1a8474` | ANSI 6 |

The header bar takes the view's accent, with white text at 4.5:1 or more: the list brand crimson `#d0142c`, the detail violet `#6b3fb8`, the warnings amber `#9a6700`, the help teal `#1f7a6c`. Keys in the footer, the header hints and help take the view's text hue. Dim is the faint attribute, not a colour, so it follows the terminal's own foreground. A selected row drops colour and uses reverse video, which reads the same on every background. With no colour, the header bar is drawn in reverse video.

**Safety.** A role is chosen in the screen model from what a label means, never from text, and the Spark version (the only log text drawn) takes no role. The SGR sequences the encoder writes at each depth are known and `tests/tui/vt.py` allowlists only those, so any other sequence fails every PTY suite. `tests/tui/test_privacy.py` proves that planted text changes no cell's style (TSF-05).

**Alternatives rejected.** Asking the terminal for its background (OSC 11) to pick hues: it needs a reply, which TRM-09 forbids, and many terminals do not answer. Colour on the selected row: a coloured row under reverse video depends on the terminal's palette.

## R13: The loading screen

**Decision.** `tui_prepare` (`cli/tui.blood`) draws the loading screen before reading: it enters the alternate screen, hides the cursor and draws `loading_lines` at the terminal's size (`explore_size`, from `std.os.term_winsize`), all while the terminal is still in cooked mode. Because the terminal's output processing is still on, each line feed of the rendered frame is written as `ESC [ B` (cursor down), so the frame lands where the renderer placed it. It leaves the alternate screen (`LOADING_LEAVE`) before any error line and before the explorer's own host enters it again, so the primary screen is left as it was and the error line is all that is printed. Both reads of the terminal size and the two writes sit in the FFI exception lines of `tests/policy/test_serve_policy.py` (ADR 0014).

**Rejected.** Keeping the stderr notice (R4): it stays on the terminal after exit, which the owner asked to avoid.

## R14: The logo and ambiguous width

**Problem.** The owner asked that the logo use no wide or ambiguous-width character. Unicode's East Asian Width property marks the full block (U+2588), the upper and lower half blocks (U+2580, U+2584), the left half block and every box-drawing character as ambiguous ("A"); only the right half block (U+2590) and the quadrants (U+2596 to U+259F) are narrow. A terminal set to draw ambiguous characters two columns wide, common in Chinese, Japanese and Korean setups, doubles each block and breaks the logo. Lettering drawn from quadrants alone cannot make a solid or half-height stroke, so it comes out dashed.

**Candidates shown to the owner.** (a) thin capitals in half blocks, 67 × 5; (b) lowercase ASCII line lettering, 52 × 6, the only strictly narrow one, but in the style of FIGlet's Standard font, which would need redrawing or the font's licence; (c) the banner wordmark in half blocks, 54 × 6.

**Decision.** The owner chose (c). In Menlo, SF Mono and DejaVu Sans Mono, and in Western terminal settings, the three blocks are one cell wide. Where ambiguous characters are likely to be drawn wide, the explorer shows the plain one-line wordmark instead: when the locale's language is `zh`, `ja` or `ko`, from the first non-empty of `LC_ALL`, `LC_CTYPE` and `LANG` (POSIX's order), up to the first `_`, `.` or `@` (`locale_is_cjk` in `explore/screen.blood`). The screen filter `fit_line` passes exactly the three block characters beyond printable ASCII and draws any other as `?`, and `tests/tui/vt.py` refuses any other.

**Residual risk.** A user outside those locales who sets their terminal to draw ambiguous characters wide sees a broken logo on the loading and help screens only; every value and the layout elsewhere are printable ASCII and unaffected.

