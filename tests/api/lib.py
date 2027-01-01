"""Shared helpers for the `bloodpipe api` suites (slice 001b; research R17).

Python 3 standard library only. Expected outputs never come from Bloodpipe:
they come from the History Server goldens (goldens/check.py), the JVM ground
truth, independent ZIP readers or the registry. This module only runs the
binary and captures what it did.
"""

import fnmatch
import json
import math
import os
import pty
import termios
import select
import subprocess
import sys
import time

API = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(API)
ROOT = os.path.dirname(TESTS)
OUT = os.path.join(TESTS, ".out")
GOLDENS = os.path.join(ROOT, "goldens")
COMMITTED = os.path.join(GOLDENS, "shs-4.1.4")

# The slice-001 inputs of the committed goldens (spec SO-07).
SLICE_001 = ["eval-*", "fx1-*-plain", "fx1-*-abrupt-plain"]
# Slice 002 (task T060): every FX1 capture (rolling, compressed, the gated
# codecs, abrupt, FX2) and the synthetic set goldens of task T006.
SLICE_002 = ["fx1-*", "set-*"]

# The fixed stderr note for Jersey's own 404 (contracts/registry.md, Notes).
JERSEY_NOTE = b"bloodpipe: note: no History Server resource matches this request (Jersey 404).\n"


def binary():
    """The built ./bloodpipe at the repository root; fails loudly when absent."""
    path = os.path.join(ROOT, "bloodpipe")
    if not os.path.isfile(path) or not os.access(path, os.X_OK):
        raise SystemExit("tests: ./bloodpipe is missing; run `blood --frozen build` first")
    return path


class Run:
    """One finished invocation: stdout and stderr as bytes, and the exit code."""

    def __init__(self, out, err, code):
        self.out = out
        self.err = err
        self.code = code

    def __repr__(self):
        return "Run(code=%r, out=%r, err=%r)" % (self.code, self.out[:200], self.err[:200])


def base_env(extra=None):
    """A small, fixed environment, so no ambient setting can reach a run."""
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "TZ": "UTC"}
    if "TMPDIR" in os.environ:
        env["TMPDIR"] = os.environ["TMPDIR"]
    if extra:
        env.update(extra)
    return env


def api(args, env=None, timeout=600, stdout=None):
    """Runs `./bloodpipe api ARGS...` with stdin closed and returns a Run.

    With `stdout`, an open file receives the body instead of a pipe; the Run's
    `out` is then empty.
    """
    proc = subprocess.run(
        [binary(), "api"] + list(args),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE if stdout is None else stdout,
        stderr=subprocess.PIPE,
        env=base_env() if env is None else env,
        timeout=timeout,
        cwd=ROOT,
    )
    return Run(proc.stdout or b"", proc.stderr, proc.returncode)


def api_tty(args, env=None, timeout=600):
    """Runs `./bloodpipe api ARGS...` with stdout on a pseudo-terminal.

    stderr is a pipe, so it is captured apart from what reached the terminal.
    Returns a Run whose `out` holds the bytes the terminal received.
    """
    master, slave = pty.openpty()
    # Raw output: no LF-to-CRLF translation, which on macOS can repeat a CR
    # when a large write fills the terminal's buffer. The slave is still a
    # terminal, so isatty holds for `api`.
    attrs = termios.tcgetattr(slave)
    attrs[1] &= ~termios.OPOST
    termios.tcsetattr(slave, termios.TCSANOW, attrs)
    proc = subprocess.Popen(
        [binary(), "api"] + list(args),
        stdin=subprocess.DEVNULL,
        stdout=slave,
        stderr=subprocess.PIPE,
        env=base_env() if env is None else env,
        cwd=ROOT,
    )
    os.close(slave)
    got = bytearray()
    deadline = time.monotonic() + timeout
    while True:
        r, _, _ = select.select([master], [], [], 0.1)
        if r:
            try:
                chunk = os.read(master, 65536)
            except OSError:
                chunk = b""
            if not chunk:
                break
            got.extend(chunk)
        elif proc.poll() is not None:
            # Drain whatever is left, then stop.
            r, _, _ = select.select([master], [], [], 0)
            if not r:
                break
        if time.monotonic() > deadline:
            proc.kill()
            break
    err = proc.stderr.read()
    code = proc.wait()
    os.close(master)
    return Run(bytes(got), err, code)


