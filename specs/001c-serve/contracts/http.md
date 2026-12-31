# HTTP contract: `serve` on the wire (slice 001c)

This contract fixes what `serve` sends for each answer. It restates ADR 0005 decision 5 and `spikes/serve/FINDINGS.md`, section 2, whose sources are History Server captures: the SP1 capture `spikes/serve/shs/heads.shs.txt` (copied unchanged to `tests/serve/shs/heads.shs.txt`), the goldens' recorded headers (`goldens/shs-4.1.4/*/responses.jsonl`, captured with `Connection: close`), and the supplementary capture `tests/serve/shs/extra.shs.txt` that task T004 makes for the cases the first two lack. Where this file and a capture disagree, the capture wins and this file is corrected. Rows marked **provisional** state the spike's behaviour until T004's capture confirms or corrects them; their tests are written against the capture, never against this text.

## Requests

- **Methods**: `GET` and `HEAD` are answered. Every other method, `OPTIONS` included, gets the 405 page if the engine matches the target to a resource, and Jersey's 404 page otherwise, because Jersey matches the resource before the method (**provisional** for the unmatched case).
- **Versions**: `HTTP/1.1` and `HTTP/1.0`. Any other version gets the bad-message 400 with reason `Unknown Version` (**provisional**); a malformed request line or header line gets the bad-message 400 with Jetty's reason (**provisional**).
- **Head size**: at most 8,192 bytes up to and including the blank line. Beyond that, the oversized-head answer: ADR 0005 decision 9 fixes 431 for oversized header fields; the status for an oversized request line (Jetty answers 414 there), the page text and the exact boundary are taken from T004's capture (**provisional**). The connection then closes.
- **Target**: passed unchanged to the engine's target decoder (engine need N4). A bad-message outcome (`//` gives `Ambiguous URI empty segment`, a malformed `%` gives `Bad Request`) becomes the bad-message 400. A target without the `/api/v1` prefix gets Jersey's 404 page; the History Server serves UI pages there, which is a documented difference.
- **Large answers**: the engine marks each answer's working set `Small` (at most 73,728 bytes) or `Large` (a parameter-dependent ordering or `/logs`, up to 4,268,032 bytes and, for `/logs`, one open descriptor). At most 16 `Large` answers are produced at once; `Small` answers never wait. A further `Large` request waits, with its idle timer stopped, until a slot frees; if none frees within 30 seconds, the connection closes without an answer. After a stop signal, waiting requests are closed at once.
- **Bodies**: never parsed. A request with `Content-Length` above 0 or with `Transfer-Encoding` is answered, then closed with the lingering close below (**provisional**: the History Server reads the body).
- **Pipelining**: requests on one connection are answered in order, one at a time.

## Answer kinds and header sets

Every head is `HTTP/1.1 <status> <reason>`, for HTTP/1.0 requests too, as Jetty answers them in the capture, followed by the headers below in this order, each ending in CRLF. `Date` is `Date: <RFC 1123 GMT>`. Reason phrases are Jetty's: `200 OK`, `400 Bad Request`, `404 Not Found`, `405 Method Not Allowed`, `431 Request Header Fields Too Large`, `500 Server Error`, `503 Service Unavailable`.

