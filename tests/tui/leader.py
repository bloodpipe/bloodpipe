#!/usr/bin/env python3
"""Session leader for the `tui` PTY tests (specs/006-tui research R1, R5).

Started by tests/tui/ptysession.py with the PTY slave as stdin, stdout and stderr,
a control pipe descriptor as argv[1] and a command pipe descriptor as
argv[2]. It makes the PTY its controlling
terminal, reads the program's environment as one JSON line from the command
pipe, starts argv[3:] with exactly that environment as the foreground process
group, and writes JSON
lines to the control pipe: {"pid": N} once started; {"stopped": true,
"restored": B} when the child stops (with the termios state compared while
it is stopped), after which it waits for a "cont" line on the command pipe
before giving the terminal back and sending SIGCONT; {"exit": N} or {"signal": N}, with "restored" and "diff",
when it ends. On macOS the slave is revoked when the session leader exits,
so the test process itself cannot be the leader and still read termios.

The environment comes over the pipe rather than from this process's own,
because CPython can change its own at startup: on Linux, C-locale coercion
(PEP 538) sets LC_CTYPE=C.UTF-8 when LANG names a locale that is not
installed, and the program would inherit a locale the test never set.

For the same reason the program starts with SIGHUP, SIGINT, SIGQUIT,
SIGTERM, SIGPIPE and SIGXFSZ freshly set to their default actions, as a shell
started by a terminal gives it. `execve` resets a caught signal's handler
but can keep its SA_SIGINFO flag, and on the macOS 26 CI runner SIGHUP
arrives as SIG_DFL with SA_SIGINFO from the runner's own processes; Blood's
terminal host reads that as someone else's handler, installs none, and
SIGHUP then ends the program without restoring the terminal
(tests/tui/test_session.py, sighup_siginfo_inherited). CPython also
ignores SIGPIPE and SIGXFSZ for itself, and `execve` keeps an ignored
signal ignored.

A session may ask for some signals to be passed on as SIG_DFL with
SA_SIGINFO instead ("siginfo" in the setup line), to test how bloodpipe
copes with the state the macOS 26 runner gives SIGHUP, or passed on
ignored ("ignore"), as `nohup` passes SIGHUP. Linux clears every
signal's flags on exec, so the option changes nothing there.

Termios is compared with PENDIN masked: the BSD tty driver sets it itself
whenever ICANON is switched back on (research R1).

Usage (by ptysession.py only):
    python3 -I tests/tui/leader.py CONTROL_FD COMMAND_FD PROGRAM [ARG...]
"""

import fcntl
import json
import os
import signal
import sys
import termios

PENDIN = getattr(termios, "PENDIN", 0)
SA_SIGINFO = 0x40 if sys.platform == "darwin" else 0x4


def set_default(sig, flags):
    """Sets `sig` to SIG_DFL with `flags` through libc's sigaction (Python's
    signal module cannot set flags); answers the old flags. Darwin's and
    glibc's struct layouts."""
    import ctypes
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        fields = [("handler", ctypes.c_void_p), ("mask", ctypes.c_uint32), ("flags", ctypes.c_int)]
    else:
        fields = [("handler", ctypes.c_void_p), ("mask", ctypes.c_ulong * 16), ("flags", ctypes.c_int), ("restorer", ctypes.c_void_p)]
    sa = type("SigAction", (ctypes.Structure,), {"_fields_": fields})
    new, old = sa(), sa()
    new.flags = flags
    if libc.sigaction(sig, ctypes.byref(new), ctypes.byref(old)) != 0:
        raise OSError(ctypes.get_errno(), "sigaction")
    return old.flags


def state(fd):
    attr = termios.tcgetattr(fd)
    attr[3] &= ~PENDIN
    return attr


def differences(a, b):
    out = []
    for i, name in enumerate(("iflag", "oflag", "cflag", "lflag", "ispeed", "ospeed")):
        if a[i] != b[i]:
            out.append("%s %#x -> %#x" % (name, a[i], b[i]))
    for j, (x, y) in enumerate(zip(a[6], b[6])):
        if x != y:
            out.append("cc[%d] %r -> %r" % (j, x, y))
    return out


def main():
    ctl = int(sys.argv[1])
    cmd = os.fdopen(int(sys.argv[2]))
    argv = sys.argv[3:]
    setup = json.loads(cmd.readline())
    environment = setup["env"]

    def say(obj):
        os.write(ctl, (json.dumps(obj) + "\n").encode())

    fcntl.ioctl(0, termios.TIOCSCTTY, 0)
    before = state(0)
    signal.signal(signal.SIGTTOU, signal.SIG_IGN)
    pid = os.fork()
    if pid == 0:
        os.setpgid(0, 0)
        os.tcsetpgrp(0, os.getpgrp())
        signal.signal(signal.SIGTTOU, signal.SIG_DFL)
        os.close(ctl)
        cmd.close()
        for name in ("SIGHUP", "SIGINT", "SIGQUIT", "SIGTERM", "SIGPIPE", "SIGXFSZ"):
            signal.signal(getattr(signal, name), signal.SIG_DFL)
        for name in setup.get("siginfo", []):
            set_default(getattr(signal, name), SA_SIGINFO)
        for name in setup.get("ignore", []):
            signal.signal(getattr(signal, name), signal.SIG_IGN)
        try:
            os.execve(argv[0], argv, environment)
        finally:
            os._exit(127)
    try:
        os.setpgid(pid, pid)
    except OSError:
        pass
    os.tcsetpgrp(0, pid)
    say({"pid": pid})
    while True:
        _, st = os.waitpid(pid, os.WUNTRACED)
        if os.WIFSTOPPED(st):
            os.tcsetpgrp(0, os.getpgrp())
            now = state(0)
            say({"stopped": True, "restored": now == before, "diff": differences(before, now)})
            cmd.readline()
            os.tcsetpgrp(0, pid)
            os.killpg(pid, signal.SIGCONT)
            continue
        break
    os.tcsetpgrp(0, os.getpgrp())
    after = state(0)
    end = {"exit": os.WEXITSTATUS(st)} if os.WIFEXITED(st) else {"signal": os.WTERMSIG(st)}
    end.update({"restored": after == before, "diff": differences(before, after)})
    say(end)


if __name__ == "__main__":
    main()
