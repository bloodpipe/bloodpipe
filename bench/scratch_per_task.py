#!/usr/bin/env python3
"""Scratch bytes per task in the History Server engine's record log, by part,
and the size of candidate encodings (ADR 0009's task-ceiling evidence).

For each task end of a log, rebuilds the record `shs/status/live.blood`
`LiveTask.record` writes today (header and TaskData tokens, byte for byte in
the token format of `shs/store/tokens.blood`) and the candidate encodings:

- C1, compact: status, flags and locality as bytes; ZigZag varints for every
  number; launch, finish and fetch as deltas; executor ID, host and
  accumulable names as indices into per-attempt dictionaries; schedulerDelay
  and gettingResultTime recomputed at answer time; the task ID left out
  (the task index holds it).
- Z, today's records compressed with Zstandard in 64 KiB blocks.
- C1+Z, the compact records compressed the same way.

It also counts the write points a task end triggers (an executor's last
active task: the executor record is written again; Spark's onTaskEnd) to show
how much of the log is superseded versions.

Usage:
    python3 -I bench/scratch_per_task.py LOG [LOG ...]
"""

import json
import sys
from compression import zstd

TM = 34


def key(k):
    return 5 + len(k.encode())


def text(v):
    return 5 + len(v.encode("utf-8", "surrogatepass"))


METRIC_KEYS = ["executorDeserializeTime", "executorDeserializeCpuTime", "executorRunTime", "executorCpuTime",
               "resultSize", "jvmGcTime", "resultSerializationTime", "memoryBytesSpilled", "diskBytesSpilled",
               "peakExecutionMemory", "inputMetrics", "bytesRead", "recordsRead", "outputMetrics", "bytesWritten",
               "recordsWritten", "shuffleReadMetrics", "remoteBlocksFetched", "localBlocksFetched", "fetchWaitTime",
               "remoteBytesRead", "remoteBytesReadToDisk", "localBytesRead", "recordsRead", "remoteReqsDuration",
               "shufflePushReadMetrics", "corruptMergedBlockChunks", "mergedFetchFallbackCount",
               "remoteMergedBlocksFetched", "localMergedBlocksFetched", "remoteMergedChunksFetched",
               "localMergedChunksFetched", "remoteMergedBytesRead", "localMergedBytesRead",
               "remoteMergedReqsDuration", "shuffleWriteMetrics", "bytesWritten", "writeTime", "recordsWritten"]


def tok_record(ev):
    """(header bytes, key bytes, value bytes) of today's record."""
    info = ev["Task Info"]
    header = 4 + 2 + 8 * 3 + 8 * TM
    keys, vals = 2, 0  # the object's brackets counted with keys
    fields = [("taskId", 9), ("index", 9), ("attempt", 9), ("partitionId", 9), ("launchTime", 9)]
    if info.get("Getting Result Time", 0):
        fields.append(("resultFetchStart", 9))
    if info.get("Finish Time", 0) - info.get("Launch Time", 0) > 0:
        fields.append(("duration", 9))
    fields += [("executorId", text(info.get("Executor ID", ""))), ("host", text(info.get("Host", ""))),
               ("status", text("SUCCESS")), ("taskLocality", text(info.get("Locality", "ANY"))), ("speculative", 1)]
    for k, n in fields:
        keys += key(k)
        vals += n
    keys += key("accumulatorUpdates")
    vals += 2
    for a in info.get("Accumulables", []):
        name = a.get("Name", "")
        if name.startswith("internal.") or a.get("Metadata") == "sql":
            continue
        keys += 2 + key("id") + key("name") + key("update") + key("value")
        vals += 9 + text(name) + text(str(a.get("Update", ""))) + text(str(a.get("Value", "")))
    reason = ev.get("Task End Reason", {}).get("Reason")
    if reason != "Success":
        keys += key("errorMessage")
        vals += text(str(ev["Task End Reason"]))
    if "Task Metrics" in ev:
        keys += key("taskMetrics") + 12 + sum(key(k) for k in METRIC_KEYS)
        vals += 9 * TM
    keys += key("schedulerDelay") + key("gettingResultTime")
    vals += 18 + 1 + 1 + 4 + len(info.get("Executor ID", ""))
    return header, keys, vals


def varint(v):
    v = (v << 1) ^ (v >> 63)  # ZigZag
    n = 1
    while v >= 0x80:
        v >>= 7
        n += 1
    return n


class Dicts:
    def __init__(self):
        self.seen = {}

    def index(self, s):
        """Bytes of the reference; a new entry costs its text once."""
        if s in self.seen:
            return varint(self.seen[s]), 0
        self.seen[s] = len(self.seen)
        return varint(self.seen[s]), len(s.encode()) + 1


