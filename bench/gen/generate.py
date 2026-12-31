#!/usr/bin/env python3
"""Deterministic Spark 4.1.4 event-log generator for the scale benchmark.

Usage:
    generate.py list
    generate.py CASE [CASE...] [--variants plain,zstd,rolling] [--one-variant] [--out DIR] [--no-verify]

Every event is built from a real Spark 4.1.4 capture made in FX1's pinned
container (brief section 15), so every event type and field set is Spark's
own. The generator only renumbers identifiers, retimes events and varies
metric values, all from a fixed seed. See bench/README.md for the model.

Outputs go to bench/.out/gen/<case>/ (gitignored):
    plain/<app-id>                         one uncompressed file
    zstd/<app-id>.zstd                     one Zstandard file, one frame per Spark flush
    zstd21/<app-id>.zstd                   the same at Zstandard level 21 (n100k only)
    rolling/eventlog_v2_<app-id>/          Spark 4.1's default layout: Zstandard segments
    expected.json                          what the History Server must report
    manifest.json                          counts, sizes and SHA-256 for every output

Before writing, the generator refuses to start unless free space exceeds the
estimated size of the variants it writes plus 10%. With --one-variant it
writes exactly one variant, leaves the case's other files alone, and keeps
the manifest entries of variants written earlier for the same stream.

Standard library only (Python 3.14 or later, for compression.zstd).
"""

import argparse
import copy
import hashlib
import heapq
import json
import math
import os
import random
import re
import shutil
import sys
import time

try:
    from compression import zstd
except ImportError:  # pragma: no cover
    sys.exit("generate.py needs Python 3.14 or later (compression.zstd)")

HERE = os.path.dirname(os.path.abspath(__file__))
BENCH = os.path.dirname(HERE)
REPO = os.path.dirname(BENCH)
GEN_VERSION = 1

# Templates: FX1's plain 4.1.4 capture supplies every event type and field set.
# Two eval captures from the same pinned image supply the shapes the plain
# capture lacks: standalone executors and a killed task end (speculation), and
# a FetchFailed task end with its failed stage (retry).
TEMPLATES = {
    "main": ("fixtures/spark/4.1.4/plain/MANIFEST.json", "events/local-1798569272368"),
    "speculation": ("eval/cases/4.1.4/speculation/MANIFEST.json", "events/app-20261230064623-0000"),
    "retry": ("eval/cases/4.1.4/retry/MANIFEST.json", "events/local-1798613139129"),
}

SEED = 20261230
SPARK_VERSION = "4.1.4"
APP_START_MS = 1798000000000          # 2026-12-23T06:13:20Z, fixed
STAGES_PER_MILLION = 100
EXECUTORS = 50
CORES = 4
ROLL_MAX_BYTES = 128 * 1024 * 1024    # spark.eventLog.rolling.maxFileSize default (128m)
ACC_STRIDE = 400                      # template accumulator IDs span 38..371
RDD_STRIDE = 16

RATES = {
    "task_retry": 0.02,               # attempt 0 fails (ExceptionFailure), attempt 1 succeeds
    "speculative": 0.01,              # a speculative copy runs; one attempt is killed
    "speculative_copy_wins": 0.5,     # share of speculative pairs where the copy wins
    "stage_retry_every": 50,          # executed stage ordinals = 25 mod 50 fail once (2%)
    "stage_retry_completed_share": 0.10,  # partitions finished before the FetchFailed
    "spill_every": 4,                 # reduce stage of every fourth unit spills
    "final_job_fails": True,          # last reduce stage aborts: one index fails 4 times
    "long_tail": 0.002,               # tasks eight times the stage median
}

# New cases go at the end: a case's app ID comes from its position.
# "extra" successful tasks are appended to the hot stage after the planned
# budget; "seed_case" names the case whose seed the stream shares, so
# hot10m-over is hot10m's plan plus one task.
CASES = {
    "smoke": {"tasks": 2_000, "hot": False, "note": "harness self-test only"},
    "n100k": {"tasks": 100_000, "hot": False, "note": "brief section 14 row 2",
              "variants": ("plain", "zstd", "rolling", "zstd21")},
    "n1m": {"tasks": 1_000_000, "hot": False, "note": "brief section 14 row 3"},
    "n5m": {"tasks": 5_000_000, "hot": False, "note": "brief section 14 row 4 (stress)"},
    "hot1m": {"tasks": 1_000_000, "hot": True, "note": "single hot stage"},
    "n10m": {"tasks": 10_000_000, "hot": False, "note": "section 13's task-attempt ceiling, 1,000 stages"},
    "hot10m": {"tasks": 10_000_000, "hot": True, "note": "section 13's task-attempt ceiling, one stage"},
    "hot10m-over": {"tasks": 10_000_001, "hot": True, "extra": 1, "seed_case": "hot10m",
                    "variants": ("plain",), "note": "hot10m plus one task: must end RESOURCE_LIMIT"},
}
CASE_NUMBERS = {name: i for i, name in enumerate(CASES)}
VARIANTS = ("plain", "zstd", "rolling", "zstd21")   # manifest output order
OPT_IN_VARIANTS = ("zstd21",)                       # written only when asked for
ZSTD_LEVELS = {"zstd": 1, "rolling": 1, "zstd21": 21}
DECODED_CEILING = 64 * 2**30                        # section 13: 64 GiB decoded per application
SPACE_MARGIN = 1.1                                  # SCL-02: the variant's size plus 10%
SPACE_REFERENCE = os.path.join(BENCH, "results", "manifests", "n1m.json")


def allowed_variants(case):
    return list(CASES[case].get("variants", ("plain", "zstd", "rolling")))


def default_variants(case):
    return [v for v in allowed_variants(case) if v not in OPT_IN_VARIANTS]


def stage_budgets(n, hot):
    """Terminal attempts per executed stage: one hot stage, or 100 stages per million split evenly."""
    if hot:
        return [n]
    stages = max(2, round(n * STAGES_PER_MILLION / 1_000_000))
    stages += stages % 2
    base, extra = divmod(n, stages)
    return [base + (1 if i < extra else 0) for i in range(stages)]

OK, RETRY, SPEC, ABORT, FETCHFAIL = 0, 1, 2, 3, 4
COST = {OK: 1, RETRY: 2, SPEC: 2, ABORT: 4, FETCHFAIL: 1}

# Listener methods that call logEvent(..., flushLogger = true) in Spark 4.1's
# EventLoggingListener. Checked against FX1's zstd capture: every frame ends
# after one of these and never after the others.
FLUSHING = {
    "SparkListenerLogStart", "SparkListenerResourceProfileAdded", "SparkListenerExecutorAdded",
    "SparkListenerBlockManagerAdded", "SparkListenerApplicationStart", "SparkListenerJobStart",
    "SparkListenerStageCompleted", "SparkListenerJobEnd", "SparkListenerApplicationEnd",
}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def load_templates():
    """Load each template capture after checking it against its committed manifest."""
    out, prov = {}, {}
    for key, (manifest, rel) in TEMPLATES.items():
        mpath = os.path.join(REPO, manifest)
        m = json.load(open(mpath))
        want = [f["sha256"] for f in m["files"] if f["path"] == rel][0]
        path = os.path.join(os.path.dirname(mpath), rel)
        got = sha256_file(path)
        if got != want:
            sys.exit("template %s changed: %s != %s" % (path, got, want))
        lines = open(path, encoding="utf-8").read().split("\n")
        if lines[-1] == "":
            lines.pop()
        out[key] = [json.loads(l) for l in lines]
        prov[key] = {"path": os.path.relpath(path, REPO), "sha256": got, "image_digest": m["image"]["digest"]}
    return out, prov


