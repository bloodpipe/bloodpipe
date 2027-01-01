"""Stop `bloodpipe api` at a moment it is provably loading (slice 014).

A test that changes an input "during the load" must act while the load
holds the input open, not merely while the process is alive. A fixed sleep
stopped proving that once the listing scope and the replay pipeline made
loads short: `/logs` on tests/api/test_streams.py's 95 MB log loads in well
under a tenth of a second. `/logs` also opens the log twice, once to load it
and once to stream it, so holding the log open does not say which phase a
process is in. The load is the only phase that holds a file of its scratch
directory open for writing (the record log; the finished catalogue reads it
through a read-only descriptor), so "holds the log and a writable scratch
file" is the load and nothing else.

Slice 004's tests/lib/openfiles.py reads open files the same way (libproc's
proc_pidfdinfo on macOS, /proc on Linux); this adds each file's access mode.
It reads only the paths and modes of a process the test started.
"""

import ctypes
import ctypes.util
import os
import signal
import sys
import time

PROC_PIDLISTFDS = 1
PROC_PIDFDVNODEPATHINFO = 2
PROX_FDTYPE_VNODE = 1
FDINFO_SIZE = 8  # struct proc_fdinfo: int32 proc_fd, uint32 proc_fdtype
VNODE_PATH_INFO_SIZE = 1200  # struct vnode_fdinfowithpath
PATH_OFFSET = 176  # proc_fileinfo (24) + vnode_info (152), then vip_path[MAXPATHLEN]
FWRITE = 0x2  # proc_fileinfo.fi_openflags, at offset 0

_libproc = None


def _lib():
    global _libproc
    if _libproc is None:
        _libproc = ctypes.CDLL(ctypes.util.find_library("proc") or "/usr/lib/libproc.dylib", use_errno=True)
    return _libproc


def open_files(pid):
    """[(real path, writable)] of the files and directories `pid` has open; empty once it has exited."""
    out = []
    if sys.platform.startswith("linux"):
        d = "/proc/%d/fd" % pid
        try:
            names = os.listdir(d)
        except OSError:
            return out
        for n in names:
            try:
                path = os.readlink(os.path.join(d, n))
                with open("/proc/%d/fdinfo/%s" % (pid, n)) as f:
                    flags = next(int(l.split()[1], 8) for l in f if l.startswith("flags:"))
            except (OSError, StopIteration, ValueError):
                continue
            if path.startswith("/"):
                out.append((path, flags & os.O_ACCMODE in (os.O_WRONLY, os.O_RDWR)))
        return out
    lib = _lib()
    n = lib.proc_pidinfo(pid, PROC_PIDLISTFDS, 0, None, 0)
    if n <= 0:
        return out
    buf = ctypes.create_string_buffer(n + 64 * FDINFO_SIZE)
    got = lib.proc_pidinfo(pid, PROC_PIDLISTFDS, 0, buf, len(buf))
    info = ctypes.create_string_buffer(VNODE_PATH_INFO_SIZE)
    for k in range(0, max(got, 0) // FDINFO_SIZE):
        fd = int.from_bytes(buf.raw[k * FDINFO_SIZE:k * FDINFO_SIZE + 4], sys.byteorder, signed=True)
        kind = int.from_bytes(buf.raw[k * FDINFO_SIZE + 4:k * FDINFO_SIZE + 8], sys.byteorder)
        if kind != PROX_FDTYPE_VNODE:
            continue
        if lib.proc_pidfdinfo(pid, fd, PROC_PIDFDVNODEPATHINFO, info, VNODE_PATH_INFO_SIZE) != VNODE_PATH_INFO_SIZE:
            continue
        path = info.raw[PATH_OFFSET:PATH_OFFSET + 1024].split(b"\0", 1)[0]
        flags = int.from_bytes(info.raw[0:4], sys.byteorder)
        if path:
            out.append((os.fsdecode(path), bool(flags & FWRITE)))
    return out


def loading(pid, log, scratch):
    """Whether `pid` holds `log` open and a file under `scratch` open for writing."""
    log, scratch = os.path.realpath(log), os.path.realpath(scratch)
    files = open_files(pid)
    held = any(p == log for p, _ in files)
    writing = any(w and p.startswith(scratch + os.sep) for p, w in files)
    return held and writing


def stop_while_loading(proc, log, scratch, timeout=120):
    """Stops `proc` (SIGSTOP) at a moment it is loading `log`, with its scratch under `scratch`, and
    answers True; the caller makes its change and resumes it with SIGCONT. Answers False if the
    process leaves the load, or exits, or `timeout` passes, without being caught in it."""
    t0 = time.monotonic()
    while proc.poll() is None and time.monotonic() - t0 < timeout:
        if loading(proc.pid, log, scratch):
            proc.send_signal(signal.SIGSTOP)
            if loading(proc.pid, log, scratch):
                return True
            proc.send_signal(signal.SIGCONT)
    return False
