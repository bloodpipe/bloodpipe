# Serve feasibility spike findings (SP1)

This spike answers whether `bloodpipe serve`, added by the accepted change of
30 December 2026 in [`docs/brief.md`](../../docs/brief.md), can be written in
Blood 0.0.26 within constitution 1.1.0: a foreground HTTP/1.1 server on
loopback only, answering like the pinned Spark History Server 4.1.4, with no
outbound connection and no subprocess. The decision is drafted in
[`docs/decisions/0005-serve.md`](../../docs/decisions/0005-serve.md).

**Verdict: feasible, on a hand-written HTTP/1.1 layer over `std` sockets.**
The first-party `http` package is not the right base (see
[The `http` package](#the-http-package)). Every item below was measured on an
Apple M2 with macOS 27.2.1 and Blood 0.0.26, under `nice` on a shared machine.
Linux was not run (see [Open items](#open-items)).

The verdict for each question in the task is:

| Item | Verdict |
| --- | --- |
| 1. Loopback-only bind, default port 18080, typed refusal before binding. | Proved. |
| 2. Exact response control and History Server compatibility. | Proved for every HTTP-level behaviour captured, with three documented differences (`gzip`, `OPTIONS`, the Jetty servlet hash). |
| 3. Capabilities and no outbound connection. | Proved with two guard layers, unit tests, a source-policy check and `lsof`. `.Process` is unavoidable in `caps`. |
| 4. Graceful stop on SIGINT and SIGTERM, exit 130 on interrupt. | Proved: 130 for SIGINT, 143 for SIGTERM, a 5 s drain. |
| 5. Memory and startup. | 2.2 MiB idle; 2.5 MiB peak while streaming 205 MB; 4.9 ms median to the first response. |

## What was built

The spike is its own package, `spike_serve`, with no dependencies. Its files are:

| File | Contents |
| --- | --- |
| `bind.blood` | `LoopbackAddr`, constructible only through `loopback_addr`, which refuses non-loopback addresses with `NonLoopbackBind` and host names with `BadBindAddress`. |
| `guard.blood` | `InboundOnly`, a `std.sys.Net` layer that refuses every outbound operation and non-loopback `listen`; `NoSpawn`, a `std.sys.Process` layer that refuses running, spawning and signalling. |
| `wire.blood` | Request-head parsing, percent-decoding, query parsing, the History Server's header sets and reason phrases, chunk framing, Jetty's error pages and the `Date` line. Bytes only, no sockets. |
| `produce.blood` | Bounded body producers: a synthetic `taskList` and a streamed stored ZIP. |
| `routes.blood` | A stand-in for the `api` replay: enough routes to produce every response shape. |
| `server.blood` | One thread and one readiness queue (kqueue on macOS, epoll on Linux) holding both listeners, every client and the signal watcher. |
| `main.blood` | Arguments, the bind check, the two guard layers and the exit status. |
| `*_tests.blood` | 34 tests. |
| `e2e.py` | The end-to-end run against the built binary. |
| `policy.py` | The source-policy check. |
| `oracle/tasklist.py` | An independent Python writer of the streamed `taskList` body. |
| `shs/capture.sh`, `shs/rawget.py`, `shs/requests.txt` | The History Server capture: one container, a raw-socket client, 39 requests. |
| `shs/heads.shs.txt` | The captured History Server heads, framing and body hashes. |
| `httpprobe/` | A probe of the `http` package, for comparison only. |

The finish gate passes: `blood check`, `blood lint` (two advisories, below),
`blood test` (34 of 34) and `blood build`. The binary is 553,064 bytes and
links only `libSystem`.

To reproduce, run these commands from `spikes/serve`:

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood test && blood build
python3 -I policy.py
sh shs/capture.sh          # one History Server container, about 30 s
python3 -I e2e.py          # about 1 minute
```

## 1. Loopback-only bind

`serve` listens on `127.0.0.1:18080` and `[::1]:18080` by default, the IPv6
socket with `IPV6_V6ONLY`. If `::1` is unavailable, the default carries on with
IPv4 alone; an explicit address that cannot be bound is an error.

The check happens before any socket exists, in two places:

- **Type:** a listener takes a `LoopbackAddr`, and the only constructor is
  `loopback_addr`, which accepts `127.0.0.0/8` and `::1` and nothing else. It
  refuses `0.0.0.0`, `::`, private and link-local addresses, `::ffff:127.0.0.1`
  (a dual-stack bind whose reach depends on the kernel) with `NonLoopbackBind`,
  and host names such as `localhost` with `BadBindAddress`, because resolving
  one would be a lookup.
- **Layer:** `InboundOnly.listen` refuses a non-loopback address again, so a
  future code path that skips `loopback_addr` still cannot bind wide.

The tests are `bind_tests.blood` (5 tests) and `guard_tests.blood` (`listen`
on `0.0.0.0` and `::` refused, on `127.0.0.1` accepted). End to end,
`--bind 0.0.0.0`, `::`, `192.168.1.10`, `::ffff:127.0.0.1` and `localhost`
each exit 2 with a one-line reason, and nothing is listening afterwards.

## 2. Response control against the History Server

### What the History Server sends

`shs/capture.sh` ran the pinned image
(`apache/spark:4.1.4-scala2.13-java21-python3-ubuntu@sha256:847f91f8…6c432c7`)
as one container with `--memory 3g`, `--network none` and no bind mounts: the
two committed synthetic fixtures were copied in with `docker cp`, and the
requests ran inside the container with `rawget.py`, which records each head
byte for byte. No port was published, which is stricter than a loopback port.

The History Server has four header sets, one per layer that answers:

| Layer | Example | Headers after the status line, in order |
| --- | --- | --- |
| Jersey resource (JSON or ZIP). | `GET /version`, `/logs`. | `Date`, `Cache-Control: no-cache, no-store, must-revalidate`, `X-Frame-Options: SAMEORIGIN`, `X-XSS-Protection: 1; mode=block`, `X-Content-Type-Options: nosniff`, [`Content-Disposition`], `Content-Type`, `Vary: Accept-Encoding` (not on `HEAD`), then `Content-Length` or `Transfer-Encoding: chunked`. |
| Spark error (`text/plain`). | `unknown job: 987654`, the `503` thread dump. | As above without `Vary`, with `Content-Type: text/plain` and `Content-Length`. |
| Jetty error page (HTML). | Jersey `404` and `405`, every `500`. | `Date`, the three `X-` headers, [`Allow`], `Cache-Control: must-revalidate,no-cache,no-store`, `Content-Type: text/html;charset=iso-8859-1`, `Content-Length`, and `Connection: close` last on a `500`. |
| Jetty bad message. | `//` in a path, a stray `%`. | `400 Bad Request` with only `Content-Type`, `Content-Length` and `Connection: close`: no `Date`. |

Framing and connection behaviour, all captured:

- **Reason phrases** are Jetty's: `500 Server Error`, not RFC 9110's
  `Internal Server Error`.
- **Length or chunked:** a body that fits Jersey's 8,192-byte buffer gets
  `Content-Length` (750 bytes observed); a longer one is chunked (13,541 bytes
  observed). HTTP/1.0 gets a close-delimited body instead.
- **`HEAD`** of a small body repeats its `Content-Length`; `HEAD` of a body
  that would be chunked says `Content-Length: 0`. `Vary` is dropped.
- **Keep-alive:** HTTP/1.1 stays open, including after a chunked body, with no
  `Connection` header. HTTP/1.0 closes unless it sent `Connection: keep-alive`,
  which is echoed after `Date`. A client's `Connection: close` is echoed after
  `Date`, then the server closes. A `500` closes.
- **Decoding:** path segments are percent-decoded, and `%2F` stays inside its
  segment (`local-…%2Fjobs` is "unknown app: local-…/jobs"). An empty segment
  (`//`) is `400` "Ambiguous URI empty segment"; a malformed `%` is `400` "Bad
  Request"; a trailing `/` is ignored. In the query, `+` is a space
  (`limit=+1` does not convert and gets Jersey's `404`), `%31` decodes, and
  repeated parameters all count (`status=succeeded&status=failed`).
- **`gzip`:** with `Accept-Encoding: gzip`, the 98 KB `environment` body comes
  back with `Content-Encoding: gzip`; the 23-byte `version` body does not.
- **`/logs`:** `application/octet-stream`, `Content-Disposition: attachment;
  filename=eventLogs-<app>.zip`, chunked, a deflated ZIP of the log files.
- **`OPTIONS`:** `200` with a WADL document and `Allow: HEAD,GET,OPTIONS`.

### What Blood reproduces

`e2e.py` asked the spike the equivalent of 19 History Server requests and
compared every head line except the `Date` value. The result is:

| Response | History Server | Spike |
| --- | --- | --- |
| `GET` and `HEAD /version`, HTTP/1.1. | Captured. | Identical. |
| HTTP/1.0, with and without `keep-alive`; HTTP/1.1 with `Connection: close`. | Captured. | Identical, including which connections close. |
| Chunked JSON, its `HEAD` (`Content-Length: 0`), and HTTP/1.0 close-delimited. | Captured. | Identical (body lengths differ by content). |
| Spark `404` and `503` (`text/plain`). | Captured. | Identical, bodies too. |
| Jersey `404` and `405` (HTML). | Captured. | Identical heads; the page template is byte-exact apart from the per-process servlet hash. |
| `400` for `//` and for a stray `%`. | Captured. | Identical, bodies too. |
| `500`. | Captured. | Identical head (`500 Server Error`, `Connection: close` last); page byte-exact apart from the servlet hash. |
| `/logs` and its `HEAD`. | Captured. | Identical heads. Members equal by name and bytes (N5); the History Server deflates, the spike stores. |
| `OPTIONS`. | `200`, WADL. | `405`. Not reproduced. |
| `Accept-Encoding: gzip`. | `Content-Encoding: gzip`. | Identity. Not reproduced. |

17 of 19 heads are identical. With the servlet name set to the History
Server's, `wire_tests.blood` reproduces the captured `404` and `500` pages
byte for byte (433 and 472 bytes). Bodies are written exactly as given: the
`version` body and both Spark error bodies have the captured SHA-256, and the
`405` page differs from the captured one only in the servlet hash.

Query and path decoding were checked end to end: `?status=succeeded&status=
failed&limit=+1&q=%2Fa%26b` decodes to the four parameters in order with
`" 1"` and `"/a&b"`, and `local%2D…%2Fx` decodes to one segment. Two pipelined
requests get two answers in order.

### Large bodies without buffering

A body is either known whole or produced a piece at a time. A producer writes
about 64 KiB per step, and the server refills a client's queue only while it
holds less than 256 KiB, so memory per client is bounded however long the
answer.

| Measurement | Result |
| --- | --- |
| Body | 205,083,147 bytes of `taskList` JSON, 510,000 tasks, chunked in 3,125 chunks. |
| Correctness | SHA-256 equal to `oracle/tasklist.py`, written from Jackson's format without the Blood code. |
| Peak RSS | 2,464 KiB sampled every 20 ms; `/usr/bin/time -l` maximum resident set 2,539,520 bytes. |
| Throughput | 1.27 s, 162 MB/s, client and server on one host (not a benchmark claim). |
| Keep-alive | The same connection answered another request after the stream. |

The `/logs` ZIP streams the same way: each member is read 64 KiB at a time,
with a data descriptor carrying the CRC-32 and sizes after its bytes, so the
archive is never held whole. Python's `zipfile.testzip` accepts it, and its
member equals the fixture byte for byte. A member that cannot be read cuts the
stream with no last chunk, so a client sees a truncated answer rather than a
complete wrong one.

## 3. Capabilities and outbound connections

`caps` is `[.Env, .Stdio, .Net, .Fs, .Clock, .Process]`, each one needed:
removing any of them makes `blood check` refuse `main`. Two are broader than
`serve` needs:

- **`.Net`** admits `connect`, `send_to`, `bind` and raw sockets. There is no
  inbound-only capability.
- **`.Process`** is required only because `std.sys.Signals.Live` declares
  `needs { std.sys.Process }` for its process-global signal calls. It also
  admits running programs.

Both are taken back by forwarding layers that `main` provides around
everything it runs, `provide { InboundOnly, NoSpawn }`:

- `InboundOnly` makes `connect`, `connect_start`, `connect_finish`,
  `connect_fd`, `bind`, `socket`, `send_to`, multicast and broadcast fail
  `NotPermitted` before any system call, and refuses non-loopback `listen`.
- `NoSpawn` makes `run_status` fail and `kill` fail `EPERM`, and does not
  forward the private spawn token, so `std.sys.spawn_io` fails `Denied`.

The evidence is:

- **Tests:** `guard_tests.blood` shows `connect` to loopback and to a public
  address refused, non-blocking connect and datagram sockets refused, `run`,
  `spawn_io` and `kill` refused, and signals still opening under `NoSpawn`. A
  control test shows the same `spawn_io` succeeding without `NoSpawn`, so the
  refusal is the layer's doing.
- **Source policy:** `policy.py` fails the build if `caps` changes, if any
  dependency, grant or FFI appears, if a non-test source names an outbound,
  process, DNS, FFI, HTTP-client or wildcard-address operation, or if anything
  but `main` provides a layer. A planted `std.sys.Net.connect` is caught.
- **Sockets at run time:** `lsof` on the running server shows only
  `127.0.0.1:18181` and `[::1]:18181` listening and loopback peers.

## 4. Graceful stop

The signal watcher's descriptor sits in the same readiness queue as the
sockets, so SIGINT and SIGTERM are ordinary events. On the first signal the
server closes both listeners at once, closes idle connections, lets open
answers finish for up to 5 s, then closes the rest. The end-to-end results are:

| Case | Result |
| --- | --- |
| SIGINT, idle, ten times. | Exit 130 each time. |
| SIGTERM, idle. | Exit 143. |
| SIGTERM during a 205 MB stream. | Both listeners refuse new connections within 0.2 s; the stream completes byte-exact; exit 143. |
| SIGINT with a client that stops reading. | Cut off 5.01 s later, exit 130; the client sees no last chunk. |

The brief defines 130 for a user interrupt only. 143 for SIGTERM follows the
128 + signal convention; ADR 0005 asks for it to be recorded.

## 5. Memory and startup

These figures come from ten cold starts of the release build, with no log
loaded:

| Measurement | Result |
| --- | --- |
| Time from `exec` to the first `200` on `127.0.0.1`. | Median 4.9 ms, range 2.9 to 7.4 ms. |
| Idle RSS after one request. | Median 2,240 KiB, range 2,224 to 2,256 KiB. |
| Peak RSS streaming 205 MB. | 2.5 MiB. |

These exclude replay. In the product, time to the first answer is the replay
of the logs at startup, which the `api` work measures; the server adds about
5 ms and 2 MiB.

## The `http` package

The first-party `http` package (0.1.0 at `v0.0.26`) was read and probed
(`httpprobe/`, an `http.App` answering like the History Server). Seven gaps
matter for `serve`:

| Need | `http` 0.1.0 | Evidence |
| --- | --- | --- |
| Jetty's reason phrase for `500`. | A fixed table of RFC 9110 phrases: `500 Internal Server Error`. | Probe; `h1/response.blood` `status_line`. |
| `Connection: close` on a `500`. | A handler's `Connection` header is dropped silently and the connection stays open. | Probe. |
| Streaming keep-alive. | `Outcome.Pull` is always chunked with `Connection: close`, so every large answer ends its connection. | `server/exchange.blood`, `Outcome.Pull` and `exchange_write_pull_head`. |
| `::1`. | `listen`, `serve` and `ServeOptions.addr` take an IPv4 `u32`; one reactor serves one listener. | Probe (`::1` refused); `app/routes.blood`, `server/server.blood`. |
| Decoding like Jersey. | Path parameters arrive undecoded (`local%2D1`); `%2F` is refused with `400`; `//` and a trailing `/` are `404`. | Probe; `app/router.blood`. |
| Header order. | `Content-Type` always follows the handler's own header lines, so it cannot precede `Vary`; a `Content-Type` line among them is dropped for the `text/plain` default; HTTP/1.0 gets `Connection: close` added. | Probe. |
| Authority. | `caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler]`, plus `tls`, `tls.io`, `html` and `schedule`: an HTTPS client and TLS in the dependency closure of a program that must never dial out. | `blood pkg add http`. |

A fork patch could fix the first six, but they touch the status line, the
`Connection` handling, the streaming state machine, the listener API and the
router, which is a fork of the package's core rather than a small patch like
Blood Meridian's `bsqlite` fix. The seventh cannot be patched away. The
hand-written layer here is about 1,650 lines including the stand-in routes,
needs only `std`, and already matches every captured head that matters.

## Blood traps hit

These cost time and are worth knowing before the product work:

- **`match` copies enum payloads.** A producer held as an enum payload was
  advanced on a copy and the progress lost. `Producer` is a tagged struct.
- **A linear `std.os.Fd` cannot live in a `Map` value.** Clients and open ZIP
  members are held as raw descriptors, re-wrapped with `std.os.from_raw` and
  `into_raw` around each call, as the toolchain's `kqueue_server` example does.
- **Linear values on impossible paths.** `connect_start` returns a linear
  `TcpConnectStart`, which must be consumed even in a test where it can never
  succeed.
- **Leading-dot constructors in `try` blocks** (`.Ok(x)`, `.Some(x)`) have no
  expected type; write `Result<T, E>.Ok(x)`.
- **Field defaults must be closed values.** `Bytes.with_capacity(65536 + 1024)`
  was refused as a default.
- **Slicing a borrowed `str` and splitting it** gives `view_escapes`; clone the
  slice first.
- **Read parameters cannot be moved into a struct**; take them `move` or clone.
- **`blood lint` reports `unused_needs` on `main`** for `std.sys.Process`,
  which only the provided `NoSpawn` layer uses; removing it makes `check`
  refuse. The advisory is a false positive. The other advisory,
  `unmarked_copy` on `TaskListGen`, is deliberate: a generator must not be
  copied.
- **`std.sys.Signals.Live` needs `.Process`.** Signal handling widens the
  capability set; `NoSpawn` narrows it back.
- **There is no `std` SHA-256 helper** (only HMAC and HKDF), so tests compare
  whole bodies.
- **`http.RouteConflict` is an enum**: a struct pattern in `catch` is refused,
  and a trailing `_` arm is refused as unreachable once the set is covered.
- **Cross-linking for Linux needs a glibc sysroot.** `blood build --target
  x86_64-unknown-linux-gnu` compiles but fails at the link step on macOS.

## Open items

These are for the product slice, not blockers:

- **Linux.** The epoll and signalfd paths compile but were not linked or run.
  The first CI run on `ubuntu-24.04` decides, as for ADR 0001.
- **Resource ceilings (constitution principle V).** The spike bounds the
  request head (8 KiB, then `431`) and each client's queue (256 KiB). The
  product also needs a connection limit and an idle timeout (Jetty's default is
  30 s); the spike has neither.
- **ZIP64.** The streamed ZIP refuses members or archives over 4 GiB by cutting
  the stream. Logs that large need ZIP64.
- **The chunking threshold.** 8,192 bytes is Jersey's buffer size and agrees
  with the captures (750 bytes by length, 13,541 chunked); the differential
  harness should pin the exact boundary.
- **One thread.** A slow answer blocks every client, so the product should
  answer from the replayed store in bounded steps, as the producers here do.
