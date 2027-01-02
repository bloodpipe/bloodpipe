# 0014: The terminal explorer's dependencies and terminal handling

- **Status:** proposed for slice 006 (tasks T002, T003 and T029); the memory
  section is filled in by T029. Amended on 2 January 2027 for the owner's
  accepted changes on the look (colour, the logo, the loading screen; task
  T039), for the 10,000,000 task-attempt re-check, and for the signal
  re-set that works around a Blood terminal-host defect (owner decision).
- **Date:** 2027-01-01; amended 2027-01-02.
- **Constitution:** 1.3.0, principle VII ("every new dependency with its
  record"), principle II (no untrusted text on the terminal) and principle V.
- **Brief:** section 8 (terminal explorer), section 13 (terminal escapes),
  section 18 slice 006 task T26 ("validate terminal dependency").
- **Feature:** `specs/006-tui/` (research R1, R4, R5, R7, R12 to R14).

## Context

`bloodpipe tui` needs raw keyboard input, the alternate screen, resize
handling, and restoration of the terminal on every catchable exit path. Brief
section 9 M0 item 5 says to stop and report if Blood cannot meet a
requirement safely.

## Decision

Use Blood's first-party terminal packages at the pinned toolchain's tag:

| Package | Version | Commit | Capabilities | C sources | Role |
| --- | --- | --- | --- | --- | --- |
| `tui` | 0.1.0 | `5e39bf1df33b` | `Env`, FFI allowed (no symbols of its own) | 0 | Drawing and key routing, `tui.run`. |
| `terminal` | 0.1.0 | `5e39bf1df33b` | `Env`, FFI allowed (Windows `kernel32` only) | 0 | The host: raw mode, alternate screen, SIGWINCH, the diff encoder, the sanitiser. |
| `ui.tokens` | 0.1.0 | `5e39bf1df33b` | none | 0 | Theme and text-width tokens `tui.Runtime.new` takes. |
| `ui.doc`, `fuzzy`, `ansi` | 0.1.0 | `5e39bf1df33b` | none | 0 | Transitive, pure. |

Commit `5e39bf1df33b` is the one the lock file already pins for `uint`, `lz4`
and `snappy`. The packages are part of the Blood repository and under its
licence, as the toolchain is. POSIX terminal restoration lives in the
standard library (`std/rt/term_exit/`), not in these packages: the host
publishes the inverse of every mode before setting it, and async-signal-safe
handlers for SIGINT, SIGTERM, SIGHUP and SIGQUIT restore it, reset the
handler and re-raise, so the process ends by the signal; SIGTSTP and SIGCONT
restore and re-enter.

The root `package.blood` lists the three direct dependencies with their
capabilities on the `Dep` edges; no `grants` entry is needed once `terminal`
is a direct dependency (Blood refuses a `Grant` for a direct dependency). The
root manifest gains `ffi: Ffi {}` with no symbol list: `main` provides
`std.os.Libc` to the terminal host (termios, `poll`, signal handlers), which
Blood allows only in a package that declares FFI. The package declares no
`extern service` of its own and adds no C source. The package's capabilities are unchanged;
none of the forbidden capabilities of `tests/policy/test_source_policy.py`
(`.Tty`, `.Db`, `.Scheduler`) is added.

**Exception to `serve`'s source policy (001c research R2,
`tests/policy/test_serve_policy.py`).** That policy kept the product free of
FFI, so that `main`'s `InboundOnly` and `NoSpawn` guards are the only way to
the network or to a process. The terminal host needs `std.os.Libc`, so the
policy is narrowed, not dropped: the manifest may hold exactly `ffi: Ffi {}`
with no symbols and `allow_ffi` only on `tui` and `terminal`; `std.os.Libc`
may be named only on the five lines of `TUI_LIBC` that hand it to the
terminal host or read the terminal's size for the loading screen
(`main.blood`'s `tui` branch, inside the guards, and the `needs` rows of
`tui_main_watched`, `tui_prepare`, `explore_run` and `explore_size`, the last
a call to `std.os.term_winsize`); `tui.` and `terminal.` names appear
only in `explore/host.blood` and on those lines; `extern service`, `@c_fn`
and any other FFI stay forbidden in every Bloodpipe source; and `tui` must be
dispatched inside the guards. Planted violations of each rule are caught. What
the exception admits is the pinned first-party packages' own use of libc,
which is reviewable at the pinned commit. Bloodpipe code makes libc calls of
its own only in the signal re-set below.

