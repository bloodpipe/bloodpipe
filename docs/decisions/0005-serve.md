# 0005: `serve` on a hand-written loopback HTTP/1.1 layer

- **Status:** accepted, 30 December 2026.
- **Date:** 2026-12-30.
- **Brief:** the accepted change of 30 December 2026 adding `bloodpipe api` and `bloodpipe serve`; sections 2, 5, 13 and 14.
- **Constitution:** 1.1.0, principle I (the `serve` exception), II, V and VII.
- **Evidence:** [`spikes/serve/FINDINGS.md`](../../spikes/serve/FINDINGS.md), the spike's 34 tests, `spikes/serve/e2e.py`, `spikes/serve/policy.py`, and the History Server capture in `spikes/serve/shs/heads.shs.txt`.

## Context

`bloodpipe serve PATH... [--port N]` answers the Spark History Server REST API
over HTTP so that existing clients work unchanged. Constitution principle I
allows it to listen on loopback only, in the foreground, read-only, and
forbids a non-loopback bind, outbound connections, background running and
subprocesses. Its Check requires a test that `serve` refuses a non-loopback
bind. `docs/shs-compatibility.md` makes status codes and error answers part of
the contract, and principle V requires an explicit ceiling on every growing
structure.

Two questions decide the design:

1. Can Blood 0.0.26 give byte-level control of the response: status line,
   header set and order, framing, `HEAD`, keep-alive, decoding, and bodies far
   larger than memory?
2. Can the program prove it never dials out or runs a program, when the
   capabilities it needs (`.Net`, and `.Process` for signals) admit both?

The first-party `http` package was the obvious base. Blood Meridian uses it
and recorded gaps in it.

## Decision

