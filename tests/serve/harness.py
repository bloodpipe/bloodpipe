"""Shared helpers for the `serve` suites (001c task T002; research R9).

Python 3 standard library only. Expected values never come from Bloodpipe:
they come from the History Server's goldens (goldens/, read through
goldens/check.py) and captures (tests/serve/shs/), or from independent facts
(an input's bytes, a generator's counts). This module starts the binary,
talks raw HTTP to it (tests/serve/rawclient.py, the same client the captures
used inside the History Server container) and compares.
"""

import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(HERE)
ROOT = os.path.dirname(TESTS)
OUT = os.path.join(TESTS, ".out")
GOLDENS = os.path.join(ROOT, "goldens")
COMMITTED = os.path.join(GOLDENS, "shs-4.1.4")
LOCAL = os.path.join(GOLDENS, ".local", "shs-4.1.4")
SHS = os.path.join(HERE, "shs")
HOOKS = os.path.join(OUT, "bloodpipe-hooks")
sys.path.insert(0, HERE)

import importlib.util  # noqa: E402
import rawclient  # noqa: E402


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# tests/lib/harness.py shares this module's name, so it is loaded by path.
Suite = _load("lib_harness", os.path.join(TESTS, "lib", "harness.py")).Suite

# The request headers the goldens were captured with (goldens/capture.py).
GOLDEN_HEADERS = ["User-Agent: Python-urllib/3.13", "Accept-Encoding: identity", "Connection: close"]
SERVLET = re.compile(rb"org\.glassfish\.jersey\.servlet\.ServletContainer-[0-9a-f]{8}")
SERVLET_FIXED = b"org.glassfish.jersey.servlet.ServletContainer-00000000"


def binary():
    """The built ./bloodpipe (or $SERVE_BINARY); fails loudly when absent."""
    path = os.environ.get("SERVE_BINARY") or os.path.join(ROOT, "bloodpipe")
    if not os.path.isfile(path) or not os.access(path, os.X_OK):
        raise SystemExit("tests/serve: %s is missing; run `blood --frozen build` first" % path)
    return path


def hooks():
    """The test-only hook program (research R11); fails loudly when absent."""
    if not os.path.isfile(HOOKS):
        raise SystemExit("tests/serve: %s is missing; run `blood build bloodpipe.testhooks.main -o %s`" % (HOOKS, HOOKS))
    return HOOKS


def private_tmp():
    """A TMPDIR of this test process's own, so scratch checks never look at a
    shared directory; created on first use, removed by `cleanup_tmp`."""
    d = os.path.join(OUT, "serve-tmp", str(os.getpid()))
    os.makedirs(d, exist_ok=True)
    return d


def cleanup_tmp():
    import shutil
    d = os.path.join(OUT, "serve-tmp", str(os.getpid()))
    if os.path.isdir(d):
        shutil.rmtree(d)


def base_env(extra=None):
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "TZ": "UTC", "TMPDIR": private_tmp()}
    if extra:
        env.update(extra)
    return env


def free_port():
    """A port free on both 127.0.0.1 and ::1 at the time of asking."""
    for _ in range(50):
        s4 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s4.bind(("127.0.0.1", 0))
        port = s4.getsockname()[1]
        try:
            s6 = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
            s6.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            s6.bind(("::1", port))
            s6.close()
        except OSError:
            s4.close()
            continue
        s4.close()
        return port
    raise SystemExit("no free port")


