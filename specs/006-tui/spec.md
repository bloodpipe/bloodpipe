# Feature specification: terminal explorer (slice 006)

**Feature directory**: `specs/006-tui` (branch `006-tui`, worktree `bloodpipe-006`)

**Created**: 2027-01-01

**Status**: Specified and clarified (sessions 2027-01-01 and 2027-01-02 below); no escalation is open.

**Governing revision**: `docs/brief.md` revision 1.0 with every accepted change through 2 January 2027, in particular section 8 (terminal explorer), US6, FR-10 and AC-08, V12, backlog T26 to T28, and **"Accepted change, 1 January 2027 (owner decision on features before measurement)"**, which makes slice 006 active before slice 004 finishes, and the two accepted changes of 2 January 2027 on the explorer's look (colour, per-view accents and a logo) and on the tagline (the banner wordmark as the logo, with a fallback in Chinese, Japanese and Korean locales). Constitution 1.3.0.

**Milestone and backlog**: M4; brief section 18, slice 006, tasks T26 (validate the terminal dependency), T27 (implement stage navigation and evidence) and T28 (run PTY tests); `docs/plan.md` S006.

**Input**: "S006 (M4), `tui`, the terminal explorer (brief tasks T26 to T28). Reuse the engine that `analyse` and `serve` use; do not fork it. Check Blood's terminal support early. Follow the existing rules on control characters from untrusted logs (tests/privacy and slice 004's V07 coverage): a log must never be able to drive the terminal. The slice carries a memory budget measured as physical footprint, not RSS; Blood's allocator never returns freed memory."

## Scope

