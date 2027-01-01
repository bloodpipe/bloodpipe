#!/usr/bin/env python3
"""`serve`'s startup (001c task T023; SRV-03, SRV-06, SRV-07, SRV-08; engine
needs N1, N2, N3, N9).

- The engine's PATH ceiling, lowered to 2 through the hook program: three
  PATHs give RESOURCE_LIMIT, exit 6, before any is read, no scratch left.
- A refused PATH among good ones stops startup with `input N: CODE`, N from 1,
  exit 3, before any socket.
- A log the History Server does not list is left out with the note naming
  its position; `/applications` lists only the others.
- The same application attempt in two PATHs: DUPLICATE_ATTEMPT, exit 3.
- The two-attempt pair of task T004, served from two PATHs, answers every
  request of tests/serve/shs/attempts/ as the History Server did (fails,
  never skips, if that capture is missing).
- A readiness queue that cannot be opened: INTERNAL_ERROR, exit 1, no scratch.
- A log rewritten on disk after startup: its JSON answers are the snapshot's;
  its `/logs` ends with no last chunk.
- One `serving` line per listener on stderr; nothing on stdout.

Usage:
    python3 -I tests/serve/test_startup.py
"""

import hashlib
import json
import os
import shutil
import signal
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import harness as H  # noqa: E402

ROLLING = os.path.join(H.ROOT, "fixtures", "spark", "4.1.4", "zstd-rolling", "events", "eventlog_v2_local-1798569004930")


def regenerate_attempts():
    """The pair's inputs are not committed: rebuild them from FX1 and check
    their SHA-256 against the capture's manifest."""
    import capture_extra as X
    d = os.path.join(HERE, "inputs", "attempts")
    os.makedirs(d, exist_ok=True)
    man = json.load(open(os.path.join(H.SHS, "attempts", "manifest.json"), encoding="utf-8"))
    want = {e["name"]: e["files"][0]["sha256"] for e in man["staged_log_directory"]}
    for name, text in X.attempt_files().items():
        p = os.path.join(d, name)
        data = text.encode("utf-8")
        if hashlib.sha256(data).hexdigest() != want.get(name):
            raise SystemExit("attempt input %s does not match its capture" % name)
        if not os.path.exists(p) or open(p, "rb").read() != data:
            with open(p, "wb") as f:
                f.write(data)