# ---------------------------------------------------------------- templates

class Shape:
    """A JSON event with placeholders, rendered with % formatting.

    A placeholder is the string "@@name@@" (raw: the value is written as is) or
    "@@name:q@@" (quoted: the value is written inside quotes). Values are ints
    or strings that need no JSON escaping.
    """

    TOKEN = re.compile(r'"@@(\w+)(:q)?@@"')

    def __init__(self, obj):
        text = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).replace("%", "%%")
        self.names = []

        def sub(m):
            self.names.append(m.group(1))
            return '"%s"' if m.group(2) else "%s"
        self.fmt = self.TOKEN.sub(sub, text)

    def render(self, v):
        return self.fmt % tuple([v[n] for n in self.names])


def P(name, quoted=False):
    return "@@%s%s@@" % (name, ":q" if quoted else "")


# Accumulable name -> metric variable. Unlisted names keep the template value.
ACC_VARS = {
    "number of output rows": "rows_out", "data size": "data_size",
    "shuffle bytes written": "sw_bytes", "shuffle records written": "sw_records",
    "shuffle write time": "sw_time", "duration": "sql_dur",
    "local blocks read": "sr_local_blocks", "local bytes read": "sr_local_bytes",
    "fetch wait time": "sr_fetch_wait", "records read": "sr_records",
    "peak memory": "peak_mem", "time in aggregation build": "agg_time",
    "internal.metrics.executorDeserializeTime": "deser",
    "internal.metrics.executorDeserializeCpuTime": "deser_cpu",
    "internal.metrics.executorRunTime": "run",
    "internal.metrics.executorCpuTime": "cpu",
    "internal.metrics.resultSize": "result_size",
    "internal.metrics.jvmGCTime": "gc",
    "internal.metrics.resultSerializationTime": "ser",
    "internal.metrics.memoryBytesSpilled": "mem_spill",
    "internal.metrics.diskBytesSpilled": "disk_spill",
    "internal.metrics.peakExecutionMemory": "peak_mem",
    "internal.metrics.peakOnHeapExecutionMemory": "peak_on_heap",
    "internal.metrics.shuffle.read.remoteBlocksFetched": "sr_remote_blocks",
    "internal.metrics.shuffle.read.localBlocksFetched": "sr_local_blocks",
    "internal.metrics.shuffle.read.remoteBytesRead": "sr_remote_bytes",
    "internal.metrics.shuffle.read.remoteBytesReadToDisk": "sr_remote_disk",
    "internal.metrics.shuffle.read.localBytesRead": "sr_local_bytes",
    "internal.metrics.shuffle.read.fetchWaitTime": "sr_fetch_wait",
    "internal.metrics.shuffle.read.recordsRead": "sr_records",
    "internal.metrics.shuffle.read.remoteReqsDuration": "sr_remote_reqs",
    "internal.metrics.shuffle.write.bytesWritten": "sw_bytes",
    "internal.metrics.shuffle.write.recordsWritten": "sw_records",
    "internal.metrics.shuffle.write.writeTime": "sw_time",
    "internal.metrics.input.recordsRead": "in_records",
}
TM_VARS = {
    "Executor Deserialize Time": "deser", "Executor Deserialize CPU Time": "deser_cpu",
    "Executor Run Time": "run", "Executor CPU Time": "cpu", "Peak Execution Memory": "peak_mem",
    "Peak On Heap Execution Memory": "peak_on_heap", "Result Size": "result_size", "JVM GC Time": "gc",
    "Result Serialization Time": "ser", "Memory Bytes Spilled": "mem_spill", "Disk Bytes Spilled": "disk_spill",
}
SR_VARS = {
    "Remote Blocks Fetched": "sr_remote_blocks", "Local Blocks Fetched": "sr_local_blocks",
    "Fetch Wait Time": "sr_fetch_wait", "Remote Bytes Read": "sr_remote_bytes",
    "Remote Bytes Read To Disk": "sr_remote_disk", "Local Bytes Read": "sr_local_bytes",
    "Total Records Read": "sr_records", "Remote Requests Duration": "sr_remote_reqs",
}
SW_VARS = {"Shuffle Bytes Written": "sw_bytes", "Shuffle Write Time": "sw_time", "Shuffle Records Written": "sw_records"}
SUM_VARS = sorted(set(ACC_VARS.values()))
# Spark registers internal accumulators in a fixed order per stage, so these
# sit at fixed offsets from executorDeserializeTime (seen in the template).
INTERNAL_OFFSETS = {"internal.metrics.jvmGCTime": 5, "internal.metrics.resultSerializationTime": 6,
                    "internal.metrics.memoryBytesSpilled": 7, "internal.metrics.diskBytesSpilled": 8}


class Templates:
    def __init__(self, t):
        main, spec, retry = t["main"], t["speculation"], t["retry"]

        def first(events, pred):
            return copy.deepcopy(next(e for e in events if pred(e)))

        ev = lambda name: (lambda e: e["Event"] == name or e["Event"].endswith("." + name))
        self.log_start = first(main, ev("SparkListenerLogStart"))
        self.resource_profile = first(main, ev("SparkListenerResourceProfileAdded"))
        self.block_manager = first(main, ev("SparkListenerBlockManagerAdded"))
        self.environment = first(main, ev("SparkListenerEnvironmentUpdate"))
        self.app_start = first(main, ev("SparkListenerApplicationStart"))
        self.app_end = first(main, ev("SparkListenerApplicationEnd"))
        self.executor = first(spec, lambda e: e["Event"] == "SparkListenerExecutorAdded" and e["Executor ID"] != "driver")
        self.task_start = first(main, ev("SparkListenerTaskStart"))

        # The repeating unit is SQL execution 0 of the plain capture: job 0 runs
        # map stage 0; job 1 skips stage 1 (AQE reuses the shuffle) and runs
        # reduce stage 2.
        sql0 = lambda e: e.get("executionId") == 0
        self.sql_start = first(main, lambda e: ev("SparkListenerSQLExecutionStart")(e) and sql0(e))
        aqe = [copy.deepcopy(e) for e in main if ev("SparkListenerSQLAdaptiveExecutionUpdate")(e) and sql0(e)]
        acc = [copy.deepcopy(e) for e in main if ev("SparkListenerDriverAccumUpdates")(e) and sql0(e)]
        self.aqe, self.driver_acc = aqe[:3], acc[:2]
        self.sql_end = first(main, lambda e: ev("SparkListenerSQLExecutionEnd")(e) and sql0(e))
        self.job_start = {j: first(main, lambda e, j=j: ev("SparkListenerJobStart")(e) and e["Job ID"] == j) for j in (0, 1)}
        self.job_end = first(main, lambda e: ev("SparkListenerJobEnd")(e) and e["Job ID"] == 0)
        self.job_end_failed = first(main, lambda e: ev("SparkListenerJobEnd")(e) and e["Job Result"]["Result"] == "JobFailed")
        st = lambda name, sid: (lambda e: ev(name)(e) and e["Stage Info"]["Stage ID"] == sid)
        self.stage_submitted = {s: first(main, st("SparkListenerStageSubmitted", s)) for s in (0, 2)}
        self.stage_completed = {s: first(main, st("SparkListenerStageCompleted", s)) for s in (0, 2)}
        te = lambda sid: (lambda e: ev("SparkListenerTaskEnd")(e) and e["Stage ID"] == sid and e["Task End Reason"]["Reason"] == "Success")
        self.task_end = {0: first(main, te(0)), 2: first(main, te(2))}
        self.failure_reason = first(main, lambda e: ev("SparkListenerTaskEnd")(e) and e["Task End Reason"]["Reason"] == "ExceptionFailure")["Task End Reason"]
        self.abort_message = self.job_end_failed["Job Result"]["Exception"]["Message"]
        killed = first(spec, lambda e: ev("SparkListenerTaskEnd")(e) and e["Task End Reason"]["Reason"] == "TaskKilled")
        self.killed_reason = killed["Task End Reason"]
        self.fetch_failed = first(retry, lambda e: ev("SparkListenerTaskEnd")(e) and e["Task End Reason"]["Reason"] == "FetchFailed")
        self.fetch_failure_reason = first(retry, lambda e: ev("SparkListenerStageCompleted")(e) and "FetchFailedException" in e["Stage Info"].get("Failure Reason", ""))["Stage Info"]["Failure Reason"]


