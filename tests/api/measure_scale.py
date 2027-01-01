#!/usr/bin/env python3
"""Measure `bloodpipe api` at the ceilings of ADR 0009 and research R9 (task T087; constitution V, X).

For each ceiling, a gen_large.py log at the ceiling and one past it:

- at the ceiling: one cold run and WARM warm runs of
  `bloodpipe api LOG /applications/APP/environment`, which forces the whole
  load (since slice 014, `/applications` loads in listing scope and replays
  only the listing's lines; APP is read from the log's first line); peak
  resident memory (the child's getrusage), peak physical footprint, the
  scratch directory's high-water mark (sampled every 50 ms) and wall time,
  as median and range;
- past the ceiling: one run, which must end with RESOURCE_LIMIT, exit 6, no
  stdout byte and no scratch directory left behind.

"Cold" is the first run in a new process after the log is written; the page
cache is not purged, which needs root.

When the at-ceiling input is itself refused (the scratch budget can bind
before a count ceiling), the largest count that loads is found by bisection
to within STEP and measured instead, and both are recorded.

Memory budget (brief, accepted change of the owner): at any one ceiling at
its real value, `api`'s peak physical footprint, which counts compressed
memory, is at most 1.5 GiB (BUDGET bytes) on the macOS reference host. On
macOS each run is wrapped in `/usr/bin/time -l -o FILE`, whose "peak memory
footprint" line is the figure; a run whose footprint cannot be read stops
the measurement rather than passing silently. Elsewhere there is no
footprint, so peak RSS stands in and is labelled as RSS. Each ceiling's
verdict takes the largest figure over every run recorded for it (at the
ceiling, the largest count that loads, and the run past it) and records pass
or fail with the margin. The budget is never raised to fit a result.

Concurrency (--jobs N, default 1): ceilings whose generated log is estimated
under SMALL_LOG may run N at a time, each with its own private directory
under tests/.out/scale-tmp/ for its logs and every run's TMPDIR, removed
only by the paths it created. max_task_starts, max_task_ends, any ceiling
whose log is SMALL_LOG or more, and max_record_bytes (whose size is found by
doubling) always run alone, one at a time, after the concurrent ones and with
the default places. Concurrent runs share the machine, so each record notes
its run mode; budget verdicts for the final record come from --jobs 1.

Disk rule (owner's instruction): no ceiling starts with less than FLOOR free;
before generating a log the free space must stay at least FLOOR + the log's
estimated size + MARGIN, counting logs other ceilings are still writing;
during a run a sampler kills `api` if free space falls below FLOOR. Each log
is deleted as soon as its measurements are taken.

Results go to tests/.out/scale.md and tests/.out/scale.json with the host
record and commit; docs/decisions/0009-api-ceilings.md copies them. No
figure is published as a performance claim (principle X).

Usage:
    nice python3 -I tests/api/measure_scale.py [--warm N] [--jobs N] [--binary PATH] [CEILING ...]

Tests: python3 -I tests/api/measure_scale_tests.py
"""

import argparse
import concurrent.futures
import contextlib
import json
import os
import platform
import re
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib  # noqa: E402
import gen_large  # noqa: E402

GIB = 1 << 30
FLOOR = 40 * GIB
MARGIN = 5 * GIB
# The owner's budget: 1.5 GiB of physical footprint at any one ceiling.
BUDGET = 3 * GIB // 2
# Only ceilings whose log is estimated under this may run concurrently.
SMALL_LOG = 2 * 10**9
ALWAYS_ALONE = ("max_task_starts", "max_task_ends")
TIME = "/usr/bin/time"
FOOTPRINT = "physical footprint (/usr/bin/time -l)"
RSS_ONLY = "peak RSS (no physical footprint on this platform)"
SCALE_TMP = os.path.join(lib.OUT, "scale-tmp")

