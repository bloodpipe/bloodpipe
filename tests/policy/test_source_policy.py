#!/usr/bin/env python3
"""Source policy (constitution I and III; research R2, R7).

Fails if any tracked .blood file outside spikes/ uses @overflow(wrap) (except
scala/order.blood, whose exact list of wrapping hash functions
tests/policy/test_api_policy.py pins; 001b research R20), a
std.sys.Net or socket API, or a process-spawning API of std.sys.Process; or if
package.blood grants .Net, .Clock, .Tty, .Db or .Scheduler; or if any file under
compare/ names std.sys.Fs, std.sys.Env or std.sys.Random (slice 003). The .Process
capability is granted only for std.sys.Signals (research R2).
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
FORBIDDEN_CAPS = [".Net", ".Clock", ".Tty", ".Db", ".Scheduler"]


def tracked_blood():
    out = subprocess.run(["git", "ls-files", "-z", "--", "*.blood"], cwd=harness.ROOT, stdout=subprocess.PIPE, check=True)
    files = [f for f in out.stdout.decode().split("\0") if f]
    return [f for f in files if not f.startswith("spikes/")]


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
    with open(os.path.join(harness.ROOT, "package.blood"), encoding="utf-8") as f:
        manifest = f.read()
    caps = re.search(r"caps:\s*\[([^\]]*)\]", manifest)
    granted = [c.strip() for c in caps.group(1).split(",")] if caps else []
    for cap in FORBIDDEN_CAPS:
        suite.check("package.blood does not grant %s" % cap, cap not in granted, granted)
    suite.equal("package.blood grants exactly the planned capabilities",
                sorted(granted), sorted([".Env", ".Fs", ".Stdio", ".Random", ".Process"]))
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
