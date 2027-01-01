# HTTP contract: `serve` on the wire (slice 001c)

This contract fixes what `serve` sends for each answer. It restates ADR 0005 decision 5 and `spikes/serve/FINDINGS.md`, section 2, whose sources are History Server captures: the SP1 capture `spikes/serve/shs/heads.shs.txt` (copied unchanged to `tests/serve/shs/heads.shs.txt`), the goldens' recorded headers (`goldens/shs-4.1.4/*/responses.jsonl`, captured with `Connection: close`), and the supplementary capture `tests/serve/shs/extra.shs.txt` that task T004 makes for the cases the first two lack. Where this file and a capture disagree, the capture wins and this file is corrected. Every row was checked against T004's captures on 1 January 2027 (`tests/serve/shs/extra.shs.txt`, `limits.shs.txt`); no row is provisional.

## Requests

- **Methods**: `GET` and `HEAD` are answered; Jetty matches method names case-sensitively, so `get` is another method. `POST` gets the 405 page on a matched resource and Jersey's 404 page otherwise. Every other method, `OPTIONS` included, gets Jetty's page-less answer (captured: Jetty's error handler writes pages only for `GET`, `POST` and `HEAD`): a 405 with `Allow: GET,OPTIONS` on a matched resource, a 404 otherwise, each with `Date`, the echo, the three `X-` headers, `Allow` on a 405 and `Content-Length: 0`, or no framing header when the connection closes. `OPTIONS *` gets Jetty's 200 with `Allow: GET, HEAD, TRACE, OPTIONS` and `Content-Length: 0`. `OPTIONS` on a matched resource is a documented difference (the History Server sends a WADL document).
- **Versions**: `HTTP/1.1` and `HTTP/1.0`. `HTTP/2.0` gets the bad-message 426 `Upgrade Required`, any other version the bad-message 505 `Unknown Version`, and a request line without a version the 505 `HTTP/0.9 not supported`. HTTP/1.1 without `Host` gets the bad-message 400 `No Host`, and a second `Host` `Duplicate Host Header`. Lines may end in CRLF or a bare LF; empty lines before a request are skipped; an absolute-form target is reduced to its path. Malformed lines get the bad-message 400 with Jetty's reason: `Illegal character SPACE=' '`, `Illegal character HTAB=0x9`, `Illegal character LF=\n` (a header line without a colon), `Illegal character CNTL=0x..` (a control byte in the target or a header), `Line Folding not supported` (a line starting with a space, tab or colon), `Invalid Content-Length Value`, `Multiple Content-Lengths` and `Bad Transfer-Encoding, chunked not last` (all captured in `tests/serve/shs/extra.shs.txt` and `limits.shs.txt`).
- **Head size**: Jetty's `requestHeaderSize` of 8,192 bytes, counted as Jetty counts: a cached method (`GET`, `HEAD`, `POST`, `PUT`, `OPTIONS`, `DELETE`, `TRACE`, `CONNECT`, `MOVE`, `PROXY`, `PRI`) and its space are not counted, nor is the space after any other method; of a known version and its line end, 4 bytes are counted; every other byte is. So a `GET` head with CRLF line ends may be 8,202 bytes long, blank line included (bisected in `limits.shs.txt`). An overflow within the target or the space after it is the bad-message 414 `URI Too Long`; elsewhere the bad-message 431 `Request Header Fields Too Large`. The connection then closes.
- **Target**: passed unchanged to the engine's target decoder (engine need N4). A bad-message outcome (`//` gives `Ambiguous URI empty segment`, a malformed `%` gives `Bad Request`) becomes the bad-message 400. A target without the `/api/v1` prefix gets Jersey's 404 page; the History Server serves UI pages there, which is a documented difference.
- **Large answers**: the engine marks each answer's working set `Small` (at most 73,728 bytes) or `Large` (a parameter-dependent ordering or `/logs`, up to 4,268,032 bytes and, for `/logs`, one open descriptor). At most 16 `Large` answers are produced at once; `Small` answers never wait. A further `Large` request waits, with its idle timer stopped, until a slot frees; if none frees within 30 seconds, the connection closes without an answer. After a stop signal, waiting requests are closed at once.
- **Bodies**: never parsed. A `Content-Length` body is discarded, byte for byte and unread, before the next request, and the connection stays open, as Jetty consumes a body the resource ignores (captured: a 10-byte, a 1 MiB and a `HEAD` body). A chunked body, and a body held back for `Expect: 100-continue`, are not read: the answer carries `Connection: close` as its last header (as captured for the `Expect` case) and the connection closes with the lingering close below. Documented difference: the History Server reads a chunked body and keeps the connection open.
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

[`Connection`] is written once, immediately after `Date`, only when the client sent the header: a `close` token, in any case, is echoed as `Connection: close`; an HTTP/1.0 client's `keep-alive` token as `Connection: keep-alive`, even beside `close` and even when the body is close-delimited (captured). A plain HTTP/1.0 request without the header gets no `Connection` header, although its connection closes. An HTTP/1.1 `Connection: keep-alive` is not echoed. A 500 carries `Connection: close` as its last header on HTTP/1.1 when the client did not send `close`; on HTTP/1.0 it carries no last one, and an HTTP/1.0 keep-alive client gets the echo `Connection: ` with an empty value (captured).

## Bodies

- **Engine bodies** (`Resource`, `Logs`, `SparkText`): exactly the engine's bytes, always from a producer (engine need N7).
- **Jetty error page**: the template captured in `heads.shs.txt`, sent as ISO-8859-1 bytes (a character above U+00FF becomes `?`), with `URI` the raw request path, percent-encoding kept, HTML-escaped as Jetty escapes it (`&amp;`, `&lt;`, `&gt;`, `&quot;`, `&apos;`), `STATUS` the code, and `SERVLET` fixed at `org.glassfish.jersey.servlet.ServletContainer-00000000` (ADR 0005 decision 5; the History Server's hash differs per process, N3 and N4). `MESSAGE` and the title's text are `Not Found` for 404, `Method Not Allowed` for 405, and `Request failed.` for 500, as captured; the engine's plain explanation of a 500 is not shown.
- **Bad message**: `<h1>Bad Message <status></h1><pre>reason: <reason></pre>`, the reason written unescaped, as captured for 400, 414, 426, 431 and 505.

## Framing

| Case | Framing |
| --- | --- |
| Body of at most 8,192 bytes, any version. | `Content-Length`. |
| HTTP/1.1, body that passes 8,192 bytes, client did not send `Connection: close`. | `Transfer-Encoding: chunked`, one chunk per producer step, a last chunk `0\r\n\r\n` when the producer ends. |
| HTTP/1.1 with `Connection: close`, or HTTP/1.0, body that passes 8,192 bytes. | Close-delimited: no framing header; the connection closes after the body. |
| `HEAD`. | The head `GET` would get, without `Vary`: a small body's `Content-Length` (a Jetty page's length included), or `Content-Length: 0` where `GET` would be chunked or close-delimited (captured). No body. |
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
