#!/usr/bin/env python3
"""Codec ceilings and memory bounds (task T031; slice 002 spec LIM-04,
COD-07, COD-08, SO-12, SO-13; ADR 0003).

Always: a Zstandard frame declaring a 128 MiB window, and a frame declaring
1 TiB of content, give RESOURCE_LIMIT, exit 6, with peak resident memory
under 16 MiB, so nothing was allocated for them. Expected values: brief
section 13's 64 MiB window ceiling and 64 GiB decoded budget.

With BLOODPIPE_SCHEDULED=1 (the scheduled CI job), SO-12's bounds, limit
tests and not performance claims: for a Spark-shaped Zstandard stream of at
least 3 GiB decoded, a 1,000-segment rolling set and a gzip stream above 100
to 1, `analyse`'s peak exceeds that of the same input cut short by at most
16 MiB, the reduced input holding at least twice Limits.spill_buffer_records
task ends; and a stream with a 64 MiB window peaks at most 16 MiB above its
bound: the same content at level 1, plus the allowance for a window above
8 MiB (2 x window + 128 KiB, read from the frame header; brief, accepted
change of 1 January 2027). No scratch directory is left behind.
"""

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "oracle", "vectors"))

import harness  # noqa: E402
import slice002 as enc  # noqa: E402

MIB = 1024 * 1024
SPILL_BUFFER_RECORDS = 262144


def peak_rss(stderr):
    text = stderr.decode("utf-8", "replace")
    if platform.system() == "Darwin":
        m = re.search(r"(\d+)\s+maximum resident set size", text)
        return int(m.group(1)) if m else None
    m = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", text)
    return int(m.group(1)) * 1024 if m else None


def measured(path, env):
    flag = "-l" if platform.system() == "Darwin" else "-v"
    proc = subprocess.run(["/usr/bin/time", flag, harness.binary(), "analyse", "--json", "--", path],
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
                          timeout=7200)
    return proc, peak_rss(proc.stderr)


def task_lines(n, start=0):
    """Spark-shaped task starts and ends for one stage, as JSON Lines."""
    out = bytearray()
    for t in range(start, start + n):
        info = '"Task Info":{"Task ID":%d,"Index":%d,"Attempt":0,"Launch Time":1100,"Finish Time":1200,"Speculative":false}' % (t, t)
        out += ('{"Event":"SparkListenerTaskStart","Stage ID":1,"Stage Attempt ID":0,%s}\n' % info).encode()
        out += ('{"Event":"SparkListenerTaskEnd","Stage ID":1,"Stage Attempt ID":0,"Task Type":"ResultTask",'
                '"Task End Reason":{"Reason":"Success"},%s,"Task Metrics":{"Executor Run Time":100,'
                '"JVM GC Time":0,"Memory Bytes Spilled":0,"Disk Bytes Spilled":0,"Peak Execution Memory":0}}\n'
                % info).encode()
    return bytes(out)


HEAD = (b'{"Event":"SparkListenerApplicationStart","App Name":"x","App ID":"app-mem","Timestamp":1000,"User":"x"}\n'
        b'{"Event":"SparkListenerStageSubmitted","Stage Info":{"Stage ID":1,"Stage Attempt ID":0,"Number of Tasks":1}}\n')


def zstd_stream(path, tasks, level=1, window_log=None):
    from compression import zstd
    opts = {zstd.CompressionParameter.compression_level: level}
    if window_log:
        opts[zstd.CompressionParameter.window_log] = window_log
    with open(path, "wb") as f:
        c = zstd.ZstdCompressor(options=opts)
        f.write(c.compress(HEAD))
        step = 100000
        for start in range(0, tasks, step):
            f.write(c.compress(task_lines(min(step, tasks - start), start)))
            f.write(c.flush(zstd.ZstdCompressor.FLUSH_FRAME))
        f.write(c.compress(b'{"Event":"SparkListenerApplicationEnd","Timestamp":2000}\n'))
        f.write(c.flush(zstd.ZstdCompressor.FLUSH_FRAME))


def zstd_window(path):
    """The window the first frame's header declares (RFC 8878 section
    3.1.1.1.2). Every frame of a zstd_stream file comes from one compressor
    with the same parameters, so the first frame's window is every frame's."""
    with open(path, "rb") as f:
        head = f.read(14)
    assert head[:4] == b"\x28\xb5\x2f\xfd", path
    fhd = head[4]
    if fhd & 0x20:  # Single segment: the window is the content size.
        size_bytes = (1, 2, 4, 8)[fhd >> 6]
        dict_bytes = (0, 1, 2, 4)[fhd & 3]
        at = 5 + dict_bytes
        size = int.from_bytes(head[at:at + size_bytes], "little")
        return size + 256 if size_bytes == 2 else size
    wd = head[5]
    base = 1 << (10 + (wd >> 3))
    return base + (base >> 3) * (wd & 7)


