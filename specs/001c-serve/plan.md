# Implementation plan: serve the History Server API on loopback (slice 001c)

**Feature directory**: `specs/001c-serve` (on `main`) | **Date**: 2026-12-30 | **Spec**: [spec.md](./spec.md)

**Governing revision**: `docs/brief.md` revision 1.0 with every accepted change through 30 December 2026, including the History Server API direction and the SP1 change (`--bind`, exit 143, drain deadline); constitution 1.1.0 (1.3.0 on `main` when implementation started; its principles I to X read the same for this feature); ADR 0005 (accepted, commit `06ad99a`); `docs/shs-compatibility.md`. **Input**: the owner's instruction of 30 December 2026: reuse the spike's proven design (hand-written HTTP/1.1 layer, `LoopbackAddr`, the `InboundOnly` and `NoSpawn` guards, the drain deadline), add the connection limit, idle timeout and ZIP64 the spike left open, and consume 001b's engine rather than re-implement it.

## Summary

Build `bloodpipe serve [--port N] [--bind ADDR]... [--] PATH...` as a thin wire layer over 001b's engine. At startup the arguments and every `--bind` address are checked before any file or socket (`LoopbackAddr`, research R1); the engine loads every PATH into one read-only catalogue (`specs/001b-api/contracts/engine.md`); then one thread with one readiness queue (kqueue on macOS, epoll on Linux) holds the listeners, every connection and the signal watcher (R3). Each request head is parsed by `serve/wire.blood`, its raw target goes to the engine's decoder, and the engine's answer (status, kind and a bounded producer for every body) is framed with the History Server's header set, reason phrase, length-or-chunked framing and connection behaviour for that kind (R4, [contracts/http.md](./contracts/http.md)). Jetty-layer answers (404 and 500 pages, bad-message 400, 405, 431) are rendered by `serve`. Ceilings: 128 connections with accept paused at the limit, an 8 KiB head, a 256 KiB send queue, an 8-second idle timeout as in Spark's connector, and a 5-second drain (R5, R6). `main` provides `InboundOnly` and `NoSpawn` around every command, and a source-policy test pins capabilities, dependencies and guards (R2). ZIP64 for `/logs` is written by the engine's `/logs` producer; this feature tests it over HTTP (R7). Expected outputs come from `goldens/` and `eval/parity/` only.

## Technical context

**Language/Version**: Blood 0.0.26, pinned in `BLOOD_VERSION` (ADR 0001).

**Primary dependencies**: Blood `std` only: `std.sys.Net` (non-blocking listeners and connections), `std.sys.Poll` (one readiness queue), `std.sys.Signals` (SIGINT and SIGTERM as a pollable descriptor), `std.time.wall_ns` under `.Clock` (the `Date` header) and `std.perf.now_ns` (the deadlines, R8), `std.bytes`. The package's other dependencies, `uint`, `lz4` and `snappy` (ADR 0010), are unchanged. 001b's engine and, through it, 001a's reading layer. No `http` package (ADR 0005, Alternatives) and no new dependency.

**Storage**: None of its own. The engine's catalogue and its scratch directory are created at startup and removed on every exit path (001b's contract).

**Testing**: `blood test` for units beside each `serve/` module (ported from `spikes/serve/*_tests.blood`); Python 3 standard-library end-to-end tests under `tests/serve/` that start the built binary and talk raw HTTP over loopback sockets (ported from `spikes/serve/e2e.py`), comparing with `goldens/` using `eval/parity/diff.py`'s normalisation for N1, N2, N5 and N6 and each golden's own N3 and N4 marks (research R9); `tests/policy/test_serve_policy.py` (ported from `spikes/serve/policy.py`).

**Target platform**: Apple Silicon macOS 15 or later and Linux x86-64, per ADR 0001. The epoll and signalfd paths are unproved until the first `ubuntu-24.04` CI run (ADR 0005, Consequences).

**Project type**: The existing single native command-line program `bloodpipe`; this feature adds the `serve` command and the `serve/` modules.

