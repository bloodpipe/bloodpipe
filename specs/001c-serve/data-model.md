# Data model: serve the History Server API on loopback (slice 001c)

`serve` holds no data of its own beyond connection state. The catalogue, answers and producers are 001b's (`specs/001b-api/contracts/engine.md`); this file lists only what `serve` adds.

## ServeArgs

The parsed command line (spec SRV-01; [contracts/cli.md](./contracts/cli.md)):

| Field | Type | Rule |
| --- | --- | --- |
| `paths` | `Vec<str>` | One or more (the engine's `ShsLimits.max_paths` bounds them), in command-line order; a PATH's position (1-based) names it in stderr notes. |
| `port` | `u16` | 1 to 65535, default 18080; anything else is `USAGE`. |
| `binds` | `Vec<LoopbackAddr>` | Zero or more; each checked by `loopback_addr` before any file or socket; a repeat is `USAGE`. Empty means the default pair. |
| `help` | `bool` | `serve --help`. |

## LoopbackAddr

| Field | Type | Rule |
| --- | --- | --- |
| `ip` | `std.sys.IpAddr` | IPv4 in `127.0.0.0/8` or IPv6 `::1`, nothing else; constructed only by `loopback_addr` or `default_addrs`. |
| `port` | `u16` | From `ServeArgs.port`. |
| `explicit` | `bool` | True when named by `--bind`; an explicit address must bind, while the default `::1` may be absent. |

## Listener

| Field | Type | Rule |
| --- | --- | --- |
| `fd` | `i32` | Raw descriptor, non-blocking; IPv6 with `IPV6_V6ONLY`. |
| `addr` | `LoopbackAddr` | The address it holds. |
| `registered` | `bool` | False while accepting is paused at `Ceilings.max_connections` or after a stop. |

## Connection

| Field | Type | Rule |
| --- | --- | --- |
| `waiting_answer` | `bool` | A parsed request whose answer is `Large` waits for a slot; the idle deadline is suspended and `slot_deadline_ns` applies. |
| `slot_deadline_ns` | `u64` | Monotonic time when a waiting request's connection closes without an answer: the wait's start plus `Ceilings.slot_wait_ns`. |
| `inbox` | `std.bytes.Bytes` | Unparsed request bytes; at most `Ceilings.max_head_bytes` before a head ends, then the oversized-head answer. |
| `outbox` | `std.bytes.Bytes` | Queued response bytes; the producer is stepped only while below `Ceilings.send_queue_bytes`. |
| `answer` | `Option<u64>` | The slot in `ServerState.answers` holding the open answer; the engine's `Answer` is linear, so it cannot live in the `Map` (research R3). |
| `framing` | enum `Length`, `Chunked`, `CloseDelimited` | Chosen per answer (R4): `Length` up to `Ceilings.buffered_max_bytes`; beyond it `Chunked` on HTTP/1.1 unless `client_close`, otherwise `CloseDelimited`. |
| `client_close` | `bool` | The connection closes after this answer because of the client: it sent `Connection: close` (HTTP/1.1), or it is HTTP/1.0 without `Connection: keep-alive`. Decides framing and `close_after`; never decides the echo. |
| `echo_connection` | enum `None`, `Close`, `KeepAlive` | The `Connection` header written once after `Date`: `Close` when the client sent `Connection: close`, `KeepAlive` when an HTTP/1.0 client sent `Connection: keep-alive`, otherwise `None` (`contracts/http.md`). |
| `head_only` | `bool` | The request is `HEAD`. |
| `close_after` | `bool` | Close when the answer ends: `client_close`, a close-delimited body, a 500, a bad-message 400, an oversized head, a request with a body, or a stop; closing is lingering (`Ceilings.linger_bytes`, `Ceilings.linger_ns`). |
| `deadline_ns` | `u64` | Monotonic time when the connection is closed unless a byte moves; reset on every read or write by `Ceilings.idle_ns`. |

## ServerState

| Field | Type | Rule |
| --- | --- | --- |
| `listeners` | `Vec<Listener>` | One or two by default; one per `--bind` otherwise. |
| `conns` | `Map<i32, Connection>` | At most `Ceilings.max_connections` entries; checked before `accept`; a connection in its lingering close keeps its entry until it closes. |
| `answers` | `Vec<Option<Answer>>` | One slot per open answer, at most `Ceilings.max_connections`; emptied with `Answer.close` when the answer ends, fails or its connection closes, and all emptied before `Catalogue.close`. |
| `large_answers` | `u64` | Open producers whose engine working set is `Large`, at most `Ceilings.max_large_answers`. |
| `accept_resume_ns` | `u64` | When accepting resumes after `EMFILE` or `ENFILE`: that failure plus `Ceilings.accept_backoff_ns`, or earlier when a connection closes. |
| `stopping` | `bool` | Set by the first signal. |
| `signal` | `Option<std.sys.Signal>` | The first signal; decides exit 130 (`Int`) or 143 (`Term`). |
| `stop_deadline_ns` | `u64` | First signal plus `Ceilings.drain_ns`. |

## Ceilings

Defaults are fixed in the build; only the test harness binary of research R11 constructs other values (as 001a's `Limits`):

| Field | Default | At the ceiling |
| --- | --- | --- |
| `max_connections` | 128 | Accepting pauses (SRV-10). |
| `max_large_answers` | 16 | A further `Large` answer waits for a slot (memory and descriptor budget, research R6). |
| `slot_wait_ns` | 30,000,000,000 | A waiting request's connection closes without an answer (SRV-10). |
| `accept_backoff_ns` | 1,000,000,000 | Longest accept pause after `EMFILE` or `ENFILE` (SRV-10). |
| `max_head_bytes` | 8,192 | The oversized-head answer, then close (SRV-11). |
| `send_queue_bytes` | 262,144 | The producer waits (SRV-09). |
| `fill_budget_bytes` | 65,536 | The budget passed to one producer step; the engine may append up to 8,192 bytes more. |
| `buffered_max_bytes` | 8,192 | Largest body sent with `Content-Length` (R4). |
| `idle_ns` | 8,000,000,000 | Close (SRV-11). |
| `drain_ns` | 5,000,000,000 | Close the rest after a stop (SRV-06). |
| `linger_bytes` | 65,536 | Input discarded at most during a lingering close (SRV-11). |
| `linger_ns` | 2,000,000,000 | Longest lingering close (SRV-11). |

## State transitions

A connection moves through these states: `ReadingHead` → (head complete) `Answering`, or, for an answer whose engine working-set class is `Large` while `Ceilings.max_large_answers` are open, `WaitingForSlot` → (a slot frees) `Answering`, or → `Closing` on the slot deadline or a stop. The engine's `answer` is called when the head completes, so its class is known, and a waiting connection's producer has done no work; it is released at once if the wait ends in `Closing`, and stepped only once admitted. From `Answering`: (answer ended) `ReadingHead` again on keep-alive, or `Closing`. `ReadingHead` → `Closing` on an oversized head, a bad-message 400, the idle deadline or a stop with nothing open. `Answering` → `Closing` on a failed producer (no last chunk), the idle deadline, or the drain deadline. The server moves `Loading` → `Listening` → (first signal) `Draining` → `Stopped`; a signal in `Loading` goes straight to `Stopped`.
