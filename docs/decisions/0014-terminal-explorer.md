# 0014: The terminal explorer's dependencies and terminal handling

- **Status:** proposed for slice 006 (tasks T002, T003 and T029); the memory
  section is filled in by T029.
- **Date:** 2027-01-01.
- **Constitution:** 1.3.0, principle VII ("every new dependency with its
  record"), principle II (no untrusted text on the terminal) and principle V.
- **Brief:** section 8 (terminal explorer), section 13 (terminal escapes),
  section 18 slice 006 task T26 ("validate terminal dependency").
- **Feature:** `specs/006-tui/` (research R1, R4, R5, R7).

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
may be named only on the three lines that hand it to the terminal host
(`main.blood`'s `tui` branch, inside the guards, and the `needs` rows of
`tui_main_watched` and `explore_run`); `tui.` and `terminal.` names appear
only in `explore/host.blood` and on those lines; `extern service`, `@c_fn`
and any other FFI stay forbidden in every Bloodpipe source; and `tui` must be
dispatched inside the guards. Planted violations of each rule are caught. What
the exception admits is the pinned first-party packages' own use of libc,
which is reviewable at the pinned commit; no Bloodpipe code gains a libc call.

**Exception to slice 014's thread policy (ADR 0012,
`tests/policy/test_source_policy.py`).** That policy keeps `std.sync` to the
replay pipeline's files. `tui.run` takes a `std.sync.Channel` as its message
inbox; the explorer starts no thread and never sends to it. So
`explore/host.blood` may name exactly `std.sync.Channel.new` and
`std.sync.Channel.release`; any other `std.sync` name there, or the inbox's
calls in any other file, is still caught, with planted cases.

Terminal configuration (research R7): alternate screen, mouse reporting off
(the terminal's own selection keeps working), no window title (an OSC),
capability probes off (the explorer uses no colour and must not wait for a
reply), Kitty keyboard protocol requested (ignored by terminals without it).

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

## Consequences

- The explorer's screen is computed by pure Bloodpipe code and only drawn by
  `tui`, so a `tui` change affects drawing, not values (research R2).
- A Blood upgrade (ADR 0001) re-runs the `tests/tui/` PTY suites on both
  platforms before it is accepted.
- Windows is not a target; `terminal`'s Windows symbols are never linked on
  the two targets.
