#!/usr/bin/env python3
"""`serve`'s wire behaviour against the History Server's captures (001c task
T025; SRV-04, SRV-05, SRV-11, SRV-13).

Every case of tests/serve/shs/heads.shs.txt (SP1, rebuilt from
spikes/serve/shs/requests.txt with its rawget.py), extra.shs.txt and
limits.shs.txt (rebuilt from tests/serve/capture_extra.py's case lists) is
sent, byte for byte, to `serve` on the same inputs through the same raw
client, and the transcript is compared with the captured one: every head line
apart from `Date`, the body's framing, length and SHA-256, the HTML pages
(apart from the servlet name), the connection's outcome, the bisected
head limits and the idle timings (within half a second). The documented
differences of contracts/http.md are asserted as such instead.

Usage:
    python3 -I tests/serve/test_wire.py [--jobs N] [LABEL-SUBSTRING ...]
"""

import argparse
import concurrent.futures
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import harness as H  # noqa: E402
import rawclient  # noqa: E402

FX1 = os.path.join(H.ROOT, "fixtures", "spark", "4.1.4")
APP = "local-1798569272368"
BAD = "local-1798569500442"

# Documented differences (contracts/http.md; docs/shs-compatibility.md,
# "HTTP-level differences in serve"): label -> what serve must do instead.
DIFFERENT = {
    "GET / outside /api/v1": "404 page",
    "GET /jobs/ outside /api/v1": "404 page",
    "GET /api outside /api/v1": "404 page",
    "chunked request body then a second request": "answer, close",
    "OPTIONS on a matched resource": "empty 405",
    "OPTIONS:/api/v1/version": "empty 405",
}


def difference(label):
    if "#Accept-Encoding: gzip" in label:
        return "identity"
    return DIFFERENT.get(label)


def stage():
    d = os.path.join(H.OUT, "serve-wire")
    if os.path.exists(d):
        shutil.rmtree(d)
    os.makedirs(d)
    shutil.copy2(os.path.join(FX1, "plain", "events", APP), os.path.join(d, APP))
    shutil.copy2(os.path.join(FX1, "abrupt-plain", "events", BAD + ".inprogress"), os.path.join(d, BAD))
    for sub in ("environment-8192", "environment-8193"):
        src = os.path.join(HERE, "inputs", sub)
        for n in os.listdir(src):
            shutil.copy2(os.path.join(src, n), os.path.join(d, n))
    return [os.path.join(d, n) for n in sorted(os.listdir(d))]


def blocks(path, sep):
    """{label: text} of a capture file, split on `sep` headings."""
    out = {}
    text = open(path, encoding="utf-8").read()
    for b in text.split("\n" + sep)[1:]:
        label, _, body = b.partition("\n")
        out[label.strip()] = body.strip("\n")
    return out


LISTING = re.compile(r"^(=== [A-Z]+ /api/v1/applications(?:/[^/ ?]+)?/?(?:\?\S*)? HTTP/1\.[01].*?)(?=^=== |\Z)", re.M | re.S)


def normalise(text):
    # Chunk boundaries are not part of the answer.
    text = re.sub(r"chunked \(\d+ chunks\)", "chunked", text)
    # N5: a ZIP is compared by members (test_parity.py does), not by bytes.
    text = re.sub(r"(Content-Type: application/octet-stream\\r\\n\n(?:.*\n)*?--- body: [^,]+), \d+ bytes, sha256 [0-9a-f]{64}",
                  r"\1, (zip)", text)
    # N1: a listing's lastUpdated is the file's modification time.
    text = LISTING.sub(lambda m: re.sub(r"sha256 [0-9a-f]{64}", "sha256 (N1)", m.group(1)), text)
    text = text.replace("largest answered 200:", "largest not refused as oversized:")
    t = re.sub(r"Date: [A-Z][a-z]{2}, \d\d [A-Z][a-z]{2} \d{4} \d\d:\d\d:\d\d GMT", "Date: (date)", text)
    t = re.sub(r"ServletContainer-[0-9a-f]{8}", "ServletContainer-(servlet)", t)
    t = re.sub(r"sha256 [0-9a-f]{64}(?=\n--- body: b'<)", "sha256 (page)", t)
    t = re.sub(r"(closed by server|still open) after (\d+\.\d) s", lambda m: "%s after %s s" % (m.group(1), m.group(2)), t)
    return t


def timing(text):
    m = re.search(r"outcome: (closed by server|still open after \S+ s|reset by server) after (\d+\.\d) s", text)
    return (m.group(1), float(m.group(2))) if m else None


def sp1_cases():
    sys.path.insert(0, os.path.join(H.ROOT, "spikes", "serve", "shs"))
    import rawget  # noqa: E402  (the SP1 capture's own request builder)
    specs = rawget.expand(["APP=" + APP, "BAD=" + BAD, open(os.path.join(H.ROOT, "spikes", "serve", "shs", "requests.txt")).read()])
    out = []
    for spec in specs:
        conn = []
        labels = []
        for one in spec.split("||"):
            method, label, raw = rawget.request_bytes(one, "127.0.0.1", 18080)
            conn.append({"raw": raw, "method": method})
            labels.append(label)
        out.append((spec, {"label": spec, "conn": conn, "observe": 1.0}, labels[0]))
    return out


