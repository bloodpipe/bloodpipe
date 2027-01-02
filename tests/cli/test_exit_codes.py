#!/usr/bin/env python3
"""Exit codes and streams for every row of contracts/cli.md (FR-08.5, CLI-03, CLI-04, CLI-06 to CLI-08).

Expected codes and texts come from contracts/cli.md and contracts/registry.md.
Also: a broken stdout pipe exits 1 with OUTPUT_FAILED on stderr; SIGINT sent
to a run on the largest ceiling input (a smoke test; the deterministic
interrupt test is in cli/run_tests.blood) gives exit 130 with empty stdout or
a normal finish, and never leaves a bloodpipe-* directory; and no run exits
101, Blood's default overflow trap.

Slice 002 (T071; spec SO-13; V07): SIGINT and SIGTERM smoke runs on a
200-segment rolling set and on a Zstandard file give the same outcomes and
leave no scratch directory (the whole run can end before the signal lands;
cli/run_tests.blood injects a signal mid-read, deterministically, for plain
and Zstandard multi-segment reads); a broken pipe on a rolling
input exits 1; and every slice 002 vector that is refused exits with its
code's row in contracts/registry.md.
"""

import json
import os
import re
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
    suite.check("--version", (r.code, r.out, r.err) == (0, b"bloodpipe 0.2.0\n", b""), r)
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
    # Slices 005 and 006 made `check` and `tui` available, so no command is
    # unavailable and CLI-04's "not available" message has no case here.
    r = run(["tui", "--help"])
    suite.check("tui --help exits 0 with its usage on stdout", r.code == 0 and r.out.startswith(b"Usage: bloodpipe tui ") and not r.err, r)
    r = run(["demo", "--help"])
    suite.check("demo --help exits 0 with its usage on stdout", r.code == 0 and r.out.startswith(b"Usage: bloodpipe demo\n") and not r.err, r)
    r = run(["demo", "extra"])
    suite.check("demo with an argument exits 2 with its usage message",
                r.code == 2 and r.out == b"" and r.err.endswith(b"Run 'bloodpipe demo --help' for usage.\n"), r)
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

    # DEMO1: `demo` runs diff and check on the bundled example logs, with no
    # input, and leaves no temporary files behind.
    d = subprocess.run([harness.binary(), "demo"], stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    codes.append(d.returncode)
    suite.check("demo exits 0 and prints diff and check on the bundled logs",
                d.returncode == 0 and d.stderr == b""
                and b"wall time: 12.00 s -> 15.00 s, +3.00 s (+25.00%)" in d.stdout
                and b"Check: breach\n" in d.stdout and b"The check exits 5:" in d.stdout, (d.returncode, d.stderr))
    suite.equal("no temporary directory left after demo", [n for n in os.listdir(tmp) if n.startswith("bloodpipe-")], [])

    # Slice 003 (T057; FR-08.9; AC-07): diff. Exit 6 for a lowered limit is
    # covered through the library entry point by cli/run_tests.blood (the
    # binary always uses the brief's limits); here the ceiling input below
    # reaches it for real on the baseline side.
    c = harness.vector_input("candidate-c")
    r = run(["diff", "--json", b, c])
    suite.equal("diff of a slower complete candidate exits 0", r.code, 0)
    r = run(["diff", b, c])
    suite.equal("diff text exits 0", r.code, 0)
    r = run(["diff", "--help"])
    suite.check("diff --help exits 0 on stdout", r.code == 0 and r.out and not r.err, r)
    for args in (["--json", b], ["--json", b, c, b], ["--json", "--top", "3", b, c],
                 ["--json", "--summary", "--fields", "deltas", b, c], ["--json", "--fields", "nope", b, c]):
        r = run(["diff"] + args)
        suite.equal("diff %s exits 2" % args[1:2], r.code, 2)
        suite.equal("diff %s gives the diff USAGE envelope" % args[1:2], r.out,
                    harness.example_003("diff-usage.json"))
    r = run(["diff", "--fields", "deltas", b, c])
    suite.check("diff --fields without --json exits 2 on stderr",
                (r.code, r.out) == (2, b"") and r.err.endswith(b"Run 'bloodpipe diff --help' for usage.\n"), r)
    missing = os.path.join(out, "missing.jsonl")
    r = run(["diff", "--json", missing, c])
    suite.check("a refused baseline exits 3", r.code == 3 and b'"side":"baseline"' in r.out, r)
    r = run(["diff", "--json", b, missing])
    suite.check("a refused candidate exits 3", r.code == 3 and b'"side":"candidate"' in r.out, r)
    r = run(["diff", "--json", "--strict", b, harness.vector_input("truncated-last")])
    suite.equal("diff --strict rejection exits 3", r.code, 3)
    r = run(["diff", "--json", b, harness.vector_input("truncated-last")])
    suite.equal("an inconclusive diff exits 4", r.code, 4)
    r = run(["diff", "--json", over, b])
    suite.check("a ceiling on the baseline exits 6", r.code == 6 and b'"side":"baseline"' in r.out, r)
    read, write = os.pipe()
    os.close(read)
    proc = subprocess.run([harness.binary(), "diff", "--json", b, c], stdin=subprocess.DEVNULL, stdout=write,
                          stderr=subprocess.PIPE, env=harness.base_env())
    os.close(write)
    codes.append(proc.returncode)
    suite.equal("diff to a closed stdout pipe exits 1", proc.returncode, 1)
    p = subprocess.Popen([harness.binary(), "diff", "--json", big, big], stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    time.sleep(0.02)
    p.send_signal(signal.SIGINT)
    sout, serr = p.communicate(timeout=300)
    codes.append(p.returncode)
    if p.returncode == 130:
        suite.equal("diff interrupted: no stdout", sout, b"")
    else:
        suite.check("diff interrupt smoke: a normal finish", p.returncode == 0, p.returncode)
    print("test_exit_codes: diff SIGINT smoke run exited %d" % p.returncode)
    suite.equal("no scratch directory left after diff", [n for n in os.listdir(tmp) if n.startswith("bloodpipe-")], [])
    slice005(suite, codes, run, out, tmp, big, over, env)
    slice002(suite, codes, out, tmp, big, env)
    suite.check("no run exits 101", 101 not in codes, codes)
    shutil.rmtree(out, ignore_errors=True)
    return suite.finish()


def slice005(suite, codes, run, out, tmp, big, over, env):
    """Slice 005 (T017; spec POL-11, CHK-02, CHK-03; brief section 5): check's
    exit codes 0, 2, 3, 4, 5, 6 and 1 and its streams, and an interrupt."""
    b, c = harness.vector_input("baseline-b"), harness.vector_input("candidate-c")
    lim = ["--comparable", "--max-runtime-increase-pct", "10"]
    with open(os.path.join(harness.CONTRACTS_005, "examples", "check-usage.json"), "rb") as f:
        usage = f.read()
    r = run(["check", "--json"] + lim + [b, b])
    suite.check("a passing check exits 0 on stdout", (r.code, r.err) == (0, b"") and b'"status":"complete"' in r.out, r)
    r = run(["check", "--json"] + lim + [b, c])
    suite.check("a breach exits 5", (r.code, r.err) == (5, b"") and b'"status":"breach"' in r.out, r)
    r = run(["check"] + lim + [b, c])
    suite.check("a breach in text exits 5", r.code == 5 and r.out.startswith(b"Check: breach\n") and not r.err, r)
    r = run(["check", "--json", "--max-runtime-increase-pct", "10", b, c])
    suite.check("a check without --comparable exits 4", r.code == 4 and b'"COMPARABLE_NOT_ASSERTED"' in r.out, r)
    r = run(["check", "--json"] + lim + [b, harness.vector_input("truncated-last")])
    suite.check("a partial side exits 4", r.code == 4 and b'"PARTIAL_INPUT"' in r.out, r)
    r = run(["check", "--help"])
    suite.check("check --help exits 0 on stdout", r.code == 0 and r.out.startswith(b"Usage: bloodpipe check") and not r.err, r)
    missing = os.path.join(out, "missing.jsonl")
    for args in (["--json", "--comparable", b, c], ["--json"] + lim + [b], ["--json"] + lim + [b, c, b],
                 ["--json", "--top", "3"] + lim + [b, c], ["--json", "--comparable", "--max-runtime-increase-pct", "10.001", missing, c]):
        r = run(["check"] + args)
        suite.equal("check %s exits 2 with the check USAGE envelope" % args[1:3], (r.code, r.out, r.err), (2, usage, b""))
    r = run(["check", "--comparable", b, c])
    suite.check("a check usage error in text exits 2 on stderr, naming no path",
                (r.code, r.out) == (2, b"") and r.err.endswith(b"Run 'bloodpipe check --help' for usage.\n")
                and b.encode() not in r.err, r)
    r = run(["check", "--json"] + lim + [missing, c])
    suite.check("a refused baseline exits 3", r.code == 3 and b'"command":"check"' in r.out and b'"side":"baseline"' in r.out, r)
    r = run(["check", "--json", "--strict"] + lim + [b, harness.vector_input("truncated-last")])
    suite.check("a strict rejection exits 3", r.code == 3 and b'"side":"candidate"' in r.out, r)
    r = run(["check", "--json"] + lim + [over, b])
    suite.check("a ceiling on the baseline exits 6", r.code == 6 and b'"side":"baseline"' in r.out, r)
    read, write = os.pipe()
    os.close(read)
    proc = subprocess.run([harness.binary(), "check", "--json"] + lim + [b, c], stdin=subprocess.DEVNULL, stdout=write,
                          stderr=subprocess.PIPE, env=harness.base_env())
    os.close(write)
    codes.append(proc.returncode)
    suite.equal("check to a closed stdout pipe exits 1, never a pass or a breach", proc.returncode, 1)
    p = subprocess.Popen([harness.binary(), "check", "--json"] + lim + [big, big], stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    time.sleep(0.02)
    p.send_signal(signal.SIGINT)
    sout, serr = p.communicate(timeout=300)
    codes.append(p.returncode)
    if p.returncode == 130:
        suite.equal("check interrupted: no stdout", sout, b"")
    else:
        suite.check("check interrupt smoke: a normal finish", p.returncode in (0, 4, 5) and sout.endswith(b"\n"), p.returncode)
    print("test_exit_codes: check SIGINT smoke run exited %d" % p.returncode)
    suite.equal("no scratch directory left after check", [n for n in os.listdir(tmp) if n.startswith("bloodpipe-")], [])


def registry_exits():
    """{code: exit} from 001a's contracts/registry.md, which slice 002 extends."""
    out = {}
    with open(os.path.join(harness.CONTRACTS, "registry.md"), encoding="utf-8") as f:
        for line in f:
            m = re.match(r"\| `([A-Z_]+)` \| (\d+) \|", line)
            if m:
                out[m.group(1)] = int(m.group(2))
    return out


def interrupted(suite, codes, label, args, env, tmp, sig):
    p = subprocess.Popen([harness.binary(), "analyse", "--json"] + args, stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    time.sleep(0.05)
    p.send_signal(sig)
    sout, serr = p.communicate(timeout=300)
    codes.append(p.returncode)
    if p.returncode == 130:
        suite.equal("%s: no stdout" % label, sout, b"")
        suite.equal("%s: stderr" % label, serr, b"bloodpipe: INTERRUPTED: Interrupted; no report was written.\n")
    else:
        suite.check("%s: a normal finish" % label, p.returncode in (0, 4) and json.loads(sout)["status"] != "error",
                    p.returncode)
    print("test_exit_codes: %s exited %d" % (label, p.returncode))
    suite.equal("%s: no scratch directory left" % label, [n for n in os.listdir(tmp) if n.startswith("bloodpipe-")], [])


def slice002(suite, codes, out, tmp, big, env):
    from compression import zstd

    with open(big, "rb") as f:
        data = f.read()
    lines = data.splitlines(keepends=True)
    rolling = os.path.join(out, "eventlog_v2_app-interrupt")
    os.makedirs(rolling)
    step = -(-len(lines) // 200)
    for k in range(200):
        with open(os.path.join(rolling, "events_%d_app-interrupt" % (k + 1)), "wb") as f:
            f.write(b"".join(lines[k * step:(k + 1) * step]))
    open(os.path.join(rolling, "appstatus_app-interrupt"), "wb").close()
    packed = os.path.join(out, "stages-at.jsonl.zstd")
    with open(packed, "wb") as f:
        f.write(zstd.compress(data))
    for sig in (signal.SIGINT, signal.SIGTERM):
        interrupted(suite, codes, "%s on a 200-segment set" % sig.name, [rolling], env, tmp, sig)
        interrupted(suite, codes, "%s on a Zstandard file" % sig.name, [packed], env, tmp, sig)
    read, write = os.pipe()
    os.close(read)
    proc = subprocess.run([harness.binary(), "analyse", "--json", harness.vector_input("rolling-b3")],
                          stdin=subprocess.DEVNULL, stdout=write, stderr=subprocess.PIPE, env=harness.base_env())
    os.close(write)
    codes.append(proc.returncode)
    suite.equal("a rolling input to a closed stdout pipe exits 1", proc.returncode, 1)
    sys.path.insert(0, os.path.join(os.path.dirname(HERE), "inputs"))
    from test_rolling import ROLLING  # noqa: E402
    from test_codecs import CODEC_VECTORS  # noqa: E402
    from test_vendor import VENDOR  # noqa: E402
    exits, seen = registry_exits(), set()
    for name in ROLLING + CODEC_VECTORS + VENDOR:
        want = harness.expectation(name)
        if want["status"] != "error":
            continue
        code = want["error"]["code"]
        seen.add(code)
        r = harness.run(["analyse", "--json", "--", harness.vector_input(name)])
        codes.append(r.code)
        suite.equal("%s (%s) exits as its registry row" % (name, code), r.code, exits[code])
    print("test_exit_codes: slice 002 refusals checked: %s" % ", ".join(sorted(seen)))
    # UNSAFE_DIRECTORY_ENTRY needs a symlink or FIFO made at run time; its
    # exit 3 is checked by tests/inputs/test_rolling.py.
    for code in ("DUPLICATE_SEGMENT", "AMBIGUOUS_ORDER", "CORRUPT_STREAM"):
        suite.check("slice 002's %s is triggered by a vector" % code, code in seen, sorted(seen))


if __name__ == "__main__":
    sys.exit(main())