def golden_ids(patterns=None):
    """The committed golden input IDs matching the slice-001 globs (or `patterns`)."""
    pats = patterns or SLICE_001
    ids = []
    for name in sorted(os.listdir(COMMITTED)):
        if os.path.exists(os.path.join(COMMITTED, name, "manifest.json")) and \
                any(fnmatch.fnmatch(name, p) for p in pats):
            ids.append(name)
    return ids


def _check_module():
    """goldens/check.py as a module, with eval/parity/diff.py behind it."""
    if GOLDENS not in sys.path:
        sys.path.insert(0, GOLDENS)
    import check  # noqa: E402  (goldens/check.py)

    return check


class Outcome:
    """One golden response compared with the implementation's answer."""

    def __init__(self, input_id, path, exact, ok, note, listed):
        self.input_id = input_id
        self.path = path
        self.exact = exact
        self.ok = ok
        self.note = note
        self.listed = listed

    def strict_failure(self):
        """Task T050's rules: a difference, a `whitespace` note, or a normalisation
        the golden does not list for this response, is a failure. Returns the
        reason, or None when the response passes."""
        if not self.ok:
            return self.note or "differs"
        if self.exact:
            return None
        if self.note == "whitespace":
            return "whitespace (equal only after re-serialising)"
        applied = [n for n in self.note.split("+") if n]
        unlisted = [n for n in applied if n not in self.listed]
        if unlisted:
            return "normalised under %s, which the golden does not list (%s)" % (unlisted, self.listed)
        return None


