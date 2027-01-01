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

Binary size: 2,258,694 bytes before and after adding the dependencies
unused; after the explorer: recorded by T029.

## Memory

Filled in by T029 from `tests/tui/test_memory.py`.

## Consequences

- The explorer's screen is computed by pure Bloodpipe code and only drawn by
  `tui`, so a `tui` change affects drawing, not values (research R2).
- A Blood upgrade (ADR 0001) re-runs the `tests/tui/` PTY suites on both
  platforms before it is accepted.
- Windows is not a target; `terminal`'s Windows symbols are never linked on
  the two targets.