def metric_values(ev):
    m = ev.get("Task Metrics")
    if not m:
        return []
    sr = m.get("Shuffle Read Metrics", {})
    sw = m.get("Shuffle Write Metrics", {})
    im = m.get("Input Metrics", {})
    om = m.get("Output Metrics", {})
    vals = [m.get(k, 0) for k in ("Executor Deserialize Time", "Executor Deserialize CPU Time", "Executor Run Time",
                                   "Executor CPU Time", "Result Size", "JVM GC Time", "Result Serialization Time",
                                   "Memory Bytes Spilled", "Disk Bytes Spilled", "Peak Execution Memory")]
    vals += [im.get("Bytes Read", 0), im.get("Records Read", 0), om.get("Bytes Written", 0), om.get("Records Written", 0)]
    vals += [sr.get(k, 0) for k in ("Remote Blocks Fetched", "Local Blocks Fetched", "Fetch Wait Time", "Remote Bytes Read",
                                    "Remote Bytes Read To Disk", "Local Bytes Read", "Total Records Read",
                                    "Remote Requests Duration")]
    push = sr.get("Push Based Shuffle", {})
    vals += [push.get(k, 0) for k in ("Corrupt Merged Block Chunks", "Merged Fetch Fallback Count",
                                      "Merged Remote Blocks Fetched", "Merged Local Blocks Fetched",
                                      "Merged Remote Chunks Fetched", "Merged Local Chunks Fetched",
                                      "Merged Remote Bytes Read", "Merged Local Bytes Read",
                                      "Merged Remote Requests Duration")]
    vals += [sw.get("Shuffle Bytes Written", 0), sw.get("Shuffle Write Time", 0), sw.get("Shuffle Records Written", 0)]
    return vals


def compact(ev, d):
    """(fixed and varint bytes, dictionary bytes) of C1."""
    info = ev["Task Info"]
    n = 3  # status, flags, locality
    launch = info.get("Launch Time", 0)
    n += varint(info.get("Index", 0)) + varint(info.get("Attempt", 0)) + varint(info.get("Partition ID", -1) - info.get("Index", 0))
    n += varint(launch - d.last_launch)
    d.last_launch = launch
    n += varint(info.get("Finish Time", 0) - launch)
    if info.get("Getting Result Time", 0):
        n += varint(info["Getting Result Time"] - launch)
    extra = 0
    for s in (info.get("Executor ID", ""), info.get("Host", "")):
        r, e = d.index(s)
        n += r
        extra += e
    accs = [a for a in info.get("Accumulables", []) if not a.get("Name", "").startswith("internal.") and a.get("Metadata") != "sql"]
    n += varint(len(accs))
    last_id = 0
    for a in accs:
        n += varint(a.get("ID", 0) - last_id)
        last_id = a.get("ID", 0)
        r, e = d.index(a.get("Name", ""))
        n += r
        extra += e
        for f in ("Update", "Value"):
            v = a.get(f)
            if isinstance(v, int):
                n += 1 + varint(v)
            elif v is None:
                n += 1
            else:
                n += 1 + varint(len(str(v))) + len(str(v).encode())
    if ev.get("Task End Reason", {}).get("Reason") != "Success":
        s = str(ev["Task End Reason"])
        n += varint(len(s)) + len(s.encode())
    for v in metric_values(ev):
        n += varint(v)
    return n, extra


import struct


