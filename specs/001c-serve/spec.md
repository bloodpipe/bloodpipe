# Feature specification: serve the History Server API on loopback (slice 001c)

**Feature directory**: `specs/001c-serve` (the project works on `main`; no feature branch)

**Created**: 2026-12-30

**Status**: Clarified and planned; split out of `specs/001-analyse-plain-log/` on 2026-12-30 and updated on the same day for ADR 0005 (spike SP1, accepted in commit `06ad99a`). Re-checked on 1 January 2027 against `main` (001b's engine, slices 002 and 003 merged; constitution 1.3.0; owner records O1 and O2 accepted as ADRs 0007 and 0008 with their brief changes); an independent analyse pass found 22 issues, all fixed the same day, and `/speckit.implement` started.

**Governing revision**: `docs/brief.md` revision 1.0 with every accepted change through 30 December 2026, in particular the History Server API direction (`bloodpipe api` and `bloodpipe serve`), the owner's split of slice 001, and the SP1 change (`--bind`, exit 143, drain deadline); constitution 1.1.0; `docs/shs-compatibility.md` as the endpoint contract, including "HTTP-level differences in `serve`"; ADR 0005.

**Milestone and backlog**: M1; `docs/plan.md` S001, split into 001a (`specs/001-analyse-plain-log/`), 001b (`specs/001b-api/`) and 001c (`specs/001c-serve/`).

**Input**: Moved from the slice 001 specification (US8, SRV-01 to SRV-08, SO-08 and the `serve` clarifications); the owner's decision that one refused PATH stops startup; ADR 0005 and `spikes/serve/FINDINGS.md`.

## Scope

| Kind | In scope |
| --- | --- |
| Stories | US8, `serve`. |
| Requirements | SRV-01 to SRV-14. |
| Depends on | 001b (`specs/001b-api/`): every answer comes from 001b's engine, which loads the PATHs, decodes request targets and produces each answer (`specs/001b-api/contracts/engine.md`); through it, 001a's reading layer and ceilings (`specs/001-analyse-plain-log/`). |
| Acceptance | SO-08 and SO-09, through the History Server goldens (`goldens/`) and the parity harness over HTTP. |

### Permitted exclusions

| Excluded | Basis | Where it lands |
| --- | --- | --- |
| UI pages and every path outside `/api/v1`. | The API accepted change ("the UI pages are out of scope"). | Not planned. |
| Re-reading or tailing logs while running, as the History Server does every few seconds. | Brief section 10: snapshot at open, never tail. | Not planned. |
| Any non-loopback address, background running, outbound connections. | Constitution 1.1.0, principle I; the SP1 accepted change. | Not planned. |
| `gzip` response compression, `OPTIONS` with a WADL document, and the per-process servlet hash in Jetty error pages. | ADR 0005 decision 8; `docs/shs-compatibility.md`, "HTTP-level differences in `serve`". | Not planned. |
| HTTPS, HTTP/2, `Expect: 100-continue`, request bodies. | ADR 0005, Consequences. | Not planned. |
| Gate 2's resource criteria. | `docs/utility-gate-2.md`. | Slice 004. |

## Clarifications

### Session 2026-12-30 (History Server API, after gate U3)

These answers moved here from `specs/001-analyse-plain-log/spec.md` when the slice split; the escalation is now decided. The session after ADR 0005 below refines the first answer.

- Q: How is `serve` started, bound and stopped? → A: `bloodpipe serve [--port N] [--bind ADDR]... [--] PATH...` with N a decimal from 1 to 65535, default 18080. It binds loopback addresses only (default `127.0.0.1` and `::1`), reads and replays every PATH before listening, never re-reads them (logs are snapshotted, never tailed, brief section 10), answers only `/api/v1` paths with the status and body 001b's engine gives for the same request, writes one line per listening address on stderr, and stops on SIGINT (exit 130) or SIGTERM (exit 143), removing its scratch directory. A port that cannot be bound gives `PORT_UNAVAILABLE`, exit 3. HTTP framing, headers, methods and concurrency follow ADR 0005.
- Q: What if a `serve` PATH is refused, or two PATHs hold the same application attempt? → A: Any PATH Bloodpipe refuses (unsupported, unsafe, ambiguous, damaged) stops startup with its code, exit 3, before listening, so a server never runs with silently missing inputs. A PATH the History Server could not list is left out of the listing with a note on stderr, as the History Server leaves it out. Attempts of one application in different PATHs are merged as the History Server merges them; the same application attempt in two PATHs gives `DUPLICATE_ATTEMPT`, exit 3. Decided by the owner on 30 December 2026: one refused PATH stops startup with exit 3.

### Session 2026-12-30 (after ADR 0005)

These answers come from ADR 0005, `spikes/serve/FINDINGS.md`, the SP1 accepted change in `docs/brief.md`, `docs/shs-compatibility.md`, the goldens' captured heads and Spark 4.1.4's `JettyUtils.scala` (tag `v4.1.4`). None needed the owner.

- Q: Which `--bind` failures stop startup, and which does the default pair tolerate? → A: `--bind` takes an IPv4 literal in `127.0.0.0/8` or `::1`; any other address, including `0.0.0.0`, `::` and `::ffff:127.0.0.1`, gives `NON_LOOPBACK_BIND`, and a host name, including `localhost`, or a repeated address gives `USAGE`, both exit 2 before any file is read and before any socket exists. Without `--bind`, `serve` listens on `127.0.0.1` and on `::1` (IPv6 only); if the host has no IPv6 loopback (address family or address unavailable), it continues on `127.0.0.1` with a note on stderr, but a port already in use on either address gives `PORT_UNAVAILABLE`, exit 3, because a client of the other address would silently reach another server. Every address named by `--bind` must be bound, or startup stops with `PORT_UNAVAILABLE`.
- Q: How many clients can be connected at once, and what happens beyond that? → A: At most 128 connections. At the limit `serve` stops accepting until a connection closes; further clients wait in the kernel's accept queue and are answered in turn, never refused with an error and never by stopping the server. With the 8 KiB head buffer, the 256 KiB send queue and one producer step of at most 72 KiB per connection, 128 connections bound the server's own buffers to about 42 MiB; every answer's producer holds at most 72 KiB unless the engine marks it `Large` (an ordering or `/logs`, up to about 4 MiB), and at most 16 `Large` answers run at once, so connections and answers together stay below about 115 MiB; light requests such as `/version` never wait behind large ones.
- Q: When does an idle or stalled connection close? → A: After 8 seconds with no byte read or written, as the History Server's connector does (`connector.setIdleTimeout(8000)`, SPARK-45248, against slow clients), whether the client is idle between requests, sending a head slowly, or not reading an answer. A connection closed during an answer gets no last chunk, so the client sees a truncated answer, never a complete wrong one. After a stop signal, the 5-second drain deadline governs instead.
- Q: Which bodies does `serve` send where `api` prints something else? → A: Where the History Server answers from Jetty rather than from a Spark resource, `serve` sends Jetty's answer as ADR 0005 decision 5 records it: the HTML error page for Jersey's own 404 (N3) and for every 500 (N4), with the servlet name fixed at `org.glassfish.jersey.servlet.ServletContainer-00000000`; Jetty's bad-message 400 for `//` and a malformed `%`; a 405 HTML page for every method other than `GET` and `HEAD`; and a 431 for a request head above 8 KiB. Every other answer's body is exactly the engine's body, which is also what `api` prints, without `api`'s trailing LF.
- Q: What happens when a signal arrives before `serve` is listening? → A: A SIGINT or SIGTERM during startup stops the replay at its next poll, removes the scratch directory, opens no socket and exits 130 or 143. After startup, the first signal closes every listener at once, closes idle connections, lets open answers finish for up to 5 seconds, then closes the rest and exits 130 or 143; a second signal does not shorten the deadline.

## User scenarios and testing *(mandatory)*

### User story 8: serve the History Server API on loopback (priority P2), added by the accepted change of 30 December 2026

An engineer runs `bloodpipe serve PATH...` so existing History Server clients (scripts, notebooks, tools that call `/api/v1`) work unchanged against local logs, for as long as the command runs in the foreground.

**Why this priority**: It reuses `api`'s answers over HTTP for clients that cannot run a command; agents need only `api`.

**Independent test**: Start `serve` on the committed golden inputs, send every golden request over HTTP to `127.0.0.1`, and compare each status, header list and body with the History Server's captures in `goldens/`.

**Acceptance scenarios**:

1. **Given** two plain logs, **When** I run `bloodpipe serve --port 18081 A B` and request `http://127.0.0.1:18081/api/v1/applications`, **Then** both applications are listed, newest end time first, and every request's status and body equal the History Server's golden for the same request after only the documented normalisations.
2. **Given** `--bind 0.0.0.0`, `--bind ::`, `--bind ::ffff:127.0.0.1` or `--bind localhost`, **When** I start `serve`, **Then** it exits 2 before reading any PATH and nothing listens.
3. **Given** a running `serve` with the default addresses, **When** a client connects to a non-loopback address of the machine on the same port, **Then** the connection is refused.
4. **Given** a port already in use on `127.0.0.1` or `::1`, **When** I start `serve` on it, **Then** it exits 3 with `PORT_UNAVAILABLE` and serves nothing.
5. **Given** a running `serve`, **When** I press Ctrl-C, **Then** it stops listening, finishes open answers within 5 seconds, removes its scratch directory and exits 130; **When** I send SIGTERM instead, **Then** it does the same and exits 143.
6. **Given** one PATH that Bloodpipe refuses (for example a rolling directory holding a symbolic link, `UNSAFE_DIRECTORY_ENTRY`), **When** I start `serve` with it, **Then** startup stops with that PATH's code and exit 3, before any port is bound.
7. **Given** a log changed on disk after startup, **When** I request any JSON endpoint again, **Then** the answer is still the snapshot taken at startup; **When** I request its `/logs`, **Then** no complete answer arrives (no head when the change is found before the first byte, otherwise no last chunk), because the engine refuses to stream bytes that no longer match the snapshot.
8. **Given** a task list of hundreds of megabytes, **When** a client requests it, **Then** it arrives chunked with bytes equal to the engine's body, the server's memory stays bounded, and the connection stays open for the next request.
9. **Given** 128 connected clients, **When** a 129th connects, **Then** it is answered after one of the others closes, and the server keeps running.

### Edge cases

- A request path outside `/api/v1` gets Jersey's 404 page, because the UI pages are out of scope (the History Server serves its UI there; recorded as a difference for `docs/shs-compatibility.md`).
- Requests from many clients are interleaved on one thread in bounded steps; each answer is still the engine's answer for its request, and pipelined requests on one connection are answered in order.
- `HEAD` gets the head `GET` would get: a small body's `Content-Length`, `Content-Length: 0` where `GET` would be chunked, and no `Vary`.
- A request with a body is answered and its connection closed: `serve` stops writing, discards at most 64 KiB of further input for at most 2 seconds, then closes, so the client can read the answer before the connection resets; the body is never parsed.
- A `/logs` answer for a log above 4 GiB uses ZIP64 records, as the engine's `/logs` producer writes them.
- An answer whose producer fails part way ends with no last chunk and the connection closed.

## Requirements *(mandatory)*

### Functional requirements

- **SRV-01**: `bloodpipe serve [--port N] [--bind ADDR]... [--] PATH...` MUST take one or more PATHs, an optional port N (a decimal from 1 to 65535, default 18080) and zero or more `--bind` addresses; any other syntax, a repeated `--bind` address or a host name MUST exit 2 with `USAGE` before any file is read. `bloodpipe serve --help` MUST describe the command and point to `docs/shs-compatibility.md`.
- **SRV-02**: `serve` MUST listen only on loopback: a `--bind` address outside `127.0.0.0/8` and `::1` MUST be refused with `NON_LOOPBACK_BIND`, exit 2, before any socket exists, and a second check MUST refuse a non-loopback listen at the socket layer. It MUST make no outbound connection, start no process, run only in the foreground and never write to its inputs (constitution 1.1.0, principle I).
- **SRV-03**: `serve` MUST load every PATH through 001b's engine before listening and never re-read them, except the snapshot bytes a `/logs` answer streams. The engine's PATH ceiling (`ShsLimits.max_paths`) applies, giving `RESOURCE_LIMIT`, exit 6, before any PATH is read. A PATH Bloodpipe refuses MUST stop startup with its code, exit 3; a PATH the History Server could not list MUST be left out of the listing with a note on stderr that names it by position, never by path; attempts of one application in different PATHs MUST merge as the History Server merges them, and the same application attempt in two PATHs MUST give `DUPLICATE_ATTEMPT`, exit 3.
- **SRV-04**: For every request the engine answers, `serve` MUST send the engine's status and body, byte for byte, with the History Server's header set, header order, reason phrase, framing and connection behaviour for that answer's kind as `contracts/http.md` records them from ADR 0005.
- **SRV-05**: `serve` MUST answer Jetty's way where the History Server's Jetty layer answers, as `contracts/http.md` lists them: Jersey's 404 page for no matching resource and for a target without the `/api/v1` prefix, the 500 page for a server error, the bad-message 400 for an ambiguous or malformed target or request, 405 for every method other than `GET` and `HEAD` on a matched resource, and the oversized-head answer above 8 KiB. Cases the SP1 capture lacks MUST be confirmed by a History Server capture before their tests are trusted.
- **SRV-06**: Once listening, `serve` MUST write one line per listening address on stderr naming its `/api/v1` URL, and nothing on stdout. On SIGINT or SIGTERM it MUST close every listener at once, close idle connections, close requests waiting for a slot, let open answers finish for up to 5 seconds, close the rest, remove its scratch directory and exit 130 for SIGINT or 143 for SIGTERM; a signal during startup MUST stop it the same way before any socket exists.
- **SRV-07**: A port that cannot be bound on an address `serve` must use MUST give `PORT_UNAVAILABLE`, exit 3, with nothing served; only an absent IPv6 loopback on the default pair is tolerated, with a note on stderr.
- **SRV-08**: `serve`'s memory and scratch use MUST stay within section 13's ceilings for its inputs while it runs, and its own buffers within the ceilings of SRV-10 and SRV-11. Its peak physical footprint at each engine ceiling at its real value MUST stay within the brief's 1.5 GiB budget (the owner's decision O3 of 1 January 2027), and the catalogue MUST keep at most `ShsLimits.max_loaded_files` (1,000,000) files over all its inputs, ending the load with `RESOURCE_LIMIT`, exit 6, beyond it; both are measured at their real values (tasks T046 and T048) and recorded in ADR 0009.
- **SRV-09**: Answers MUST stream: every body is produced by the engine in bounded steps (a 64 KiB budget, at most 72 KiB appended per step), a connection's send queue is refilled only while it holds less than 256 KiB, and memory per connection is bounded however long the answer.
- **SRV-10**: `serve` MUST hold at most 128 connections, a connection in its lingering close included, and produce at most 16 answers whose engine working set is `Large` at once (a further `Large` request waits for a slot with its idle timer stopped, and its connection closes without an answer after 30 seconds; `Small` answers never wait); at the limit, and when `accept` fails for lack of descriptors, it MUST stop accepting until a connection closes (or, for lack of descriptors, for at most 1 second), without an error answer and without stopping; an aborted connection MUST be skipped.
- **SRV-11**: A request head MUST NOT exceed 8 KiB (then the oversized-head answer and close); a connection with no byte read or written for 8 seconds MUST be closed, an open answer then ending with no last chunk; every close after an answer while the client may still be sending MUST stop writing first and discard at most 64 KiB of input for at most 2 seconds.
- **SRV-12**: Every process-level outbound network operation and every process start MUST fail before any system call, through guard layers that `main` provides around every command, and a source-policy test MUST fail the build if the capabilities, dependencies, guards or any outbound, process, DNS, FFI, HTTP-client or wildcard-address operation change.
- **SRV-13**: Request targets MUST be decoded by 001b's engine, so `api` and `serve` read the same target the same way; `serve` MUST pass the raw request target unchanged.
- **SRV-14**: `serve` MUST run on one thread with one readiness queue holding every listener, every connection and the signal watcher, so a signal is an ordinary event.

