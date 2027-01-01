# 0007: Client-driven limits in `serve` act per connection

- **Status:** accepted by the owner, 30 December 2026 (001c owner item O1).
- **Date:** 2026-12-30.
- **Kind:** a written exception under the constitution's Governance section
  ("Deviations need a written exception and regression tests").
- **Constitution:** 1.2.0, principle V ("Bounded resource use"), bullet 1:
  "A ceiling is checked before insertion, and exceeding it returns
  `RESOURCE_LIMIT` with exit 6."
- **Brief:** section 13 (the ceilings table and "Check before insertion, exit 6
  on excess"); the SP1 accepted change of 30 December 2026 (`serve`, `--bind`,
  the drain deadline); ADR 0005 decision 9.
- **Feature:** `specs/001c-serve/` (research R5 and R6, spec SRV-08, SRV-10 and
  SRV-11, plan Complexity tracking, the first row).

## Context

Principle V turns every ceiling into a process exit: `RESOURCE_LIMIT`, exit 6.
That is right for a command that reads one input and stops, because the input
is the only thing that can reach a ceiling. `serve` also has structures that
its clients grow: open connections, answers in progress, request heads and
queued response bytes. If one of those ended the process, any local client
could stop the server for every other client by opening connections, sending a
long head, or not reading.

ADR 0005 decision 9 already set the head and send-queue ceilings with a
per-request outcome (`431`, a paused producer), but it predates the connection
limit, the large-answer slots and the idle timeout, and it was not written in
the governance form principle V needs.

The History Server behaves the same way. Spark 4.1.4's
`JettyUtils.startJettyServer` sets the connector's idle timeout to 8,000 ms
(SPARK-45248, "set the idle timeout to prevent slow DoS"), and Jetty answers an
oversized head and keeps running.

## Decision

`serve`'s five client-driven limits act on the connection that reaches them and
never end the process. None of them returns `RESOURCE_LIMIT` or exit 6:

| Limit | Value | At the limit |
| --- | --- | --- |
| Open connections (`Ceilings.max_connections`) | 128, a connection in its lingering close included. | Listeners leave the readiness queue until a connection closes; waiting clients stay in the kernel's accept queue and are answered in turn. `EMFILE` or `ENFILE` from `accept` pause accepting for at most 1 second; `ECONNABORTED` is skipped. |
| Large answers in production (`Ceilings.max_large_answers`) and their wait (`Ceilings.slot_wait_ns`) | 16 answers the engine marks `Large`; a 30-second wait for a slot. | A further `Large` request waits with its idle timer stopped and is answered when a slot frees. After 30 seconds without a slot its connection closes unanswered. `Small` answers never wait. |
| Request head (`Ceilings.max_head_bytes`) | 8,192 bytes. | The oversized-head answer the History Server gives (captured by 001c task T004), then a lingering close. |
| Send queue per connection (`Ceilings.send_queue_bytes`) | 262,144 bytes. | The connection's producer is not stepped until the queue drains below the limit. |
| Idle time (`Ceilings.idle_ns`) | 8 seconds without a byte read or written. | The connection closes; an open chunked answer ends without its last chunk, so the client sees it as incomplete. |

**Scope.** The exception covers exactly these five limits, in `serve/` only
(`serve/conn.blood` and `serve/server.blood`), while `serve` is listening.
Everything else keeps principle V unchanged:

- Every ceiling that the inputs reach (section 13's and 001b's `ShsLimits`,
  `max_paths` included) is checked while `serve` loads its PATHs, before any
  socket exists, and still ends the process with `RESOURCE_LIMIT`, exit 6.
- The engine's per-answer bounds (a producer step of at most 64 KiB plus
  8,192 bytes; a producer working set of at most 4,268,032 bytes) are
  internal invariants. Exceeding one is `INTERNAL_ERROR`, not a client limit.
- `api` and every other command have no client and are not covered.
- The lingering close (64 KiB discarded, 2 seconds) and the 5-second drain are
  deadlines on the server's own closing work, not ceilings a client grows, so
  they need no exception.