**Widening, 2 January 2027: re-setting signals inherited with SA_SIGINFO.**
Blood 0.0.26's terminal host installs its restore handler for SIGHUP,
SIGINT, SIGQUIT, SIGTERM and SIGTSTP only when the inherited disposition is
SIG_DFL *without* SA_SIGINFO; with the flag, it takes the signal for another
program's handler and installs none, so the signal ends (or stops) bloodpipe
with the terminal raw and the alternate screen open
(`docs/blood-upstream.md`, "The terminal host skips a default signal that
carries SA_SIGINFO"). `execve` resets a caught signal's handler but macOS
keeps its flags, and the macOS 26 CI runner's processes pass SIGHUP on as
SIG_DFL with flags `0x42`. The evidence is run 53299625856 (`diag-sighup-2`,
three runs per variant): SIGHUP as inherited, 0 of 3 restored; its flags
cleared, 3 of 3; every other setting reset but SIGHUP as inherited, 0 of 3.
Run 53294156152 first showed the failure and the pass with every disposition
reset. By the owner's decision, `tui_main_watched` (`cli/tui.blood`) calls
`clear_inherited_siginfo` after the terminal check and the read have
succeeded and before `explore_run` starts the host: on macOS, for each of
those five signals, it reads the disposition with
`std.sys.ProcSys.darwin_sigaction` and, only when it is SIG_DFL with
SA_SIGINFO, sets it to SIG_DFL with no flags. An ignored signal (`nohup`) and
a real handler are left as they are. A probe that read the flags back showed
that `std.sys.ProcSys.signal(SIG_DFL)` also clears SA_SIGINFO but would
replace an ignored disposition, so `sigaction` is used for both the read and
the write. Linux clears every signal's flags on exec, so the function
returns at once there.

`std.sys.ProcSys` is a standard-library `extern service`, a raw libc
binding, so this widens the exception by exactly those lines: the policy
admits the function's declaration and its two `darwin_sigaction` calls as
whole lines in `cli/tui.blood`, each exactly once (`TUI_PROCSYS` in
`tests/policy/test_serve_policy.py`), and the capability name only on the
`main.blood` provide line and `tui_main_watched`'s `needs` row (`TUI_LIBC`).
Planted cases catch another `ProcSys` function (`signal`, `kill`,
`linux_sigaction`), a different argument, a second copy, the call in another
file, and the capability on another function. The same change made naming
any other standard-library libc binding (`std.sys.FsSys`, `std.os.KqueueSys`
and the rest) a policy failure, and confined `std.os.ExitCleanup` to the
terminal host's lines.

`siginfo_product` in `tests/tui/test_session.py` has the test leader pass
all five signals on as SIG_DFL with SA_SIGINFO and requires the terminal
restored on SIGHUP, SIGINT, SIGQUIT and SIGTERM, and while stopped on
SIGTSTP; without the re-set it fails on macOS 27.2 for all five. It also
checks that an inherited ignored SIGHUP stays ignored.

**Removal condition.** When a Blood release's terminal host installs its
handler whenever the inherited handler is SIG_DFL, whatever the flags,
proven on macOS by `siginfo_product` with `clear_inherited_siginfo` removed,
the function, its call, its `needs` and provide entries and `TUI_PROCSYS`
go, and this paragraph and the upstream entry are closed.

**Exception to slice 014's thread policy (ADR 0012,
`tests/policy/test_source_policy.py`).** That policy keeps `std.sync` to the
replay pipeline's files. `tui.run` takes a `std.sync.Channel` as its message
inbox; the explorer starts no thread and never sends to it. So
`explore/host.blood` may name exactly `std.sync.Channel.new` and
`std.sync.Channel.release`; any other `std.sync` name there, or the inbox's
calls in any other file, is still caught, with planted cases.