**Performance goals**: None claimed (brief section 14; gate 2's resource criteria belong to slice 004). The spike measured 4.9 ms to first answer without replay, 2.2 MiB idle and 2.5 MiB peak while streaming 205 MB (ADR 0005, Evidence); these are design inputs, not claims.

**Constraints**: Loopback only; no outbound connection, no process start; foreground; read-only inputs; bounded memory per connection; byte-exact bodies; History Server heads apart from the documented differences.

**Scale/scope**: Any number of PATHs up to the engine's `ShsLimits.max_paths`, each within section 13's ceilings; 128 concurrent connections and at most 16 `Large` answers produced at once; answers of any length streamed. At most 152 descriptors, within macOS's default soft limit of 256 (research R6).

No item above is left as "NEEDS CLARIFICATION"; [research.md](./research.md) records each decision.

## Constitution check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Each row answers the principle's **Check** line from `.specify/memory/constitution.md` (version 1.1.0).

| Principle | Check line | Answer | Result |
| --- | --- | --- | --- |
| I. Offline operation | No network, process-spawning or remote-storage dependency other than `serve`'s loopback listener; an offline run with the network disabled and a read-only input directory; for `serve`, a test that it refuses a non-loopback bind. | The only network use is `serve`'s loopback listener. `package.blood` gains `.Net` and `.Clock`; `InboundOnly` refuses every outbound operation and non-loopback `listen` before any system call, `NoSpawn` refuses every process start, and `main` provides both around every command (R2). `tests/policy/test_serve_policy.py` fails the build if capabilities, dependencies, guards or forbidden operations change, and confines `std.sys.Net` to `serve/`. Refusal tests: `serve/bind_tests.blood`, `serve/guard_tests.blood` and `tests/serve/test_bind.py` (each refused address exits 2 and nothing listens). `tests/offline/run.sh` runs the `serve` end-to-end suite with outbound traffic blocked and a read-only input directory, and `tests/serve/test_sockets.py` checks that only loopback sockets exist. | Pass |
| II. Input privacy | Every decoded and emitted text field named; V07 cases for each untrusted text field touched; fixtures manifested or synthetic. | Bodies are the engine's (principle II's exception for `api` and `serve`). `serve` itself writes only fixed stderr lines: listening URLs, registry codes with fixed messages, and the position (never the path) of an unlisted PATH. The request target is echoed only inside Jetty's HTML error page, HTML-escaped as Jetty escapes it, and never to the terminal. `tests/serve/test_privacy.py` sends targets carrying a fake secret and ANSI controls and plants them in log fields, and checks that stderr carries neither and that the HTML page escapes them. Inputs are the committed golden inputs (FX1 captures with `fixtures/spark/MANIFEST.json`) and synthetic logs. | Pass |
| III. Exact measured counters | Every metric maps to a section 11 row; section 12 and V06 cases listed. | Not applicable: `serve` computes no metric; every value is the engine's, under 001b's tests. | Not applicable |
| IV. Visible uncertainty | Each new failure mode has a registry code, status, exit code and test; no unknown turned into zero. | New codes `NON_LOOPBACK_BIND` (2), `PORT_UNAVAILABLE` (3), `TERMINATED` (143), and `serve`'s use of `USAGE`, `INTERRUPTED` and `DUPLICATE_ATTEMPT` ([contracts/registry.md](./contracts/registry.md)), each with a test. A failed producer ends the stream with no last chunk, so a client can never mistake a truncated answer for a complete one. | Pass |
| V. Bounded resource use | Every growing structure with its ceiling and the test that reaches it; graceful exit 6 at each ceiling the feature introduces. | R6 lists every structure, its ceiling and its test. The engine's load-time ceilings, including its PATH ceiling, end with exit 6 (`tests/serve/test_startup.py`). The client-driven ceilings are reached without exit 6 by design (Complexity tracking). | Pass with a recorded exception (ADR 0007, owner record O1) |
| VI. Deterministic versioned outputs | Schema validation and snapshots under two locales and time zones; published-field changes stated. | `serve` publishes no JSON document of its own. Bodies are the engine's and are compared with goldens under two locales and time zones (`tests/serve/test_parity.py` runs under `LC_ALL=C TZ=UTC` and `LC_ALL=hu_HU.UTF-8 TZ=Pacific/Kiritimati`). The `Date` header is RFC 1123 GMT, independent of locale and time zone. | Pass |
| VII. Native Blood builds | Pinned toolchain and every new dependency with its decision record; tasks end with the finish gate on both platforms. | Blood 0.0.26 (ADR 0001); no new dependency (ADR 0005). The final phase runs `blood check`, `lint`, `test`, `build` and the `serve` suites on macOS arm64 and Linux x86-64 in CI. | Pass |
| VIII. Fixture-driven compatibility | Every input variant with a named fixture, manifest entry and expected outcome; unsupported listed. | Inputs are 001b's (plain single files and single-file ZIPs); the expected HTTP answers are the committed goldens under `goldens/shs-4.1.4/`, captured from the pinned image; `spikes/serve/shs/heads.shs.txt` for the SP1 wire cases; and T004's captures `tests/serve/shs/extra.shs.txt` and `tests/serve/shs/attempts/`, whose derived inputs (a padded `/environment` log and a two-attempt pair from the FX1 4.1.4 plain capture) are committed under `tests/serve/inputs/` with `MANIFEST.md` entries (source, transformation, size, SHA-256). Unsupported: spec, Permitted exclusions. | Pass |
| IX. Independent test oracles | Each expected output names its oracle. | Bodies, statuses and headers: `goldens/` (History Server). Wire cases: `heads.shs.txt` and T004's `extra.shs.txt` (History Server). Merged attempts: T004's `attempts/` (History Server). Large streams: the generator's task count in pull requests and a local History Server golden of the same generated input in the scheduled suite (R9). `/logs` and ZIP64: Python's `zipfile` and the input's own SHA-256. Comparing `serve`'s body with `api`'s stdout (SO-08) is a consistency check, never an oracle. Contract rows marked provisional are never test expectations. Tests are written to fail before the code. | Pass |
| X. Reproducible performance claims | Any performance statement links to raw measurement. | No performance claim. The memory bounds in SO-09 are ceilings tested by `tests/serve/test_memory.py`, not benchmarks. The monotonic clock is used for the idle and drain deadlines only, never in output (Complexity tracking, R8). | Pass with a recorded exception (ADR 0008, owner record O2) |