def main():
    suite = harness.Suite("test_codec_limits")
    out = os.path.join(harness.OUT, "codec-limits")
    tmp = os.path.join(out, "tmp")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(tmp)
    env = harness.base_env()
    env["TMPDIR"] = tmp
    limit = harness.compact(harness.error_envelope("RESOURCE_LIMIT"))
    cases = {
        "window-128mib.zstd": b"\x28\xb5\x2f\xfd\x00" + bytes([17 << 3]) + enc.zstd_block(b"abc", last=True),
        "declared-1tib.zstd": (b"\x28\xb5\x2f\xfd" + bytes([(3 << 6) | (1 << 5)]) + (1 << 40).to_bytes(8, "little")
                               + enc.zstd_block(b"x", last=True)),
    }
    for name, data in cases.items():
        p = os.path.join(out, name)
        with open(p, "wb") as f:
            f.write(data)
        proc, rss = measured(p, env)
        suite.equal("%s: RESOURCE_LIMIT" % name, proc.stdout, limit)
        suite.equal("%s: exit 6" % name, proc.returncode, 6)
        suite.check("%s: peak under 16 MiB" % name, rss is not None and rss < 16 * MIB, rss)
        print("test_codec_limits: %s peak %s bytes" % (name, rss))

    if os.environ.get("BLOODPIPE_SCHEDULED") == "1":
        small_tasks = 2 * SPILL_BUFFER_RECORDS
        # A Spark-shaped Zstandard stream of at least 3 GiB decoded, and the same cut short.
        big = os.path.join(out, "big.zstd")
        cut = os.path.join(out, "cut.zstd")
        zstd_stream(big, 7_000_000)
        zstd_stream(cut, small_tasks)
        _, big_rss = measured(big, env)
        _, cut_rss = measured(cut, env)
        print("test_codec_limits: zstd 3 GiB peak %s, cut short %s" % (big_rss, cut_rss))
        suite.check("zstd: within 16 MiB of the short input", big_rss - cut_rss <= 16 * MIB, (big_rss, cut_rss))
        # A 1,000-segment rolling set, and 100 segments of it.
        for n, label in ((1000, "set-1000"), (100, "set-100")):
            d = os.path.join(out, label)
            os.makedirs(d)
            per = (small_tasks * 2) // n + 1
            for k in range(1, n + 1):
                body = (HEAD if k == 1 else b"") + task_lines(per, (k - 1) * per)
                with open(os.path.join(d, "events_%d_app-mem.zstd" % k), "wb") as f:
                    f.write(enc.zstd_frame(body, block=100000))
            open(os.path.join(d, "appstatus_app-mem"), "wb").close()
        _, s1000 = measured(os.path.join(out, "set-1000"), env)
        _, s100 = measured(os.path.join(out, "set-100"), env)
        print("test_codec_limits: 1,000 segments peak %s, 100 segments %s" % (s1000, s100))
        suite.check("1,000 segments: within 16 MiB of 100", s1000 - s100 <= 16 * MIB, (s1000, s100))
        # gzip above 100 to 1, and cut short.
        for tasks, label in ((4_000_000, "ratio.gz"), (small_tasks, "ratio-cut.gz")):
            c = zlib.compressobj(9, zlib.DEFLATED, 31)
            with open(os.path.join(out, label), "wb") as f:
                f.write(c.compress(HEAD))
                step = 200000
                for start in range(0, tasks, step):
                    f.write(c.compress(task_lines(min(step, tasks - start), 0)))
                f.write(c.flush())
        _, g_big = measured(os.path.join(out, "ratio.gz"), env)
        _, g_cut = measured(os.path.join(out, "ratio-cut.gz"), env)
        print("test_codec_limits: gzip peak %s, cut short %s" % (g_big, g_cut))
        suite.check("gzip: within 16 MiB of the short input", g_big - g_cut <= 16 * MIB, (g_big, g_cut))
        # A 64 MiB window (level 19 with window_log 26). Its bound is derived,
        # not fixed: the peak of the same content at level 1 (a window of at
        # most 8 MiB, so no allowance), plus the allowance its frame header
        # declares, 2 x window + 128 KiB, plus SO-12's 16 MiB margin.
        w = os.path.join(out, "window-64mib.zstd")
        w1 = os.path.join(out, "window-level1.zstd")
        zstd_stream(w, small_tasks, level=19, window_log=26)
        zstd_stream(w1, small_tasks, level=1)
        window = zstd_window(w)
        proc, w_rss = measured(w, env)
        _, l1_rss = measured(w1, env)
        suite.equal("64 MiB window: header declares 64 MiB", window, 64 * MIB)
        suite.check("level 1: no window allowance", zstd_window(w1) <= 8 * MIB, zstd_window(w1))
        bound = l1_rss + 2 * window + 128 * 1024 + 16 * MIB if l1_rss is not None else None
        print("test_codec_limits: 64 MiB window peak %s, level 1 peak %s, bound %s" % (w_rss, l1_rss, bound))
        suite.equal("64 MiB window: complete", json.loads(proc.stdout)["status"] in ("complete", "partial"), True)
        suite.check("64 MiB window: within level 1 + allowance + 16 MiB",
                    w_rss is not None and bound is not None and w_rss <= bound, (w_rss, l1_rss, bound))
    else:
        print("test_codec_limits: memory bounds skipped (set BLOODPIPE_SCHEDULED=1)")
    suite.equal("no scratch directory left", [n for n in os.listdir(tmp) if n.startswith("bloodpipe-")], [])
    shutil.rmtree(out, ignore_errors=True)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