Terminal configuration (research R7): alternate screen, mouse reporting off
(the terminal's own selection keeps working), no window title (an OSC),
capability probes off (the colour depth comes from `TERM`, `COLORTERM` and
`NO_COLOR`, so the explorer never waits for a reply), Kitty keyboard protocol
requested (ignored by terminals without it).

## Colour, the logo and the loading screen (2 January 2027)

The brief's accepted changes of 2 January 2027 give the explorer the brand
palette, per-view accents, a logo and the new tagline. The owner approved the
colours, accents, dimming, header bar and loading screen from rendered stills
and chose the logo from three candidates. Research R12 to R14 hold the
detail; the decisions are:

- **Roles, not text, choose colour.** The screen model gives each piece of
  Bloodpipe's own text a role; `explore/palette.blood` maps role, line style,
  depth and view to colours. The Spark version, the only log text drawn, takes
  no role. The encoder's SGR output per depth is known, and `tests/tui/vt.py`
  allowlists only it; `tests/tui/test_privacy.py` proves planted text changes
  no cell's style (spec TSF-05).
- **Hues that read on any background.** The explorer does not ask the
  terminal for its background, so every text hue has a contrast of at least
  4.5:1 on both black and white (exact WCAG 2.2 arithmetic, tested), and the
  explorer paints no background except the header bar: the `tui` package's
  theme is replaced with a default `tui.Theme { depth }`.
- **Depth from the environment.** `terminal.caps_for_env` over `TERM` and
  `COLORTERM`: true colour or 256 colours, else the 16 ANSI stand-ins; none
  under `NO_COLOR`, `--no-color` or a monochrome terminal, where the header
  bar is drawn in reverse video.
- **The loading screen on the alternate screen.** `tui_prepare` draws it in
  cooked mode while the log is read, under a watcher for SIGINT, SIGTERM,
  SIGHUP and SIGQUIT, and leaves it before any error line, so nothing of the
  explorer's stays on the terminal. It replaces the stderr notice.
- **The logo is the banner wordmark, (c).** Six rows of 54 columns in U+2588,
  U+2584 and U+2580. These three are East Asian Width "ambiguous", which
  breaks the owner's first rule that the logo use no ambiguous-width
  character; so does every character that can draw a solid or half-height
  stroke (only the quadrants and the right half block are narrow), and the
  only strictly narrow candidate, ASCII line lettering, was in the style of a
  FIGlet font. The owner kept (c). To honour the rule where it matters, the
  explorer shows the plain one-line wordmark when the locale's language is
  Chinese, Japanese or Korean (the first non-empty of `LC_ALL`, `LC_CTYPE` and
  `LANG`), the setups where terminals commonly draw ambiguous characters two
  columns wide. The screen filter and `vt.py` admit exactly these three
  characters beyond printable ASCII. A user elsewhere who sets their terminal
  to draw ambiguous characters wide sees a broken logo on the loading and help
  screens only.

Binary size with the look (macOS arm64, `blood build`, this branch with
`main` merged at `2878c89`): 3,035,494 bytes. The earlier figures below
predate `main`'s later slices, so they are not a like-for-like comparison.

## Evidence (T26)

A probe program built with Blood 0.0.26 passed `check`, `lint`, `test` and
`build`, and under a real PTY restored the line discipline, left the
alternate screen and showed the cursor after `q`, the Ctrl-C key, SIGINT,
SIGTERM, SIGHUP, SIGQUIT and two resizes (research R1 has the table). After a
normal exit, the only termios difference was `PENDIN`, which the BSD tty
driver sets itself when canonical mode returns; the PTY tests mask it.

Binary size (macOS arm64, `blood build`): 2,258,694 bytes before, and with the
dependencies added but unused; 2,803,942 bytes with the explorer (+545,248
bytes, 24 per cent).

## Memory

Budget (spec TMEM-01, TMEM-02): at each section 13 ceiling `analyse` reaches,
at its real value, the explorer's peak physical footprint is at most
`analyse`'s on the same input plus 32 MiB and never above 1.5 GiB; and 10,000
keys raise it by at most 4 MiB over 10 keys, because Blood's allocator keeps
freed memory (`docs/blood-upstream.md`) and any per-key growth would show.

Measured on 1 January 2027 by `tests/tui/test_memory.py` on the macOS
reference host (Apple M2, macOS 27.2.1, arm64), one-minute load 8.0 while
other work ran (memory, not time, so the load does not invalidate it), on the
branch `006-tui` build. Medians of three runs; the PTY is 120 × 40:

| Input | `analyse --json` peak footprint | `tui` peak footprint | Margin to `analyse` + 32 MiB |
| --- | --- | --- | --- |
| 100,000 stage attempts (the ceiling) | 402.4 MiB (421,937,944 bytes) | 402.4 MiB (421,937,944 bytes) | 32.0 MiB |
| 100,000 jobs (the ceiling) | 20.8 MiB (21,840,328 bytes) | 21.0 MiB (22,053,320 bytes) | 31.8 MiB |
| 100,000 task attempts | 82.3 MiB (86,311,416 bytes) | 82.5 MiB (86,508,024 bytes) | 31.8 MiB |

TMEM-02 at the stage-attempt ceiling: 10 keys 421,954,328 bytes, 10,000 keys
cycling movement, sorts, the filter and every view 421,954,328 bytes
(samples 421,954,328, 421,970,736 and 421,954,328): no growth beyond 16 KiB
between samples.

The explorer's own structures (six orderings of at most 100,000 indices, one
frame of lines, `tui`'s cell grid) fit within memory `analyse`'s peak has
already claimed and freed, which is why the stage-ceiling figures are equal.
**The 10,000,000 task-attempt ceiling** (`tests/tui/test_memory.py --heavy`,
tasks T028 and T029), measured on 1 January 2027 from 23:02 to 23:12 with
the host given to this run alone (no agent, build or test; desktop
applications only, one-minute load 10.2 at the start and 7.5 at the end),
`nice -n 10`, on AC power (`pmset -g batt`: AC attached, 80 per cent, at the
start and the end), built from `7f13f4a` (binary SHA-256 prefix
`49c3da568915c09b`). The input is 10,000 stage attempts of 1,000 measured
task ends each (about 2.5 GB), generated by the script. The default set was
measured again in the same run, and all 18 checks passed:

| Input | `analyse --json` samples (bytes) | median | `tui` samples (bytes) | median | Margin to `analyse` + 32 MiB |
| --- | --- | --- | --- | --- | --- |
| 10,000,000 task attempts (the ceiling) | 223,773,248; 153,322,048; 213,729,880 | 203.8 MiB | 244,023,920 (all three) | 232.7 MiB | 3.1 MiB |
| 100,000 stage attempts | 424,968,984; 421,954,328; 423,297,816 | 403.7 MiB | 421,970,736; 421,970,736; 423,576,344 | 402.4 MiB | 33.3 MiB |
| 100,000 jobs | 21,971,424; 22,823,392; 21,643,720 | 21.0 MiB | 23,151,072; 23,003,616; 23,020,000 | 22.0 MiB | 31.0 MiB |
| 100,000 task attempts | 86,671,864; 87,638,520; 87,343,608 | 83.3 MiB | 86,524,408; 87,343,608; 87,736,824 | 83.3 MiB | 32.0 MiB |

TMEM-02 in the same run: 10 keys 421,937,944 bytes (median), 10,000 keys
421,937,944 bytes: no growth.

At 10,000,000 task attempts the explorer passes with 3.1 MiB to spare, the
smallest margin measured, and its figure is well inside the 1.5 GiB budget.
Two things in that row are not yet explained. `analyse`'s own samples spread
over 70 MB (146.2 to 213.4 MiB) while the explorer's three are identical, so
`analyse`'s peak there depends on timing (the spill and merge of the task
store). And the explorer peaks 20 to 29 MiB above `analyse`, though it adds
only orderings of 10,000 rows and a 120 × 40 cell grid; the difference is
about the same as `analyse`'s largest sample to the explorer's. Both are
recorded rather than explained: the budget holds, and the margin is the
figure to watch if the store or the explorer changes.

