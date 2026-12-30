#!/usr/bin/env python3
"""Exit codes and streams for every row of contracts/cli.md (FR-08.5, CLI-03, CLI-04, CLI-06 to CLI-08).

Expected codes and texts come from contracts/cli.md and contracts/registry.md.
Also: a broken stdout pipe exits 1 with OUTPUT_FAILED on stderr; SIGINT sent
to a run on the largest ceiling input (a smoke test; the deterministic
interrupt test is in cli/run_tests.blood) gives exit 130 with empty stdout or
a normal finish, and never leaves a bloodpipe-* directory; and no run exits
101, Blood's default overflow trap.
"""

import json
import os
import shutil
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "limits"))

import harness  # noqa: E402
import test_ceilings  # noqa: E402

USAGE = harness.compact(harness.error_envelope("USAGE"))


def main():
    suite = harness.Suite("test_exit_codes")
    codes = []

    def run(args, **kw):
        r = harness.run(args, **kw)
        codes.append(r.code)
        return r

    b = harness.vector_input("baseline-b")
    r = run(["--version"])
    suite.check("--version", (r.code, r.out, r.err) == (0, b"bloodpipe 0.1.0\n", b""), r)
    for args in (["--help"], ["-h"], ["analyse", "--help"]):
        r = run(args)
        suite.check("%s exits 0 on stdout" % args, r.code == 0 and r.out and not r.err, r)
    r = run([])
    suite.check("no arguments: exit 2, help on stderr", r.code == 2 and not r.out and b"Usage:" in r.err, r)
    missing = os.path.join(harness.OUT, "does-not-exist.jsonl")
    r = run(["analyse", "--top", "0", missing])
    suite.check("usage error before I/O, text", r.code == 2 and not r.out and r.err.startswith(b"bloodpipe: "), r)
    r = run(["analyse", "--json", "--top", "0", missing])
    suite.check("usage error before I/O, JSON", (r.code, r.out, r.err) == (2, USAGE, b""), r)
    for name in ("api", "serve", "diff", "check", "tui"):
        r = run([name, b])
        want = ("bloodpipe: '%s' is not available in this build.\n" % name).encode()
        suite.check("%s exits 2" % name, (r.code, r.out, r.err) == (2, b"", want), r)
    r = run(["analyse", "--json", b])
    suite.equal("complete exits 0", r.code, 0)
    r = run(["analyse", "--json", harness.vector_input("malformed-middle")])
    suite.equal("partial exits 4", r.code, 4)
    r = run(["analyse", "--json", harness.vector_input("two-applications")])
    suite.equal("refusal exits 3", r.code, 3)
    r = run(["analyse", "--json", "--strict", harness.vector_input("malformed-middle")])
    suite.equal("strict rejection exits 3", r.code, 3)
    for args in (["--summary", "--top", "3"], ["--fields", "tasks"], ["--json", "--fields", "nope"],
                 ["--json", "--fields", "tasks,tasks"], ["--json", "--fields", ""], ["--json", "--fields", "tasks.success"]):
        r = run(["analyse"] + args + [b])
        suite.equal("%s exits 2" % args, r.code, 2)
        if "--json" in args:
            suite.equal("%s gives the USAGE envelope" % args, r.out, USAGE)
    out = os.path.join(harness.OUT, "exit-codes")
    tmp = os.path.join(out, "tmp")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(tmp)
    over = os.path.join(out, "jobs-over.jsonl")
    test_ceilings.write_log(over, test_ceilings.CEILING + 1, 0)
    r = run(["analyse", "--json", over])
    suite.equal("a ceiling exits 6", r.code, 6)
    read, write = os.pipe()
    os.close(read)
    proc = subprocess.run([harness.binary(), "analyse", "--json", b], stdin=subprocess.DEVNULL, stdout=write,
                          stderr=subprocess.PIPE, env=harness.base_env())
    os.close(write)
    codes.append(proc.returncode)
    suite.equal("a closed stdout pipe exits 1", proc.returncode, 1)
    suite.equal("OUTPUT_FAILED on stderr", proc.stderr, b"bloodpipe: OUTPUT_FAILED: The report could not be written.\n")
    big = os.path.join(out, "stages-at.jsonl")
    test_ceilings.write_log(big, test_ceilings.CEILING, test_ceilings.CEILING)
    env = harness.base_env()
    env["TMPDIR"] = tmp
    p = subprocess.Popen([harness.binary(), "analyse", "--json", big], stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    time.sleep(0.02)
    p.send_signal(signal.SIGINT)
    sout, serr = p.communicate(timeout=120)
    codes.append(p.returncode)
    if p.returncode == 130:
        suite.equal("interrupted: no stdout", sout, b"")
        suite.equal("interrupted: stderr", serr, b"bloodpipe: INTERRUPTED: Interrupted; no report was written.\n")
    else:
        suite.check("interrupt smoke: a normal finish", p.returncode == 0 and json.loads(sout)["status"] == "complete",
                    p.returncode)
    print("test_exit_codes: SIGINT smoke run exited %d" % p.returncode)
    suite.equal("no scratch directory left", [n for n in os.listdir(tmp) if n.startswith("bloodpipe-")], [])
    suite.check("no run exits 101", 101 not in codes, codes)
    shutil.rmtree(out, ignore_errors=True)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
