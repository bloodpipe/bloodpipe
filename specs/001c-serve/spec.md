# Feature specification: serve the History Server API on loopback (slice 001c)

**Feature directory**: `specs/001c-serve` (the project works on `main`; no feature branch)

**Created**: 2026-12-30

**Status**: Draft; split out of `specs/001-analyse-plain-log/` on 2026-12-30. Plan, tasks and analyse wait for ADR 0005 (spike SP1, HTTP server feasibility).

**Governing revision**: `docs/brief.md` revision 1.0 with every accepted change through 30 December 2026, in particular the History Server API direction (`bloodpipe api` and `bloodpipe serve`), the tool-survey decision on exact task counters, and the owner's split of slice 001; constitution 1.1.0; `docs/shs-compatibility.md` as the endpoint contract.

**Milestone and backlog**: M1; `docs/plan.md` S001, split into 001a (`specs/001-analyse-plain-log/`), 001b (`specs/001b-api/`) and 001c (`specs/001c-serve/`).

**Input**: Moved from the slice 001 specification (US8, SRV-01 to SRV-08, SO-08 and the `serve` clarifications); the owner's decision that one refused PATH stops startup.

## Scope

| Kind | In scope |
| --- | --- |
| Stories | US8, `serve`. |
| Requirements | SRV-01 to SRV-08. |
| Depends on | 001b (`specs/001b-api/`): every answer is `api`'s answer for the same path; 001a's reading layer and ceilings (`specs/001-analyse-plain-log/`). |
| Acceptance | SO-08, through the parity harness over HTTP. |

### Permitted exclusions

| Excluded | Basis | Where it lands |
| --- | --- | --- |
| UI pages and every path outside `/api/v1`. | The API accepted change ("the UI pages are out of scope"). | Not planned. |
| Re-reading or tailing logs while running, as the History Server does every few seconds. | Brief section 10: snapshot at open, never tail. | Not planned. |
| Any address other than `127.0.0.1`, background running, outbound connections. | Constitution 1.1.0, principle I. | Not planned. |
| Gate 2's resource criteria. | `docs/utility-gate-2.md`. | Slice 004. |

## Clarifications

### Session 2026-12-30 (History Server API, after gate U3)

These answers moved here from `specs/001-analyse-plain-log/spec.md` when the slice split; the escalation is now decided.

- Q: How is `serve` started, bound and stopped? → A: `bloodpipe serve [--port N] [--] PATH...` with N a decimal from 1 to 65535, default 18080. It binds `127.0.0.1` only, with no option to bind anything else, reads and replays every PATH before listening, never re-reads them (logs are snapshotted, never tailed, brief section 10), answers only `/api/v1` paths with exactly the status and body `api` gives for the same path, writes one line naming the URL on stderr, and stops on SIGINT or SIGTERM with exit 130, removing its scratch directory. A port that cannot be bound gives `PORT_UNAVAILABLE`, exit 3. HTTP framing, headers, methods and concurrency follow ADR 0005 (spike SP1).
- Q: What if a `serve` PATH is refused, or two PATHs hold the same application attempt? → A: Any PATH Bloodpipe refuses (unsupported, unsafe, ambiguous, damaged) stops startup with its code, exit 3, before listening, so a server never runs with silently missing inputs. A PATH the History Server could not list is left out of the listing with a note on stderr, as the History Server leaves it out. Attempts of one application in different PATHs are merged as the History Server merges them; the same application attempt in two PATHs gives `DUPLICATE_ATTEMPT`, exit 3. Decided by the owner on 30 December 2026: one refused PATH stops startup with exit 3.

## User scenarios and testing *(mandatory)*

### User story 8: serve the History Server API on loopback (priority P2), added by the accepted change of 30 December 2026

An engineer runs `bloodpipe serve PATH...` so existing History Server clients (scripts, notebooks, tools that call `/api/v1`) work unchanged against local logs, for as long as the command runs in the foreground.

**Why this priority**: It reuses `api`'s answers over HTTP for clients that cannot run a command; agents need only `api`.

**Independent test**: Start `serve` on the slice-001 parity inputs, send every harness request over HTTP to `127.0.0.1`, and compare with the History Server's captures and with `api`'s answers.

**Acceptance scenarios**:

1. **Given** two plain logs, **When** I run `bloodpipe serve --port 18081 A B` and request `http://127.0.0.1:18081/api/v1/applications`, **Then** both applications are listed, newest end time first, and every request's status and body equal `api`'s for the same path.
2. **Given** a running `serve`, **When** a client connects to any non-loopback address of the machine, **Then** the connection is refused, and no option exists to bind elsewhere.
3. **Given** a port already in use, **When** I start `serve` on it, **Then** it exits 3 with `PORT_UNAVAILABLE` and serves nothing.
4. **Given** a running `serve`, **When** I press Ctrl-C or send SIGTERM, **Then** it stops listening, removes its scratch directory and exits 130.
5. **Given** one PATH that Bloodpipe refuses (for example a Zstandard file), **When** I start `serve` with it, **Then** startup stops with that PATH's code and exit 3, before any port is bound.
6. **Given** a log changed on disk after startup, **When** I request it again, **Then** the answer is still the snapshot taken at startup.

### Edge cases

- A request path outside `/api/v1` sent to `serve` gets 404, because the UI pages are out of scope.
- Two requests at once are answered as ADR 0005 decides; each answer is still `api`'s answer for its path.

## Requirements *(mandatory)*

### Functional requirements

- **SRV-01**: `bloodpipe serve [--port N] [--] PATH...` MUST take one or more PATHs and an optional port N, a decimal from 1 to 65535, default 18080; anything else MUST exit 2 before any file is read.
- **SRV-02**: `serve` MUST bind `127.0.0.1` only, offer no way to bind another address, make no outbound connection, run only in the foreground, and never write to its inputs (constitution 1.1.0, principle I).
- **SRV-03**: `serve` MUST read and replay every PATH before listening and never re-read them. A PATH Bloodpipe refuses MUST stop startup with its code, exit 3; a PATH the History Server could not list MUST be left out of the listing with a note on stderr; attempts of one application in different PATHs MUST merge as the History Server merges them, and the same application attempt in two PATHs MUST give `DUPLICATE_ATTEMPT`, exit 3.
- **SRV-04**: For every `/api/v1` request, `serve` MUST answer with the status and body `api` gives for the same path and inputs; framing, headers, methods and concurrency MUST follow ADR 0005.
- **SRV-05**: `serve` MUST answer 404 for every path outside `/api/v1`.
- **SRV-06**: `serve` MUST write one line naming its URL on stderr once listening, and MUST stop on SIGINT or SIGTERM by closing the listener, removing its scratch directory and exiting 130.
- **SRV-07**: A port that cannot be bound MUST give `PORT_UNAVAILABLE`, exit 3, with nothing served.
- **SRV-08**: `serve`'s memory and scratch use MUST stay within section 13's ceilings for its inputs while it runs.

### Key entities *(include if feature involves data)*

- **Served application**: one application attempt loaded by `serve` at startup, with its snapshot replay.

## Success criteria *(mandatory)*

### Measurable outcomes

- **SO-08**: For every request of 001b's SO-07, `serve` over HTTP on `127.0.0.1` gives the same status and body as `api`, and a connection to any non-loopback address is refused.

## Assumptions

- ADR 0005 (spike SP1: loopback HTTP, exact headers and bodies, streaming, capabilities, signals) decides framing, headers, methods and concurrency; the plan waits for it.
- 001b's `api` answers are the reference for every `serve` answer.