### Key entities *(include if feature involves data)*

- **Catalogue**: every application attempt loaded by 001b's engine at startup, with its snapshot replay; read-only while `serve` runs.
- **Listener**: one bound loopback address and port.
- **Connection**: one client, with its request buffer, send queue, current answer and idle timer.
- **Answer**: the engine's status, answer kind, working-set class and body producer, framed by `serve`.

## Success criteria *(mandatory)*

### Measurable outcomes

- **SO-08**: For every request of every committed golden input of slice 001 (`eval-*`, `fx1-*-plain` and `fx1-*-abrupt-plain` under `goldens/shs-4.1.4/`), and of the single-file ZIP of each, and, through slice 002, of every listed `fx1-*` and `set-*` golden, the multi-attempt sets and the two fetched EMR inputs that 001b handed over (tasks T045 and T047), sent with the goldens' own request headers, `serve` over HTTP on `127.0.0.1` gives the History Server's status, the same header names and values in the same order apart from `Date`, and a body equal to the golden after only normalisations N1 to N6; for every request, the body also equals `bloodpipe api`'s stdout without its trailing LF (except `/logs`, which `api` writes without one), except the Jetty pages of SRV-05.
- **SO-09**: Every ceiling `serve` adds (connections, large answers and the slot wait, request head, send queue, idle time, drain deadline) is reached by a test that shows the documented behaviour, and a 4 GiB-plus `/logs` answer and a 200 MB-plus task list each stream with the server's resident memory growing by less than 16 MiB over its level after startup.

## Assumptions

- ADR 0005 decides framing, headers, methods, concurrency, guards and the drain; `spikes/serve/` is its proven design and `spikes/serve/shs/heads.shs.txt` plus the goldens' `headers` are the History Server's captured heads.
- 001b's engine is the only source of answers; `serve` adds the wire layer and never re-implements an endpoint, a target decoder or the `/logs` ZIP.
- The goldens in `goldens/` and the parity harness `eval/parity/` are the acceptance oracle; expected outputs never come from Bloodpipe or `proto/`.
- Linux is unproved by the spike (epoll and signalfd compiled only); the first `ubuntu-24.04` CI run decides, as for ADR 0001.