**Likely cause, and a re-measurement owed.** Slice 005 has since found that
macOS libmalloc's large-block cache keeps freed blocks from the task
store's doubling buffers resident, in amounts that depend on allocation
history: at 100,000 task attempts, `MallocLargeCache=0` removes the excess on
both sides and cuts `analyse`'s peak by 31 per cent. That would explain both
oddities above: `analyse`'s spread, and the explorer's different allocation
history giving a different peak. This is a hypothesis for this row, not yet
tested here. A 3.1 MiB margin is too thin to ship on, so when the fix lands
(fixed-capacity store buffers, branch `store-fixed-buffers`, after slice
005), the 10,000,000 task-attempt check is measured again on a quiet host on
the fixed build, with a `MallocLargeCache=0` control run beside it, and the
results replace or amend this row. Until then TMEM-01 at this ceiling counts
as passed but not settled.

**The re-check, 2 January 2027.** Measured by `tests/tui/test_memory.py
--heavy` from 09:35 to 09:48, on AC power at 80 per cent, one-minute load 4.9
to 8.6, `nice -n 10`, on a local merge of this branch at `3daaa8e` with
`store-fixed-buffers` at `21f5a80` (merge commit `343945c`) plus `ea11eb2`
(the `MallocLargeCache` pass-through now in `test_memory.py`), built with
`--release --lto full` (binary SHA-256
`c9caee2ea64e64c1e95384cd53efdd57dceadef3ad83b32a528de48e139af85c`). Each
mode ran all 18 checks, and all passed. Medians of three runs, `analyse
--json` / `tui`:

