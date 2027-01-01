#!/usr/bin/env python3
"""An input that changes while a command reads it (slice 004 task T027; SEC-01, SEC-02; brief V07).

Two kinds of change, each made while the run reads the input:

- **Symlink retarget:** the PATH is a symbolic link, atomically retargeted
  (rename over it) to a byte-identical copy with another inode. The link has
  the target's name, which decides the codec and layout. Covers every form
  of tests/lib/v07_inputs.py: plain, Zstandard, Snappy, LZF, gzip (`analyse`
  and `diff` only: `api` and `serve` refuse gzip by its name), rolling,
  Databricks, EMR and ZIP.
- **Append:** a plain file or a rolling set's last segment gains a line.

`analyse` and `diff` (changing the baseline; the candidate is the small
`baseline-b` vector, so the baseline takes most of the run) must finish with exit 4,
`status` `partial` and the `INPUT_CHANGED` warning (registry: Partial, at
most once), or, when the change leaves nothing to read (a set's first
segment changed before it was read), refuse with the `INPUT_CHANGED` error
and exit 3; `api` and `serve` must refuse at load with exit 3 and their
load-phase INPUT_CHANGED line, answering nothing. No run may leave scratch.

Each case first runs unchanged and must succeed. Then the change is made
while the run holds the input open (tests/lib/openfiles.py): the process is
stopped (SIGSTOP) at a moment it has the input, or a file of the set, open,
changed under, and resumed. A process that is merely alive is not enough:
it may not have opened its input yet, or may have closed it, and then an
unreported change is correct. (An earlier version changed the input at 40
per cent of the unchanged run's time; on a CI runner whose exec was slower,
the change landed before the open, and the run rightly read the new target.)

Usage:
    python3 -I tests/inputs/test_v07_changes.py
"""

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile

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
    return {form: [a[form], b[form]] for form in a}, app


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


def case(label, argv, prepare, change, target, tmp, fails):
    """`target()` answers the path the run must be holding open when `change()` is made."""
    serve = argv[0] == "serve"
    prepare()
    p = start(argv, tmp)
    out, err, code = finish(p, serve)
    if code not in (0, "listened") or b"note:" in err:
        fails.append("%s: the unchanged run exits %s: %r" % (label, code, err[-200:]))
        return
    prepare()
    held = target()
    p = start(argv, tmp)
    # The change is made while the run holds the input open: the process is stopped at such a moment,
    # changed under, and resumed. A process that is merely alive may not have opened its input yet, or
    # may have closed it already, and then an unreported change is correct, not a missed one.
    if not openfiles.stop_while_reading(p, held):
        p.communicate()
        fails.append("%s: never caught holding %s open (exit %s)" % (label, os.path.basename(held), p.returncode))
        return
    change()
    p.send_signal(signal.SIGCONT)
    out, err, code = finish(p, serve)
    if argv[0] in ("analyse", "diff"):
        doc = None
        try:
            doc = json.loads(out)
        except ValueError:
            pass
        # Partial with the INPUT_CHANGED warning; or, when the change left nothing to read (a set's first
        # segment changed before it was read), the INPUT_CHANGED refusal itself.
        error = ((doc or {}).get("error") or {}).get("code")
        ok = (code == 4 and "INPUT_CHANGED" in json.dumps(doc)) or (code == 3 and error == "INPUT_CHANGED")
        if not ok:
            fails.append("%s: exit %s, INPUT_CHANGED %s, stdout %r, stderr %r"
                         % (label, code, "INPUT_CHANGED" in json.dumps(doc), out[:300], err[-300:]))
    else:
        if code != 3 or out != b"" or not err.startswith(b"bloodpipe: ") or not err.endswith(LOAD_CHANGED):
            fails.append("%s: exit %s, stdout %d bytes, stderr %r" % (label, code, len(out), err[-300:]))
    left = os.listdir(tmp)
    if left:
        fails.append("%s: scratch left: %r" % (label, left))
    print("%s: changed while held open: exit %s" % (label, code))


def main():
    harness.binary()
    out = os.path.join(harness.OUT, "v07-changes")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    forms, app = inputs(out)
    tmp = os.path.join(out, "tmp")
    os.makedirs(tmp)
    fails = []
    # diff's candidate is small, so the baseline (the changed input) takes most of the run.
    small = harness.vector_input("baseline-b")

    def command(cmd, path):
        if cmd == "analyse":
            return ["analyse", "--json", "--", path]
        if cmd == "diff":
            return ["diff", "--json", "--", path, small]
        if cmd == "api":
            return ["api", path, "/applications/%s/jobs" % app]
        return ["serve", "--port", str(free_port()), "--", path]

    for form in forms:
        a, b = forms[form]
        # The link keeps the target's name: the name decides the codec and the layout, as Spark's does.
        link = os.path.join(out, "links", form, os.path.basename(a))
        os.makedirs(os.path.dirname(link))
        for cmd in ("analyse", "diff") if form in v07_inputs.NOT_READ_BY_SHS else ("analyse", "diff", "api", "serve"):
            case("%s, %s, symlink retargeted" % (cmd, form), command(cmd, link),
                 lambda: link_to(link, a), lambda: link_to(link, b), lambda: a, tmp, fails)

    def appender(path):
        def go():
            with open(path, "ab") as f:
                f.write(b'{"Event":"SparkListenerLogStart","Spark Version":"4.1.4"}\n')
        return go

    plain_a = forms["plain"][0]
    original = os.path.join(out, "plain-original")
    shutil.copy(plain_a, original)
    seg = os.path.join(forms["rolling"][0], "events_2_" + app)
    seg_original = os.path.join(out, "segment-original")
    # Held open means a segment file: the set's directory is open during its inventory too, before the
    # listing a later change is checked against, and a change made then is read, not missed.
    segments = [os.path.join(forms["rolling"][0], n) for n in sorted(os.listdir(forms["rolling"][0]))
                if n.startswith("events_")]
    shutil.copy(seg, seg_original)
    for cmd in ("analyse", "diff"):
        case("%s, plain, appended" % cmd, command(cmd, plain_a), lambda: shutil.copy(original, plain_a),
             appender(plain_a), lambda: plain_a, tmp, fails)
        case("%s, rolling, last segment appended" % cmd, command(cmd, forms["rolling"][0]),
             lambda: shutil.copy(seg_original, seg), appender(seg), lambda: segments, tmp, fails)

    for f in fails:
        print("FAIL " + f)
    shutil.rmtree(out, ignore_errors=True)
    if fails:
        return 1
    print("ok: a retargeted link or an appended input is reported, never answered from")
    return 0


if __name__ == "__main__":
    sys.exit(main())