| Kind (engine answer or `serve` case) | Headers after the status line, in order |
| --- | --- |
| Resource, JSON (engine `Resource`). | `Date`, [`Connection`], `Cache-Control: no-cache, no-store, must-revalidate`, `X-Frame-Options: SAMEORIGIN`, `X-XSS-Protection: 1; mode=block`, `X-Content-Type-Options: nosniff`, `Content-Type: application/json`, `Vary: Accept-Encoding` (not on `HEAD`), then the framing header if any. |
| Resource, `/logs` ZIP (engine `Logs { file_name }`). | As JSON, with `Content-Disposition: attachment; filename=<file_name>` before `Content-Type: application/octet-stream`. |
| Spark error, `text/plain` (engine `SparkText`: 400, 404, 503). | `Date`, [`Connection`], `Cache-Control: no-cache, no-store, must-revalidate`, the three `X-` headers, `Content-Type: text/plain`, `Content-Length`. No `Vary`. |
| Jetty error page (engine `JerseyNotFound`, engine `ServerError`, and `serve`'s 405). | `Date`, [`Connection`], the three `X-` headers, `Allow: GET,OPTIONS` (405 only), `Cache-Control: must-revalidate,no-cache,no-store`, `Content-Type: text/html;charset=iso-8859-1`, `Content-Length`, then `Connection: close` last on a 500 when the client did not send `Connection: close`. |
| Jetty bad message (`decode_target`'s `Bad`, and `serve`'s malformed request and oversized head). | `Content-Type: text/html;charset=iso-8859-1`, `Content-Length`, `Connection: close`. No `Date`. |

[`Connection`] is written once, immediately after `Date`, only when the client sent the header: `Connection: close` is echoed as `Connection: close`, and an HTTP/1.0 client's `Connection: keep-alive` as `Connection: keep-alive`. A plain HTTP/1.0 request without the header gets no `Connection` header, although its connection closes. A 500 answered to an HTTP/1.0 client that sent `keep-alive` is taken from T004's capture (**provisional**: the echo after `Date` and `Connection: close` last). A 500 answered to a client that sent `Connection: close` carries that one header after `Date` and no second one, as the goldens show.

## Bodies

- **Engine bodies** (`Resource`, `Logs`, `SparkText`): exactly the engine's bytes, always from a producer (engine need N7).
- **Jetty error page**: the template captured in `heads.shs.txt`, with `URI` the raw request path HTML-escaped as Jetty escapes it, `STATUS` the code, and `SERVLET` fixed at `org.glassfish.jersey.servlet.ServletContainer-00000000` (ADR 0005 decision 5; the History Server's hash differs per process, N3 and N4). `MESSAGE` and the title's text are `Not Found` for 404, `Method Not Allowed` for 405, and `Request failed.` for 500, as captured; the engine's plain explanation of a 500 is not shown.
- **Bad message**: `<h1>Bad Message 400</h1><pre>reason: <reason></pre>` as captured; the oversized-head page is taken from T004's capture.

## Framing

| Case | Framing |
| --- | --- |
| Body of at most 8,192 bytes, any version. | `Content-Length`. |
| HTTP/1.1, body that passes 8,192 bytes, client did not send `Connection: close`. | `Transfer-Encoding: chunked`, one chunk per producer step, a last chunk `0\r\n\r\n` when the producer ends. |
| HTTP/1.1 with `Connection: close`, or HTTP/1.0, body that passes 8,192 bytes. | Close-delimited: no framing header; the connection closes after the body. |
| `HEAD`. | The head `GET` would get, without `Vary`: a small body's `Content-Length`, or `Content-Length: 0` where `GET` would be chunked (captured) or close-delimited (**provisional**). No body. |
| A producer that fails before its first byte (an engine `Answer.internal_error()`, or a `/logs` whose first file fails its reopen check), found by the probe before any head is sent. | No head at all: the connection closes. The History Server has no such case; `api` gives no stdout and exit 3 or 1 for the same answer, and a client sees no answer rather than a wrong one. |
| A producer that fails after the head. | No further bytes and no last chunk; the connection closes (for a close-delimited body the client sees a short body, which only the absent last chunk can signal on HTTP/1.1, so clients that need certainty use keep-alive). |

The exact boundary (8,192 bytes with `Content-Length`, 8,193 framed otherwise) is confirmed by T004's capture of bodies of exactly those sizes.

## Connections

- HTTP/1.1 stays open after an answer, including a chunked one, with no `Connection` header, unless the client sent `Connection: close`.
- HTTP/1.0 closes after the answer unless the client sent `Connection: keep-alive` and the body was framed by `Content-Length`.
- A 500, a bad-message 400, an oversized head and a request with a body close the connection after the answer.
- **Lingering close**: whenever `serve` closes after an answer, it first shuts down its sending side, then discards at most 64 KiB of further input for at most 2 seconds, then closes, so that unread client bytes do not reset the connection before the client reads the answer.
- At most 128 connections; at the limit no new connection is accepted until one closes. If `accept` fails for lack of descriptors (`EMFILE`, `ENFILE`), accepting pauses until a connection closes or 1 second passes; an aborted connection (`ECONNABORTED`) is skipped.
- A connection with no byte read or written for 8 seconds is closed.
- After a stop signal, listeners close at once, idle connections close, open answers get 5 seconds, then every connection closes.

## Documented differences from the History Server

Listed in `docs/shs-compatibility.md`, "HTTP-level differences in `serve`": no `gzip` (identity always); `OPTIONS` gets 405 rather than a WADL document; the servlet name is fixed; `Date` differs by definition. Also listed there: paths outside `/api/v1` get 404 rather than UI pages; request bodies are discarded rather than read; and a `Large` request that waits 30 seconds for a slot is closed unanswered, where the History Server's connector would queue it.
