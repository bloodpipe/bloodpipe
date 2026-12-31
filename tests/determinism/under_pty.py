"""Runs a command with a pseudo-terminal as its stdin and stdout.

Usage: python3 -I under_pty.py ARGV...

The child gets the terminal as its controlling terminal on stdin and stdout,
and /dev/null on stderr, so only stdout reaches the terminal. Every byte the
terminal receives is copied to this process's stdout, and the exit status is
the child's.

Two artefacts of the obvious `pty.spawn` route are avoided:

* `pty.spawn` stops copying as soon as the terminal reports end of file, even
  when output it has already read is still waiting for a full stdout pipe.
  On a loaded runner whose pipe is slow to drain, the end of a large document
  is silently lost. Here the copy blocks until every byte is written.
* Output post-processing is off, so the terminal does not turn LF into CRLF.
  On macOS that translation can repeat a CR when a large write fills the
  terminal's buffer. The bytes copied out are exactly the bytes written.
"""
import errno
import os
import pty
import sys
import termios


def main(argv):
    pid, master = pty.fork()
    if pid == 0:
        try:
            attrs = termios.tcgetattr(1)
            attrs[1] &= ~termios.OPOST
            termios.tcsetattr(1, termios.TCSANOW, attrs)
            null = os.open(os.devnull, os.O_WRONLY)
            os.dup2(null, 2)
            os.close(null)
            os.execvp(argv[0], argv)
        finally:
            os._exit(127)
    out = sys.stdout.buffer
    while True:
        try:
            chunk = os.read(master, 65536)
        except OSError as e:
            # Linux reports the closed terminal as EIO, macOS as end of file.
            if e.errno != errno.EIO:
                raise
            chunk = b""
        if not chunk:
            break
        out.write(chunk)
    out.flush()
    os.close(master)
    _, status = os.waitpid(pid, 0)
    return os.waitstatus_to_exitcode(status) if hasattr(os, "waitstatus_to_exitcode") else status >> 8


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