**Gate result (pre-research)**: pass, with two exceptions recorded in Complexity tracking that need the owner's written record before `/speckit.implement` (governance: a deviation needs a written exception, a Complexity tracking row, boundary tests and, if behaviour changes, an accepted change).

**Re-check after Phase 1 design**: pass. The design adds no dependency, opens no outbound socket, starts no process, and every structure has a ceiling with a test. The capabilities `.Net` and `.Clock` widen the whole program, and the guards and the policy test narrow them back (R2).

## Brief inconsistencies recorded before implementation

Brief section 17 asks the plan to record these:

1. **Idle timeout.** ADR 0005 decision 9 names "Jetty's default is 30 s", but Spark 4.1.4's `JettyUtils.startJettyServer` sets the connector's idle timeout to 8,000 ms (SPARK-45248). This plan uses 8 seconds, which matches the History Server (R5); ADR 0005 does not fix the value, so no change is needed, but its parenthesis could be corrected.
2. **Client-driven ceilings and exit 6 (owner record O1).** Principle V says exceeding a ceiling returns `RESOURCE_LIMIT` with exit 6. For a server, a client's head size or connection count must not stop the process, and ADR 0005 decision 9 already sets 431 for the head. The plan pauses accepting at 128 connections and answers 431 above 8 KiB; neither stops the server.
3. **Monotonic clock (owner record O2).** Section 11 and principle X say "use a monotonic clock only for benchmarks". The SP1 accepted change requires a drain deadline, and the idle timeout needs a timer; both read the monotonic clock. Neither value reaches any output. The plan reads that sentence as governing measurement in reports and asks for the reading to be recorded.
4. **`serve` in the section 5 synopsis.** The CLI block in section 5 still lists only `analyse`, `diff`, `check` and `tui`; the accepted changes add `api`, `serve`, `--bind` and exit 143 but not the synopsis lines. Recorded, not changed.
5. **`DUPLICATE_ATTEMPT` and `HISTORY_SERVER_CANNOT_LOAD`** come from 001b's engine and registry; `serve` uses them as the engine reports them.
6. **Capabilities.** ADR 0005 decision 4 lists `[.Env, .Stdio, .Net, .Fs, .Clock, .Process]`; the product also keeps 001a's `.Random` (scratch directory names), so its caps are those plus `.Random`.
7. **Exit 3 for `PORT_UNAVAILABLE`.** Section 5 describes exit 3 as "input unavailable, unsupported, ambiguous..."; a port is not an input, but the caller's action ("obtain a supported export" does not fit; choose another port) is closest to exit 3 among the existing codes, which the SP1 clarification already chose. Recorded, not changed.
8. **Differences not yet in `docs/shs-compatibility.md`.** Paths outside `/api/v1` get 404 rather than UI pages, request bodies are discarded rather than read, and a `Large` request that waits 30 seconds for a slot is closed unanswered; the owner should add all three to "HTTP-level differences in `serve`". Resolved: all three are in `docs/shs-compatibility.md`.
9. **`docs/shs-compatibility.md` table formatting.** The N6 row added in commit `677429c` follows a blank line, so Markdown renders it outside the normalisations table. Recorded for the owner. Resolved: the row is back inside the table.

