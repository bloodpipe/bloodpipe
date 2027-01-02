#!/usr/bin/env python3
"""An input that changes while a command reads it (slice 004 task T027; SEC-01, SEC-02; brief V07).

Each case runs the command unchanged first (it must succeed), then again,
stopped (SIGSTOP) in a known phase of reading its input, changed under and
resumed (tests/lib/openfiles.py `stop_in_phase`). The phase is observed,
not assumed from timing, and each phase has one correct outcome:

- **Reading:** the process holds the file, or a named segment of the set,
  open and has used at least 10 ms of CPU while holding it, so replay of it
  is under way (checking a segment's codec reads only its first bytes).
  Something has been read, so `analyse` and `diff` must give a partial
  report with the `INPUT_CHANGED` warning and exit 4.
- **Before reading** (a rolling set only): the process holds the set's
  directory, and no file of the set is or has been seen held, with no two
  polls more than 20 ms apart, so no byte has been replayed. A partial report
  may hold only bytes of the input that was opened, so a PATH retargeted to
  another directory now is the `INPUT_CHANGED` refusal: `analyse` and `diff`
  exit 3 with the `INPUT_CHANGED` error.

The same refusal for a segment, rather than the PATH, needs the segment to
change after the inventory recorded it and before any of it is replayed. From outside the process that moment cannot be told
apart from the inventory itself (a change before the inventory is simply
read), so the reading layer's own tests pin it, with a file-system layer
that changes the segment at the exact call: source/reading_tests.blood,
"the first segment changed between the inventory and select" and "the
first segment changed after select".

`api` and `serve` must refuse at load in either phase: exit 3 and their
load-phase INPUT_CHANGED line, answering nothing. No run may leave scratch.
A phase that is not observed within 20 attempts fails the case.

The changes:

- **Symlink retarget:** the PATH is a symbolic link, atomically retargeted
  (rename over it) to a byte-identical copy with another inode. The link has
  the target's name, which decides the codec and layout. Every form of
  tests/lib/v07_inputs.py while reading it (gzip through `analyse` and
  `diff` only: `api` and `serve` refuse gzip by its name), and the rolling
  set before reading it too. For `analyse`, the report must cover the whole
  log: the records of one directory, never a mix of two.
- **Append:** a plain file, or a rolling set's last segment while its first
  is read.
- **Stop, not skip:** a five-segment set whose segment 3 grows while segment
  1 or 2 is read. The report must be partial with `INPUT_CHANGED` and cover
  segments 1 and 2 only: its records equal those of a set of just those two
  segments, so nothing after the change was read.

`diff` changes its baseline; its candidate is the small `baseline-b` vector.

Usage:
    python3 -I tests/inputs/test_v07_changes.py
"""

import json
import os
import shutil
import signal
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(TESTS, "lib"))
sys.path.insert(0, os.path.join(TESTS, "api"))
import harness  # noqa: E402
import gen_large  # noqa: E402
import v07_inputs  # noqa: E402
import openfiles  # noqa: E402

# api: "bloodpipe: INPUT_CHANGED: ..."; serve names the input by position: "bloodpipe: input 1: INPUT_CHANGED: ...".
LOAD_CHANGED = b"INPUT_CHANGED: The input changed or disappeared while it was being read; no answer was given.\n"
ATTEMPTS = 20
PARTIAL, REFUSED = "partial report with INPUT_CHANGED, exit 4", "INPUT_CHANGED error, exit 3"


def free_port():
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def inputs(out):
    """Two byte-identical builds of every form, a and b, under out/a and out/b."""
    log = os.path.join(gen_large.OUT, "local-large-tasks-100k")
    if not os.path.exists(log):
        gen_large.generate("tasks-100k")
    app, a = v07_inputs.build(log, os.path.join(out, "a"), copy_plain=True)
    _, b = v07_inputs.build(log, os.path.join(out, "b"), copy_plain=True)
    return {form: [a[form], b[form]] for form in a}, app, log