# name -> (shape, at the ceiling, past it, what it bounds, bisection step)
CEILINGS = {
    # gen_large's header adds the driver: N generated executors are N + 1.
    "max_executors": ("executors", 99_999, 100_000, "ShsLimits.max_executors", None),
    "max_jobs": ("jobs", 100_000, 100_001, "Limits.max_jobs (section 13)", None),
    "max_stage_attempts": ("stages", 100_000, 100_001, "Limits.max_stage_attempts (section 13)", None),
    "max_task_starts": ("task-starts", 10_000_000, 10_000_001, "Limits.max_task_starts (section 13)", 50_000),
    "max_task_ends": ("task-ends", 10_000_000, 10_000_001, "Limits.max_task_ends (section 13)", 50_000),
    # A few store entities besides the processes: the driver, its resource
    # profile, the environment.
    "max_entities": ("misc", 9_999_990, 10_000_001, "ShsLimits.max_entities", 10),
    # 1,000-byte IDs: 1,073,000 of them hold 1,073,000,000 bytes of key text,
    # 741,824 under 1 GiB.
    "max_resident_text_bytes": ("text", 1_073_000, 1_074_000, "ShsLimits.max_resident_text_bytes", 1_000),
    "max_record_bytes": ("rdd-partitions", None, None, "ShsLimits.max_record_bytes", 1_000),
}


class DiskError(Exception):
    """Free disk space is, or would fall, below the owner's floor."""


def free_bytes(path):
    return shutil.disk_usage(path).free


def dir_bytes(path):
    total = 0
    for base, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.lstat(os.path.join(base, f)).st_size
            except OSError:
                pass
    return total


