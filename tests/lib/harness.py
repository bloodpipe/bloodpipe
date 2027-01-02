"""Shared helpers for Bloodpipe's end-to-end suites (research R11, R12).

Python 3 standard library only. Expected values never come from Bloodpipe:
they are loaded from oracle/ through oracle/check.py's `resolve`, or computed
here independently of Bloodpipe (the nonblank line count of SC-04).
"""

import json
import os
import subprocess
import sys

TESTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(TESTS)
ORACLE = os.path.join(ROOT, "oracle")
VECTORS = os.path.join(ORACLE, "vectors")
CONTRACTS = os.path.join(ROOT, "specs", "001-analyse-plain-log", "contracts")
CONTRACTS_003 = os.path.join(ROOT, "specs", "003-findings-and-diff", "contracts")
CONTRACTS_005 = os.path.join(ROOT, "specs", "005-check", "contracts")
OUT = os.path.join(TESTS, ".out")

sys.path.insert(0, ORACLE)
sys.path.insert(0, VECTORS)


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


def base_env():
    """A small, fixed environment, so no ambient setting can reach a run."""
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "TZ": "UTC"}
    if "TMPDIR" in os.environ:
        env["TMPDIR"] = os.environ["TMPDIR"]
    return env


def run(args, env=None, timeout=600, cwd=None):
    """Runs ./bloodpipe with `args`, stdin closed, and returns a Run."""
    proc = subprocess.run(
        [binary()] + list(args),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=base_env() if env is None else env,
        timeout=timeout,
        cwd=cwd,
    )
    return Run(proc.stdout, proc.stderr, proc.returncode)


def compact(document):
    """An oracle expectation serialised as Bloodpipe must print it: compact,
    in the expectation's own key order, UTF-8, followed by LF."""
    text = json.dumps(document, separators=(",", ":"), ensure_ascii=False)
    return text.encode("utf-8") + b"\n"


def expectation(name):
    """The full tolerant envelope for oracle vector `name`, via check.py."""
    import check  # noqa: E402  (oracle/check.py, on sys.path above)

    return check.resolve(name)


def vector_spec(name):
    with open(os.path.join(VECTORS, name, "expected.json"), encoding="utf-8") as f:
        return json.load(f)


def vector_input(name):
    """The input file a vector names in its expected.json ("events")."""
    spec = vector_spec(name)
    return os.path.join(VECTORS, name, spec.get("events", "events.jsonl"))


def error_envelope(code):
    import check  # noqa: E402

    return check.error_expectation(code)


def example_003(filename):
    """Slice 003's contract example `filename` as this build prints it: only
    `schema_version` changes (oracle/check.py example_003)."""
    import check  # noqa: E402

    return check.example_003(os.path.join(CONTRACTS_003, "examples", filename))


def diff(args, env=None, timeout=600, cwd=None):
    """Runs `./bloodpipe diff` with `args` (options and both paths) and
    returns a Run with stdout and stderr as bytes and the exit code."""
    return run(["diff"] + list(args), env=env, timeout=timeout, cwd=cwd)


def diff_names():
    """The oracle's hand-written diff pairs, oracle/diffs/<name>.json."""
    import check  # noqa: E402

    return check.diff_names()


def diff_runs(name):
    """Every run of one oracle diff pair, through oracle/check.py's loader:
    dicts with `label`, `args` (after `diff`), `expect` (the whole envelope,
    or None when nothing is printed on stdout) and `exit`."""
    import check  # noqa: E402

    return check.diff_runs(name)


def check(args, env=None, timeout=600, cwd=None):
    """Runs `./bloodpipe check` with `args` (options and both paths) and
    returns a Run with stdout and stderr as bytes and the exit code."""
    return run(["check"] + list(args), env=env, timeout=timeout, cwd=cwd)


def check_names():
    """The oracle's hand-written check pairs, oracle/checks/<name>.json (slice 005)."""
    import check as oracle_check  # noqa: E402

    return oracle_check.check_names()


def load_check_spec(name):
    """The hand-written oracle/checks/<name>.json, as loaded."""
    with open(os.path.join(ORACLE, "checks", name + ".json"), encoding="utf-8") as f:
        return json.load(f)


def check_runs(name):
    """Every run of one oracle check pair, through oracle/check.py's loader:
    dicts with `label`, `args` (after `check`), `expect` (the whole envelope,
    or None when nothing is printed on stdout) and `exit`."""
    import check as oracle_check  # noqa: E402

    return oracle_check.check_runs(name)


def nonblank_lines(path):
    """Counts nonblank physical lines independently of Bloodpipe (SC-04).

    A byte order mark at byte 0 of the file is removed first. A line is the
    bytes between LF terminators, and a final line without LF counts. A line
    is blank when it holds only spaces, tabs and CR.
    """
    with open(path, "rb") as f:
        data = f.read()
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    parts = data.split(b"\n")
    if parts and parts[-1] == b"":
        parts.pop()
    return sum(1 for part in parts if part.strip(b" \t\r") != b"")


class Suite:
    """Collects named checks and reports them; exit status 1 on any failure."""

    def __init__(self, name):
        self.name = name
        self.passed = 0
        self.failed = []

    def check(self, label, ok, detail=""):
        if ok:
            self.passed += 1
        else:
            self.failed.append((label, detail))
            print("FAIL %s: %s" % (label, detail), file=sys.stderr)

    def equal(self, label, got, want):
        self.check(label, got == want, "got %r, want %r" % (got, want))

    def finish(self):
        total = self.passed + len(self.failed)
        print("%s: %d of %d checks passed" % (self.name, self.passed, total))
        return 0 if not self.failed else 1