class Serve:
    """One running `serve` (or hook program) process."""

    def __init__(self, paths, port=None, extra_args=(), env=None, program=None, prefix=(), wait=True,
                 listeners=None, timeout=600):
        self.port = port or free_port()
        exe = program or binary()
        self.argv = [exe] + list(prefix) + ["serve", "--port", str(self.port)] + list(extra_args) + ["--"] + list(paths)
        self.proc = subprocess.Popen(self.argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, env=env or base_env(), cwd=ROOT)
        self.err = b""
        self.out = b""
        self.lines = []
        self.rss = []
        self._sampling = False
        self._reader = threading.Thread(target=self._read_err, daemon=True)
        self._reader.start()
        if wait:
            self.wait_listening(listeners, timeout)

    def _read_err(self):
        for line in self.proc.stderr:
            self.err += line
            self.lines.append(line)

    def wait_listening(self, listeners=None, timeout=600):
        """Waits for the `serving` lines (two by default, or `listeners`)."""
        want = listeners or 2
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            n = sum(1 for l in self.lines if l.startswith(b"bloodpipe: serving "))
            noted = any(b"no IPv6 loopback" in l for l in self.lines)
            if n >= want or (noted and n >= 1):
                return True
            if self.proc.poll() is not None:
                self._reader.join(5)
                return False
            time.sleep(0.02)
        raise SystemExit("serve did not listen within %d s: %r" % (timeout, self.err[-2000:]))

    def serving(self):
        return [l.decode() for l in self.lines if l.startswith(b"bloodpipe: serving ")]

    def request(self, raw, method="GET", host="127.0.0.1", observe=0.2, timeout=120, sink=None):
        """One request on a fresh connection: (results, after)."""
        return rawclient.exchange(host, self.port, [{"raw": raw, "method": method}], observe=observe,
                                  timeout=timeout, sink=sink)

    def get(self, path, headers=(), method="GET", version="HTTP/1.1", host="127.0.0.1", observe=0.2):
        raw = rawclient_request(method, path, headers, version, self.port)
        res, after = self.request(raw, method, host, observe)
        return res[0], after

    def send(self, sig):
        self.proc.send_signal(sig)

    def stop(self, sig=signal.SIGTERM, timeout=30):
        """Signals the process and answers its exit status."""
        if self.proc.poll() is None:
            self.proc.send_signal(sig)
        try:
            self.proc.wait(timeout)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
            raise SystemExit("serve did not stop within %d s" % timeout)
        self._reader.join(5)
        self.out = self.proc.stdout.read()
        self._sampling = False
        return self.proc.returncode

    def wait_exit(self, timeout=600):
        self.proc.wait(timeout)
        self._reader.join(5)
        self.out = self.proc.stdout.read()
        return self.proc.returncode

    def sample_rss(self, interval=0.02):
        """Starts sampling resident memory (KiB) every `interval` seconds."""
        self._sampling = True

        def run():
            while self._sampling and self.proc.poll() is None:
                self.rss.append(rss_kib(self.proc.pid))
                time.sleep(interval)
        threading.Thread(target=run, daemon=True).start()

    def stop_sampling(self):
        self._sampling = False


def rss_kib(pid):
    p = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True)
    try:
        return int(p.stdout.strip() or 0)
    except ValueError:
        return 0


def rawclient_request(method, path, headers=(), version="HTTP/1.1", port=18080, host="127.0.0.1"):
    """Raw request bytes: request line, Host, headers, blank line."""
    lines = ["%s %s %s" % (method, path, version), "Host: %s:%d" % (host, port)] + list(headers)
    return ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1")


def head_lines(head):
    """A response head as (status line, [(name, value)...]) with values as sent."""
    rows = head.decode("latin-1").split("\r\n")
    out = []
    for r in rows[1:]:
        if not r:
            continue
        k, _, v = r.partition(":")
        out.append((k, v.strip()))
    return rows[0], out


def status_of(head):
    return int(head.split(b" ")[1])


def scratch_dirs():
    """Bloodpipe's scratch directories in this process's private TMPDIR."""
    d = private_tmp()
    try:
        return {n for n in os.listdir(d) if n.startswith("bloodpipe-")}
    except OSError:
        return set()


# ---------------------------------------------------------------- goldens

def check_module():
    sys.path.insert(0, GOLDENS)
    import check  # noqa: E402  (goldens/check.py: load_golden, stage, read_body)
    return check


def golden_ids(patterns, root=COMMITTED, listed_only=True):
    import fnmatch
    import json
    out = []
    if not os.path.isdir(root):
        return out
    for x in sorted(os.listdir(root)):
        mf = os.path.join(root, x, "manifest.json")
        if not os.path.exists(mf) or not any(fnmatch.fnmatch(x, p) for p in patterns):
            continue
        if listed_only:
            with open(mf, encoding="utf-8") as f:
                if not json.load(f)["load"]["listed"]:
                    continue
        out.append(x)
    return out


def serve_paths(man, logdir):
    """The PATHs `serve` is started with for one golden's staged directory:
    each staged entry (a file or a rolling directory) is one PATH."""
    return [os.path.join(logdir, e["name"]) for e in man["staged_log_directory"]]


