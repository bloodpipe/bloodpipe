"""Send raw HTTP/1.x requests and print each response head byte for byte.

Usage: python3 rawget.py HOST PORT [APP=id] [BAD=id] SPEC-or-FILE-TEXT...

Each SPEC is METHOD:PATH or METHOD:PATH@VERSION, optionally followed by
#Header: value^Header: value for extra request headers; several SPECs joined
with '||' go down one connection, to show keep-alive. An argument holding
several lines (a whole requests.txt) is split into SPECs, with {APP}, {ID},
{BAD} and {A} filled in. Bodies are not printed whole: the script prints their
framing, length and SHA-256, the first 160 bytes of JSON or text, and HTML
error pages whole. Runs inside the History Server container (python3 is in the
image) or against Bloodpipe on the host. Standard library only.
"""

import hashlib
import socket
import sys


def read_head(sock, buf):
    while b"\r\n\r\n" not in buf:
        chunk = sock.recv(65536)
        if not chunk:
            return None, buf
        buf += chunk
    head, rest = buf.split(b"\r\n\r\n", 1)
    return head + b"\r\n\r\n", rest


def header(head, name):
    for line in head.split(b"\r\n")[1:]:
        if b":" in line:
            k, v = line.split(b":", 1)
            if k.strip().lower() == name:
                return v.strip()
    return None


def read_body(sock, head, rest, method, sink=None):
    """Returns (body, leftover, framing). With `sink`, body bytes go to sink(bytes) and the
    returned body is empty, so a 200 MB answer is never held."""
    status = int(head.split(b" ")[1])
    keep = [] if sink is None else None

    def put(b):
        if sink is None:
            keep.append(b)
        else:
            sink(b)

    def done(framing):
        return (b"".join(keep) if keep is not None else b""), rest, framing

    if method == "HEAD" or status in (204, 304) or 100 <= status < 200:
        return b"", rest, "none"
    te = header(head, b"transfer-encoding")
    cl = header(head, b"content-length")
    if te and te.lower() == b"chunked":
        chunks = 0
        while True:
            while b"\r\n" not in rest:
                more = sock.recv(1 << 20)
                if not more:
                    return done("chunked, cut short after %d chunks" % chunks)
                rest += more
            size_line, rest = rest.split(b"\r\n", 1)
            size = int(size_line.split(b";")[0], 16)
            while len(rest) < size + 2:
                more = sock.recv(1 << 20)
                if not more:
                    put(rest[:size])
                    rest = b""
                    return done("chunked, cut short inside chunk %d" % (chunks + 1))
                rest += more
            if size == 0:
                rest = rest[2:]
                return done("chunked (%d chunks)" % chunks)
            put(rest[:size])
            rest = rest[size + 2:]
            chunks += 1
    if cl is not None:
        n = int(cl)
        got = 0
        while got < n:
            if not rest:
                rest = sock.recv(1 << 20)
                if not rest:
                    return done("content-length, cut short")
            take = rest[: n - got]
            put(take)
            got += len(take)
            rest = rest[len(take):]
        return done("content-length")
    if rest:
        put(rest)
    rest = b""
    while True:
        more = sock.recv(1 << 20)
        if not more:
            break
        put(more)
    return done("close-delimited")


def request_bytes(spec, host, port):
    extra = ""
    if "#" in spec:
        spec, hdrs = spec.split("#", 1)
        extra = "".join(h + "\r\n" for h in hdrs.split("^"))
    method, rest = spec.split(":", 1)
    path, version = (rest.split("@", 1) + ["HTTP/1.1"])[:2]
    req = "%s %s %s\r\nHost: %s:%d\r\nUser-Agent: rawget\r\nAccept: */*\r\n%s\r\n" % (
        method, path, version, host, port, extra)
    label = "%s %s %s%s" % (method, path, version,
                            (" [" + extra.strip().replace("\r\n", "; ") + "]") if extra else "")
    return method, label, req.encode("ascii")


def exchange(host, port, specs, sink=None, timeout=120, keep_prefix=4096):
    """One connection, every spec in turn. Returns a list of result dicts (each with the head,
    framing, body length, SHA-256 and the first `keep_prefix` body bytes) and what the server
    did with the connection afterwards. `sink`, if given, also receives every body byte."""
    sock = socket.create_connection((host, port), timeout=timeout)
    buf = b""
    out = []
    for spec in specs:
        method, label, req = request_bytes(spec, host, port)
        sock.sendall(req)
        head, rest_bytes = read_head(sock, buf)
        r = {"label": label, "head": head}
        out.append(r)
        if head is None:
            break
        h = hashlib.sha256()
        n = [0]
        prefix = bytearray()

        def feed(b):
            h.update(b)
            n[0] += len(b)
            if len(prefix) < keep_prefix:
                prefix.extend(b[: keep_prefix - len(prefix)])
            if sink:
                sink(b)
        _, buf, framing = read_body(sock, head, rest_bytes, method, sink=feed)
        r.update({"framing": framing, "length": n[0], "sha256": h.hexdigest(),
                  "ctype": (header(head, b"content-type") or b"").lower(), "prefix": bytes(prefix)})
    sock.settimeout(1.0)
    try:
        tail = sock.recv(1)
        after = "closed by server" if tail == b"" else "unexpected bytes"
    except socket.timeout:
        after = "still open after 1 s"
    except ConnectionResetError:
        after = "reset by server"
    sock.close()
    return out, after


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
            if b"text/html" in r["ctype"] and r["length"] < 4096:
                lines.append("--- body: %r" % p)
            elif b"json" in r["ctype"] or b"text" in r["ctype"]:
                lines.append("--- first bytes: %r" % p[:160])
    lines.append("--- after last response: %s" % after)
    return "\n".join(lines) + "\n"


def expand(args):
    """Each argument is a spec, or a whole requests.txt (several lines) with
    {APP}, {ID}, {BAD} and {A} filled from APP=..., BAD=... arguments."""
    subs = {}
    specs = []
    for a in args:
        if "\n" not in a and "=" in a.split(":", 1)[0]:
            k, v = a.split("=", 1)
            subs[k] = v
            continue
        for line in a.splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                specs.append(line)
    if "APP" in subs:
        subs["ID"] = subs["APP"].split("-", 1)[1]
        subs["A"] = "/api/v1/applications/" + subs["APP"]
    out = []
    for s in specs:
        for k in ("A", "APP", "ID", "BAD"):
            if k in subs:
                s = s.replace("{%s}" % k, subs[k])
        out.append(s)
    return out


def main():
    host, port = sys.argv[1], int(sys.argv[2])
    for spec in expand(sys.argv[3:]):
        results, after = exchange(host, port, spec.split("||"))
        sys.stdout.write(show(results, after) + "\n")


if __name__ == "__main__":
    main()