## Project structure

### Documentation (this feature)

```text
specs/001c-serve/
├── spec.md
├── plan.md                  # This file
├── research.md              # R1 to R12
├── data-model.md            # ServeArgs, Listener, Connection, ServerState, Ceilings
├── quickstart.md            # Run and validation guide
├── contracts/
│   ├── cli.md               # serve synopsis, parsing, stderr lines, exit codes
│   ├── http.md              # Header sets, framing, connection rules, Jetty pages, ceilings
│   ├── registry.md          # Codes serve adds or uses
│   └── engine-needs.md      # What serve uses from 001b's engine, mapped to engine.md
├── checklists/requirements.md
└── tasks.md                 # /speckit.tasks output
```

### Source code (repository root)

```text
main.blood                   # provide { std.sys.Host } { provide { InboundOnly, NoSpawn } { every command } }; dispatches serve
testhooks/main.blood         # test-only second program with fault layers (research R11); never built for a release
package.blood                # caps gain .Net and .Clock
cli/
├── args.blood               # gains the serve grammar (ServeArgs)
└── help.blood               # serve --help; root help lists serve as available
serve/
├── bind.blood               # LoopbackAddr, loopback_addr, default_addrs (from spikes/serve/bind.blood)
├── guard.blood              # InboundOnly and NoSpawn layers (from spikes/serve/guard.blood)
├── wire.blood               # request-head parsing, reason phrases, header sets, chunk framing, Jetty pages, Date
├── frame.blood              # engine answer to head and body framing: length or chunked, HEAD, HTTP/1.0
├── conn.blood               # Connection state, idle deadline, send-queue refill
├── server.blood             # the event loop: accept (paused at the limit), read, answer, write, stop and drain
├── listen.blood             # opening listeners, the IPv6-absent rule, URL lines
├── run.blood                # serve's top level: args, bind check, engine load, listen, run, exit status
└── *_tests.blood            # unit tests beside each module
tests/
├── serve/                   # end-to-end over loopback (from spikes/serve/e2e.py)
│   ├── harness.py           # start, wait for the URL lines, raw-socket client, stop
│   ├── test_cli.py, test_bind.py, test_startup.py, test_parity.py, test_wire.py,
│   ├── test_ceilings.py, test_signals.py, test_stream.py,
│   ├── test_sockets.py, test_privacy.py, test_memory.py
│   ├── shs/                 # History Server captures: heads.shs.txt (SP1), extra.shs.txt and attempts/ (T004)
│   ├── capture_extra.py     # the supplementary capture (T004), pinned image, network none
│   ├── inputs/              # committed derived inputs for the T004 captures, with MANIFEST.md
│   ├── fuzz_wire.py         # bounded fuzzing of the head parser (research R12)
│   ├── scheduled.py         # the scheduled suite: ZIP64, /logs memory and large-body bytes
│   └── gen_large.py         # generated logs of known shape (large task list, 4 GiB-plus log)
└── policy/test_serve_policy.py
```

