#!/usr/bin/env python3
"""Self-test for bench/zstd_window.py (slice 004 T038): windows read from frame headers, and the allowance.

Usage:
    python3 -I bench/zstd_window_tests.py
"""

import os
import sys
import tempfile
from compression import zstd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
FAILS = []


def check(cond, msg):
    if not cond:
        FAILS.append(msg)


def stream(data, window_log):
    """A frame written without a known size, as Spark's streaming writer does, at a fixed window log."""
    c = zstd.ZstdCompressor(options={zstd.CompressionParameter.window_log: window_log})
    return c.compress(data) + c.flush()


def main():
    try:
        import zstd_window as Z
    except ImportError as e:
        print("FAIL: bench/zstd_window.py cannot be imported: %s" % e)
        return 1
    data = b'{"Event":"SparkListenerTaskEnd"}\n' * 4000
    with tempfile.TemporaryDirectory() as tmp:
        def put(name, blob):
            p = os.path.join(tmp, name)
            open(p, "wb").write(blob)
            return p
        for wl in (19, 23, 26):
            got = Z.max_window(put("w%d.zstd" % wl, stream(data, wl)))
            check(got == 2 ** wl, "window log %d reads as %r" % (wl, got))
        mixed = put("mixed.zstd", stream(data, 19) + stream(data, 26) + stream(data, 20))
        check(Z.max_window(mixed) == 2 ** 26, "the largest window of several frames")
        skippable = (0x184D2A50).to_bytes(4, "little") + (5).to_bytes(4, "little") + b"12345"
        check(Z.max_window(put("skip.zstd", skippable + stream(data, 21))) == 2 ** 21, "a skippable frame is passed")
        single = put("single.zstd", zstd.compress(b"x" * 1000))
        w = Z.max_window(single)
        check(w is not None and w <= 1000 + 1024, "a single-segment frame's window is its content size: %r" % w)
        check(Z.max_window(put("plain", data)) is None, "a plain log has no window")
        roll = os.path.join(tmp, "eventlog_v2_app")
        os.makedirs(roll)
        open(os.path.join(roll, "events_1_app.zstd"), "wb").write(stream(data, 20))
        open(os.path.join(roll, "events_2_app.zstd"), "wb").write(stream(data, 26))
        open(os.path.join(roll, "appstatus_app"), "wb").write(b"")
        check(Z.max_window(roll) == 2 ** 26, "a rolling directory's largest window across segments")
    mib = 2 ** 20
    check(Z.allowance(None) == 0 and Z.allowance(512 * 1024) == 0, "no allowance for small windows or plain logs")
    check(Z.allowance(8 * mib) == 0, "exactly 8 MiB gets no allowance (the brief: above 8 MiB)")
    check(Z.allowance(8 * mib + 1) == 2 * (8 * mib + 1) + 128 * 1024, "just above 8 MiB gets the decoder bound")
    check(Z.allowance(64 * mib) == 128 * mib + 128 * 1024, "at the 64 MiB ceiling: 128.1 MiB")
    if FAILS:
        for x in FAILS:
            print("FAIL: " + x)
        return 1
    print("ok: Zstandard windows from frame headers, and the high-window allowance")
    return 0


if __name__ == "__main__":
    sys.exit(main())