def tok_bytes(ev):
    """Today's record, byte for byte: the header, then TaskData tokens."""
    info = ev["Task Info"]
    m = metric_values(ev)
    has = bool(m)
    if not has:
        m = [-1] + [0] * (TM - 1)
    launch = info.get("Launch Time", 0)
    finish = info.get("Finish Time", 0)
    duration = finish - launch if finish else 0
    fetch = info.get("Getting Result Time", 0) or -1
    out = bytearray(struct.pack("<I", 2 + 8 * 3 + 8 * TM))
    out += bytes([0, 1 if has else 0]) + struct.pack("<qqq", launch, duration, fetch)
    for v in m:
        out += struct.pack("<q", v)

    def k(name):
        b = name.encode()
        out.extend(bytes([5]) + struct.pack("<I", len(b)) + b)

    def lng(v):
        out.extend(bytes([7]) + struct.pack("<q", v))

    def txt(v):
        b = v.encode("utf-8", "surrogatepass")
        out.extend(bytes([6]) + struct.pack("<I", len(b)) + b)

    out.append(1)
    for name, v in (("taskId", info["Task ID"]), ("index", info.get("Index", 0)), ("attempt", info.get("Attempt", 0)),
                    ("partitionId", info.get("Partition ID", -1))):
        k(name)
        lng(v)
    k("launchTime")
    out.extend(bytes([9]) + struct.pack("<q", launch))
    if fetch > 0:
        k("resultFetchStart")
        out.extend(bytes([9]) + struct.pack("<q", fetch))
    if duration > 0:
        k("duration")
        lng(duration)
    for name, v in (("executorId", info.get("Executor ID", "")), ("host", info.get("Host", "")),
                    ("status", "SUCCESS"), ("taskLocality", info.get("Locality", "ANY"))):
        k(name)
        txt(v)
    k("speculative")
    out.append(10 if info.get("Speculative") else 11)
    k("accumulatorUpdates")
    out.append(3)
    for a in info.get("Accumulables", []):
        if a.get("Name", "").startswith("internal.") or a.get("Metadata") == "sql":
            continue
        out.append(1)
        k("id")
        lng(a.get("ID", 0))
        k("name")
        txt(a.get("Name", ""))
        for f, kk in (("Update", "update"), ("Value", "value")):
            if f in a:
                k(kk)
                txt(str(a[f]))
        out.append(2)
    out.append(4)
    if ev.get("Task End Reason", {}).get("Reason") != "Success":
        k("errorMessage")
        txt(str(ev["Task End Reason"]))
    if has:
        k("taskMetrics")
        out.append(1)
        nested = {"inputMetrics", "outputMetrics", "shuffleReadMetrics", "shufflePushReadMetrics", "shuffleWriteMetrics"}
        i = 0
        for name in METRIC_KEYS:
            k(name)
            if name in nested:
                out.append(1)
            else:
                lng(m[i])
                i += 1
        out += bytes([2]) * 6
    ex = info.get("Executor ID", "").encode()
    out.extend(bytes([13, 1]) + struct.pack("<I", len(ex)) + ex)
    k("schedulerDelay")
    lng(0)
    k("gettingResultTime")
    lng(0)
    out.append(2)
    return bytes(out)


def c1_bytes(ev, d):
    """C1 as bytes, for compression: varints and dictionary references."""
    info = ev["Task Info"]
    out = bytearray([0, 0, 0])

    def vi(v):
        v = (v << 1) ^ (v >> 63)
        while v >= 0x80:
            out.append((v & 0x7F) | 0x80)
            v >>= 7
        out.append(v)
    launch = info.get("Launch Time", 0)
    vi(info.get("Index", 0))
    vi(info.get("Attempt", 0))
    vi(info.get("Partition ID", -1) - info.get("Index", 0))
    vi(launch - d.zl)
    d.zl = launch
    vi(info.get("Finish Time", 0) - launch)
    for s in (info.get("Executor ID", ""), info.get("Host", "")):
        vi(d.seen.get(s, 0))
    for v in metric_values(ev):
        vi(v)
    return bytes(out)


def blocks_z(chunks):
    total, block = 0, b""
    for c in chunks:
        block += c
        if len(block) >= 65536:
            total += len(zstd.compress(block))
            block = b""
    if block:
        total += len(zstd.compress(block))
    return total


def run(path):
    d = Dicts()
    d.last_launch = 0
    d.zl = 0
    n = 0
    head = keys = vals = c1 = dict_bytes = 0
    exec_rewrites = 0
    active = {}
    raw_chunks, c1_chunks = [], []
    with open(path, "rb") as f:
        for line in f:
            if b'"Event":"SparkListenerTask' not in line[:40]:
                continue
            ev = json.loads(line)
            e = ev["Event"]
            ex = ev["Task Info"].get("Executor ID", "")
            if e == "SparkListenerTaskStart":
                active[ex] = active.get(ex, 0) + 1
                continue
            if e != "SparkListenerTaskEnd":
                continue
            n += 1
            h, k, v = tok_record(ev)
            head += h
            keys += k
            vals += v
            c, extra = compact(ev, d)
            c1 += c
            dict_bytes += extra
            tb = tok_bytes(ev)
            if len(tb) != h + k + v:
                raise SystemExit("today's record rebuilt as %d bytes, modelled as %d" % (len(tb), h + k + v))
            raw_chunks.append(tb)
            c1_chunks.append(c1_bytes(ev, d))
            active[ex] = max(0, active.get(ex, 0) - 1)
            if active[ex] == 0:
                exec_rewrites += 1
    if not n:
        return
    today = head + keys + vals
    print("%s: %d task ends" % (path, n))
    print("  today:   %6.0f B/task  (header %.0f, keys %.0f, values %.0f)" % (today / n, head / n, keys / n, vals / n))
    print("  C1:      %6.1f B/task  (+ %d B of dictionaries in all)" % (c1 / n, dict_bytes))
    print("  Z:       %6.0f B/task  (Zstandard on 64 KiB blocks of today's records)" % (blocks_z(raw_chunks) / n))
    print("  C1+Z:    %6.1f B/task  (the same on C1's metric and index varints)" % (blocks_z(c1_chunks) / n))
    print("  executor rewrites: %.2f per task end" % (exec_rewrites / n))


if __name__ == "__main__":
    for p in sys.argv[1:]:
        run(p)
