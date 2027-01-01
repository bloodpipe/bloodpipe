"""A raw HTTP/1.x client that records every response byte for byte.

Python 3 standard library only. It runs on the host against `serve` and,
piped into `python3 -`, inside the pinned History Server container (whose
image has Python), so both sides are asked exactly the same bytes
(slice 001c, research R9; tests/serve/capture_extra.py). Ported from
spikes/serve/shs/rawget.py and e2e.py.

A case is a dict:

- `label`: a name printed after `===`.
- `conn`: a list of requests sent down one connection, in order. Each is
  `{"raw": bytes or "b64:...", "method": "GET"}`, optionally with
  `"sleep_before": seconds`, `"after": bytes` (sent once the head is answered),
  `"no_response": true` (send only, wait for nothing) or `"pipeline": true`
  (sent together with the next request before any answer is read).
- `observe`: seconds to wait after the last answer for the server to close
  (default 1).
- `kind`: `"exchange"` (default), `"idle"` (connect, send `raw` if any, and
  time how long the server takes to close or answer, up to `limit` seconds),
  or `"bisect"` (find the largest padding the server answers 200, see
  `bisect_case`).

As a program, it reads a JSON list of cases on stdin (bytes as `b64:...`)
and prints each result in the layout of heads.shs.txt.
"""

import base64
import hashlib
import json
import socket
import sys
import time


def as_bytes(v):
    if isinstance(v, bytes):
        return v
    if isinstance(v, str) and v.startswith("b64:"):
        return base64.b64decode(v[4:])
    return v.encode("latin-1")


def header(head, name):
    """The first value of header `name` (lower-case bytes) in a response head."""
    for line in head.split(b"\r\n")[1:]:
        if b":" in line:
            k, v = line.split(b":", 1)
            if k.strip().lower() == name:
                return v.strip()
    return None


def read_head(sock, buf):
    while b"\r\n\r\n" not in buf:
        try:
            chunk = sock.recv(65536)
        except (ConnectionResetError, socket.timeout):
            return None, buf
        if not chunk:
            return None, buf
        buf += chunk
    head, rest = buf.split(b"\r\n\r\n", 1)
    return head + b"\r\n\r\n", rest


def read_body(sock, head, rest, method, sink):
    """Reads one body; returns (leftover, framing). Body bytes go to sink(bytes)."""
    status = int(head.split(b" ")[1])
    if method == "HEAD" or status in (204, 304) or 100 <= status < 200:
        return rest, "none"
    te = header(head, b"transfer-encoding")
    cl = header(head, b"content-length")

    def recv():
        try:
            return sock.recv(1 << 20)
        except (ConnectionResetError, socket.timeout):
            return b""

    if te and te.lower() == b"chunked":
        chunks = 0
        while True:
            while b"\r\n" not in rest:
                more = recv()
                if not more:
                    return b"", "chunked, cut short after %d chunks" % chunks
                rest += more
            size_line, rest = rest.split(b"\r\n", 1)
            try:
                size = int(size_line.split(b";")[0], 16)
            except ValueError:
                return b"", "chunked, bad chunk size %r" % size_line[:40]
            while len(rest) < size + 2:
                more = recv()
                if not more:
                    sink(rest[:size])
                    return b"", "chunked, cut short inside chunk %d" % (chunks + 1)
                rest += more
            if rest[size:size + 2] != b"\r\n":
                return b"", "chunked, chunk %d not followed by CRLF" % (chunks + 1)
            if size == 0:
                return rest[2:], "chunked (%d chunks)" % chunks
            sink(rest[:size])
            rest = rest[size + 2:]
            chunks += 1
    if cl is not None:
        n = int(cl)
        got = 0
        while got < n:
            if not rest:
                rest = recv()
                if not rest:
                    return b"", "content-length, cut short"
            take = rest[: n - got]
            sink(take)
            got += len(take)
            rest = rest[len(take):]
        return rest, "content-length"
    if rest:
        sink(rest)
    while True:
        more = recv()
        if not more:
            break
        sink(more)
    return b"", "close-delimited"