def capture_cases():
    import capture_extra as X  # noqa: E402  (the case lists the captures were made from)
    return [(c["label"], c) for c in X.wire_cases()], [(c["label"], c) for c in X.limit_cases()]


def rendered_sp1(port, case):
    """Our transcript of one SP1 connection, in heads.shs.txt's layout."""
    res, after = rawclient.exchange("127.0.0.1", port, case["conn"], observe=1.0)
    return rawclient.show(res, after)


def check_different(suite, label, kind, ours, theirs):
    status = re.findall(r"^HTTP/1\.1 (\d+)", ours, re.M)
    if kind == "404 page":
        suite.check("%s: 404 rather than the UI (documented)" % label, status[:1] == ["404"], ours[:300])
    elif kind == "answer, close":
        suite.check("%s: answered, then closed (documented: bodies are not read)" % label,
                    bool(status) and "closed by server" in ours, ours[-300:])
    elif kind == "empty 405":
        suite.check("%s: 405 rather than WADL (documented)" % label, status[:1] == ["405"], ours[:300])
    elif kind == "identity":
        suite.check("%s: identity rather than gzip (documented)" % label,
                    status[:1] == ["200"] and "Content-Encoding" not in ours, ours[:300])
    elif kind == "same":
        suite.equal("%s" % label, normalise(ours.strip("\n")), normalise(theirs))


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("only", nargs="*")
    a = ap.parse_args(argv)
    suite = H.Suite("test_wire")
    paths = stage()
    srv = H.Serve(paths)
    # The SP1 capture served only the FX1 plain log and the renamed abrupt one.
    srv_sp1 = H.Serve([p for p in paths if os.path.basename(p) in (APP, BAD)])
    suite.check("serve started", srv.proc.poll() is None and srv_sp1.proc.poll() is None, srv.err[-500:])
    heads = blocks(os.path.join(H.SHS, "heads.shs.txt"), "=== ")
    extra = blocks(os.path.join(H.SHS, "extra.shs.txt"), "### ")
    limits = blocks(os.path.join(H.SHS, "limits.shs.txt"), "### ")
    wire, lim = capture_cases()

    def want(label):
        return not a.only or any(x in label for x in a.only)

    jobs = []
    for label, case, first in sp1_cases():
        jobs.append(("sp1", label, case, first))
    for label, case in wire:
        jobs.append(("extra", label, case, None))
    for label, case in lim:
        jobs.append(("limits", label, case, None))
    jobs = [j for j in jobs if want(j[1])]

    def run(job):
        src, label, case, first = job
        if src == "sp1":
            return job, rendered_sp1(srv_sp1.port, case).replace(
            "=== " + rawclient.first_line(case["conn"][0]["raw"]), "=== " + first, 1)
        return job, rawclient.run_case("127.0.0.1", srv.port, case)

    sp1_text = open(os.path.join(H.SHS, "heads.shs.txt"), encoding="utf-8").read()
    with concurrent.futures.ThreadPoolExecutor(a.jobs) as ex:
        for (src, label, case, first), ours in ex.map(run, jobs):
            if src == "sp1":
                # heads.shs.txt is split by request, not by connection: find
                # this connection's transcript by its first request line.
                # Several connections can start with the same request: take
                # the one with as many requests as this connection.
                theirs = None
                at = 0
                while True:
                    start = sp1_text.find("=== " + first + "\n", at)
                    if start < 0:
                        break
                    end = sp1_text.find("\n", sp1_text.find("--- after last response:", start))
                    block = sp1_text[start:end].strip("\n")
                    if block.count("\n=== ") + 1 == len(case["conn"]):
                        theirs = block
                        break
                    at = end
            else:
                theirs = (extra if src == "extra" else limits).get(label)
                ours = ours.split("\n", 1)[1]
            if theirs is None:
                suite.check("%s: %s has a capture" % (src, label), False)
                continue
            kind = difference(label)
            if kind:
                check_different(suite, label, kind, ours, theirs)
                continue
            if case.get("kind") == "idle":
                t_ours, t_theirs = timing(ours), timing(theirs)
                suite.check("%s: %s closes as captured (%r vs %r)" % (src, label, t_ours, t_theirs),
                            t_ours is not None and t_theirs is not None and t_ours[0] == t_theirs[0]
                            and abs(t_ours[1] - t_theirs[1]) <= 0.5, ours)
                continue
            n_ours, n_theirs = normalise(ours.strip("\n")), normalise(theirs)
            ok = n_ours == n_theirs
            suite.check("%s: %s" % (src, label), ok, "\n--- ours:\n%s\n--- History Server:\n%s" % (n_ours[:1500], n_theirs[:1500]) if not ok else "")
    suite.equal("serve exits 143 after SIGTERM", srv.stop(), 143)
    suite.equal("serve exits 130 after SIGINT", srv_sp1.stop(__import__("signal").SIGINT), 130)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
