"""Checks that a pty runner passes a large document through intact.

Usage: python3 -I check_under_pty.py [RUNNER]

RUNNER defaults to under_pty.py beside this file. The runner's stdout is a
pipe left nearly full and not read until the child has exited, which is how a
loaded macOS runner exposed `pty.spawn` dropping the end of a document. Exits
0 when every byte arrives exactly as written, 1 otherwise. Passing a script
that calls `pty.spawn(sys.argv[1:])` as RUNNER shows the failure.
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
# One line of 24 KiB, as large as the largest determinism output, then LF.
DOC = (b"0123456789abcdef" * 1536) + b"\n"
WRITER = "import sys; sys.stdout.buffer.write(bytes.fromhex(sys.argv[1]))"


def attempt(runner, room):
    r, w = os.pipe()
    os.set_blocking(w, False)
    filled = 0
    try:
        while True:
            filled += os.write(w, b"F" * 1024)
    except BlockingIOError:
        pass
    # Leave `room` bytes free: drain that much filler.
    drained = 0
    while drained < room:
        drained += len(os.read(r, min(1024, room - drained)))
    os.set_blocking(w, True)
    proc = subprocess.Popen(
        [sys.executable, "-I", runner, sys.executable, "-I", "-c", WRITER, DOC.hex()],
        stdin=subprocess.DEVNULL, stdout=w)
    os.close(w)
    time.sleep(0.5)
    got = bytearray()
    while True:
        chunk = os.read(r, 65536)
        if not chunk:
            break
        got += chunk
    os.close(r)
    proc.wait()
    return bytes(got[filled - drained:])


def main(argv):
    runner = argv[0] if argv else os.path.join(HERE, "under_pty.py")
    bad = []
    for room in range(8 * 1024, 32 * 1024 + 1, 2 * 1024):
        got = attempt(runner, room)
        if got != DOC:
            bad.append("%d bytes free: got %d of %d bytes" % (room, len(got), len(DOC)))
    for line in bad:
        print("check_under_pty: " + line, file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