# ---------------------------------------------------------------- sinks

class Sinks:
    """Write one event stream as plain, single-file Zstandard and rolling Zstandard."""

    def __init__(self, root, app_id, variants, roll_max):
        self.app_id, self.variants, self.roll_max = app_id, variants, roll_max
        self.buf, self.buf_bytes = [], 0
        self.lines = 0
        self.dec_bytes = 0
        self.dec_sha = hashlib.sha256()
        self.outputs = {}
        if "plain" in variants:
            p = os.path.join(root, "plain", app_id)
            os.makedirs(os.path.dirname(p))
            self.plain = {"path": p, "f": open(p, "wb", buffering=1 << 20), "sha": hashlib.sha256(), "bytes": 0}
        if "zstd" in variants:
            p = os.path.join(root, "zstd", app_id + ".zstd")
            os.makedirs(os.path.dirname(p))
            self.zs = self._zopen(p)
        if "zstd21" in variants:
            p = os.path.join(root, "zstd21", app_id + ".zstd")
            os.makedirs(os.path.dirname(p))
            self.z21 = self._zopen(p, ZSTD_LEVELS["zstd21"])
        if "rolling" in variants:
            self.rdir = os.path.join(root, "rolling", "eventlog_v2_" + app_id)
            os.makedirs(self.rdir)
            self.seg_no, self.segs, self.seg_bytes = 0, [], 0
            self._roll()

    @staticmethod
    def _zopen(path, level=1):
        return {"path": path, "f": open(path, "wb", buffering=1 << 20), "sha": hashlib.sha256(), "bytes": 0,
                "c": zstd.ZstdCompressor(level=level), "frames": 0, "open_frame": False,
                "dec_sha": hashlib.sha256(), "dec_bytes": 0, "lines": 0}

    @staticmethod
    def _zwrite(z, data):
        if data:
            z["f"].write(data)
            z["sha"].update(data)
            z["bytes"] += len(data)

    def _zfeed(self, z, chunk, nlines):
        self._zwrite(z, z["c"].compress(chunk))
        z["dec_sha"].update(chunk)
        z["dec_bytes"] += len(chunk)
        z["lines"] += nlines
        z["open_frame"] = True

    def _zframe(self, z):
        if z["open_frame"]:
            self._zwrite(z, z["c"].flush(zstd.ZstdCompressor.FLUSH_FRAME))
            z["frames"] += 1
            z["open_frame"] = False

    def _zclose(self, z):
        self._zframe(z)
        z["f"].close()
        return {"path": z["path"], "bytes": z["bytes"], "sha256": z["sha"].hexdigest(),
                "decoded_bytes": z["dec_bytes"], "decoded_sha256": z["dec_sha"].hexdigest(),
                "decoded_lines": z["lines"], "frames": z["frames"]}

    def _roll(self):
        if self.seg_no:
            self.segs.append(self._zclose(self.seg))
        self.seg_no += 1
        self.seg = self._zopen(os.path.join(self.rdir, "events_%d_%s.zstd" % (self.seg_no, self.app_id)))
        self.seg_bytes = 0

    def _drain(self, frame_end):
        if self.buf:
            chunk = b"".join(self.buf)
            n = len(self.buf)
            self.buf, self.buf_bytes = [], 0
            self.dec_sha.update(chunk)
            if "plain" in self.variants:
                self.plain["f"].write(chunk)
                self.plain["sha"].update(chunk)
                self.plain["bytes"] += len(chunk)
            if "zstd" in self.variants:
                self._zfeed(self.zs, chunk, n)
            if "zstd21" in self.variants:
                self._zfeed(self.z21, chunk, n)
            if "rolling" in self.variants:
                self._zfeed(self.seg, chunk, n)
        if frame_end:
            if "zstd" in self.variants:
                self._zframe(self.zs)
            if "zstd21" in self.variants:
                self._zframe(self.z21)
            if "rolling" in self.variants:
                self._zframe(self.seg)

    def write(self, line, flush):
        b = line.encode("utf-8") + b"\n"
        if "rolling" in self.variants:
            # RollingEventLogFilesWriter rolls before an event that would take
            # the current file past maxFileSize, counted in decoded bytes.
            if self.seg_bytes and self.seg_bytes + len(b) > self.roll_max:
                self._drain(False)
                self._roll()
            self.seg_bytes += len(b)
        self.buf.append(b)
        self.buf_bytes += len(b)
        self.lines += 1
        self.dec_bytes += len(b)
        if flush or self.buf_bytes >= (1 << 20):
            self._drain(flush)

    def close(self):
        self._drain(False)
        files = []
        if "plain" in self.variants:
            p = self.plain
            p["f"].close()
            files.append({"variant": "plain", "layout": "single-file", "files": [{
                "path": p["path"], "bytes": p["bytes"], "sha256": p["sha"].hexdigest(),
                "decoded_bytes": p["bytes"], "decoded_sha256": p["sha"].hexdigest(), "decoded_lines": self.lines}]})
        if "zstd" in self.variants:
            files.append({"variant": "zstd", "layout": "single-file", "files": [self._zclose(self.zs)]})
        if "rolling" in self.variants:
            self.segs.append(self._zclose(self.seg))
            # Spark marks a completed rolling log with an empty appstatus file;
            # Hadoop's local file system adds the checksum file seen in FX1.
            st = os.path.join(self.rdir, "appstatus_" + self.app_id)
            open(st, "wb").close()
            with open(os.path.join(self.rdir, ".appstatus_%s.crc" % self.app_id), "wb") as f:
                f.write(b"crc\x00\x00\x00\x02\x00")
            files.append({"variant": "rolling", "layout": "rolling-directory", "directory": self.rdir,
                          "segments": len(self.segs), "roll_max_bytes": self.roll_max, "files": self.segs})
        if "zstd21" in self.variants:
            files.append({"variant": "zstd21", "layout": "single-file", "zstd_level": ZSTD_LEVELS["zstd21"],
                          "files": [self._zclose(self.z21)]})
        return files


# ---------------------------------------------------------------- generator