def split_set(log, d, app, n, keep=None):
    """`log` as a rolling set of `n` segments of equal line counts in `d`; with `keep`, only the first
    `keep` segments are written."""
    os.makedirs(d)
    lines = open(log, "rb").read().split(b"\n")
    if lines and lines[-1] == b"":
        lines.pop()
    size = -(-len(lines) // n)
    for k in range(keep or n):
        part = lines[k * size:(k + 1) * size]
        open(os.path.join(d, "events_%d_%s" % (k + 1, app)), "wb").write(b"\n".join(part) + b"\n")
    open(os.path.join(d, "appstatus_" + app), "wb").close()
    return d


def link_to(link, target):
    tmp = link + ".new"
    os.symlink(target, tmp)
    os.replace(tmp, link)


def start(argv, tmp):
    env = dict(harness.base_env(), TMPDIR=tmp)
    return subprocess.Popen([harness.binary()] + argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, env=env)


def finish(p, serve):
    """stdout, stderr and exit status; a serve that started listening is stopped and reported as such."""
    if serve:
        head = b""
        while True:
            line = p.stderr.readline()
            head += line
            if not line or line.startswith(b"bloodpipe: serving "):
                break
        if line:
            p.send_signal(signal.SIGTERM)
            out, err = p.communicate(timeout=60)
            return out, head + err, "listened"
        out, err = p.communicate(timeout=600)
        return out, head + err, p.returncode
    out, err = p.communicate(timeout=600)
    return out, err, p.returncode


def records(doc):
    """The records a report covers (analyse's coverage.records)."""
    return ((doc or {}).get("result") or {}).get("coverage", {}).get("records")


def case(label, argv, prepare, change, container, segment, phase, tmp, fails, check_doc=None, expect=PARTIAL):
    serve = argv[0] == "serve"
    prepare()
    out, err, code = finish(start(argv, tmp), serve)
    if code not in (0, "listened") or b"note:" in err:
        fails.append("%s: the unchanged run exits %s: %r" % (label, code, err[-200:]))
        return
    for attempt in range(1, ATTEMPTS + 1):
        prepare()
        p = start(argv, tmp)
        if openfiles.stop_in_phase(p, container, segment, phase):
            break
        # Not caught in that phase this time: end this attempt (a serve would otherwise listen on).
        p.send_signal(signal.SIGCONT)
        p.kill()
        p.communicate()
        for n in os.listdir(tmp):
            shutil.rmtree(os.path.join(tmp, n), ignore_errors=True)
    else:
        fails.append("%s: the %s phase was not observed in %d attempts" % (label, phase, ATTEMPTS))
        return
    change()
    p.send_signal(signal.SIGCONT)
    out, err, code = finish(p, serve)
    if argv[0] in ("analyse", "diff"):
        try:
            doc = json.loads(out)
        except ValueError:
            doc = None
        want = expect
        status = (doc or {}).get("status")
        error = ((doc or {}).get("error") or {}).get("code")
        if want == REFUSED:
            ok = code == 3 and status == "error" and error == "INPUT_CHANGED"
        else:
            ok = code == 4 and status not in ("error", None) and error is None and "INPUT_CHANGED" in json.dumps(doc)
        if ok and check_doc:
            problem = check_doc(doc)
            if problem:
                ok = False
                want += "; " + problem
        if not ok:
            fails.append("%s (%s): expected %s; got exit %s, status %s, error %s, stderr %r, stdout %r"
                         % (label, phase, want, code, status, error, err[-200:], out[:300]))
    else:
        if code != 3 or out != b"" or not err.startswith(b"bloodpipe: ") or not err.endswith(LOAD_CHANGED):
            fails.append("%s (%s): exit %s, stdout %d bytes, stderr %r" % (label, phase, code, len(out), err[-300:]))
    left = os.listdir(tmp)
    if left:
        fails.append("%s: scratch left: %r" % (label, left))
    print("%s: changed %s (attempt %d): exit %s" % (label, phase, attempt, code), flush=True)


def main():
    harness.binary()
    out = os.path.join(harness.OUT, "v07-changes")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    forms, app, log = inputs(out)
    tmp = os.path.join(out, "tmp")
    os.makedirs(tmp)
    fails = []
    small = harness.vector_input("baseline-b")
    R, B = openfiles.READING, openfiles.BEFORE_READING

    def command(cmd, path):
        if cmd == "analyse":
            return ["analyse", "--json", "--", path]
        if cmd == "diff":
            return ["diff", "--json", "--", path, small]
        if cmd == "api":
            return ["api", path, "/applications/%s/jobs" % app]
        return ["serve", "--port", str(free_port()), "--", path]

    all_records = records(json.loads(harness.run(["analyse", "--json", "--", log]).out))

    def whole(doc):
        got = records(doc)
        return None if got == all_records else "records %r, but the whole log holds %r" % (got, all_records)

    for form in forms:
        a, b = forms[form]
        link = os.path.join(out, "links", form, os.path.basename(a))
        os.makedirs(os.path.dirname(link))
        rolling = os.path.isdir(a)
        held = os.path.join(a, "events_1_" + app) if rolling else a
        for cmd in ("analyse", "diff") if form in v07_inputs.NOT_READ_BY_SHS else ("analyse", "diff", "api", "serve"):
            for phase in (B, R) if rolling else (R,):
                case("%s, %s, symlink retargeted" % (cmd, form), command(cmd, link), lambda: link_to(link, a),
                     lambda: link_to(link, b), a, held, phase, tmp, fails,
                     check_doc=whole if cmd == "analyse" and phase == R else None,
                     expect=REFUSED if phase == B else PARTIAL)

    def appender(path):
        def go():
            with open(path, "ab") as f:
                f.write(b'{"Event":"SparkListenerLogStart","Spark Version":"4.1.4"}\n')
        return go

    def restorer(path, original):
        return lambda: shutil.copy(original, path)

    plain_a = forms["plain"][0]
    plain_original = os.path.join(out, "plain-original")
    shutil.copy(plain_a, plain_original)
    roll = forms["rolling"][0]
    last = os.path.join(roll, "events_2_" + app)
    last_original = os.path.join(out, "last-original")
    shutil.copy(last, last_original)
    five = split_set(log, os.path.join(out, "five", "eventlog_v2_" + app), app, 5)
    two = split_set(log, os.path.join(out, "two", "eventlog_v2_" + app), app, 5, keep=2)
    third = os.path.join(five, "events_3_" + app)
    third_original = os.path.join(out, "third-original")
    shutil.copy(third, third_original)
    first_two = records(json.loads(harness.run(["analyse", "--json", "--", two]).out))

    def only_first_two(doc):
        got = records(doc)
        return None if got == first_two else "records %r, but segments 1 and 2 hold %r" % (got, first_two)

    for cmd in ("analyse", "diff"):
        case("%s, plain, appended" % cmd, command(cmd, plain_a), restorer(plain_a, plain_original),
             appender(plain_a), plain_a, plain_a, R, tmp, fails)
        case("%s, rolling, last segment appended" % cmd, command(cmd, roll), restorer(last, last_original),
             appender(last), roll, os.path.join(roll, "events_1_" + app), R, tmp, fails)
        for k in (1, 2):
            case("%s, 5 segments, segment 3 grows while segment %d is read" % (cmd, k), command(cmd, five),
                 restorer(third, third_original), appender(third), five, os.path.join(five, "events_%d_%s" % (k, app)),
                 R, tmp, fails, check_doc=only_first_two if cmd == "analyse" else None)

    for f in fails:
        print("FAIL " + f)
    shutil.rmtree(out, ignore_errors=True)
    if fails:
        return 1
    print("ok: each change has the one outcome its phase allows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