1. **Write the HTTP/1.1 layer by hand on `std`.** Use `std.sys.Net` for
   sockets, `std.sys.Poll` for one readiness queue (kqueue on macOS, epoll on
   Linux) and `std.sys.Signals` for SIGINT and SIGTERM, on one thread. Do not
   depend on the `http` package (see [Alternatives](#alternatives-considered)).
2. **Listen on loopback only.** By default, listen on `127.0.0.1:18080` and
   `[::1]:18080` (`IPV6_V6ONLY`). If `::1` is unavailable, continue on IPv4
   alone. A listener takes a `LoopbackAddr`, whose only constructor accepts
   `127.0.0.0/8` and `::1` and refuses everything else, including
   `::ffff:127.0.0.1` and host names, with a typed error before any socket
   exists. The refusal exits 2.
3. **Expose `--bind ADDR`, loopback literals only (needs an accepted change).**
   The brief's synopsis has `--port` alone. A repeatable `--bind` that accepts
   only `127.0.0.1` (or any `127.0.0.0/8` address) and `::1` lets a user choose
   one family, and it puts the constitution's refusal test at the command line
   rather than only on an internal function. Without the accepted change, keep
   the fixed pair and test the refusal on the internal constructor.
4. **Take back what the capabilities over-grant.** Set `caps` to
   `[.Env, .Stdio, .Net, .Fs, .Clock, .Process]`; each is required.
   `main` provides two forwarding layers around everything it runs:
   - `InboundOnly` (`std.sys.Net`) fails `connect`, `connect_start`,
     `connect_finish`, `connect_fd`, `bind`, `socket`, `send_to`, multicast and
     broadcast before any system call, and refuses non-loopback `listen`.
   - `NoSpawn` (`std.sys.Process`) fails `run_status` and `kill`, and does not
     forward the private spawn token, so every `std.sys.spawn*` fails `Denied`.
   A source-policy check (`spikes/serve/policy.py`, to move into CI) fails the
   build if `caps` change, a dependency, grant or FFI appears, a non-test
   source names an outbound, process, DNS, HTTP-client or wildcard-address
   operation, or anything but `main` provides a layer.
5. **Match the History Server's wire behaviour, as captured.** The details are
   in the findings; in short:
   - Four header sets, one for each layer that answers in the History Server:
     a Jersey resource, a Spark `text/plain` error, a Jetty HTML error page,
     and Jetty's bad-message `400`.
   - Jetty's reason phrases, including `500 Server Error`.
   - `Content-Length` for a body of up to 8,192 bytes (Jersey's buffer), chunked
     above it, and close-delimited on HTTP/1.0. `HEAD` repeats a small body's
     length, sends `Content-Length: 0` for a chunked one, and drops `Vary`.
   - HTTP/1.1 keep-alive, including after a streamed body. HTTP/1.0 keep-alive
     only when asked, echoed after `Date`. A client's `Connection: close` is
     echoed. A `500` and a bad-message `400` close.
   - Percent-decoding per path segment, with `%2F` kept inside its segment.
     `//` and a malformed `%` get Jetty's `400` reasons, and a trailing `/` is
     ignored. In the query, `+` is a space and repeated parameters are kept in
     order.
   - Jetty's HTML error page byte for byte, with the servlet name fixed at
     `org.glassfish.jersey.servlet.ServletContainer-00000000`. The History
     Server's name carries a per-process hash, which parity normalisations N3
     and N4 already ignore. A fixed name keeps `serve`'s output repeatable.
6. **Stream large bodies through bounded producers.** A producer appends about
   64 KiB per step, and a client's send queue is refilled only below 256 KiB.
   `/logs` is a ZIP streamed member by member, with data descriptors, so no
   archive or log is held whole. A producer that fails cuts the stream with no
   last chunk, so the client sees a truncated answer, never a wrong one.
7. **Stop gracefully in the foreground.** On the first SIGINT or SIGTERM, close
   both listeners, close idle connections, give open answers 5 s to finish,
   then close the rest. Exit 130 after SIGINT (brief section 5). Exit 143 after
   SIGTERM, which needs an accepted change adding it to the section 5 table;
   until then, 130 for both is the fallback.
8. **Leave three things unreproduced, and document them in
   `docs/shs-compatibility.md`:**
   - **`Accept-Encoding: gzip`:** `serve` answers identity, which HTTP always
     allows. The History Server compresses larger bodies.
   - **`OPTIONS`:** `serve` answers `405`. The History Server answers `200`
     with a generated WADL document.
   - **The servlet hash** in Jetty error pages (decision 5).
9. **Set these resource ceilings, as principle V requires:**
   - An 8 KiB request head (then `431`).
   - A 256 KiB send queue per client.
   - A connection limit and an idle timeout (Jetty's default is 30 s), which
     the spike lacks and the slice must add with tests that reach them.
   Request bodies are never read; a request with one is answered and its
   connection closed.

## Evidence

All of this was measured on an Apple M2 with macOS 27.2.1 and Blood 0.0.26,
under `nice` on a shared machine. The History Server was the pinned image
(`sha256:847f91f8…6c432c7`), one container, `--memory 3g`, `--network none`,
with no bind mounts.

| Question | Result |
| --- | --- |
| Typed refusal before binding. | `0.0.0.0`, `::`, `192.168.1.10`, `::ffff:127.0.0.1` and `localhost` each exit 2; nothing listens. Unit tests cover `LoopbackAddr` and `InboundOnly.listen`. |
| Head parity. | 17 of 19 compared heads identical to the History Server's, apart from the `Date` value; the two differences are decision 8. |
| Body parity. | `version`, both Spark error bodies and both bad-message pages equal the captured bytes; the `404` and `500` pages are byte-exact given the servlet name. |
| Large body. | 205,083,147 bytes streamed with a 2.5 MiB peak RSS, SHA-256 equal to an independent Python writer, and the connection kept alive. |
| `/logs`. | Members equal to the fixture and to the History Server's ZIP by name and bytes (N5). |
| No outbound, no subprocess. | Guard tests (with a control showing `spawn_io` works without `NoSpawn`), the source policy (a planted `connect` is caught), and `lsof` showing only loopback sockets. |
| Stop. | SIGINT 130, SIGTERM 143; listeners closed within 0.2 s; an in-flight 205 MB stream completes; a stalled client is cut at 5.01 s. |
| Startup and footprint. | 4.9 ms median from `exec` to the first answer (2.9 to 7.4 ms, ten cold starts); 2.2 MiB idle RSS; 553,064-byte binary linking only `libSystem`. |

## Consequences

- **No new dependency.** `serve` needs only `std`, so the HTTPS client, TLS and
  their authority never enter the product, and there is nothing to fork.
- **Bloodpipe owns its HTTP parsing.** The parser is strict and small: it
  answers `GET` and `HEAD`, gives every other method a `405`, reads no request
  bodies, and has no `Expect: 100-continue` or HTTP/2. It must be fuzzed with
  the other input parsers (brief section 15).
- **One thread.** A slow answer delays every client. Answers must come from the
  replayed store in bounded steps, as the spike's producers do. Replay itself
  happens before the first answer, so startup time is the replay's.
- **Linux is unproved.** The epoll and signalfd paths compile for
  `x86_64-unknown-linux-gnu` but were not linked or run. The first
  `ubuntu-24.04` CI run decides, as in ADR 0001.
- **ZIP64 is needed** for logs over 4 GiB; the spike cuts such a stream.
- **Document changes are needed before the slice.** Accepted changes in
  `docs/brief.md` for `--bind` (decision 3) and exit 143 (decision 7), and
  `docs/shs-compatibility.md` entries for decision 8 and for the
  chunking threshold, which the differential harness should pin exactly.
- **The guards are a Blood idiom, not a capability.** They hold because
  `main` provides them and the policy check stops anything from providing the
  raw layers again. A future Blood capability for inbound-only networking, or
  a signals capability separate from `.Process`, would let `caps` say this
  directly.

## Alternatives considered

- **The `http` package as it is.** A probe answering like the History Server
  showed seven gaps:
  - `500 Internal Server Error` is fixed.
  - A handler's `Connection: close` is dropped silently.
  - Every streamed (`Outcome.Pull`) answer is chunked with `Connection: close`,
    so large answers end their connections.
  - Listeners are IPv4 only, one per reactor.
  - Path parameters arrive undecoded, and `%2F` is refused.
  - `Content-Type` cannot precede custom headers.
  - The package needs `.Random` and `.Scheduler` and brings TLS and an HTTPS
    client into a program that must never dial out.
- **A fork patch of `http`, as Blood Meridian did for `bsqlite`.** The first
  six gaps sit in the status line, connection handling, streaming state
  machine, listener API and router: a fork of the package's core, not a small
  patch, carried against upstream changes. The seventh cannot be patched away.
- **`http` plus the guard layers.** The guards would block outbound calls at
  run time, but the dependency closure and caps would still contain a client,
  and the six wire gaps would remain.