class Gen:
    def __init__(self, case, tpl, sinks, rng, tasks=None):
        self.case, self.tpl, self.sinks, self.r = case, tpl, sinks, rng
        cfg = CASES[case]
        self.n, self.hot = cfg["tasks"] if tasks is None else tasks, cfg["hot"]
        self.extra = cfg.get("extra", 0)
        if self.extra and not self.hot:
            raise ValueError("extra tasks are defined for the hot shape only")
        self.app_id = "app-20261223061320-%04d" % CASE_NUMBERS[case]
        self.now = APP_START_MS
        self.next_tid = 0
        self.task_starts = self.task_ends = 0
        self.seq = 0
        self.execs = [(str(i), "bench-worker-%02d" % (i // 2)) for i in range(EXECUTORS)]
        self.expected = {"app_id": self.app_id, "spark_version": SPARK_VERSION, "executors": EXECUTORS + 1,
                         "jobs": [], "stages": [], "sql_executions": 0}
        self.shapes = {}

    # -- writing

    def emit(self, obj):
        name = obj["Event"].rsplit(".", 1)[-1]
        flush = name in FLUSHING or obj["Event"].startswith("org.apache.spark.sql.")
        self.sinks.write(json.dumps(obj, separators=(",", ":"), ensure_ascii=False), flush)

    def tick(self, ms=1):
        self.now += ms
        return self.now

    # -- identifiers

    def remap(self, obj, unit, parent=None):
        """Renumber accumulators, stages, jobs, RDDs and SQL executions for one unit."""
        acc = unit * ACC_STRIDE
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k == "accumulatorId":
                    obj[k] = v + acc
                elif k == "ID" and parent in ("Accumulables", "Accumulator Updates"):
                    obj[k] = v + acc
                elif k == "accumUpdates":
                    obj[k] = [[a + acc, b] for a, b in v]
                elif k in ("executionId", "rootExecutionId"):
                    obj[k] = unit
                elif k == "Stage ID":
                    obj[k] = v + 3 * unit
                elif k == "Stage IDs":
                    obj[k] = [s + 3 * unit for s in v]
                elif k == "Job ID":
                    obj[k] = v + 2 * unit
                elif k == "RDD ID":
                    obj[k] = v + RDD_STRIDE * unit
                elif k == "Parent IDs":
                    obj[k] = [p + (RDD_STRIDE if parent == "RDD Info" else 3) * unit for p in v]
                elif k in ("Properties", "Spark Properties"):
                    self.patch_props(v, unit)
                else:
                    self.remap(v, unit, k)
        elif isinstance(obj, list):
            for v in obj:
                self.remap(v, unit, parent)
        return obj

    def patch_props(self, props, unit=None):
        fixed = {
            "spark.app.id": self.app_id, "spark.app.name": "bloodpipe-bench",
            "spark.master": "spark://bench-master:7077", "spark.driver.host": "bench-driver",
            "spark.app.startTime": str(APP_START_MS), "spark.app.submitTime": str(APP_START_MS - 1500),
            "spark.eventLog.compress": "true", "spark.eventLog.rolling.enabled": "true",
            "spark.eventLog.rolling.maxFileSize": "128m", "spark.eventLog.dir": "file:///work/out/events",
        }
        for k, v in fixed.items():
            if k in props:
                props[k] = v
        if unit is not None:
            for k in ("spark.sql.execution.id", "spark.sql.execution.root.id"):
                if k in props:
                    props[k] = str(unit)

    # -- task-end shapes

    def task_end_shape(self, unit, role, outcome, spill):
        key = (unit, role, outcome, spill)
        s = self.shapes.get(key)
        if s:
            return s
        t = self.remap(copy.deepcopy(self.tpl.task_end[role]), unit)
        acc = t["Task Info"]["Accumulables"]
        names = {a["Name"]: a for a in acc}
        deser = names["internal.metrics.executorDeserializeTime"]["ID"]
        # Spark lists only non-zero internal accumulators; these are always
        # non-zero here (GC and serialisation >= 1) or zero for a whole stage.
        extra = ["internal.metrics.jvmGCTime", "internal.metrics.resultSerializationTime"]
        if spill:
            extra += ["internal.metrics.memoryBytesSpilled", "internal.metrics.diskBytesSpilled"]
        for name in extra:
            if name not in names:
                acc.append({"ID": deser + INTERNAL_OFFSETS[name], "Name": name, "Update": 0, "Value": 0,
                            "Internal": True, "Count Failed Values": True})
        acc.sort(key=lambda a: a["ID"])
        for a in acc:
            var = ACC_VARS.get(a["Name"])
            if var:
                q = isinstance(a["Update"], str)
                a["Update"] = a["Value"] = P(var, q)
        tm = t["Task Metrics"]
        for k, var in TM_VARS.items():
            tm[k] = P(var)
        for k, var in SR_VARS.items():
            tm["Shuffle Read Metrics"][k] = P(var)
        for k, var in SW_VARS.items():
            tm["Shuffle Write Metrics"][k] = P(var)
        tm["Input Metrics"]["Records Read"] = P("in_records")
        ti = t["Task Info"]
        for k, var in (("Task ID", "tid"), ("Index", "index"), ("Attempt", "attempt"), ("Partition ID", "partition"),
                       ("Launch Time", "launch"), ("Finish Time", "finish"), ("Speculative", "spec")):
            ti[k] = P(var)
        ti["Executor ID"] = P("exec", True)
        ti["Host"] = P("host", True)
        t["Stage Attempt ID"] = P("stage_attempt")
        sql_ids = [a["ID"] for a in acc if not a["Name"].startswith("internal.")]
        if outcome == "failed":
            r = copy.deepcopy(self.tpl.failure_reason)
            r["Accumulator Updates"] = [{"ID": sql_ids[0], "Update": P("run", True), "Internal": False, "Count Failed Values": True},
                                        {"ID": sql_ids[1], "Update": "0", "Internal": False, "Count Failed Values": True}]
            t["Task End Reason"] = r
            ti["Failed"] = True
            ti["Accumulables"] = [a for a in acc if a["Name"] == "internal.metrics.executorRunTime"]
        elif outcome == "killed":
            r = copy.deepcopy(self.tpl.killed_reason)
            r["Kill Reason"] = P("kill_reason", True)
            r["Accumulator Updates"] = [{"ID": sql_ids[0], "Update": P("run", True), "Internal": False, "Count Failed Values": True},
                                        {"ID": sql_ids[1], "Update": "0", "Internal": False, "Count Failed Values": True}]
            t["Task End Reason"] = r
            ti["Killed"] = True
            ti["Accumulables"] = []
        elif outcome == "fetch_failed":
            f = copy.deepcopy(self.tpl.fetch_failed)
            f["Stage ID"] = t["Stage ID"]
            f["Stage Attempt ID"] = P("stage_attempt")
            f["Task Type"] = t["Task Type"]
            r = f["Task End Reason"]
            r["Block Manager Address"] = {"Executor ID": P("map_exec", True), "Host": P("map_host", True), "Port": 7337}
            r["Shuffle ID"] = unit
            r["Map ID"] = P("map_id")
            r["Map Index"] = P("map_index")
            r["Reduce ID"] = P("partition")
            r["Message"] = r["Message"].replace("spark-fixture", "bench-worker-00")
            fi = f["Task Info"]
            for k in ti:
                if k not in ("Failed", "Killed", "Accumulables", "Locality", "Getting Result Time"):
                    fi[k] = ti[k]
            fi["Failed"] = True
            fi["Accumulables"] = []
            t = f
        s = Shape(t)
        self.shapes[key] = s
        return s

    def start_shape(self, unit, role):
        key = ("start", unit, role)
        s = self.shapes.get(key)
        if s:
            return s
        t = copy.deepcopy(self.tpl.task_start)
        t["Stage ID"] = 3 * unit + role
        t["Stage Attempt ID"] = P("stage_attempt")
        ti = t["Task Info"]
        for k, var in (("Task ID", "tid"), ("Index", "index"), ("Attempt", "attempt"), ("Partition ID", "partition"),
                       ("Launch Time", "launch"), ("Speculative", "spec")):
            ti[k] = P(var)
        ti["Executor ID"] = P("exec", True)
        ti["Host"] = P("host", True)
        s = Shape(t)
        self.shapes[key] = s
        return s

    # -- metric values

    def metrics(self, role, run_ms, spill):
        x = self.r.getrandbits(64)
        deser = 1 + (x & 31)
        run = max(1, run_ms)
        v = {"deser": deser, "deser_cpu": deser * 400_000 + (x >> 5 & 0xFFFF), "run": run,
             "cpu": run * (500_000 + (x >> 21 & 0x3FFFF)), "result_size": 1800 + (x >> 39 & 0x3FF),
             "gc": 1 + run * (x >> 49 & 7) // 100, "ser": 1 + (x >> 52 & 3),
             "sql_dur": max(0, run - deser), "agg_time": run // 2}
        if role == 0:
            rows = 20_000 + (x >> 54 & 0x3FF) * 8
            v.update(rows_out=rows, data_size=rows * 16, sw_records=rows, sw_bytes=rows * 5 + (x & 0xFFF),
                     sw_time=rows * 1100, in_records=rows, peak_mem=0, peak_on_heap=0,
                     sr_remote_blocks=0, sr_local_blocks=0, sr_fetch_wait=0, sr_remote_bytes=0, sr_remote_disk=0,
                     sr_local_bytes=0, sr_records=0, sr_remote_reqs=0)
        else:
            rec = 10_000 + (x >> 54 & 0x3FF) * 4
            remote = rec * 4
            v.update(rows_out=rec // 100, data_size=rec * 4, sw_records=rec // 100, sw_bytes=rec // 3,
                     sw_time=rec * 800, in_records=0, peak_mem=262_144 * (1 + (x >> 7 & 7)),
                     peak_on_heap=4_456_432, sr_remote_blocks=EXECUTORS - 1, sr_local_blocks=1,
                     sr_fetch_wait=x >> 11 & 15, sr_remote_bytes=remote, sr_remote_disk=0,
                     sr_local_bytes=rec // 10, sr_records=rec, sr_remote_reqs=x >> 15 & 63)
        if spill:
            v["mem_spill"] = run * 40_000
            v["disk_spill"] = run * 12_000
        else:
            v["mem_spill"] = v["disk_spill"] = 0
        return v

    def duration(self, median):
        d = median * math.exp(self.r.gauss(0.0, 0.45))
        if self.r.random() < RATES["long_tail"]:
            d *= 8
        return max(3, int(d))

    # -- plans

    def plan(self, budget, retried, abort):
        """Kinds per partition, using exactly `budget` terminal attempts."""
        reserve = (COST[FETCHFAIL] if retried else 0) + (COST[ABORT] if abort else 0)
        left = budget - reserve
        kinds = bytearray()
        rr, rs = RATES["task_retry"], RATES["task_retry"] + RATES["speculative"]
        rnd = self.r.random
        while left > 0:
            u = rnd()
            k = RETRY if u < rr else SPEC if u < rs else OK
            if COST[k] > left:
                k = OK
            kinds.append(k)
            left -= COST[k]
        if abort:
            kinds.append(ABORT)
        return kinds

    # -- stage execution

    def run_attempt(self, unit, role, stage_id, attempt, parts, kinds, median, spill, tail):
        """Schedule one stage attempt on EXECUTORS x CORES slots and emit its task events.

        parts[i] is the partition for task-set index i; kinds[i] its plan. `tail`
        is FETCHFAIL or None: a final task that fails the attempt after every
        other task has ended. Returns per-attempt counts and metric sums.
        """
        r = self.r
        slots = [(self.now, s) for s in range(EXECUTORS * CORES)]
        heapq.heapify(slots)
        pending = []
        st = {"complete": 0, "failed": 0, "killed": 0, "speculative": 0, "metrics": dict.fromkeys(SUM_VARS, 0)}
        sums = st["metrics"]
        start_shape = self.start_shape(unit, role)
        last_end = [self.now]
        abort_rec = None

        def horizon():
            # Latest scheduled event so far: busy slots and pending kills alike.
            return max(max(s[0] for s in slots), max((p[0] for p in pending), default=0), last_end[0])

        def push(t, kind, rec):
            self.seq += 1
            heapq.heappush(pending, (t, self.seq, kind, rec))

        def flush_until(t):
            while pending and pending[0][0] <= t:
                et, _, kind, rec = heapq.heappop(pending)
                if kind == 0:
                    rec["tid"] = self.next_tid
                    self.next_tid += 1
                    self.sinks.write(start_shape.render(rec), False)
                    self.task_starts += 1
                else:
                    self.sinks.write(rec["shape"].render(rec), False)
                    self.task_ends += 1
                    if et > last_end[0]:
                        last_end[0] = et

        def attempt_rec(index, att, partition, slot, launch, finish, outcome, spec=False, kill_reason=None):
            ex, host = self.execs[(slot // CORES) % EXECUTORS]
            rec = {"index": index, "attempt": att, "partition": partition, "launch": launch, "finish": finish,
                   "exec": ex, "host": host, "spec": "true" if spec else "false", "stage_attempt": attempt}
            if outcome == "fetch_failed":
                mex, mhost = self.execs[(slot // CORES + 1) % EXECUTORS]
                rec.update(map_exec=mex, map_host=mhost, map_id=partition, map_index=partition)
            else:
                rec.update(self.metrics(role, finish - launch, spill))
                for k in SUM_VARS:
                    sums[k] += rec[k]
            if kill_reason:
                rec["kill_reason"] = kill_reason
            rec["shape"] = self.task_end_shape(unit, role, outcome, spill)
            st[{"success": "complete", "failed": "failed", "killed": "killed", "fetch_failed": "failed"}[outcome]] += 1
            if spec:
                st["speculative"] += 1
            push(launch, 0, rec)
            push(finish, 1, rec)
            return rec

        for i, k in enumerate(kinds):
            free, slot = heapq.heappop(slots)
            launch = free + 1
            flush_until(launch)
            part = parts[i]
            d = self.duration(median)
            if k == OK:
                attempt_rec(i, 0, part, slot, launch, launch + d, "success")
                free = launch + d
            elif k == RETRY:
                f0 = launch + max(2, d // 3)
                attempt_rec(i, 0, part, slot, launch, f0, "failed")
                l1 = f0 + 2
                attempt_rec(i, 1, part, slot, l1, l1 + d, "success")
                free = l1 + d
            elif k == SPEC:
                other = (slot + CORES) % (EXECUTORS * CORES)
                if r.random() < RATES["speculative_copy_wins"]:
                    # The original straggles; the copy launched later finishes first.
                    lc = launch + d
                    fc = lc + d
                    attempt_rec(i, 1, part, other, lc, fc, "success", spec=True)
                    attempt_rec(i, 0, part, slot, launch, fc + 3, "killed", kill_reason="another attempt succeeded")
                    free = fc + 3
                else:
                    fo = launch + d
                    lc = launch + max(1, d // 2)
                    attempt_rec(i, 0, part, slot, launch, fo, "success")
                    attempt_rec(i, 1, part, other, lc, fo + 3, "killed", spec=True, kill_reason="another attempt succeeded")
                    free = fo
            elif k == ABORT:
                # Four failures of one index (spark.task.maxFailures = 4); the last
                # ends after every other task, so nothing is left running.
                t = launch
                for a in range(4):
                    f = t + max(2, d // 3)
                    if a == 3:
                        f = max(f, horizon() + 10)
                    abort_rec = attempt_rec(i, a, part, slot, t, f, "failed")
                    t = f + 2
                free = t
            heapq.heappush(slots, (free, slot))
        if tail == FETCHFAIL:
            free, slot = heapq.heappop(slots)
            launch = free + 1
            finish = max(launch + 20, horizon() + 10)
            flush_until(launch)
            i = len(kinds)
            attempt_rec(i, 0, parts[i], slot, launch, finish, "fetch_failed")
        flush_until(float("inf"))
        self.now = last_end[0]
        st["abort_tid"] = abort_rec["tid"] if abort_rec else None
        return st

    def run_stage(self, unit, role, kinds, retried, abort, spill):
        """Run every attempt of one stage. Returns the failure text if the stage aborts."""
        stage_id = 3 * unit + role
        nparts = len(kinds)
        median = int(math.exp(self.r.uniform(math.log(200), math.log(2000))))
        attempts = [(0, list(range(nparts)), kinds, None)]
        if retried:
            k = max(1, int(nparts * RATES["stage_retry_completed_share"]))
            k = min(k, nparts - 2) if nparts > 2 else 1
            # Attempt 0 finishes k partitions, then a fetch failure fails it;
            # attempt 1 reruns only the partitions still missing.
            attempts = [(0, list(range(k + 1)), kinds[:k], FETCHFAIL),
                        (1, list(range(k, nparts)), kinds[k:], None)]
        failure = None
        for attempt, parts, ks, tail in attempts:
            ntasks = nparts if attempt == 0 else len(parts)
            sub = self.tick(5)
            ss = self.remap(copy.deepcopy(self.tpl.stage_submitted[role]), unit)
            ss["Stage Info"] = self.stage_info(unit, role, attempt, ntasks, nparts, submitted=sub)
            self.emit(ss)
            st = self.run_attempt(unit, role, stage_id, attempt, parts, ks, median, spill, tail)
            done = self.tick(5)
            sc = self.remap(copy.deepcopy(self.tpl.stage_completed[role]), unit)
            info = self.stage_info(unit, role, attempt, ntasks, nparts, submitted=sub, completed=done)
            info["Accumulables"] = self.stage_accumulables(sc["Stage Info"]["Accumulables"], st["metrics"], spill)
            status = "COMPLETE"
            if tail == FETCHFAIL:
                info["Failure Reason"] = self.tpl.fetch_failure_reason.replace("spark-fixture", "bench-worker-00")
                status = "FAILED"
            elif abort and attempt == attempts[-1][0]:
                failure = self.abort_text(stage_id, attempt, len(ks) - 1, st["abort_tid"])
                info["Failure Reason"] = failure
                status = "FAILED"
            sc["Stage Info"] = info
            self.emit(sc)
            m = st["metrics"]
            self.expected["stages"].append({
                "stage_id": stage_id, "attempt_id": attempt, "status": status,
                "num_tasks": ntasks, "complete": st["complete"], "failed": st["failed"],
                "killed": st["killed"], "speculative": st["speculative"],
                "terminal_attempts": st["complete"] + st["failed"] + st["killed"],
                "executor_run_ms": m.get("run", 0), "shuffle_write_bytes": m.get("sw_bytes", 0),
                "shuffle_read_bytes": m.get("sr_remote_bytes", 0) + m.get("sr_local_bytes", 0),
                "memory_spill_bytes": m.get("mem_spill", 0), "disk_spill_bytes": m.get("disk_spill", 0)})
        return failure

    def abort_text(self, stage_id, attempt, idx, tid):
        rest = self.tpl.abort_message.partition("): ")[2]
        return ("Job aborted due to stage failure: Task %d in stage %d.%d failed 4 times, most recent failure: "
                "Lost task %d.3 in stage %d.%d (TID %d) (bench-worker-00 executor 0): %s"
                % (idx, stage_id, attempt, idx, stage_id, attempt, tid, rest))

    def stage_accumulables(self, tmpl_acc, sums, spill):
        """The stage's accumulables: the template's list, valued with this attempt's totals."""
        acc = [dict(a) for a in tmpl_acc]
        names = {a["Name"] for a in acc}
        deser = next(a["ID"] for a in acc if a["Name"] == "internal.metrics.executorDeserializeTime")
        extra = ["internal.metrics.jvmGCTime", "internal.metrics.resultSerializationTime"]
        if spill:
            extra += ["internal.metrics.memoryBytesSpilled", "internal.metrics.diskBytesSpilled"]
        for name in extra:
            if name not in names:
                acc.append({"ID": deser + INTERNAL_OFFSETS[name], "Name": name, "Value": 0,
                            "Internal": True, "Count Failed Values": True})
        acc.sort(key=lambda a: a["ID"])
        for a in acc:
            var = ACC_VARS.get(a["Name"])
            if var in sums:
                a["Value"] = str(sums[var]) if isinstance(a["Value"], str) else sums[var]
        return acc

    def job(self, unit, role_job, roles, kinds, flags):
        """One job: JobStart, its stages, JobEnd. Job 0 runs stage 0; job 1 runs stage 2 and skips stage 1."""
        js = self.remap(copy.deepcopy(self.tpl.job_start[role_job]), unit)
        js["Submission Time"] = self.tick(10)
        parts = {0: len(kinds[0]), 1: len(kinds[0]), 2: len(kinds.get(2, b""))}
        infos = js["Stage Infos"]
        for info in infos:
            role = info["Stage ID"] - 3 * unit
            info["Number of Tasks"] = parts[role]
            for rdd in info["RDD Info"]:
                rdd["Number of Partitions"] = parts[role]
        self.emit(js)
        failure = None
        for role in roles:
            f = flags[role]
            failure = self.run_stage(unit, role, kinds[role], f["retried"], f["abort"], f["spill"]) or failure
        je = copy.deepcopy(self.tpl.job_end if failure is None else self.tpl.job_end_failed)
        je["Job ID"] = js["Job ID"]
        je["Completion Time"] = self.tick(5)
        if failure is not None:
            je["Job Result"]["Exception"]["Message"] = failure
        self.emit(je)
        skipped = [i["Stage ID"] for i in infos if i["Stage ID"] - 3 * unit not in roles]
        self.expected["jobs"].append({"job_id": js["Job ID"], "status": "SUCCEEDED" if failure is None else "FAILED",
                                      "stage_ids": js["Stage IDs"], "skipped_stage_ids": skipped})
        for s in skipped:
            self.expected["stages"].append({"stage_id": s, "attempt_id": 0, "status": "SKIPPED",
                                            "num_tasks": parts[s - 3 * unit], "complete": 0, "failed": 0,
                                            "killed": 0, "speculative": 0, "terminal_attempts": 0})

    def stage_info(self, unit, role, attempt, ntasks, nparts, submitted=None, completed=None):
        info = self.remap(copy.deepcopy(self.tpl.stage_completed[role]["Stage Info"]), unit, "Stage Info")
        info["Stage Attempt ID"] = attempt
        info["Number of Tasks"] = ntasks
        for rdd in info["RDD Info"]:
            rdd["Number of Partitions"] = nparts
        info.pop("Failure Reason", None)
        if submitted is None:
            info.pop("Submission Time", None)
        else:
            info["Submission Time"] = submitted
        if completed is None:
            info.pop("Completion Time", None)
            info["Accumulables"] = []
        else:
            info["Completion Time"] = completed
        return info

    def run(self):
        t = self.tpl
        e = copy.deepcopy(t.log_start)
        e["Spark Version"] = SPARK_VERSION
        self.emit(e)
        rp = copy.deepcopy(t.resource_profile)
        rp["Executor Resource Requests"]["cores"]["Amount"] = CORES
        rp["Executor Resource Requests"]["memory"]["Amount"] = 8192
        self.emit(rp)
        bm = copy.deepcopy(t.block_manager)
        bm["Block Manager ID"] = {"Executor ID": "driver", "Host": "bench-driver", "Port": 40000}
        bm["Timestamp"] = self.tick(300)
        self.emit(bm)
        env = copy.deepcopy(t.environment)
        sp = env["Spark Properties"]
        self.patch_props(sp)
        sp.update({"spark.speculation": "true", "spark.executor.instances": str(EXECUTORS),
                   "spark.executor.cores": str(CORES), "spark.executor.memory": "8g",
                   "spark.sql.adaptive.enabled": "true", "spark.task.maxFailures": "4"})
        sp.pop("spark.executor.id", None)
        sp["spark.executor.id"] = "driver"
        self.emit(env)
        a = copy.deepcopy(t.app_start)
        a.update({"App Name": "bloodpipe-bench", "App ID": self.app_id, "Timestamp": APP_START_MS, "User": "fixture"})
        self.emit(a)
        for ex, host in self.execs:
            x = copy.deepcopy(t.executor)
            ts = self.tick(7)
            x["Timestamp"] = ts
            x["Executor ID"] = ex
            info = x["Executor Info"]
            info["Host"] = host
            info["Total Cores"] = CORES
            info["Log Urls"] = {k: "http://%s:8081/logPage/?appId=%s&executorId=%s&logType=%s" % (host, self.app_id, ex, k)
                                for k in ("stdout", "stderr")}
            info["Registration Time"] = ts
            self.emit(x)
            b = copy.deepcopy(t.block_manager)
            b["Block Manager ID"] = {"Executor ID": ex, "Host": host, "Port": 40001 + int(ex)}
            b["Timestamp"] = self.tick(2)
            self.emit(b)

        budgets = stage_budgets(self.n - self.extra, self.hot)
        units = 1 if self.hot else len(budgets) // 2
        retried_ordinals = set()
        if not self.hot:
            retried_ordinals = {o for o in range(2 * units) if o % RATES["stage_retry_every"] == 25}
            if not retried_ordinals:
                retried_ordinals = {2 * (units // 2) + 1}
        for u in range(units):
            self.unit(u, budgets, retried_ordinals, last=(u == units - 1))
        end = copy.deepcopy(t.app_end)
        end["Timestamp"] = self.tick(100)
        self.emit(end)
        self.expected["sql_executions"] = units
        return self.expected

    def unit(self, u, budgets, retried_ordinals, last):
        t = self.tpl
        s = copy.deepcopy(t.sql_start)
        self.remap(s, u)
        s["time"] = self.tick(20)
        self.emit(s)
        for ev in (t.aqe[0], t.driver_acc[0]):
            e = self.remap(copy.deepcopy(ev), u)
            self.emit(e)
        if self.hot:
            kinds = {0: self.plan(budgets[0], False, False)}
            # hot10m-over: extra successful tasks after the planned ones, same stage.
            kinds[0].extend([OK] * self.extra)
            flags = {0: {"retried": False, "abort": False, "spill": False}}
            self.job(u, 0, [0], kinds, flags)
        else:
            om, orr = 2 * u, 2 * u + 1
            flags = {0: {"retried": om in retried_ordinals, "abort": False, "spill": False},
                     2: {"retried": orr in retried_ordinals, "abort": last and RATES["final_job_fails"],
                         "spill": u % RATES["spill_every"] == 1}}
            kinds = {0: self.plan(budgets[om], flags[0]["retried"], False),
                     2: self.plan(budgets[orr], flags[2]["retried"], flags[2]["abort"])}
            self.job(u, 0, [0], kinds, flags)
            for ev in (t.aqe[1], t.driver_acc[1]):
                self.emit(self.remap(copy.deepcopy(ev), u))
            self.job(u, 1, [2], kinds, flags)
            self.emit(self.remap(copy.deepcopy(t.aqe[2]), u))
        e = self.remap(copy.deepcopy(t.sql_end), u)
        e["time"] = self.tick(5)
        self.emit(e)


# ---------------------------------------------------------------- verification

def verify_zstd(entry, joined):
    """Decode each Zstandard file independently and check frames, bytes and digests.

    `joined` accumulates the decoded bytes of all files in order, so a rolling
    directory can be checked against the whole stream.
    """
    for f in entry["files"]:
        data_sha = hashlib.sha256()
        dec_sha = hashlib.sha256()
        frames = 0
        dec_bytes = 0
        d = zstd.ZstdDecompressor()
        with open(f["path"], "rb") as fh:
            while True:
                chunk = fh.read(1 << 20)
                if not chunk:
                    break
                data_sha.update(chunk)
                while chunk:
                    out = d.decompress(chunk)
                    dec_sha.update(out)
                    joined.update(out)
                    dec_bytes += len(out)
                    if d.eof:
                        frames += 1
                        chunk = d.unused_data
                        d = zstd.ZstdDecompressor()
                    else:
                        chunk = b""
                        while not d.needs_input:
                            out = d.decompress(b"")
                            dec_sha.update(out)
                            joined.update(out)
                            dec_bytes += len(out)
                            if d.eof:
                                frames += 1
                                chunk = d.unused_data
                                d = zstd.ZstdDecompressor()
                                break
        ok = (data_sha.hexdigest() == f["sha256"] and dec_sha.hexdigest() == f["decoded_sha256"]
              and dec_bytes == f["decoded_bytes"] and frames == f["frames"])
        if not ok:
            raise SystemExit("verification failed for %s: frames %d/%d bytes %d/%d" % (
                f["path"], frames, f["frames"], dec_bytes, f["decoded_bytes"]))
        f["verified"] = True


def rel(p):
    return os.path.relpath(p, BENCH)


def n1m_bytes_per_attempt():
    """Bytes per terminal attempt of each variant, from the committed n1m manifest (research R44)."""
    try:
        m = json.load(open(SPACE_REFERENCE))
    except OSError:
        sys.exit("free-space guard: %s is missing" % os.path.relpath(SPACE_REFERENCE, REPO))
    n = m["intended_terminal_attempts"]
    per = {o["variant"]: sum(f["bytes"] for f in o["files"]) / n for o in m["outputs"]}
    # n1m has no level-21 variant; level 1's size bounds it from above.
    per["zstd21"] = per["zstd"]
    return per


def space_needed(case, variants, tasks=None):
    """Bytes the variants are estimated to take, plus 10% (SCL-02)."""
    n = CASES[case]["tasks"] if tasks is None else tasks
    per = n1m_bytes_per_attempt()
    return int(sum(per[v] * n for v in variants) * SPACE_MARGIN)


def free_space(path):
    """Free bytes on the file system that will hold `path`."""
    p = os.path.abspath(path)
    while not os.path.exists(p):
        p = os.path.dirname(p)
    return shutil.disk_usage(p).free


def tree_bytes(path):
    if os.path.isfile(path):
        return os.path.getsize(path)
    total = 0
    for d, _, files in os.walk(path):
        for f in files:
            try:
                total += os.lstat(os.path.join(d, f)).st_size
            except OSError:
                pass
    return total


def check_variants(case, variants, one_variant):
    if not variants:
        raise SystemExit("no variant requested")
    allowed = allowed_variants(case)
    for v in variants:
        if v not in VARIANTS:
            raise SystemExit("unknown variant %s" % v)
        if v not in allowed:
            raise SystemExit("case %s has no %s variant (it has %s)" % (case, v, ", ".join(allowed)))
    if one_variant and len(variants) != 1:
        raise SystemExit("--one-variant writes exactly one variant; %d requested" % len(variants))


def generate(case, out_root, variants, verify, one_variant=False, tasks=None):
    """Write `variants` of `case` and return its manifest.

    `tasks` overrides the case's terminal attempts for the self-test, through
    the same code paths; the manifest records it as `test_tasks`. With
    `one_variant`, only that variant's directory is replaced, and the case's
    earlier manifest entries for the same stream are kept.
    """
    check_variants(case, variants, one_variant)
    variants = [v for v in VARIANTS if v in variants]
    root = os.path.join(out_root, case)
    doomed = [os.path.join(root, v) for v in variants] if one_variant else [root]
    doomed = [p for p in doomed if os.path.exists(p)]
    need = space_needed(case, variants, tasks)
    free = free_space(root) + sum(tree_bytes(p) for p in doomed)
    if free < need:
        raise SystemExit("refusing to generate %s %s: it needs %.2f GiB free (estimate plus 10%%), %.2f GiB free"
                         % (case, ",".join(variants), need / 2**30, free / 2**30))
    tpl_raw, prov = load_templates()
    tpl = Templates(tpl_raw)
    previous = None
    if one_variant:
        try:
            previous = json.load(open(os.path.join(root, "manifest.json")))
        except (OSError, ValueError):
            previous = None
    for p in doomed:
        shutil.rmtree(p)
    os.makedirs(root, exist_ok=True)
    seed_key = "%d:%s" % (SEED, CASES[case].get("seed_case", case))
    rng = random.Random(seed_key)
    g = Gen(case, tpl, None, rng, tasks)
    sinks = Sinks(root, g.app_id, variants, ROLL_MAX_BYTES)
    g.sinks = sinks
    t0 = time.monotonic()
    expected = g.run()
    outputs = sinks.close()
    gen_s = time.monotonic() - t0
    st = [s for s in expected["stages"] if s["status"] != "SKIPPED"]
    totals = {k: sum(s[k] for s in st) for k in ("terminal_attempts", "complete", "failed", "killed", "speculative")}
    expected["totals"] = dict(totals, stage_attempts=len(st), stage_ids=len({s["stage_id"] for s in st}),
                              skipped_stages=len(expected["stages"]) - len(st),
                              jobs=len(expected["jobs"]),
                              failed_jobs=sum(j["status"] == "FAILED" for j in expected["jobs"]),
                              stage_retries=sum(s["attempt_id"] > 0 for s in st),
                              task_starts=g.task_starts, task_ends=g.task_ends,
                              decoded_lines=sinks.lines, decoded_bytes=sinks.dec_bytes,
                              decoded_sha256=sinks.dec_sha.hexdigest())
    hot = max(st, key=lambda s: (s["terminal_attempts"], -s["stage_id"]))
    expected["largest_stage_attempt"] = {"stage_id": hot["stage_id"], "attempt_id": hot["attempt_id"]}
    # SCL-01: the exact counts and the decoded ceiling, before any manifest is written.
    for name, got in (("terminal attempts", totals["terminal_attempts"]), ("task starts", g.task_starts),
                      ("task ends", g.task_ends)):
        if got != g.n:
            raise SystemExit("generator bug: %d %s, intended %d" % (got, name, g.n))
    if sinks.dec_bytes >= DECODED_CEILING:
        raise SystemExit("generator bug: %d decoded bytes, not under the 64 GiB ceiling" % sinks.dec_bytes)
    if verify:
        whole = sinks.dec_sha.hexdigest()
        for o in outputs:
            joined = hashlib.sha256()
            if o["variant"] == "plain":
                f = o["files"][0]
                if sha256_file(f["path"]) != whole:
                    raise SystemExit("plain digest mismatch for %s" % f["path"])
                f["verified"] = True
            else:
                verify_zstd(o, joined)
                if joined.hexdigest() != whole:
                    raise SystemExit("%s does not decode to the plain stream" % o["variant"])
            o["decodes_to_stream_sha256"] = whole
    for o in outputs:
        for f in o["files"]:
            f["path"] = rel(f["path"])
        if "directory" in o:
            o["directory"] = rel(o["directory"])
    if previous and previous.get("counts", {}).get("decoded_sha256") == sinks.dec_sha.hexdigest():
        kept = [o for o in previous.get("outputs", []) if o["variant"] not in variants]
        outputs = sorted(kept + outputs, key=lambda o: VARIANTS.index(o["variant"]))
    manifest = {
        "manifest_version": 1, "generator": "bench/gen/generate.py", "generator_version": GEN_VERSION,
        "case": case, "seed": SEED, "rng": "random.Random('%s')" % seed_key, "python": sys.version.split()[0],
        "spark_version": SPARK_VERSION, "app_id": g.app_id, "intended_terminal_attempts": g.n,
        "hot_stage": CASES[case]["hot"], "stages_per_million": STAGES_PER_MILLION,
        "executors": EXECUTORS, "cores_per_executor": CORES, "rates": RATES, "zstd_level": 1,
        "templates": prov, "counts": expected["totals"], "generation_seconds": round(gen_s, 1),
        "outputs": outputs,
    }
    if g.extra:
        manifest["extra_tasks"] = g.extra
    if tasks is not None:
        manifest["test_tasks"] = tasks
    with open(os.path.join(root, "expected.json"), "w") as f:
        json.dump(expected, f, indent=1)
    with open(os.path.join(root, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    return manifest


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cases", nargs="+")
    ap.add_argument("--variants", default=None,
                    help="comma-separated: plain, zstd, rolling, zstd21 (n100k only); default: the case's "
                         "variants without zstd21")
    ap.add_argument("--one-variant", action="store_true",
                    help="write exactly one variant, keeping the case's other files and manifest entries")
    ap.add_argument("--out", default=os.path.join(BENCH, ".out", "gen"))
    ap.add_argument("--no-verify", action="store_true")
    ap.add_argument("--test-tasks", type=int, default=None, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.cases == ["list"]:
        for k, v in CASES.items():
            print("%-11s %10d attempts  %s%s [%s]" % (k, v["tasks"], "hot stage, " if v["hot"] else "", v["note"],
                                                     ",".join(allowed_variants(k))))
        return
    for c in a.cases:
        if c not in CASES:
            sys.exit("unknown case %s; try: generate.py list" % c)
    plans = []
    for c in a.cases:
        variants = default_variants(c) if a.variants is None else [v for v in a.variants.split(",") if v]
        check_variants(c, variants, a.one_variant)
        plans.append((c, variants))
    for c, variants in plans:
        m = generate(c, a.out, variants, not a.no_verify, a.one_variant, a.test_tasks)
        n = m["counts"]
        print("%s: %d attempts (%d ok, %d failed, %d killed, %d speculative), %d stage attempts, %d jobs, "
              "%.1f MiB decoded, %.1f s" % (c, n["terminal_attempts"], n["complete"], n["failed"], n["killed"],
                                            n["speculative"], n["stage_attempts"], n["jobs"],
                                            n["decoded_bytes"] / 2**20, m["generation_seconds"]), flush=True)
        for o in m["outputs"]:
            if o["variant"] not in variants:
                continue
            enc = sum(f["bytes"] for f in o["files"])
            print("  %-8s %3d file(s) %10.1f MiB encoded" % (o["variant"], len(o["files"]), enc / 2**20))


if __name__ == "__main__":
    main()