def connect(host, port, timeout):
    fam = socket.AF_INET6 if ":" in host else socket.AF_INET
    s = socket.socket(fam, socket.SOCK_STREAM)
    s.settimeout(timeout)
    s.connect((host, port))
    return s


def after_state(sock, wait):
    """What the server does with the connection within `wait` seconds."""
    if wait <= 0:
        return "not observed"
    sock.settimeout(wait)
    try:
        tail = sock.recv(1)
        return "closed by server" if tail == b"" else "unexpected bytes"
    except socket.timeout:
        return "still open after %g s" % wait
    except ConnectionResetError:
        return "reset by server"


def exchange(host, port, conn, observe=1.0, timeout=120, keep_prefix=4096, sink=None):
    """Sends each request of `conn` on one connection and reads its answer.

    Returns (results, after). Each result has `label` (the request line),
    `head` (bytes or None), `framing`, `length`, `sha256`, `ctype` and the
    first `keep_prefix` body bytes as `prefix`. `sink`, if given, receives
    every body byte as well.
    """
    sock = connect(host, port, timeout)
    buf = b""
    out = []
    pending = b""
    try:
        for req in conn:
            raw = as_bytes(req["raw"])
            if req.get("sleep_before"):
                time.sleep(req["sleep_before"])
            if req.get("pipeline"):
                pending += raw
                continue
            try:
                sock.sendall(pending + raw)
            except (BrokenPipeError, ConnectionResetError):
                out.append({"label": first_line(raw), "head": None})
                break
            pending = b""
            if req.get("no_response"):
                continue
            for r in expected_answers(conn, req):
                head, rest = read_head(sock, buf)
                res = {"label": first_line(r), "head": head}
                out.append(res)
                if head is None:
                    break
                h = hashlib.sha256()
                n = [0]
                prefix = bytearray()

                def feed(b, h=h, n=n, prefix=prefix):
                    h.update(b)
                    n[0] += len(b)
                    if len(prefix) < keep_prefix:
                        prefix.extend(b[: keep_prefix - len(prefix)])
                    if sink:
                        sink(b)

                method = (r.split(b" ", 1)[0]).decode("latin-1")
                buf, framing = read_body(sock, head, rest, method, feed)
                res.update({"framing": framing, "length": n[0], "sha256": h.hexdigest(),
                            "ctype": (header(head, b"content-type") or b"").lower(), "prefix": bytes(prefix)})
                if req.get("after"):
                    try:
                        sock.sendall(as_bytes(req["after"]))
                    except (BrokenPipeError, ConnectionResetError):
                        pass
            if out and out[-1]["head"] is None:
                break
        after = after_state(sock, observe)
    finally:
        sock.close()
    return out, after


def expected_answers(conn, req):
    """The raw requests whose answers follow `req`: any pipelined ones queued before it, then it."""
    i = conn.index(req)
    j = i
    while j > 0 and conn[j - 1].get("pipeline"):
        j -= 1
    return [as_bytes(conn[k]["raw"]) for k in range(j, i + 1)]


def first_line(raw):
    line = raw.split(b"\r\n", 1)[0].split(b"\n", 1)[0]
    if len(line) > 120:
        line = line[:100] + b"...(%d bytes)" % len(line)
    return line.decode("latin-1").encode("unicode_escape").decode("ascii")


def idle_case(host, port, raw, limit):
    """Connects, sends `raw` (possibly empty) and times the server's reaction."""
    sock = connect(host, port, limit + 5)
    t0 = time.monotonic()
    if raw:
        sock.sendall(raw)
    sock.settimeout(limit)
    got = b""
    try:
        while True:
            b = sock.recv(65536)
            if not b:
                outcome = "closed by server"
                break
            got += b
    except socket.timeout:
        outcome = "still open after %g s" % limit
    except ConnectionResetError:
        outcome = "reset by server"
    dt = time.monotonic() - t0
    sock.close()
    return outcome, dt, got