def compare_goldens(cmd, ids, golden_root=COMMITTED, stage_hook=None, jobs=None, exit_map="spec001",
                    picked=None):
    """Runs `cmd` (goldens/check.py's template syntax) for every golden request of
    `ids` and returns (outcomes, skipped). The comparison is goldens/check.py's:
    its staging, its exit map and eval/parity/diff.py's compare(); only the
    per-response notes are kept, which check.py's own report drops.

    `stage_hook(manifest, logdir, log)` may replace the {logdir} and {log}
    values (the ZIP wrapper of task T004 uses it); it returns (logdir, log).
    `picked`, a shard_plan() result, limits an input it names to the
    responses whose index its predicate accepts.
    """
    import concurrent.futures

    check = _check_module()
    import diff  # noqa: E402  (eval/parity/diff.py, put on sys.path by check.py)

    emap = check.parse_map(exit_map)
    outcomes, skipped = [], []
    for input_id in ids:
        d = os.path.join(golden_root, input_id)
        man, resp, blob = check.load_golden(d)
        logdir, err = check.stage(man)
        if err:
            skipped.append((input_id, err))
            continue
        entries = man["staged_log_directory"]
        log = os.path.join(logdir, entries[0]["name"]) if len(entries) == 1 else logdir
        if not man["load"]["listed"]:
            skipped.append((input_id, "not listed by the History Server"))
            continue
        run_dir, run_log = (logdir, log) if stage_hook is None else stage_hook(man, logdir, log)

        def one(ent):
            g_body = check.read_body(blob, ent, logdir)
            code, body, _stderr = check.run_impl(cmd, run_dir, run_log, ent["path"], 600)
            st = ent["status"] if code is not None and check.status_ok(code, ent["status"], emap) else "exit %s" % code
            exact, ok, note = diff.compare((ent["status"], g_body), (st, body), man["incomplete"])
            return Outcome(input_id, ent["path"], exact, ok, note, ent.get("normalisations", []))

        if picked is not None and input_id in picked:
            resp = [e for i, e in enumerate(resp) if picked[input_id](i)]

        with concurrent.futures.ThreadPoolExecutor(jobs or max(1, (os.cpu_count() or 2) // 2)) as ex:
            outcomes.extend(ex.map(one, resp))
    return outcomes, skipped


def shard(ids, spec):
    """The inputs of shard `spec` ("K/N", K from 1): `ids` split into N parts
    of about equal response counts (goldens/shs-4.1.4/index.json), largest
    first, each to the part with the fewest so far. Every input is in exactly
    one part, so the N shards together cover `ids`."""
    k, n = (int(x) for x in spec.split("/"))
    if not 1 <= k <= n:
        raise SystemExit("shard %s: K must be 1 to N" % spec)
    with open(os.path.join(COMMITTED, "index.json"), encoding="utf-8") as f:
        weight = {r["input_id"]: max(1, r.get("responses", 1)) for r in json.load(f)["inputs"]}
    loads = [0] * n
    parts = [[] for _ in range(n)]
    for i in sorted(ids, key=lambda i: (-weight.get(i, 1), i)):
        j = loads.index(min(loads))
        parts[j].append(i)
        loads[j] += weight.get(i, 1)
    return sorted(parts[k - 1])


def golden_index():
    """goldens/shs-4.1.4/index.json's record of each input, by input ID."""
    with open(os.path.join(COMMITTED, "index.json"), encoding="utf-8") as f:
        return {r["input_id"]: r for r in json.load(f)["inputs"]}


def parse_shard(spec):
    """(K, N) from "K/N" with 1 <= K <= N; anything else ends the run."""
    parts = spec.split("/") if isinstance(spec, str) else []
    if len(parts) != 2 or not all(p.isdigit() for p in parts) or not 1 <= int(parts[0]) <= int(parts[1]):
        raise SystemExit("--shard takes K/N with 1 <= K <= N, not %r" % (spec,))
    return int(parts[0]), int(parts[1])


def shard_units(costs, spec, whole=()):
    """The units of shard `spec` ("K/N"), as sorted (input_id, j, m) tuples:
    response i of input_id belongs to the unit with j == i mod m.

    `costs` maps each input to (estimated cost, response count). An input
    costing more than a sixth of an even shard is cut into m parts of its
    responses (at most one per response), unless it is in `whole`; then the
    units go, costliest first, each to the shard with the least cost so far.
    Every response of every input is in exactly one unit of one shard."""
    k, n = parse_shard(spec)
    total = sum(c for c, _ in costs.values()) or 1.0
    cap = total / n / 6
    units = []
    for input_id, (cost, responses) in costs.items():
        m = 1 if input_id in whole or responses <= 1 else max(1, min(responses, math.ceil(cost / cap)))
        units += [(cost / m, input_id, j, m) for j in range(m)]
    loads = [0.0] * n
    parts = [[] for _ in range(n)]
    for cost, input_id, j, m in sorted(units, key=lambda u: (-u[0], u[1], u[2])):
        s = loads.index(min(loads))
        parts[s].append((input_id, j, m))
        loads[s] += cost
    return sorted(parts[k - 1])


def shard_plan(units):
    """{input_id: predicate on a response index} for shard_units()' units."""
    by = {}
    for input_id, j, m in units:
        by.setdefault(input_id, (m, set()))[1].add(j)
    return {i: (lambda idx, m=m, js=frozenset(js): idx % m in js) for i, (m, js) in by.items()}


def unlisted_verdicts(cmd, ids, golden_root=COMMITTED, stage_hook=None):
    """For each input of `ids` the History Server does not list, goldens/check.py's
    verdict on `cmd` for /applications: "refuses", "lists nothing" or "loads
    more" (the gate's loads-more test). Answers [(input_id, verdict, exit)]."""
    check = _check_module()
    out = []
    for input_id in ids:
        d = os.path.join(golden_root, input_id)
        man, _, _ = check.load_golden(d)
        if man["load"]["listed"]:
            continue
        logdir, err = check.stage(man)
        if err:
            out.append((input_id, "skipped: " + err, None))
            continue
        entries = man["staged_log_directory"]
        log = os.path.join(logdir, entries[0]["name"]) if len(entries) == 1 else logdir
        run_dir, run_log = (logdir, log) if stage_hook is None else stage_hook(man, logdir, log)
        code, body, _ = check.run_impl(cmd, run_dir, run_log, "/applications", 600)
        empty = body.strip() in (b"", b"[ ]", b"[]")
        out.append((input_id, "refuses" if code != 0 else "lists nothing" if empty else "loads more", code))
    return out


def summarise(outcomes):
    """Totals, the exact share and the strict failures of a list of Outcomes."""
    n = len(outcomes)
    exact = sum(1 for o in outcomes if o.exact)
    norm = {}
    for o in outcomes:
        if o.ok and not o.exact:
            norm[o.note] = norm.get(o.note, 0) + 1
    failures = [(o, o.strict_failure()) for o in outcomes if o.strict_failure()]
    return {"responses": n, "exact": exact, "exact_share": (exact / n) if n else 0.0,
            "normalised": norm, "failures": failures}


def endpoint_class(path):
    """A coarse endpoint family for reporting differences."""
    p = path.split("?")[0]
    parts = [x for x in p.split("/") if x]
    if p.startswith("/api/v1/"):
        parts = parts[2:]
    if not parts:
        return "root"
    if parts[0] != "applications":
        return parts[0]
    if len(parts) <= 2:
        return "applications"
    for fam in ("jobs", "stages", "executors", "allexecutors", "threads", "storage", "environment",
                "sql", "logs", "streaming", "allmiscellaneousprocess"):
        if fam in parts[2:4]:
            return fam
    return "attempt"
