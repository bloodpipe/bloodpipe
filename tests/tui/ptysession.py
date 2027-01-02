#!/usr/bin/env python3
"""PTY sessions for the `tui` tests (specs/006-tui research R5).

`Session(argv, cols, rows)` starts argv under a new PTY through
tests/tui/leader.py, feeds everything it writes into a `vt.Screen`, and lets
a test press keys, send signals, resize, wait for text, continue a stopped
child, and finish with the exit status and whether termios was restored.

Keys are bytes as a terminal sends them in its default (legacy) mode; `KEYS`
names the ones the explorer uses.
"""

import fcntl
import json
import os
import select
import signal
import struct
import subprocess
import sys
import termios
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import vt  # noqa: E402

KEYS = {
    "up": b"\x1b[A", "down": b"\x1b[B", "right": b"\x1b[C", "left": b"\x1b[D",
    "pgup": b"\x1b[5~", "pgdn": b"\x1b[6~", "home": b"\x1b[H", "end": b"\x1b[F",
    "enter": b"\r", "esc": b"\x1b", "ctrl-c": b"\x03", "ctrl-z": b"\x1a",
}


def set_size(fd, cols, rows):
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


class Session:
    def __init__(self, argv, cols=80, rows=24, env=None, cwd=None, siginfo=(), ignore=()):
        self.master, self.slave = os.openpty()
        set_size(self.slave, cols, rows)
        attr = termios.tcgetattr(self.slave)
        self.screen = vt.Screen(cols, rows)
        self.raw = b""
        self.rejected = None
        ctl_r, ctl_w = os.pipe()
        cmd_r, cmd_w = os.pipe()
        leader = os.path.join(HERE, "leader.py")
        self.proc = subprocess.Popen([sys.executable, "-I", leader, str(ctl_w), str(cmd_r)] + list(argv),
                                     stdin=self.slave, stdout=self.slave, stderr=self.slave,
                                     start_new_session=True, pass_fds=(ctl_w, cmd_r), env=env, cwd=cwd)
        os.close(ctl_w)
        os.close(cmd_r)
        self.ctl = os.fdopen(ctl_r)
        self.cmd = os.fdopen(cmd_w, "w")
        # The program's exact environment (leader.py says why it is not
        # simply inherited from the leader).
        # `siginfo`: signal names the program inherits as SIG_DFL with
        # SA_SIGINFO; `ignore`: names it inherits ignored (leader.py).
        self.cmd.write(json.dumps({"env": dict(os.environ) if env is None else dict(env), "siginfo": list(siginfo),
                                   "ignore": list(ignore)}) + "\n")
        self.cmd.flush()
        self.pid = json.loads(self.ctl.readline())["pid"]
        self.events = []
        self.result = None
        del attr

    # Output

    def pump(self, seconds=0.05):
        end = time.time() + seconds
        while True:
            left = end - time.time()
            r, _, _ = select.select([self.master], [], [], max(0.0, left))
            if r:
                try:
                    data = os.read(self.master, 65536)
                except OSError:
                    data = b""
                if data:
                    self.raw += data
                    if self.rejected is None:
                        try:
                            self.screen.feed(data)
                        except vt.Rejected as e:
                            self.rejected = str(e)
                    continue
            if left <= 0:
                return

    def wait_for(self, predicate, timeout=20.0):
        """Pumps until predicate(screen) holds; answers whether it did."""
        end = time.time() + timeout
        while time.time() < end:
            self.pump(0.05)
            if predicate(self.screen):
                return True
            if self.rejected is not None:
                return False
        return predicate(self.screen)

    def wait_text(self, needle, timeout=20.0):
        return self.wait_for(lambda s: s.find(needle) is not None, timeout)

    def settle(self, quiet=0.3, timeout=10.0):
        """Pumps until no byte has arrived for `quiet` seconds."""
        end = time.time() + timeout
        while time.time() < end:
            before = len(self.raw)
            self.pump(quiet)
            if len(self.raw) == before:
                return

    # Input

    def press(self, *keys, gap=0.02):
        for k in keys:
            data = KEYS.get(k, k.encode() if isinstance(k, str) else k)
            os.write(self.master, data)
            self.pump(gap)

    def signal(self, sig):
        os.kill(self.pid, sig)

    def resize(self, cols, rows):
        set_size(self.slave, cols, rows)
        self.screen.resize(cols, rows)

    # Stop and continue

    def next_event(self, timeout=10.0):
        end = time.time() + timeout
        while time.time() < end:
            self.pump(0.05)
            r, _, _ = select.select([self.ctl], [], [], 0)
            if r:
                line = self.ctl.readline()
                if not line:
                    return None
                d = json.loads(line)
                self.events.append(d)
                return d
        return None

    def cont(self):
        self.cmd.write("cont\n")
        self.cmd.flush()

    # End

    def finish(self, timeout=20.0):
        """Waits for the child to end; answers {"exit": N} or {"signal": N}
        with "restored" and "diff". Kills it on timeout."""
        end = time.time() + timeout
        while self.result is None and time.time() < end:
            d = self.next_event(max(0.1, end - time.time()))
            if d is not None and ("exit" in d or "signal" in d):
                self.result = d
        if self.result is None:
            try:
                os.killpg(self.pid, signal.SIGKILL)
            except OSError:
                pass
            self.result = {"timeout": True, "restored": False, "diff": []}
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self.pump(0.1)
        for fd in (self.master, self.slave):
            try:
                os.close(fd)
            except OSError:
                pass
        self.ctl.close()
        self.cmd.close()
        return self.result