def bisect_case(host, port, make, lo, hi, over=(414, 431)):
    """The largest n in [lo, hi] for which make(n) (raw bytes) is not answered
    with a status in `over` (an oversized head).

    Assumes lo passes and hi does not. Returns (n, status_at_n_plus_1, head_at_n_plus_1).
    """
    def status(n):
        res, _ = exchange(host, port, [{"raw": make(n)}], observe=0.05)
        if not res or res[0]["head"] is None:
            return None, None
        h = res[0]["head"]
        return int(h.split(b" ")[1]), h
    def ok(n):
        st = status(n)[0]
        return st is not None and st not in over
    assert ok(lo), "bisect: low end refused"
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if ok(mid):
            lo = mid
        else:
            hi = mid
    st, h = status(lo + 1)
    return lo, st, h


def show(results, after):
    lines = []
    for r in results:
        lines.append("=== " + r["label"])
        if r["head"] is None:
            lines.append("(connection closed before a response)")
            continue
        lines.append(r["head"].decode("latin-1").replace("\r\n", "\\r\\n\n").rstrip("\n"))
        lines.append("--- body: %s, %d bytes, sha256 %s" % (r["framing"], r["length"], r["sha256"]))
        p = r["prefix"]
        if p:
            if (b"text/html" in r["ctype"] or not r["ctype"]) and r["length"] < 4096:
                lines.append("--- body: %r" % p)
            elif b"json" in r["ctype"] or b"text" in r["ctype"]:
                lines.append("--- first bytes: %r" % p[:160])
    lines.append("--- after last response: %s" % after)
    return "\n".join(lines) + "\n"


def run_case(host, port, case):
    kind = case.get("kind", "exchange")
    title = "### " + case["label"] + "\n"
    if kind == "idle":
        outcome, dt, got = idle_case(host, port, as_bytes(case.get("raw", b"")), case.get("limit", 20))
        text = "=== %s\n--- outcome: %s after %.1f s\n--- received %d bytes: %r\n" % (
            first_line(as_bytes(case.get("raw", b""))) or "(nothing sent)", outcome, dt, len(got), got[:600])
        return title + text
    if kind == "bisect":
        make = BISECTS[case["make"]]
        n, st, h = bisect_case(host, port, lambda k: make(k, case), case["lo"], case["hi"],
                               tuple(case.get("over", (414, 431))))
        text = "=== bisect %s\n--- largest not refused as oversized: %d bytes (%s)\n--- at %d bytes: status %s\n%s\n" % (
            case["make"], n, case["measure"], n + 1, st,
            (h or b"").decode("latin-1").replace("\r\n", "\\r\\n\n").rstrip("\n"))
        return title + text
    results, after = exchange(host, port, case["conn"], observe=case.get("observe", 1.0))
    return title + show(results, after)


def head_of_size(n, case):
    """A request of case["path"] whose whole head, blank line included, is n
    bytes, padded in a last X-Pad header; case may set `method`, `version`,
    `eol` and `extra` (header lines placed before the padding)."""
    eol = case.get("eol", "\r\n")
    base = "%s %s %s%sHost: %s%s" % (case.get("method", "GET"), case["path"], case.get("version", "HTTP/1.1"),
                                     eol, case["host"], eol)
    base += "".join(h + eol for h in case.get("extra", []))
    base += "X-Pad: "
    pad = n - len(base) - 2 * len(eol)
    return (base + "a" * max(pad, 0) + eol + eol).encode("ascii")


def line_of_size(n, case):
    """A request whose request line, line end excluded, is n bytes, padded in
    the query; case may set `eol`, `method` and `version`."""
    eol = case.get("eol", "\r\n")
    base = "%s %s?pad=" % (case.get("method", "GET"), case["path"])
    tail = " " + case.get("version", "HTTP/1.1")
    pad = n - len(base) - len(tail)
    return (base + "a" * max(pad, 0) + tail + eol + "Host: %s" % case["host"] + eol + eol).encode("ascii")


BISECTS = {"head": head_of_size, "request-line": line_of_size}


def main():
    host, port = sys.argv[1], int(sys.argv[2])
    cases = json.load(sys.stdin)
    for case in cases:
        sys.stdout.write(run_case(host, port, case) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