Requirement IDs from the brief keep their brief numbering. Requirements this spec adds carry a prefix naming their subject: `TUI` (the explorer's behaviour, brief section 8), `TRM` (terminal handling: entry, restoration, resize, signals and refusal), `TSF` (terminal safety: what a log can and cannot put on the terminal), `TMEM` (memory) and `TSO` (measurable outcomes). The outcomes use `TSO` rather than continuing the shared `SO` numbering because slices 005, 011 and S014 are specified at the same time and would otherwise collide.

The slice covers these brief IDs:

| Kind | In scope |
| --- | --- |
| Stories | US6 (explore locally). |
| Requirements | FR-10; brief section 8 in full; section 5's `bloodpipe tui PATH` row, `--help` and `--`, and the exit table as it applies to `tui`; section 13's terminal rule ("Reject terminal escapes by displaying allowlisted values only") and its privacy exclusions, for `tui`. |
| Acceptance | AC-08. |
| Product criteria | SC-03 (the explorer's screen does not depend on locale or time zone), SC-04 (missing evidence is visible, never hidden). |
| Verification | V12 (TUI resize, navigation, filters, Ctrl-C and restoration, on both target platforms); V07 for `tui` (fake secrets and ANSI controls in every untrusted text field, interrupt and cleanup); V08 for `tui` (redirected terminal and non-TTY). |
| Backlog | T26, T27, T28. |

### Permitted exclusions

The slice excludes the following, each with its basis:

| Excluded | Basis | Where it lands |
| --- | --- | --- |
| Live polling of a log that is still being written, and remote access. | Brief section 2, M4 row ("Hold back: live polling and remote access"); section 10 ("never tail"). | Not planned. |
| Comparing two runs in the explorer. | Brief section 5 synopsis (`bloodpipe tui PATH`, one path); section 8 describes one run. | Not planned; `diff` answers this. |
| Task rows beyond each stage attempt's five retained slowest successful attempts. | Brief section 6 (slow task: "Retain up to five"); section 8 ("its slowest retained tasks"); section 13 (no unbounded task table). | Not planned. |
| `--strict`, `--top`, `--json`, `--summary` and `--fields` for `tui`. | Brief section 5 synopsis gives `tui` no flags; `--top` limits returned rows, and the explorer lists every row. | Not planned. |
| Mouse input. | Brief section 8 specifies keyboard navigation; mouse reporting would also stop the terminal's own text selection, which "keep values selectable" needs (clarification below). | Not planned. |
| Stage matching, capacity, SQL metrics and model estimates. | Slices 007 to 010. | Those slices, which may add rows to the detail view later. |
| `check`. | Slice 005. | Slice 005. |
| Windows. | Brief section 9 (targets are Apple Silicon macOS and Linux x86-64). | Not planned. |
| Any performance figure for `tui`. | Constitution X; brief section 14 has no `tui` row. The memory budget below is an engineering check, not a published figure. | Not planned. |

## Clarifications

### Session 2027-01-01

The specifying session answered these questions itself from the brief, its accepted changes, the constitution, the existing contracts of slices 001a to 003, and the T26 probe of Blood 0.0.26's `tui` and `terminal` packages (`specs/006-tui/research.md`). Each answer gives its source. None is escalated; the owner can still overrule any of them, and the affected requirement IDs are listed so a change is cheap.

#### The terminal dependency (T26)

- Q: Can Blood 0.0.26 support the explorer, or does a limitation block a requirement? → A: It can. Blood ships first-party `tui` (retained-frame layout, input decoding, a headless test driver) over `terminal` (raw mode, alternate screen, SIGWINCH, and restoration of the terminal on SIGINT, SIGTERM, SIGHUP, SIGQUIT and on crash, with no C code), plus `pty` and `vt` for tests. A probe built with the pinned toolchain passed `check`, `lint`, `test` and `build`, and under a real PTY restored termios, left the alternate screen and showed the cursor after `q`, the Ctrl-C key, SIGINT, SIGTERM, SIGHUP, SIGQUIT and two resizes. The only termios difference after a normal exit was `PENDIN`, a flag the BSD tty driver sets itself when a descriptor returns to canonical mode; it is not a restoration fault. Nothing is escalated. Research R1 records the evidence; the dependency decision becomes ADR 0014 (TRM-10).

#### What the explorer shows

- Q: Where do the explorer's values come from? → A: From the frozen `Analysis` that `analyse` builds (`report/model.blood`), produced by the same reading, replay and finalisation code path (`run_side` in `cli/run.blood`), before any view truncates it: every stage row, every finding before the 50-row cap, and every warning group. The explorer never parses JSON or text output. Source: brief section 8 ("The TUI reads the internal aggregate store, never reparses the CLI's truncated JSON"); constitution VI ("Text, JSON and the terminal explorer render the same frozen model"); the brief's request to reuse the engine.
- Q: Which "spill" does the main pane show and sort by? → A: Disk spill (`disk_spill_bytes`). It is the counter behind the `DISK_SPILL` finding; memory spill is a different quantity that section 11 says is never added to it, and it appears in the detail view. Source: brief sections 8 and 11.
- Q: What does `f` ("toggle failed attempts") filter? → A: It switches the main pane between every stage attempt and only the stage attempts with a failure: those whose outcome is `failed`, or that have at least one failed task attempt. A stage that succeeded after task retries is where a user looks for "what failed", and the failed-count column already shows it. The active filter is named in text (TUI-06). Source: brief section 8 and section 11's `FAILED_ATTEMPTS`; the alternative reading, hiding failed attempts, would remove exactly the rows section 5 says to "label visibly".
- Q: How do the three sorts order rows? → A: Each is descending by its value (duration, shuffle read bytes, disk spill bytes), then by stage ID and attempt ID ascending, the ranking rule of `--top` (brief section 5). A null value sorts after every value, whatever the direction (section 8: "Nulls always sort last"). The default sort is duration, which is `analyse`'s order, so the first screen matches `analyse`'s stage list.
- Q: What is the header's "warning count"? → A: The number of warning occurrences, the sum of every group's `count`, with the number of distinct codes beside it, because a partial report with one code seen 10,000 times and one seen once are different situations. Source: brief section 6 warning `count`.
- Q: Can the user see why a report is partial? → A: Yes. `w` opens the warning list (code, occurrence count, first location, in `analyse`'s order); a partial report without it would say "partial" and hide the reason, which SC-04 forbids in spirit. This is one key beyond section 8's list; the section does not close the list, and `?` documents it.
- Q: What does "keep values selectable without colour cues" require? → A: Two things. Nothing depends on colour: every value, status and finding is in the text, and emphasis also uses bold, reverse video and a `>` marker glyph, so a screen read without colour says everything a coloured one does. And it leaves mouse reporting off, so the terminal's own selection can copy any value on screen. Source: brief sections 5 and 8. (The session of 2027-01-01 answered this with no colour at all; the owner's accepted change of 2 January 2027 adds colour, below, and keeps this rule.)
- Q: Which units and number forms? → A: `analyse`'s text forms, from the same functions: IEC units with two decimals for scaled bytes and raw bytes below 1 KiB, durations as `analyse` prints them, `n/a` for missing (brief section 5). A half-millisecond median prints as `analyse` prints it.

#### Keys, exit codes and signals

- Q: What exit status does quitting give? → A: `q` exits with the status `analyse` gives the same report: 0 for complete, 4 for partial (brief section 5's table: "4, partial analysis"). The explorer is interactive, but a script that starts it, or a user reading `$?`, still learns whether the report was complete.
- Q: What do Ctrl-C and signals do? → A: While the log is being read, exactly what `analyse` does: SIGINT or SIGTERM ends the run with `INTERRUPTED`, exit 130, after the scratch directory is removed, and the terminal has not yet been changed. Once the explorer is on screen, the terminal is in raw mode, so Ctrl-C arrives as a key: it leaves the explorer, restores the terminal and exits 130 (section 5: "130, user interrupt"). A SIGINT, SIGTERM, SIGHUP or SIGQUIT sent from elsewhere while the explorer is on screen restores the terminal and then ends the process by that same signal, so the calling shell sees 128 + N (130 for SIGINT, 143 for SIGTERM) and a shell script that ran it stops as it would for any interrupted program. No scratch directory exists by then (it is removed when reading ends), so nothing is left behind. Source: brief sections 5 and 8; Blood's `terminal` host, which restores and re-raises (research R1).
- Q: What about suspending with Ctrl-Z? → A: In raw mode Ctrl-Z is an ordinary key and the explorer ignores it; a SIGTSTP sent from elsewhere restores the terminal while the process is stopped and redraws on SIGCONT, which Blood's host does (research R1). No suspend key is added, because section 8 does not ask for one.
- Q: What counts as "non-TTY output"? → A: Standard output or standard input not being a terminal, or `TERM` unset or `dumb`: the explorer can neither draw nor read keys in any of these cases. It refuses before reading the log with a new registry code `NOT_A_TERMINAL`, exit 2, and a fixed message that suggests `bloodpipe analyse` (brief section 8: "On non-TTY output reject with exit 2 and suggest analyse"). A new code rather than `USAGE`, because the command line is valid; adding a registry code is a minor change (constitution VI).
- Q: What happens when the log cannot be read, is refused, or reaches a ceiling? → A: The same stderr line and exit code as `analyse` for the same input (`bloodpipe: CODE: message`, exit 3, 6, 130 or 1), and the terminal is never switched to the explorer. A partial report opens the explorer with the partial state in the header.
- Q: How does a too-small terminal behave? → A: Below 80 columns or 24 rows the explorer shows only a fixed message naming the minimum and the current size, and accepts `q` and Ctrl-C; every other key is ignored, and the last state (selection, sort, filter, open view) is kept and shown again when the terminal grows. Source: brief section 8.

#### Safety and memory

- Q: Which untrusted text can reach the terminal? → A: None. Every string the explorer draws is a fixed label, a registry code name, a number formatted from an integer, or the Spark version, which the reader already accepts only in a numeric grammar with a safe suffix (slice 001a). Even so, every drawn string passes through Blood's terminal sanitiser, so a future field added without thought cannot drive the terminal; a test proves the sanitiser is on the path (TSF-02). Source: brief section 13; constitution II; tests/privacy.
- Q: What does the memory budget measure, and against what? → A: Peak physical footprint (macOS `/usr/bin/time -l` "peak memory footprint"; Linux peak RSS as secondary evidence), the measure the brief's accepted changes of 31 December 2026 and 1 January 2027 set for `api` and `serve`. Because the explorer holds the report `analyse` builds, its budget is relative: at most `analyse`'s peak on the same input plus 32 MiB, and never above 1.5 GiB, at every section 13 ceiling `analyse` can reach, at its real value (TMEM-01). Because Blood's allocator never returns freed memory (`docs/blood-upstream.md`), a second requirement bounds growth while the explorer runs: a long session must not raise the peak (TMEM-02).

### Session 2027-01-02 (owner decisions on the look)

These answers apply the brief's two accepted changes of 2 January 2027; the owner approved the colours, accents and layout from rendered stills, and chose the logo from three candidates.

- Q: How does the explorer use colour? → A: With the brand palette (`docs/brand/README.md`), in true colour or 256 colours, falling back to the 16 ANSI colours, and none under `NO_COLOR`, `--no-color` or a monochrome terminal. Colour marks status (complete, partial, succeeded, failed, unresolved), finding codes and each finding's key figure, a per-view accent on the header bar and the key hints, and dims secondary text (units, sample counts, zeros, `n/a`) with the faint attribute. The explorer paints no background of its own except the header bar, so it reads on a light or a dark terminal; every text colour has a contrast of at least 4.5:1 on both black and white. A selected row drops colour and uses reverse video. Colour never carries meaning alone, and no text from a log chooses its own style. Affects TUI-13, TUI-17, TSF-05.
- Q: What does the explorer show while it reads? → A: A loading screen on the alternate screen: the logo, the tagline and `Reading the input...`, centred. The terminal stays in cooked mode until the explorer opens, and the loading screen is left again before any error line, so after exit the terminal holds nothing of the explorer's. It replaces the stderr notice of the first session. Affects TRM-02, TRM-03.
- Q: Which logo? → A: The banner's wordmark, heavy lowercase `bloodpipe` with the blood drop as the dot of the i, six rows of 54 columns drawn with the full, upper half and lower half blocks (U+2588, U+2580, U+2584), in brand crimson, with the tagline "Debug Spark jobs without standing up a History Server." It appears on the loading and help screens; the header bar carries the plain wordmark. Affects TUI-16.
- Q: The three block characters are East Asian Width "ambiguous": terminals set to draw ambiguous characters two columns wide break the logo. What then? → A: No character that draws a solid or half-height stroke is strictly narrow (research R14), so the owner kept the wordmark and the explorer shows the plain one-line wordmark instead when the locale's language is Chinese, Japanese or Korean, the locales whose terminals commonly use that setting. The language is read from the first non-empty of `LC_ALL`, `LC_CTYPE` and `LANG`, as POSIX orders them. Affects TUI-16.

## User scenarios and testing *(mandatory)*

### User story 6: explore a run locally (priority P3), brief US6

A data engineer has one Spark event log and a terminal. They run `bloodpipe tui run.json`, see the run's coverage, wall time, job outcomes and warnings at the top, scan the stage attempts by duration, shuffle or spill, open one to see its evidence and its slowest tasks, go back to where they were, and quit with the terminal as they left it.

**Why this priority**: P3 in the brief. `analyse` and `diff` answer the same questions in text and JSON; the explorer makes a run with hundreds of stages quicker to search by hand.

**Independent test**: under a PTY at 80 × 24, open the section 12 baseline B, move to stage 7 attempt 0, press Enter, read its evidence and slowest tasks, press Esc, check the selection is unchanged, press `q`, and check the exit status and that the terminal's mode, screen and cursor are restored.

**Acceptance scenarios**:

1. **Given** baseline B (brief section 12), **when** I run `bloodpipe tui B` in an 80 × 24 terminal, **then** the header shows `complete`, coverage of 22 records with 0 ignored, 0 invalid and 0 unknown, wall time `12.00 s`, jobs 1 succeeded, 0 failed and 0 unresolved, and 0 warnings, and the main pane lists stage 7 attempt 0, succeeded, `9.00 s`, 8 successful and 0 failed tasks, `800 B` of shuffle read and `4.00 KiB` of disk spill, with the codes of its two findings.
2. **Given** the explorer on B, **when** I select stage 7 attempt 0 and press Enter, **then** I see its findings `DISK_SPILL` and `LONG_TASK_TAIL` worded as `analyse` words them (8 samples, median `1.00 s`, slowest task 7 at `8.00 s`, 8.00 times the median; `4.00 KiB` of disk spill across 8 measured attempts), its slowest retained tasks in section 6's order (task 7 at `8.00 s`, then tasks 0, 1, 2 and 3 at `1.00 s`), and each metric with its unit and sample count (8 samples each).
3. **Given** the detail view opened from the fourth row of a many-stage log, **when** I press Esc, **then** the main pane returns with the fourth row still selected and the same rows visible, sort and filter unchanged (AC-08).
4. **Given** any view, **when** I press `q`, **then** the process exits with 0 for a complete report or 4 for a partial one, and the terminal's mode, primary screen contents and cursor are as before the command ran (AC-08).
5. **Given** any view, **when** I press Ctrl-C, or the process receives SIGINT or SIGTERM, **then** the terminal is restored the same way, and the exit status is 130 for the key, or death by that signal (shell status 130 or 143) for a signal (AC-08).
6. **Given** a log with stage attempts whose shuffle read is missing in some and present in others, **when** I press `s` until the sort is shuffle read, **then** rows are ordered by shuffle read descending with every null row after every valued row, and the header names the active sort in text.
7. **Given** a log with a failed stage attempt and a succeeded stage attempt that had a failed task attempt, **when** I press `f`, **then** only those two rows remain, the header names the filter in text, and pressing `f` again restores every row with the previously selected row still selected.
8. **Given** the explorer at 100 × 30, **when** the terminal is resized to 60 × 20, **then** a message asks for at least 80 × 24 and `q` still exits; **when** it is resized back to 100 × 30, **then** the previous view, selection, sort and filter return.
9. **Given** standard output redirected to a file or a pipe, or standard input not a terminal, or `TERM=dumb`, **when** I run `bloodpipe tui B`, **then** it writes nothing to standard output, prints `NOT_A_TERMINAL` with a suggestion to use `bloodpipe analyse` on stderr, exits 2, and reads nothing from the log.
10. **Given** a log carrying fake secrets, ESC, BEL, CSI and OSC sequences in every untrusted text field tests/privacy plants, **when** I open it in the explorer and visit every view, **then** no canary and no byte of those sequences reaches the terminal.

### Edge cases

- An idle application with no stages: the main pane says there are no stage attempts; Enter does nothing; every other key works.
- A stage attempt with no duration (untimed): it sorts after every timed row under the duration sort, and shows `n/a`.
- A stage attempt with no retained slow tasks (no successful timed attempt): the detail view says so rather than showing an empty table.
- The filter leaves no rows: the main pane says no stage attempts match the filter and names it; `f` restores the rows.
- 100,000 stage attempts (the section 13 ceiling): the list scrolls with arrows, j/k, Page Up/Page Down, Home/End and g/G, and draws only the visible rows.
- A stage ID or task ID at the u64 maximum, and byte totals above 2^64: they print exactly, as in `analyse`.
- A partial report from a truncated, rolled, compacted or Zstandard log: the header shows partial on every view.
- A terminal with 16 colours, or none (`NO_COLOR`, `--no-color`, `TERM` without colour): the same text; 16 colours use the ANSI stand-ins, and no colour draws the header bar in reverse video.
- A Chinese, Japanese or Korean locale: the loading and help screens show the one-line wordmark instead of the block logo.
- Resize while the detail, warning or help view is open: the view stays open and is laid out again.
- A terminal that answers no capability query, or answers slowly: the explorer neither waits for nor depends on any reply.
- Input that the reader refuses (unsupported, ambiguous, multiple applications, resource ceiling): `analyse`'s stderr line and exit code, and the terminal is never touched.
- The log changes while the explorer is open: nothing happens; it was snapshot and fully read at start (brief section 10).
- Many keys pressed at once (a held key or a paste): each is handled in order; a bracketed paste is ignored.


## Requirements *(mandatory)*

### Functional requirements

#### Command line (brief section 5)

- **TUI-01**: `bloodpipe tui PATH` MUST accept the inputs `analyse` accepts (one plain, compressed or rolling log, a recognised application directory, or a ZIP holding one), with `--` before the path, at most one `--no-color` before it (TUI-17), and `bloodpipe tui --help` printing usage to stdout with exit 0. Any other argument MUST be refused with `USAGE`, exit 2, before any terminal check or I/O, with a `tui` row in the `USAGE` messages table.
- **TUI-02**: `bloodpipe --help` and the command list MUST name `tui`, and `tui` MUST leave the "not available in this build" list.

#### The explorer (brief section 8; FR-10)

- **TUI-03**: A fixed header MUST show, on every view: the report status (complete or partial) and coverage (records, ignored, invalid, unknown); application wall time; job outcomes (succeeded, failed, unresolved); the warning occurrence count and the number of distinct warning codes; and the active sort and filter in words.
- **TUI-04**: The main pane MUST list stage attempts, one per row, with stage ID, attempt ID, outcome (failed attempts labelled in text), duration, successful and failed task counts, shuffle read bytes and disk spill bytes, and the codes of the stage attempt's findings in short form, with a `>` marker and reverse video on the selected row.
- **TUI-05**: `s` MUST cycle the sort through duration, shuffle read and disk spill. Each orders descending by its value, then by stage ID and attempt ID ascending; null values MUST sort after every value. The default is duration, matching `analyse`'s order. Changing the sort MUST keep the same stage attempt selected and scroll it into view.
- **TUI-06**: `f` MUST toggle between all stage attempts and the stage attempts with a failure (outcome failed, or at least one failed task attempt). Toggling MUST keep the selected stage attempt when it remains visible, and otherwise select the first row. The header MUST name the filter.
- **TUI-07**: Up and Down arrows and `k` and `j` MUST move the selection by one row; Page Up and Page Down by one screen; Home, End, `g` and `G` to the first and last row. The list MUST draw only the rows on screen.
- **TUI-08**: Enter MUST open the selected stage attempt's detail view: its outcome and duration; task counts (success, failed, killed, other, speculative); each metric with its unit, value and sample count; duration samples, median, p95 and maximum; each finding for this stage attempt with its evidence, worded as `analyse` words it; and its retained slowest tasks (task ID, index, attempt, duration, speculative) in section 6's order. The view MUST scroll when it does not fit.
- **TUI-09**: Esc MUST return from the detail, warning or help view to the main pane with selection, scroll position, sort and filter unchanged (AC-08). Esc on the main pane MUST do nothing.
- **TUI-10**: `w` MUST open the warning list (code, occurrence count, first location where recorded, in `analyse`'s order; the report keeps one group per code, so none is omitted); `?` MUST open help listing every key. Both return with Esc.
- **TUI-11**: `q` MUST quit from every view and exit with the status `analyse` gives the same report (0 complete, 4 partial).
- **TUI-12**: Values MUST use `analyse`'s text forms, produced by the same functions: IEC units with two decimals for scaled bytes and raw bytes below 1 KiB, `analyse`'s duration form, and `n/a` for missing.
- **TUI-13**: Nothing MUST depend on colour to be read: every status, value and finding MUST be in the text, and emphasis MUST also use bold, reverse video or glyphs. Colour MAY mark status, finding codes and their key figures, the open view's accent on the header bar and key hints, and dimmed secondary text, from the brand palette only (contracts/screens.md "Colour"), with each text colour at a contrast of at least 4.5:1 on both black and white. The explorer MUST paint no background other than the header bar's.
- **TUI-14**: The explorer MUST read the report from the same reading, replay and finalisation code `analyse` uses, holding every stage row and every finding before any cap, and MUST NOT parse or produce JSON or text output to obtain it.
- **TUI-15**: For the same input, terminal size and colour depth, every view's screen content, characters and styles, MUST be identical under different locales and time zones (SC-03).
- **TUI-16**: The loading and help screens MUST show the logo (contracts/screens.md "Logo") and the tagline, and the header bar the wordmark `bloodpipe`. When the locale's language (the first non-empty of `LC_ALL`, `LC_CTYPE`, `LANG`, before any `_`, `.` or `@`) is `zh`, `ja` or `ko`, the one-line wordmark MUST replace the logo, so no ambiguous-width character is drawn. Beyond printable ASCII, the explorer MUST draw only the logo's three block characters.
- **TUI-17**: Colour depth MUST follow the terminal (`TERM` and `COLORTERM`): true colour or 256 colours, else 16. `NO_COLOR` set to any value, `--no-color`, or a monochrome terminal MUST give no colour, in which case the header bar MUST be drawn in reverse video.

#### Terminal handling (brief section 8)

- **TRM-01**: Before reading the log, the explorer MUST refuse with `NOT_A_TERMINAL`, exit 2, a fixed message that suggests `bloodpipe analyse PATH`, and no stdout byte, when standard output or standard input is not a terminal, or `TERM` is unset or `dumb`.
- **TRM-02**: While the log is read, the loading screen (contracts/screens.md "Loading") MUST be shown on the alternate screen with the line discipline unchanged; SIGINT, SIGTERM, SIGHUP and SIGQUIT MUST end the run as SIGINT and SIGTERM end `analyse` (`INTERRUPTED`, exit 130, scratch removed), after leaving the alternate screen.
- **TRM-03**: A fatal outcome of reading (any registry error) MUST give `analyse`'s stderr line and exit code for the same input, MUST NOT open the explorer, and MUST leave the loading screen before the line is written, so that the line is all that remains on the terminal.
- **TRM-04**: The explorer MUST use the alternate screen, hide the cursor, and leave mouse reporting and the window title untouched.
- **TRM-05**: On `q`, Ctrl-C, and any error after the explorer has started, the explorer MUST restore the terminal's line discipline (apart from flags the kernel itself manages), leave the alternate screen so the primary screen is as it was, show the cursor, and undo every mode it enabled, before exiting.
- **TRM-06**: A SIGINT, SIGTERM, SIGHUP or SIGQUIT sent while the explorer is on screen MUST restore the terminal as TRM-05 does and then end the process by that signal.
- **TRM-07**: A SIGTSTP sent while the explorer is on screen MUST restore the terminal while the process is stopped, and SIGCONT MUST re-enter and redraw it. Ctrl-Z is an ordinary key and MUST be ignored.
- **TRM-08**: The explorer MUST follow terminal resizes; below 80 columns or 24 rows it MUST show only a message naming the minimum and current size and accept only `q` and Ctrl-C, keeping the view state for when the terminal grows.
- **TRM-09**: The explorer MUST NOT depend on a terminal's reply to any query to draw or accept keys.
- **TRM-10**: The Blood packages the explorer uses MUST be first-party packages pinned by the lock file at the toolchain tag, recorded in an architecture decision (ADR 0014) with their capabilities and linkage, and MUST add no C source to the product binary.

#### Terminal safety (brief section 13; constitution II; V07)

- **TSF-01**: The explorer MUST NOT draw any text taken from the log other than the Spark version the reader has validated; everything else drawn is a fixed label, a registry code name or a number formatted from an integer.
- **TSF-02**: Every string drawn MUST pass through the terminal sanitiser, so that a C0 control, DEL, a C1 control or an escape sequence cannot reach the terminal even if a future field carries one.
- **TSF-03**: A log with the fake secrets and control sequences of tests/privacy in every untrusted text field, opened in the explorer with every view visited, MUST put no canary and no byte of a planted sequence on the terminal, and its stderr MUST obey the same rule.
- **TSF-05**: No text from a log MUST be able to choose or change a style: every role is chosen by the screen model from what a label means, the Spark version is drawn with no role of its own, and the only SGR sequences written are the palette's for the terminal's depth. A log whose untrusted fields hold planted text MUST draw every view with the same characters and styles, cell for cell, as the same log with that text replaced (apart from the Spark version's own cells).
- **TSF-04**: Section 13's privacy exclusions MUST hold for every view: no SQL text, application names, host names, user names, environment values, stack traces, literal paths, archive member names or raw identifiers other than numeric job, stage and task IDs.

#### Memory (brief section 13; accepted changes on memory; `docs/blood-upstream.md`)

- **TMEM-01**: At each section 13 ceiling that `analyse` reaches, at its real value, the explorer's peak physical footprint on the macOS reference host, opened, drawn once and quit, MUST be at most `analyse`'s median peak on the same input plus 32 MiB, and MUST NOT exceed 1.5 GiB.
- **TMEM-02**: At the 100,000 stage-attempt ceiling, a session of 10,000 key events cycling navigation, sort, filter, detail and warning views MUST raise the peak physical footprint by at most 4 MiB over a session of 10 key events on the same input.
- **TMEM-03**: The explorer MUST keep no per-row formatted text for rows that are not on screen, and MUST allocate its sort and filter orderings once per sort and filter, not per key press.

### Key entities *(include if feature involves data)*

- **Analysis**: the frozen report `analyse` builds (`report/model.blood`); the explorer reads it and never changes it.
- **Orderings**: for each sort key, the permutation of stage rows in that order; with the filter, the visible rows. Built once.
- **View state**: the open view (main, detail, warnings, help), the selected stage attempt by identity (stage ID, attempt ID), the first visible row, the detail view's scroll offset, the sort, the filter, and whether the locale calls for the plain wordmark. Survives resizes and view changes.
- **Screen**: what one frame draws, from the Analysis, the Orderings and the View state only.

## Success criteria *(mandatory)*

### Measurable outcomes

- **TSO-01**: AC-08's walk (overview, stage attempt, slowest tasks, return with selection preserved, exit with the terminal restored) passes under a PTY on macOS arm64 and Linux x86-64 in CI, for `q`, the Ctrl-C key, SIGINT, SIGTERM, SIGHUP and SIGQUIT.
- **TSO-02**: Every value the explorer shows for the section 12 vectors B, C, R, D and M equals the reference reducer's value for the same field (oracle: `oracle/reduce.py` and the hand-checked vectors), in `analyse`'s text form.
- **TSO-03**: The V07 run for `tui` over every untrusted text field passes on both platforms, and the V07 coverage table of slice 004 gains a `tui` column with a named test in every cell that applies.
- **TSO-04**: The non-TTY refusal holds for redirected stdout, piped stdin, `TERM` unset and `TERM=dumb`, with no stdout byte and exit 2.
- **TSO-05**: TMEM-01 and TMEM-02 pass on the macOS reference host, with the figures recorded in ADR 0014.
- **TSO-06**: The resize walk (TRM-08) and the stop and continue walk (TRM-07) pass under a PTY on both platforms.
- **TSO-07**: Under a PTY on both platforms, the explorer draws only the palette's colours in true colour and in 16 colours and none under `NO_COLOR` and `--no-color`; the determinism check (TUI-15) passes with colour on and with `NO_COLOR`; and the styling proof of TSF-05 passes.
- **TSO-08**: The README's stills of the explorer (`docs/brand/tui-shots.py`) are regenerated from the built binary in CI and match the committed files byte for byte.

## Assumptions

- Slice 004's V07 coverage table exists on `main` or on slice 004's branch by the time this slice's V07 task runs; if it is not yet merged, this slice records its `tui` column in its own research notes for slice 004 to absorb.
- Slice 005 (`check`) is active in parallel and edits the same command-line and registry files; this slice keeps its edits to those files small and rebases on whichever merges first.
- The Python test harness's PTY support (standard library `pty`, `termios`, `fcntl`) is available on both CI platforms; no new Python package is needed.
- The `tui` package's headless driver (`tui.TestApp`) is sufficient for unit tests of views and keys, so most behaviour is tested without a terminal, and the PTY tests cover only what needs a real one.