**Structure decision**: one package, as 001a. `serve/` holds only the wire layer; endpoints, target decoding, the catalogue and the `/logs` ZIP live in 001b's modules and are consumed through [contracts/engine-needs.md](./contracts/engine-needs.md).

## Complexity tracking

| Violation | Why needed | Simpler alternative rejected because |
| --- | --- | --- |
| Principle V, "exceeding it returns `RESOURCE_LIMIT` with exit 6", for the five ceilings a client drives: connections (128), large answers (16, with a 30-second slot wait), request head (8 KiB), send queue (256 KiB) and idle time (8 s). Written exception: ADR 0005 decision 9 for the head and send queue; `docs/decisions/0007-serve-client-limits.md` (owner record O1) for all five in governance form. | A client must not be able to stop the server for every other client; the History Server answers 431 and keeps running. Boundary tests: `tests/serve/test_ceilings.py` (8,192-byte head answered, 8,193 refused; 128 connections served, the 129th waits and is then served; idle, slow-head and unread connections closed at 8 s), `serve/conn_tests.blood` and `tests/serve/test_stream.py` (the producer pauses at 256 KiB queued). | Exiting 6 turns one client's behaviour into a denial of service; a 503 for the 129th client is an answer the History Server never sends. |
| Principle X and brief section 11, "use a monotonic clock only for benchmarks", for the idle timeout, the drain deadline, the lingering close and the accept back-off; and the wider `.Clock` capability. Written exception: `docs/decisions/0008-serve-monotonic-timers.md` (owner record O2). | The SP1 accepted change requires a drain deadline, and SPARK-45248 shows the idle timeout is the History Server's defence against slow clients; wall time can be set back. Boundary tests: `tests/policy/test_serve_policy.py` confines every clock read to `serve/wire.blood` (wall clock, for `Date`) and `serve/conn.blood` and `serve/server.blood` (monotonic clock), and fails on a planted read anywhere else; `tests/serve/test_signals.py` and `test_ceilings.py`. | Counting poll timeouts drifts when other events wake the loop; wall-clock deadlines break when the clock is set back. |

## Owner records needed before `/speckit.implement`

- **O1** (resolved: `docs/decisions/0007-serve-client-limits.md`, with its accepted change in `docs/brief.md`): a written exception in `docs/decisions/` (an addendum to ADR 0005 or a new record) naming principle V, brief section 13, the five client-driven ceilings, the reason, the narrowest scope (`serve/` only) and the rejected alternative (exit 6); the measurements principle V asks for (the spike's 2.5 MiB peak while streaming and the per-connection figures `tests/serve/test_memory.py` records); and an accepted change in `docs/brief.md`, because pausing accepting and closing idle connections are product behaviour. Draft text: research R6.
- **O2** (resolved: `docs/decisions/0008-serve-monotonic-timers.md`, with its accepted change in `docs/brief.md`): a written exception in `docs/decisions/` naming principle X and brief section 11, scoped to `serve`'s deadlines, plus an accepted change in `docs/brief.md` scoping section 11's sentence to measurement and output (governance: the brief wins, and only an accepted change amends it; a MINOR constitution amendment may follow). Draft text: research R8.
- **O3** (open, raised by the analyse pass of 1 January 2027): the brief's 1.5 GiB memory budget names `api` only. `serve` loads up to `ShsLimits.max_paths` (10,000) inputs into one catalogue, and each input's file list (`LoadedLog.files`) is bounded only per input. The owner decides whether `serve` is held to the same 1.5 GiB at each ceiling at its real value, or to another figure, or whether a catalogue-wide ceiling on loaded files is added. Until then task T046 measures against 1.5 GiB and reports the figure without a verdict.
- **Engine** (resolved: merged on `main`, re-checked 1 January 2027 in [contracts/engine-needs.md](./contracts/engine-needs.md)): 001b's engine (`specs/001b-api/contracts/engine.md`) must be implemented, with the 001a reading-layer changes it needs (001b plan, N1 to N5); this feature's tasks consume it ([contracts/engine-needs.md](./contracts/engine-needs.md), reconciled with `engine.md` on 2026-12-30).