def compare_response(ent, g_body, head, body, incomplete, diff, byte_exact_html=True):
    """Compares one answer with its golden: status, headers in order apart
    from Date (Content-Length only where the body is compared byte for byte),
    and the body. Answers a list of problems (empty when equal) and whether the
    body was byte-identical."""
    problems = []
    st = status_of(head)
    if st != ent["status"]:
        return ["status %s, golden %s" % (st, ent["status"])], False
    _, ours = head_lines(head)
    theirs = [(k, v) for k, v in ent["headers"]]
    exact_body = body == g_body
    is_html = any(k.lower() == "content-type" and "html" in v for k, v in theirs)
    if is_html:
        exact_body = body == SERVLET.sub(SERVLET_FIXED, g_body)
        if not exact_body:
            problems.append("HTML page differs: %r vs %r" % (body[:160], g_body[:160]))
    elif not exact_body:
        _, ok, note = diff.compare((ent["status"], g_body), (st, body), incomplete)
        if not ok:
            problems.append("body differs: %s" % note)

    def keep(rows):
        out = []
        for k, v in rows:
            if k.lower() == "date":
                continue
            if k.lower() == "content-length" and not exact_body:
                continue
            out.append((k.lower(), v))
        return out
    if keep(ours) != keep(theirs):
        problems.append("headers %r vs golden %r" % (keep(ours), keep(theirs)))
    return problems, exact_body


def parity(input_id, root=COMMITTED, program=None, jobs=8, zip_hook=None, env=None, api_check=None):
    """Starts one `serve` on a golden input and compares every golden request.
    Answers (responses, exact, normalised, problems[(path, problem)]).
    `zip_hook(man, logdir)` may return other PATHs (the single-file ZIP)."""
    import concurrent.futures
    check = check_module()
    import diff  # noqa: E402  (eval/parity/diff.py)
    d = os.path.join(root, input_id)
    man, resp, blob = check.load_golden(d)
    logdir, err = check.stage(man)
    if err:
        raise SystemExit("%s: %s" % (input_id, err))
    paths = serve_paths(man, logdir) if zip_hook is None else zip_hook(man, logdir)
    srv = Serve(paths, program=program, env=env)
    if srv.proc.poll() is not None:
        raise SystemExit("%s: serve exited %s: %r" % (input_id, srv.proc.returncode, srv.err[-1000:]))
    counts = {"responses": 0, "exact": 0, "normalised": 0}
    problems = []

    def one(ent):
        g_body = check.read_body(blob, ent, logdir)
        raw = rawclient_request("GET", "/api/v1" + ent["path"], GOLDEN_HEADERS, port=srv.port)
        chunks = []
        res, _ = rawclient.exchange("127.0.0.1", srv.port, [{"raw": raw, "method": "GET"}], observe=0.0,
                                    sink=chunks.append, keep_prefix=0)
        if not res or res[0]["head"] is None:
            return ent["path"], ["no answer"], False, None
        body = b"".join(chunks)
        probs, exact = compare_response(ent, g_body, res[0]["head"], body, man["incomplete"], diff)
        extra = api_check(ent, body, logdir) if api_check and not probs else None
        if extra:
            probs.append(extra)
        return ent["path"], probs, exact, res[0]["framing"]

    try:
        with concurrent.futures.ThreadPoolExecutor(jobs) as ex:
            for path, probs, exact, _ in ex.map(one, resp):
                counts["responses"] += 1
                if probs:
                    problems.append((path, probs))
                elif exact:
                    counts["exact"] += 1
                else:
                    counts["normalised"] += 1
    finally:
        code = srv.stop(signal.SIGTERM)
    if code != 143:
        problems.append(("(exit)", ["serve exited %s after SIGTERM, want 143: %r" % (code, srv.err[-500:])]))
    return counts, problems


def run(args, env=None, timeout=120, program=None):
    """Runs the binary to completion: (exit, stdout, stderr)."""
    p = subprocess.run([program or binary()] + list(args), stdin=subprocess.DEVNULL, capture_output=True,
                       env=env or base_env(), timeout=timeout, cwd=ROOT)
    return p.returncode, p.stdout, p.stderr


def refused(port, host="127.0.0.1"):
    """Whether a connection to host:port is refused (nothing listens)."""
    fam = socket.AF_INET6 if ":" in host else socket.AF_INET
    s = socket.socket(fam, socket.SOCK_STREAM)
    s.settimeout(2)
    try:
        s.connect((host, port))
        return False
    except (ConnectionRefusedError, OSError):
        return True
    finally:
        s.close()


FX1_PLAIN = os.path.join(ROOT, "fixtures", "spark", "4.1.4", "plain", "events", "local-1798569272368")
FX1_APP = "local-1798569272368"


def stage_dir(name):
    """A fresh directory of this test's own under tests/.out/serve-stage/."""
    import shutil
    d = os.path.join(OUT, "serve-stage", name)
    if os.path.exists(d):
        shutil.rmtree(d)
    os.makedirs(d)
    return d
