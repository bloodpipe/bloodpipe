# 0008: `serve`'s timers read the monotonic clock

- **Status:** accepted by the owner, 30 December 2026 (001c owner item O2).
- **Date:** 2026-12-30.
- **Kind:** a written exception under the constitution's Governance section
  ("Deviations need a written exception and regression tests").
- **Constitution:** 1.2.0, principle X ("Reproducible performance claims"),
  bullet 5: "A monotonic clock is used only for benchmarks (§11)." Principle VI
  bullet 1 ("Processing duration and current time never appear in a report")
  is kept unchanged, and this record relies on it.
- **Brief:** section 11, "Use a monotonic clock only for benchmarks"; the SP1
  accepted change of 30 December 2026, which requires a drain deadline after
  SIGINT or SIGTERM; ADR 0005 decision 9 (an idle timeout).
- **Feature:** `specs/001c-serve/` (research R5, R6 and R8, plan Complexity
  tracking, the second row).

## Context

The sentence in section 11 and principle X keeps time out of measurement:
Bloodpipe's numbers come from the log, and a clock is read only to time a
benchmark. `serve` needs timers that have nothing to do with measurement:

- The SP1 accepted change requires a 5-second drain deadline after a stop
  signal.
- ADR 0005 decision 9 requires an idle timeout, and 001c research R5 sets it to
  the History Server's 8 seconds (SPARK-45248).
- ADR 0007 adds a 30-second wait for a large-answer slot and a 1-second pause
  after `EMFILE` or `ENFILE`; the lingering close gives a client 2 seconds.

A timer needs a clock. The wall clock can be set back or jump forward, which
would stretch or cut every deadline, so the monotonic clock is the right one.

The HTTP `Date` header is the other clock read in `serve`. It reads the wall
clock, as the History Server does. It is a header, not a body, and the parity
harness ignores it (`volatile_headers` in every golden manifest).

## Decision

`serve` reads the monotonic clock (`std.perf.now_ns`) for five deadlines and
the wall clock (`std.time.wall_ns`) for one header, and nothing else in
Bloodpipe reads a clock outside benchmarks:

| Use | Clock | Where |
| --- | --- | --- |
| Idle timeout, 8 seconds | Monotonic. | `serve/conn.blood`. |
| Lingering close, 2 seconds | Monotonic. | `serve/conn.blood`. |
| Drain deadline after a stop signal, 5 seconds | Monotonic. | `serve/server.blood`. |
| Accept back-off after `EMFILE` or `ENFILE`, at most 1 second | Monotonic. | `serve/server.blood`. |
| Wait for a large-answer slot, 30 seconds | Monotonic. | `serve/server.blood`. |
| `Date` response header, RFC 1123 GMT | Wall. | `serve/wire.blood`. |

The poll wait's timeout is the nearest of these deadlines.

**Scope.** No report and no answer body ever depends on a clock:

- A clock value decides only when a connection closes, when accepting resumes
  and when the process stops. It never enters a body, a report, a status code
  or stderr.
- The engine (`shs/`), the reading layer, `api`, `analyse` and every other
  command read no clock. Where the History Server uses "now", the engine uses
  the log's modification time (001b research R16, API-05), so a body is the
  same whenever it is asked for.
- The `Date` header is the only clock-derived byte `serve` writes, and it is
  independent of locale and time zone.

Section 11's sentence is read as governing measurement and output: a monotonic
clock never measures anything Bloodpipe reports, outside benchmarks.

**Reason.** The drain deadline is an accepted product requirement, and the idle
timeout is the History Server's own defence against slow clients. Neither can
be built without a clock, and neither value reaches any output.

## Rejected alternatives

- **Counting poll timeouts instead of reading a clock.** Every readiness event
  wakes the loop early, so the count drifts and a busy server would never time
  out an idle client.
- **Wall-clock deadlines.** A clock set back would stretch every deadline; one
  set forward would close connections at once.
- **No timers.** Leaves slow clients holding connections without bound and
  breaks the SP1 drain requirement.

## Regression tests that pin the boundary

These 001c tasks fail if the exception widens, that is, if a clock is read
outside the files above or a clock value reaches output:

| Task | Test | What it pins |
| --- | --- | --- |
| T008 | `tests/policy/test_serve_policy.py` | Wall-clock reads only in `serve/wire.blood` and `std.perf.now_ns` only in `serve/conn.blood` and `serve/server.blood`; a clock read planted in `report/` in a temporary copy is caught; the package's caps are exactly the listed set, so no other capability arrives with `.Clock`. |
| T012 | `serve/conn_tests.blood` | The idle deadline and the lingering close run on an injected monotonic clock. |
| T032 | `serve/server_tests.blood` | The drain deadline, the slot wait and the accept back-off run on an injected clock. |
| T026 | `tests/serve/test_ceilings.py` | The 8-second idle close and the 30-second slot wait, end to end. |
| T027 | `tests/serve/test_signals.py` | The 5-second drain, and a second signal not shortening it. |
| T024 | `tests/serve/test_parity.py` | Every body equals its History Server golden under `TZ=UTC` and `TZ=Pacific/Kiritimati`, with `Date` the only header ignored. |

001b's `tests/determinism/run_api.sh` (001b task T059) also shows that `api`'s
bodies do not change with locale, time zone or terminal.

## Consequences

- 001c's plan, Complexity tracking row 2, links this record.
- Any new clock read, in `serve` or elsewhere, needs a new decision record and
  an update of T008.
- Section 11's sentence is product text, so governance item 4 asks for an
  accepted change at the top of `docs/brief.md`. Draft: "**Accepted change,
  30 December 2026 (ADR 0008):** section 11's 'Use a monotonic clock only for
  benchmarks' governs measurement and output. `serve` may read the monotonic
  clock for its idle timeout, drain deadline, lingering close, accept back-off
  and large-answer wait, and the wall clock for the HTTP `Date` header; no
  report or answer body depends on a clock."
- A later MINOR constitution amendment may fold this reading into principle X.
