"""The paths of the regular files and directories another process has open, quickly enough to poll.

Slice 004's V07 gap tests change or interrupt an input while a command reads
it. "While it reads" must mean while the command holds the input open, not
merely while the process is alive: a process can still be starting, before
it opens its input, or finishing, after it closed it. `lsof` takes about a
quarter of a second per call on macOS, longer than some whole runs, so this
reads the kernel's table directly: libproc's proc_pidinfo and
proc_pidfdinfo on macOS, /proc/PID/fd on Linux. It reads only paths, of a
process this test started.
"""

import ctypes
import ctypes.util
import os
import sys

PROC_PIDLISTFDS = 1
PROC_PIDFDVNODEPATHINFO = 2
PROX_FDTYPE_VNODE = 1
FDINFO_SIZE = 8  # struct proc_fdinfo: int32 proc_fd, uint32 proc_fdtype
VNODE_PATH_INFO_SIZE = 1200  # struct vnode_fdinfowithpath
PATH_OFFSET = 176  # proc_fileinfo (24) + vnode_info (152), then vip_path[MAXPATHLEN]

_libproc = None


def _lib():
    global _libproc
    if _libproc is None:
        _libproc = ctypes.CDLL(ctypes.util.find_library("proc") or "/usr/lib/libproc.dylib", use_errno=True)
    return _libproc


def open_paths(pid):
    """The set of paths `pid` has open as files or directories; empty once it has exited."""
    if sys.platform.startswith("linux"):
        out = set()
        d = "/proc/%d/fd" % pid
        try:
            names = os.listdir(d)
        except OSError:
            return out
        for n in names:
            try:
                out.add(os.readlink(os.path.join(d, n)))
            except OSError:
                pass
        return out
    lib = _lib()
    n = lib.proc_pidinfo(pid, PROC_PIDLISTFDS, 0, None, 0)
    if n <= 0:
        return set()
    buf = ctypes.create_string_buffer(n + 64 * FDINFO_SIZE)
    got = lib.proc_pidinfo(pid, PROC_PIDLISTFDS, 0, buf, len(buf))
    out = set()
    info = ctypes.create_string_buffer(VNODE_PATH_INFO_SIZE)
    for k in range(0, max(got, 0) // FDINFO_SIZE):
        fd = int.from_bytes(buf.raw[k * FDINFO_SIZE:k * FDINFO_SIZE + 4], sys.byteorder, signed=True)
        kind = int.from_bytes(buf.raw[k * FDINFO_SIZE + 4:k * FDINFO_SIZE + 8], sys.byteorder)
        if kind != PROX_FDTYPE_VNODE:
            continue
        if lib.proc_pidfdinfo(pid, fd, PROC_PIDFDVNODEPATHINFO, info, VNODE_PATH_INFO_SIZE) != VNODE_PATH_INFO_SIZE:
            continue
        path = info.raw[PATH_OFFSET:PATH_OFFSET + 1024].split(b"\0", 1)[0]
        if path:
            out.add(os.fsdecode(path))
    return out


def holds(pid, target):
    """Whether `pid` has `target` (a file) or anything under it (a directory) open, by real path;
    `target` may be a list, any of which counts."""
    reals = [os.path.realpath(t) for t in ([target] if isinstance(target, str) else target)]
    for p in open_paths(pid):
        for real in reals:
            if p == real or p.startswith(real + os.sep):
                return True
    return False


def stop_while_reading(proc, target, timeout=120, attempts=1000):
    """Stops `proc` (SIGSTOP) at a moment it holds `target` open, and answers True; the caller then makes
    its change or sends its signal and resumes it with SIGCONT. Answers False if the process exits, or
    `timeout` seconds pass, without being caught holding it."""
    import signal
    import time
    t0 = time.monotonic()
    tries = 0
    while proc.poll() is None and time.monotonic() - t0 < timeout and tries < attempts:
        if holds(proc.pid, target):
            proc.send_signal(signal.SIGSTOP)
            if holds(proc.pid, target):
                return True
            # It closed the input between the check and the stop: let it run on and look again.
            tries += 1
            proc.send_signal(signal.SIGCONT)
    return False


PROC_PIDTASKINFO = 4
TASKINFO_SIZE = 96  # struct proc_taskinfo; pti_total_user at 16, pti_total_system at 24 (mach time units)
_timebase = None


def cpu_ns(pid):
    """The CPU time `pid` has used so far, in nanoseconds, or None once it has exited."""
    if sys.platform.startswith("linux"):
        try:
            return int(open("/proc/%d/schedstat" % pid).read().split()[0])
        except (OSError, ValueError, IndexError):
            return None
    global _timebase
    if _timebase is None:
        class Timebase(ctypes.Structure):
            _fields_ = [("numer", ctypes.c_uint32), ("denom", ctypes.c_uint32)]
        tb = Timebase()
        ctypes.CDLL(ctypes.util.find_library("System") or "/usr/lib/libSystem.dylib").mach_timebase_info(ctypes.byref(tb))
        _timebase = (tb.numer, tb.denom)
    buf = ctypes.create_string_buffer(TASKINFO_SIZE)
    if _lib().proc_pidinfo(pid, PROC_PIDTASKINFO, 0, buf, TASKINFO_SIZE) != TASKINFO_SIZE:
        return None
    ticks = int.from_bytes(buf.raw[16:24], sys.byteorder) + int.from_bytes(buf.raw[24:32], sys.byteorder)
    return ticks * _timebase[0] // _timebase[1]


BEFORE_READING = "before reading"
READING = "reading"


def stop_in_phase(proc, container, segment, phase, timeout=60, max_gap=0.02, cpu_reading_ns=10_000_000):
    """Stops `proc` in a known phase of reading the input `container` (a directory, or the file itself),
    and answers True; False if that phase was never observed with certainty (the caller retries).

    - BEFORE_READING: `proc` holds `container` open, no file of it other than `container` itself is held
      now, none was seen held at any earlier poll, and no two polls so far were more than `max_gap` apart.
      Replaying a segment holds it open for far longer than one poll, so no segment's replay has begun.
    - READING: `proc` holds `segment` open, and has used at least `cpu_reading_ns` of CPU time while every
      poll since first seeing it found it held. Checking a segment's codec reads only its first bytes
      and uses far less, so replay of `segment` is under way.
    """
    import signal
    import time
    t0 = last = time.monotonic()
    tight = True
    seen_member = False
    held_since = None
    real = os.path.realpath(container)
    while proc.poll() is None and time.monotonic() - t0 < timeout:
        now = time.monotonic()
        if now - last > max_gap:
            tight = False
        last = now
        paths = open_paths(proc.pid)
        inside = [p for p in paths if p.startswith(real + os.sep)]
        if phase == BEFORE_READING:
            if inside:
                return False
            if real in paths and tight and not seen_member:
                proc.send_signal(signal.SIGSTOP)
                again = open_paths(proc.pid)
                if not [p for p in again if p.startswith(real + os.sep)]:
                    return True
                proc.send_signal(signal.SIGCONT)
                return False
        else:
            if holds(proc.pid, segment):
                c = cpu_ns(proc.pid)
                if held_since is None:
                    held_since = c
                elif c is not None and held_since is not None and c - held_since >= cpu_reading_ns:
                    proc.send_signal(signal.SIGSTOP)
                    if holds(proc.pid, segment):
                        return True
                    proc.send_signal(signal.SIGCONT)
                    return False
            else:
                held_since = None
        seen_member = seen_member or bool(inside)
    return False
