#!/usr/bin/env python3
"""Source policy (constitution I and III; research R2, R7).

Fails if any tracked .blood file outside spikes/ uses @overflow(wrap) (except
scala/order.blood, whose exact list of wrapping hash functions
tests/policy/test_api_policy.py pins; 001b research R20), a
std.sys.Net or socket API, or a process-spawning API of std.sys.Process; or if
package.blood grants .Net, .Clock, .Tty, .Db or .Scheduler; or if any file under
compare/ names std.sys.Fs, std.sys.Env or std.sys.Random (slice 003); or if
any non-test file under codec/ or source/ names the clock service
std.sys.Clock, or any ordering in source/inventory.blood or
source/rollover.blood (a sort_by and every function it calls) reads a
modification time (slice 002 T072; spec INV-04, VEN-04). The .Process
capability is granted only for std.sys.Signals (research R2).

Slice 001c (task T015; its research R2): `serve` adds .Net and .Clock to the
capabilities, and serve/ and testhooks/ may name std.sys.Net and
std.sys.Process (the guard layers, and the guard tests' control cases).
tests/policy/test_serve_policy.py checks their use instead.
"""

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

import harness  # noqa: E402

FORBIDDEN = [
    (r"@overflow\(\s*wrap\s*\)", "@overflow(wrap)"),
    (r"\bstd\.sys\.Net\b", "std.sys.Net"),
    (r"\bstd\.sys\.Unix\b", "a socket API (std.sys.Unix)"),
    (r"\bstd\.os\.(socket|connect|bind|listen|accept)\b", "a socket API"),
    (r"\bstd\.sys\.Process\.", "a std.sys.Process API"),
    (r"\bstd\.sys\.(command|spawn|spawn_io|run|run_bytes|exec)\b", "a process-spawning API"),
    (r"\bstd\.os\.(fork|exec\w*|spawn\w*|posix_spawn)\b", "a process-spawning API"),
]
FORBIDDEN_CAPS = [".Tty", ".Db", ".Scheduler"]
# Patterns test_serve_policy.py checks instead under these directories.
SERVE_EXEMPT = {"std.sys.Net", "a std.sys.Process API", "a process-spawning API"}
SERVE_DIRS = ("serve/", "testhooks/")


def tracked_blood():
    out = subprocess.run(["git", "ls-files", "-z", "--", "*.blood"], cwd=harness.ROOT, stdout=subprocess.PIPE, check=True)
    files = [f for f in out.stdout.decode().split("\0") if f]
    return [f for f in files if not f.startswith("spikes/")]


def strip_comments(text):
    return "\n".join(line.split("//", 1)[0] for line in text.splitlines())


def block_at(text, i):
    """The text from the brace at or after i to its matching close."""
    start = text.index("{", i)
    depth = 0
    for j in range(start, len(text)):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                return text[start:j + 1]
    raise ValueError("unbalanced braces")


def function_bodies(text):
    """{name: body} of every top-level fn, keyed by its final name component."""
    out = {}
    for m in re.finditer(r"^(?:pub |priv )?fn ([\w.]+)\(", text, re.M):
        out[m.group(1).split(".")[-1]] = block_at(text, m.end())
    return out


def ordering_reads_time(text):
    """[(what, function)] for every sort_by closure, or function it calls
    (followed through the file's own functions), that names a time."""
    bodies = function_bodies(text)
    hits = []
    for m in re.finditer(r"\.sort_by\s*\{", text):
        todo, seen = [("sort_by at offset %d" % m.start(), block_at(text, m.end() - 1))], set()
        while todo:
            label, body = todo.pop()
            if re.search(r"mtime|modified|Timestamp|std\.sys\.Clock", body):
                hits.append(label)
            for call in re.findall(r"\b(\w+)\(", body):
                if call in bodies and call not in seen:
                    seen.add(call)
                    todo.append((call, bodies[call]))
    return hits


def main():
    suite = harness.Suite("test_source_policy")
    files = tracked_blood()
    suite.check("some .blood files are scanned", len(files) > 20, len(files))
    for rel in files:
        with open(os.path.join(harness.ROOT, rel), encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                code = line.split("//", 1)[0]
                for pattern, what in FORBIDDEN:
                    if what == "@overflow(wrap)" and rel == "scala/order.blood":
                        continue
                    if what in SERVE_EXEMPT and rel.startswith(SERVE_DIRS):
                        continue
                    if re.search(pattern, code):
                        suite.check("%s:%d uses %s" % (rel, n, what), False, line.strip())
    # Slice 003 (T065; brief section 9): the comparison has no file system,
    # environment or randomness: compare/ names none of those services.
    compare = [f for f in files if f.startswith("compare/")]
    suite.check("compare/ files are scanned", len(compare) >= 4, compare)
    for rel in compare:
        with open(os.path.join(harness.ROOT, rel), encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                code = line.split("//", 1)[0]
                m = re.search(r"\bstd\.sys\.(Fs|Env|Random)\b", code)
                if m:
                    suite.check("%s:%d names std.sys.%s" % (rel, n, m.group(1)), False, line.strip())
    # Slice 002 (T072): no clock in codec/ or source/, and no ordering that
    # reads a modification time.
    layered = [f for f in files if f.startswith(("codec/", "source/")) and not f.endswith("_tests.blood")]
    suite.check("codec/ and source/ files are scanned", len(layered) >= 12, layered)
    for rel in layered:
        with open(os.path.join(harness.ROOT, rel), encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                if re.search(r"\bstd\.sys\.Clock\b", line.split("//", 1)[0]):
                    suite.check("%s:%d names std.sys.Clock" % (rel, n), False, line.strip())
    for rel in ("source/inventory.blood", "source/rollover.blood"):
        with open(os.path.join(harness.ROOT, rel), encoding="utf-8") as f:
            text = strip_comments(f.read())
        suite.check("%s has an ordering to check" % rel, ".sort_by" in text, rel)
        suite.equal("%s: orderings that read a time" % rel, ordering_reads_time(text), [])
    # The check itself detects a time read in a comparator.
    planted = "fn cmp(a: E, b: E) -> Ordering { if a.mtime < b.mtime { .Less } else { .Equal } }\nfn f() { v.sort_by { a, b => cmp(a, b) } }\n"
    suite.equal("a comparator that reads mtime is detected", len(ordering_reads_time(planted)), 1)
    with open(os.path.join(harness.ROOT, "package.blood"), encoding="utf-8") as f:
        manifest = f.read()
    caps = re.search(r"caps:\s*\[([^\]]*)\]", manifest)
    granted = [c.strip() for c in caps.group(1).split(",")] if caps else []
    for cap in FORBIDDEN_CAPS:
        suite.check("package.blood does not grant %s" % cap, cap not in granted, granted)
    suite.equal("package.blood grants exactly the planned capabilities",
                sorted(granted), sorted([".Env", ".Fs", ".Stdio", ".Random", ".Process", ".Net", ".Clock"]))
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