def check_disk(name, paths, free=free_bytes):
    """Refuses to start ceiling `name` when any of `paths` has under FLOOR free."""
    for p in paths:
        f = free(p)
        if f < FLOOR:
            raise DiskError("disk: %.1f GiB free under %s; refusing to start %s below %d GiB"
                            % (f / GIB, p, name, FLOOR // GIB))


# Bytes of logs being written by concurrent ceilings, not yet visible as used.
_lock = threading.Lock()
_reserved = [0]


@contextlib.contextmanager
def _reserve(n):
    with _lock:
        _reserved[0] += n
    try:
        yield
    finally:
        with _lock:
            _reserved[0] -= n


def estimate(shape, n, logs=None):
    """Bytes of a log of `n` items, from a log of 1,000."""
    path = gen_large.generate(shape, 1000, os.path.join(logs or gen_large.OUT, "estimate"))
    size = os.path.getsize(path)
    os.remove(path)
    return size * max(n, 1000) // 1000


def generate(shape, n, logs=None, free=free_bytes):
    logs = logs or gen_large.OUT
    need = estimate(shape, n, logs)
    with _lock:
        avail = free(logs) - _reserved[0]
        if avail - need < FLOOR + MARGIN:
            raise DiskError("disk: %s %d needs about %.1f GiB; %.1f GiB free leaves less than %d GiB"
                            % (shape, n, need / GIB, avail / GIB, (FLOOR + MARGIN) // GIB))
        _reserved[0] += need
    try:
        return gen_large.generate(shape, n, os.path.join(logs, "local-large-%s-%d" % (shape, n)))
    finally:
        with _lock:
            _reserved[0] -= need


_TIME_LINE = re.compile(r"^\s*(\d+)\s+(maximum resident set size|peak memory footprint)\s*$")


def parse_time_l(text):
    """{"rss", "footprint"} in bytes from macOS `/usr/bin/time -l` output.

    The footprint line must appear exactly once; otherwise ValueError, so a
    changed `time` cannot pass a run unmeasured.
    """
    found = {"maximum resident set size": [], "peak memory footprint": []}
    for raw in text.splitlines():
        m = _TIME_LINE.match(raw.replace("\r", ""))
        if m:
            found[m.group(2)].append(int(m.group(1)))
    feet = found["peak memory footprint"]
    if len(feet) != 1:
        raise ValueError("/usr/bin/time -l: expected one 'peak memory footprint' line, found %d" % len(feet))
    rss = found["maximum resident set size"]
    return {"rss": rss[0] if len(rss) == 1 else None, "footprint": feet[0]}


_TIME_NOTE = re.compile(rb"^time: .*$")


def split_time_stderr(err):
    """`api`'s own stderr, and whether `time` reported an abnormal end.

    `time -o` writes its figures to the file, but its own notes ("time:
    command terminated abnormally", "time: signal: ...") still go to the
    shared stderr, after the child's last byte.
    """
    lines = err.splitlines(keepends=True)
    abnormal = False
    while lines and _TIME_NOTE.match(lines[-1].rstrip(b"\r\n")):
        abnormal = abnormal or b"terminated abnormally" in lines[-1]
        lines.pop()
    return b"".join(lines), abnormal


def footprint_available():
    return sys.platform == "darwin" and os.access(TIME, os.X_OK)


def full_route(log):
    """A route that loads in full scope (contracts/engine.md `load_scope`)
    and answers little: the log's application's environment. gen_large.py
    logs are plain; their application start follows a log start, an
    executor and an environment update, so the first lines are searched."""
    app = None
    try:
        with open(log, "rb") as f:
            for _ in range(64):
                ln = f.readline()
                if not ln:
                    break
                if ln.startswith(b'{"Event":"SparkListenerApplicationStart"'):
                    app = json.loads(ln).get("App ID")
                    break
    except (OSError, ValueError, AttributeError):
        app = None
    return "/applications/%s/environment" % (app or "_")


def run_once(log, tmp, binary=None):
    high = [0]
    low_free = [free_bytes(tmp)]
    killed = [False]
    done = threading.Event()
    cmd = [binary or lib.binary(), "api", log, full_route(log)]
    tfile = None
    if footprint_available():
        # Next to the run's TMPDIR, so it never counts as scratch.
        fd, tfile = tempfile.mkstemp(prefix="time-l-", suffix=".txt", dir=os.path.dirname(tmp))
        os.close(fd)
        cmd = [TIME, "-l", "-o", tfile] + cmd
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                env=lib.base_env({"TMPDIR": tmp}), cwd=lib.ROOT, start_new_session=True)

        def sample():
            while not done.is_set():
                high[0] = max(high[0], dir_bytes(tmp))
                f = free_bytes(tmp)
                low_free[0] = min(low_free[0], f)
                if f < FLOOR and not killed[0]:
                    killed[0] = True
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(proc.pid, signal.SIGKILL)
                time.sleep(0.05)

        t = threading.Thread(target=sample)
        t.start()
        start = time.monotonic()
        err_box = []
        reader = threading.Thread(target=lambda: err_box.append(proc.stderr.read()))
        reader.start()
        out = proc.stdout.read()
        _pid, status, usage = os.wait4(proc.pid, 0)
        wall = time.monotonic() - start
        done.set()
        t.join()
        reader.join()
        err = err_box[0]
        code = os.waitstatus_to_exitcode(status)
        proc.returncode = code
        proc.stdout.close()
        proc.stderr.close()
        rss = usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024)
        if killed[0]:
            raise DiskError("disk: free space fell below %d GiB; the run was stopped" % (FLOOR // GIB))
        extra = {}
        if tfile:
            err, abnormal = split_time_stderr(err)
            if abnormal and code >= 0:
                # time re-raises the child's signal on itself, except SIGKILL
                # (jetsam's), which it cannot; it then exits 1.
                code = -signal.SIGKILL
                extra["signal_inferred"] = "SIGKILL: /usr/bin/time reported an abnormal end and exited %d" % (
                    os.waitstatus_to_exitcode(status))
            with open(tfile) as f:
                figures = parse_time_l(f.read())
            footprint, source = figures["footprint"], FOOTPRINT
        else:
            footprint, source = rss, RSS_ONLY
    finally:
        if tfile:
            with contextlib.suppress(FileNotFoundError):
                os.remove(tfile)
    left = os.listdir(tmp)
    rec = {"exit": code, "rss": rss, "footprint": footprint, "footprint_source": source, "scratch": high[0],
           "wall": wall, "stdout_bytes": len(out), "stderr": err.decode(errors="replace").strip(), "left": left,
           "min_free": low_free[0]}
    rec.update(extra)
    return rec


class Place:
    """Where one ceiling writes its logs and each run's TMPDIR.

    Shared (the default, and every ceiling that runs alone): gen_large's
    directory and the caller's TMPDIR, as before. Private (a concurrent
    ceiling): a new directory under tests/.out/scale-tmp/ holding logs/ and
    tmp/; on exit only those directories are removed, and only when empty,
    so nothing the place did not create is deleted.
    """

    def __init__(self, name, private=False):
        self.name = name
        self.private = private
        self.base = None
        self.logs = gen_large.OUT
        self.tmp = os.environ.get("TMPDIR")

    def __enter__(self):
        if self.private:
            os.makedirs(SCALE_TMP, exist_ok=True)
            self.base = tempfile.mkdtemp(prefix="%s-" % self.name, dir=SCALE_TMP)
            self.logs = os.path.join(self.base, "logs")
            self.tmp = os.path.join(self.base, "tmp")
            os.mkdir(self.logs)
            os.mkdir(self.tmp)
        else:
            os.makedirs(self.logs, exist_ok=True)
        return self

    def __exit__(self, *exc):
        if self.private:
            self.remove_empty(self.base)
        return False

    @staticmethod
    def remove_empty(base):
        for d in (os.path.join(base, "logs"), os.path.join(base, "tmp"), base):
            try:
                os.rmdir(d)
            except FileNotFoundError:
                pass
            except OSError:
                print("  left %s: not empty" % d, flush=True)

    def disk_paths(self):
        return [self.logs, self.tmp or tempfile.gettempdir()]


def runs(log, n_warm, place, binary=None):
    out = []
    for _ in range(1 + n_warm):
        with tempfile.TemporaryDirectory(dir=place.tmp) as tmp:
            out.append(run_once(log, tmp, binary))
        if out[-1]["exit"] != 0:
            break
    return out


def summary(rs):
    def stat(k):
        v = [r[k] for r in rs]
        return {"cold": v[0], "median": statistics.median(v[1:] or v), "min": min(v), "max": max(v)}
    s = {"runs": len(rs), "exit": rs[0]["exit"], "rss": stat("rss"), "scratch": stat("scratch"),
         "wall": stat("wall"), "stderr": rs[0]["stderr"], "min_free": min(r["min_free"] for r in rs),
         "footprint": stat("footprint"), "footprint_source": rs[0]["footprint_source"]}
    inferred = [r["signal_inferred"] for r in rs if "signal_inferred" in r]
    if inferred:
        s["signal_inferred"] = inferred[0]
    return s


def budget_verdict(rec, limit=BUDGET):
    """Pass or fail against the budget: the largest figure over every run of the ceiling."""
    figures, sources = [], set()
    for key in ("at_result", "largest_result"):
        if key in rec and "footprint" in rec[key]:
            figures.append(rec[key]["footprint"]["max"])
            sources.add(rec[key]["footprint_source"])
    past = rec.get("past_result", {})
    if "footprint" in past:
        figures.append(past["footprint"])
        sources.add(past["footprint_source"])
    if not figures:
        return {"limit_bytes": limit, "verdict": "unknown", "measure": None}
    top = max(figures)
    measure = FOOTPRINT if sources == {FOOTPRINT} else RSS_ONLY
    return {"limit_bytes": limit, "measure": measure, "max_bytes": top, "margin_bytes": limit - top,
            "verdict": "pass" if top <= limit else "fail",
            "covers": "every run at the ceiling, the largest count that loads, and the run past it"}


def measure(name, n_warm, place=None, spec=None, binary=None, mode="alone", free=free_bytes):
    shape, at, past, what, step = spec or CEILINGS[name]
    place = place or Place(name)
    say = lambda m: print("  %s: %s" % (name, m), flush=True)  # noqa: E731

    def loads(n):
        log = generate(shape, n, place.logs, free)
        try:
            with tempfile.TemporaryDirectory(dir=place.tmp) as tmp:
                r = run_once(log, tmp, binary)
        finally:
            os.remove(log)
        return r["exit"] == 0, r

    def bisect(lo, hi):
        """The largest n in [lo, hi) that loads, to within step; lo must load."""
        while hi - lo > step:
            mid = (lo + hi) // 2
            ok, _ = loads(mid)
            lo, hi = (mid, hi) if ok else (lo, mid)
            say("bisect %s: [%d, %d)" % (shape, lo, hi))
        return lo

    rec = {"ceiling": name, "bounds": what, "shape": shape, "run_mode": mode}
    if at is None:
        # The record is the RDD's v1 view; its size per partition is found by
        # bisection against the real 64 MiB ceiling.
        hi = 100_000
        while loads(hi)[0]:
            hi *= 2
        at = bisect(hi // 2, hi)
        past = at + step
        rec["note"] = "at is the largest partition count that loads, to within %d" % step
    rec["at"], rec["past"] = at, past
    log = generate(shape, at, place.logs, free)
    try:
        rec["log_bytes"] = os.path.getsize(log)
        rs = runs(log, n_warm, place, binary)
    finally:
        os.remove(log)
    rec["at_result"] = summary(rs)
    if rs[0]["exit"] != 0 and step:
        lo = 1_000
        while True:
            ok, _ = loads(lo * 2)
            if not ok or lo * 2 >= at:
                break
            lo *= 2
        best = bisect(lo, min(lo * 2, at))
        log = generate(shape, best, place.logs, free)
        try:
            rec["largest_loading"] = best
            rec["largest_log_bytes"] = os.path.getsize(log)
            rec["largest_result"] = summary(runs(log, n_warm, place, binary))
        finally:
            os.remove(log)
    ok, r = loads(past)
    rec["past_result"] = {"exit": r["exit"], "stdout_bytes": r["stdout_bytes"], "stderr": r["stderr"],
                          "scratch_left": r["left"], "refused_cleanly": (not ok and r["exit"] == 6 and r["stdout_bytes"] == 0
                                                                       and not r["left"]),
                          "rss": r["rss"], "footprint": r["footprint"], "footprint_source": r["footprint_source"]}
    rec["budget"] = budget_verdict(rec)
    return rec


def plan(names, jobs, sizes):
    """(concurrent, alone): which ceilings may share the machine, in order."""
    if jobs <= 1:
        return [], list(names)
    together, alone = [], []
    for n in names:
        size = sizes.get(n)
        small = n not in ALWAYS_ALONE and size is not None and size < SMALL_LOG
        (together if small else alone).append(n)
    if len(together) < 2:
        return [], list(names)
    return together, alone


def run_all(names, warm, jobs=1, binary=None, ceilings=None, on_result=None, free=free_bytes):
    """Measures `names`; returns (results, errors). Stops starting new
    ceilings after a disk error; ceilings already running finish."""
    table = ceilings or CEILINGS
    stop = threading.Event()
    results, errors = [], []
    sizes = {}
    if jobs > 1:
        os.makedirs(gen_large.OUT, exist_ok=True)
        for n in names:
            shape, at = table[n][0], table[n][1]
            sizes[n] = None if at is None else estimate(shape, at)
    together, alone = plan(names, jobs, sizes)

    def one(name, private, mode):
        if stop.is_set():
            return
        print("measuring %s (%s)" % (name, mode), flush=True)
        try:
            with Place(name, private) as place:
                check_disk(name, place.disk_paths(), free)
                rec = measure(name, warm, place, table[name], binary, mode, free)
        except DiskError as e:
            stop.set()
            errors.append(str(e))
            return
        results.append(rec)
        if on_result:
            on_result(rec)

    if together:
        mode = "concurrent (jobs=%d)" % jobs
        with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
            for f in [pool.submit(one, n, True, mode) for n in together]:
                f.result()
    for n in alone:
        one(n, False, "alone")
    return results, errors


def mib(v):
    return "%.1f" % (v / 2**20)


def row(label, n, s):
    foot = s.get("footprint")
    tail = "%s (%s to %s)%s" % (mib(foot["median"]), mib(foot["min"]), mib(foot["max"]),
                                "" if s.get("footprint_source") == FOOTPRINT else " (RSS)") if foot else "n/a"
    return "| %s | %s | %d | %s (%s to %s) | %s (%s to %s) | %.1f (%.1f to %.1f) | %d | %s |\n" % (
        label, format(n, ","), s["exit"], mib(s["rss"]["median"]), mib(s["rss"]["min"]), mib(s["rss"]["max"]),
        mib(s["scratch"]["median"]), mib(s["scratch"]["min"]), mib(s["scratch"]["max"]),
        s["wall"]["median"], s["wall"]["min"], s["wall"]["max"], s["runs"], tail)


def render(results, host):
    order = list(CEILINGS)
    results = sorted(results, key=lambda r: order.index(r["ceiling"]) if r["ceiling"] in order else len(order))
    js = {"host": host, "budget_bytes": BUDGET, "results": results}
    md = ["Host: %s. Request: `/applications/APP/environment` (full scope). Figures are the median of the warm runs, with the range "
          "over every run (the first is cold); memory and scratch in MiB, wall time in seconds. Peak "
          "footprint is the physical footprint from `/usr/bin/time -l`, which counts compressed memory; "
          "where marked (RSS), the platform has none and peak RSS stands in.\n\n" % host,
          "| Input | Count | Exit | Peak RSS | Scratch high-water | Wall | Runs | Peak footprint |\n",
          "| --- | --- | --- | --- | --- | --- | --- | --- |\n"]
    for r in results:
        md.append(row("`%s` at `%s`" % (r["shape"], r["ceiling"]), r["at"], r["at_result"]))
        if "largest_result" in r:
            md.append(row("`%s`, largest that loads" % r["shape"], r["largest_loading"], r["largest_result"]))
    md.append("\nPast each ceiling:\n\n")
    for r in results:
        p = r["past_result"]
        md.append("- `%s` %s: exit %d, %s.\n" % (r["shape"], format(r["past"], ","), p["exit"],
                  "refused cleanly" if p["refused_cleanly"] else "NOT refused cleanly: %r" % p))
    md.append("\nMemory budget: at most %s bytes (1.5 GiB) of physical footprint at any one ceiling, over "
              "every run recorded for it:\n\n" % format(BUDGET, ","))
    md.append("| Ceiling | Verdict | Largest (MiB) | Margin (MiB) | Measure | Run mode |\n")
    md.append("| --- | --- | --- | --- | --- | --- |\n")
    for r in results:
        b = r.get("budget") or budget_verdict(r)
        if b["verdict"] == "unknown":
            md.append("| `%s` | unknown | n/a | n/a | n/a | %s |\n" % (r["ceiling"], r.get("run_mode", "alone")))
        else:
            md.append("| `%s` | %s | %s | %s | %s | %s |\n" % (r["ceiling"], b["verdict"], mib(b["max_bytes"]),
                      mib(b["margin_bytes"]), b["measure"], r.get("run_mode", "alone")))
    return js, "".join(md)


def write(results, out=None):
    out = out or lib.OUT
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=lib.ROOT, stdout=subprocess.PIPE,
                            text=True).stdout.strip()
    host = "%s %s, %s, Python %s, commit %s" % (platform.system(), platform.machine(), platform.platform(),
                                               platform.python_version(), commit)
    js, md = render(results, host)
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "scale.json"), "w") as f:
        json.dump(js, f, indent=1)
    with open(os.path.join(out, "scale.md"), "w") as f:
        f.write(md)
    print("wrote %s" % os.path.join(out, "scale.md"))


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--warm", type=int, default=10)
    ap.add_argument("--jobs", type=int, default=1,
                    help="ceilings with a log under 2 GB measured at once (task ceilings always alone)")
    ap.add_argument("--binary", help="the bloodpipe to measure (default: ./bloodpipe at the repository root)")
    ap.add_argument("ceiling", nargs="*")
    a = ap.parse_args(argv)
    if a.binary and not (os.path.isfile(a.binary) and os.access(a.binary, os.X_OK)):
        ap.error("--binary %s is not an executable file" % a.binary)
    if a.jobs < 1:
        ap.error("--jobs must be at least 1")
    for c in a.ceiling:
        if c not in CEILINGS:
            ap.error("unknown ceiling %s; choose from %s" % (c, ", ".join(CEILINGS)))
    binary = os.path.abspath(a.binary) if a.binary else lib.binary()
    names = a.ceiling or list(CEILINGS)
    results = []
    path = os.path.join(lib.OUT, "scale.json")
    if os.path.exists(path):
        with open(path) as f:
            results = [r for r in json.load(f)["results"] if r["ceiling"] not in names]
    lock = threading.Lock()

    def done(rec):
        with lock:
            results.append(rec)
            write(results)
            b = rec["budget"]
            if b["verdict"] != "unknown":
                print("  %s: budget %s, largest %s MiB, margin %s MiB (%s)" % (
                    rec["ceiling"], b["verdict"], mib(b["max_bytes"]), mib(b["margin_bytes"]), b["measure"]),
                    flush=True)

    _done, errors = run_all(names, a.warm, a.jobs, binary=binary, on_result=done)
    if errors:
        raise SystemExit("\n".join(errors))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