| Input | Default | `MallocLargeCache=0` |
| --- | --- | --- |
| 10,000,000 task attempts (the ceiling) | 150.9 / 151.1 MiB | 137.2 / 137.2 MiB |
| 100,000 stage attempts | 412.8 / 412.8 MiB | 307.9 / 307.9 MiB |
| 100,000 jobs | 20.7 / 20.9 MiB | 13.0 / 13.0 MiB |
| 100,000 task attempts | 57.3 / 57.5 MiB | 56.2 / 56.2 MiB |

TMEM-02: 10,000 keys showed no growth over 10 keys in either mode.

With fixed-capacity store buffers the explorer's peak at the 10,000,000
task-attempt ceiling is within 0.2 MiB of `analyse`'s, against 28.9 MiB above
it without them (203.8 / 232.7 MiB, the 3.1 MiB margin above), and the
`MallocLargeCache=0` control closes even that. The hypothesis holds: the
excess came from libmalloc keeping the store's freed doubling buffers, not
from the explorer. TMEM-01 at this ceiling is settled for the build with the
pool. `store-fixed-buffers` is not yet on `main`, so these figures hold for
`main` once slice 005's pool pull request lands; until then `main` carries
the 1 January figures above.

## Consequences

- The explorer's screen is computed by pure Bloodpipe code and only drawn by
  `tui`, so a `tui` change affects drawing, not values (research R2).
- A Blood upgrade (ADR 0001) re-runs the `tests/tui/` PTY suites on both
  platforms before it is accepted.
- Windows is not a target; `terminal`'s Windows symbols are never linked on
  the two targets.