def main():
    suite = H.Suite("test_startup")
    hooks = H.hooks()
    stage = H.stage_dir("startup")

    # The PATH ceiling, before any PATH is read (the PATHs do not exist).
    missing = [os.path.join(stage, "missing-%d" % i) for i in range(3)]
    code, out, err = H.run(["--max-paths", "2", "serve", "--port", str(H.free_port())] + missing, program=hooks)
    suite.equal("three PATHs over a ceiling of 2: exit 6", code, 6)
    suite.check("RESOURCE_LIMIT before any PATH is read", err.startswith(b"bloodpipe: RESOURCE_LIMIT: ")
                and b"INPUT_NOT_FOUND" not in err and b"serving" not in err, err)
    suite.check("no scratch left after RESOURCE_LIMIT", not H.scratch_dirs(), H.scratch_dirs())

    # A refused PATH: a rolling directory holding a symbolic link.
    bad = os.path.join(stage, "eventlog_v2_local-1798569004930")
    shutil.copytree(ROLLING, bad)
    os.symlink(os.path.join(bad, "appstatus_local-1798569004930"), os.path.join(bad, "link"))
    port = H.free_port()
    code, out, err = H.run(["serve", "--port", str(port), H.FX1_PLAIN, bad])
    suite.equal("a refused PATH stops startup: exit 3", code, 3)
    suite.check("the refusal names the input by position", err.startswith(b"bloodpipe: input 2: UNSAFE_DIRECTORY_ENTRY: "), err)
    suite.check("the refusal names no path", bad.encode() not in err and b"eventlog_v2" not in err, err)
    suite.check("nothing listens after a refused PATH", H.refused(port) and H.refused(port, "::1"))
    suite.check("no scratch left after a refused PATH", not H.scratch_dirs(), H.scratch_dirs())

    # An unlisted log: an application start without User (synthetic).
    sys.path.insert(0, os.path.join(H.GOLDENS, "synthetic"))
    import make_cases  # noqa: E402  (goldens/synthetic/make_cases.py)
    syn = os.path.join(stage, "synthetic")
    make_cases.generate(["synthetic-no-user"], out=syn)
    nouser_dir = os.path.join(syn, "synthetic-no-user")
    nouser = os.path.join(nouser_dir, os.listdir(nouser_dir)[0])
    srv = H.Serve([H.FX1_PLAIN, nouser])
    suite.check("an unlisted log gets the note with its position",
                b"bloodpipe: note: input 2 is not listed by the History Server (HISTORY_SERVER_CANNOT_LOAD).\n" in srv.err, srv.err)
    res, _ = srv.get("/api/v1/applications")
    body = res["prefix"]
    suite.check("the listing holds only the listed application", H.FX1_APP.encode() in body and body.count(b'"id" :') == 1, body[:300])
    suite.equal("one serving line per listener", len(srv.serving()), 2)
    suite.equal("stderr is notes and serving lines, then the stop line",
                [l for l in srv.lines if not l.startswith((b"bloodpipe: note: ", b"bloodpipe: serving "))], [])
    suite.equal("SIGINT: exit 130", srv.stop(signal.SIGINT), 130)
    suite.equal("nothing on stdout", srv.out, b"")
    suite.check("the stop line is INTERRUPTED", srv.err.endswith(b"bloodpipe: INTERRUPTED: Interrupted; the server stopped.\n"), srv.err[-200:])

    # The same application attempt twice.
    twin = os.path.join(stage, "twin")
    shutil.copy2(H.FX1_PLAIN, twin)
    code, out, err = H.run(["serve", "--port", str(H.free_port()), H.FX1_PLAIN, twin])
    suite.equal("the same attempt twice: exit 3", code, 3)
    suite.check("DUPLICATE_ATTEMPT", err.startswith(b"bloodpipe: DUPLICATE_ATTEMPT: "), err)

    # The two-attempt pair against its History Server capture.
    have = os.path.exists(os.path.join(H.SHS, "attempts", "manifest.json"))
    suite.check("the two-attempt capture exists (task T004)", have)
    if have:
        regenerate_attempts()
        counts, problems = H.parity("attempts", root=H.SHS)
        print("attempts pair: %d responses, exact %d, normalised %d, problems %d" % (
            counts["responses"], counts["exact"], counts["normalised"], len(problems)))
        for path, probs in problems[:5]:
            print("    %s\n        %s" % (path, "; ".join(probs)[:400]))
        suite.check("the two-attempt pair answers as captured", not problems and counts["responses"] > 3000, len(problems))

    # A readiness queue that cannot be opened.
    code, out, err = H.run(["--poll-fails", "serve", "--port", str(H.free_port()), H.FX1_PLAIN], program=hooks)
    suite.equal("a failing readiness queue: exit 1", code, 1)
    suite.check("INTERNAL_ERROR", err.endswith(b"bloodpipe: INTERNAL_ERROR: An unexpected internal error occurred.\n"), err)
    suite.check("no scratch left after INTERNAL_ERROR", not H.scratch_dirs(), H.scratch_dirs())

    # A log rewritten after startup.
    live = os.path.join(stage, H.FX1_APP)
    shutil.copy2(H.FX1_PLAIN, live)
    srv = H.Serve([live])
    before, _ = srv.get("/api/v1/applications/%s/jobs/0" % H.FX1_APP)
    data = bytearray(open(live, "rb").read())
    data[100:110] = b"XXXXXXXXXX"
    with open(live, "wb") as f:
        f.write(bytes(data))
    after, _ = srv.get("/api/v1/applications/%s/jobs/0" % H.FX1_APP)
    suite.equal("a JSON answer is the snapshot's after the log changed", (after["sha256"], after["length"]),
                (before["sha256"], before["length"]))
    logs, _ = srv.get("/api/v1/applications/%s/logs" % H.FX1_APP)
    # The reopen check fails before the first byte, so no head is sent;
    # a failure later would end the chunked body with no last chunk.
    suite.check("/logs of a changed log is never a complete answer",
                logs["head"] is None or logs.get("framing", "").startswith("chunked, cut short"), logs)
    suite.equal("the server keeps running after a failed answer", srv.proc.poll(), None)
    suite.check("a failed answer writes nothing on stderr", b"INPUT_CHANGED" not in srv.err, srv.err)
    suite.equal("SIGTERM: exit 143", srv.stop(), 143)
    suite.check("no scratch left after the stop", not H.scratch_dirs(), H.scratch_dirs())
    shutil.rmtree(stage)
    H.cleanup_tmp()
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
