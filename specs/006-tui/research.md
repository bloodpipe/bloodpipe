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
