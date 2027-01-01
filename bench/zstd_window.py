#!/usr/bin/env python3
"""The largest Zstandard window a log's frames declare, read from the frame headers only (slice 004 T038).

The brief's accepted change of 1 January 2027 (owner decisions on memory) gives section 14's memory
budgets an allowance for a log whose Zstandard frames declare a window above 8 MiB: the decoder's
bound for that window, 2 x window + 128 KiB (at most 128.1 MiB at the 64 MiB ceiling). The allowance
is derived from the frame headers, never from a case name. This module reads each frame's header and
block headers (skipping block contents), so a multi-gigabyte log costs only its header reads.

Usage:
    python3 -I bench/zstd_window.py PATH...     print each path's largest declared window
"""

import os
import sys

MAGIC = 0xFD2FB528
ALLOWANCE_THRESHOLD = 8 * 2**20
DECODER_EXTRA = 128 * 1024


class NotZstd(Exception):
    pass


def _frames(f):
    """Yield each frame's declared window in bytes (None for a skippable frame)."""
    while True:
        head = f.read(4)
        if not head:
            return
        if len(head) < 4:
            raise NotZstd("truncated frame magic")
        magic = int.from_bytes(head, "little")
        if 0x184D2A50 <= magic <= 0x184D2A5F:
            size = int.from_bytes(f.read(4), "little")
            f.seek(size, os.SEEK_CUR)
            continue
        if magic != MAGIC:
            raise NotZstd("not a Zstandard frame")
        fhd = f.read(1)[0]
        fcs_flag, single, checksum, dict_flag = fhd >> 6, (fhd >> 5) & 1, (fhd >> 2) & 1, fhd & 3
        window = None
        if not single:
            wd = f.read(1)[0]
            base = 1 << (10 + (wd >> 3))
            window = base + (base // 8) * (wd & 7)
        f.seek([0, 1, 2, 4][dict_flag], os.SEEK_CUR)
        fcs_len = [1 if single else 0, 2, 4, 8][fcs_flag]
        fcs = int.from_bytes(f.read(fcs_len), "little") if fcs_len else None
        if fcs_len == 2:
            fcs += 256
        if single:
            window = fcs
        while True:
            bh = int.from_bytes(f.read(3), "little")
            last, btype, bsize = bh & 1, (bh >> 1) & 3, bh >> 3
            f.seek(1 if btype == 1 else bsize, os.SEEK_CUR)
            if last:
                break
        if checksum:
            f.seek(4, os.SEEK_CUR)
        yield window


def max_window(path):
    """The largest window any frame of a file, or of every file in a rolling directory, declares; None if
    no file is Zstandard."""
    paths = [os.path.join(path, n) for n in sorted(os.listdir(path))] if os.path.isdir(path) else [path]
    best = None
    for p in paths:
        if not os.path.isfile(p):
            continue
        with open(p, "rb") as f:
            first = int.from_bytes(f.read(4), "little")
            if first != MAGIC and not 0x184D2A50 <= first <= 0x184D2A5F:
                continue
            f.seek(0)
            try:
                for w in _frames(f):
                    if w is not None:
                        best = w if best is None else max(best, w)
            except (NotZstd, IndexError):
                continue
    return best


def allowance(window):
    """The memory allowance for a declared window: 2 x window + 128 KiB above 8 MiB, otherwise 0."""
    if window is None or window <= ALLOWANCE_THRESHOLD:
        return 0
    return 2 * window + DECODER_EXTRA


if __name__ == "__main__":
    for p in sys.argv[1:]:
        w = max_window(p)
        print("%s: %s" % (os.path.basename(p.rstrip("/")),
                          "not Zstandard" if w is None else "%d bytes (allowance %d)" % (w, allowance(w))))