**Bound on memory.** Per connection, `serve` holds the 8 KiB head buffer, at
most 256 KiB queued, one producer step of at most 72 KiB and a `Small`
producer of at most 72 KiB: 408 KiB, so 128 connections bound these to about
51 MiB. Sixteen `Large` producers add at most 16 × 4,268,032 bytes, about
64 MiB: about 115 MiB in all (001c research R6). At most 152 descriptors are
open, within macOS's default soft limit of 256.

**Reason.** One client must not be able to stop the server for the others, and
the History Server answers a client's excess on that connection and keeps
running. Every limit is still checked before it is exceeded, and memory stays
bounded, which is what principle V protects.

## Rejected alternatives

- **Exit 6 at each limit, as principle V's wording requires.** It turns one
  client's behaviour into a denial of service for every other client.
- **A `503` for the 129th client.** The History Server never sends that answer,
  so existing clients would see an error they do not expect.
- **No connection limit, relying on the kernel.** Leaves memory and
  descriptors unbounded, which principle V forbids.

## Regression tests that pin the boundary

These 001c tasks fail if the exception widens, that is, if a client-driven
limit stops the server, a limit's value changes, or an input-driven ceiling
stops ending the process with exit 6:

| Task | Test | What it pins |
| --- | --- | --- |
| T026 | `tests/serve/test_ceilings.py` | Heads of 8,192 bytes answered and 8,193 bytes refused as captured; 128 connections answered and a 129th answered only after one closes; idle, slow-head and unread connections closed at 8 seconds, a chunked answer then lacking its last chunk; 16 slow `Large` answers holding every slot while `/version` and an ID-ordered task list are answered at once; a 17th `Large` request answered when a slot frees and another closed after 30 seconds; the process still running after each. |
| T012 | `serve/conn_tests.blood` | The producer stepped only below 262,144 queued bytes; each step within the engine's bound; the idle deadline reset by each read and write and expiring at 8 seconds on an injected monotonic clock; `Ceilings` defaults equal `data-model.md`. |
| T032 | `serve/server_tests.blood` | Accepting paused at 128 and resumed on a close; `EMFILE` and `ENFILE` pausing for at most 1 second; `ECONNABORTED` skipped; `Large` admission at 16 and the 30-second slot deadline. |
| T028 | `tests/serve/test_stream.py` | A slow reader never leaves more than 256 KiB plus one step queued. |
| T029 | `tests/serve/test_memory.py` | Resident growth within 128 × 408 KiB plus 8 MiB for 128 `Small` answers, and within about 115 MiB with 16 `Large` answers; it records the per-connection figure for this record. |
| T023 | `tests/serve/test_startup.py` | An input-driven ceiling (`ShsLimits.max_paths` lowered to 2) still gives `RESOURCE_LIMIT`, exit 6, before any socket. |

## Measurements

Principle V asks for measurements with a ceiling decision:

- **SP1:** 2.2 MiB resident when idle and 2.5 MiB peak while streaming 205 MB
  to one client (ADR 0005, Evidence; `spikes/serve/FINDINGS.md`).
- **Per connection (001c task T029, 1 January 2027, Apple M2, macOS 27.2.1,
  resident memory sampled every 20 ms from the level after startup):** one
  stream of a 353 MB task list grew it by 0.16 MiB; 128 concurrent
  slow-reading task lists (`Small`) by 16.92 MiB, 135.4 KiB per connection,
  against the design bound of 408 KiB; 16 `Large` answers beside 112 `Small`
  ones by 12.09 MiB, against the design bound of about 115 MiB. Linux x86-64
  figures come from the same suite in CI. These are engineering measurements,
  not performance claims.

## Consequences

- 001c's plan, Complexity tracking row 1, links this record.
- A change to any of the five values, or a sixth client-driven limit, needs a
  new decision record and an update of T026.
- Pausing accepting, the slot wait and closing idle connections are product
  behaviour, so governance item 4 asks for an accepted change at the top of
  `docs/brief.md`. Draft: "**Accepted change, 30 December 2026 (ADR 0007):**
  `serve` limits each client rather than exiting: at most 128 connections
  (accepting pauses at the limit), 16 large answers at once (a further one
  waits up to 30 seconds, then its connection closes unanswered), an 8 KiB
  request head, a 256 KiB send queue per connection and an 8-second idle
  timeout. Reaching one acts on that connection only and never exits 6.
  Section 13's ceilings still end `serve` with exit 6 when its inputs reach
  them at startup."
