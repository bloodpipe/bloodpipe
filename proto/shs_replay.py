"""Replay a Spark event log the way the Spark History Server 4.1.4 does.

This is a port, for the U3 prototype, of the parts of Spark that build the
History Server's REST answers from an event log:

- `JsonProtocol` (event decoding, defaults, and which faults stop a replay),
- `ReplayListenerBus` (truncated last lines, unknown events),
- `AppStatusListener` and `LiveEntity` (replay with live=false: entities are
  written on `update` and on the final flush only),
- `SQLAppStatusListener`, `SparkPlanGraph` and `MetricUtils` (the /sql API),
- `FsHistoryProvider.AppListingListener` (the application listing).

It is written from Spark's source at tag v4.1.4 (core/src/main/scala/org/apache/
spark/status/, sql/core/.../execution/ui/), not from History Server output.
Standard library only. See docs/shs-compatibility.md.
"""

import json
import os

import shs_jackson as J

# ---------------------------------------------------------------- JsonProtocol

class Missing:
    """A field the record does not have (Jackson's `get` returning null)."""

    def __init__(self, key):
        self.key = key


ABSENT = Missing(None)


class ParseFault(Exception):
    """A record JsonProtocol cannot decode: replay of the log stops here."""


class JsonFault(Exception):
    """A line that is not JSON (Jackson's JsonParseException)."""


def g(node, key):
    if not isinstance(node, dict):
        raise ParseFault("expected an object for %r" % key)
    return node[key] if key in node else Missing(key)


def opt(v):
    return None if isinstance(v, Missing) or v is None else v


def _num(v):
    if isinstance(v, Missing):
        raise ParseFault("missing field %r" % v.key)
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ParseFault("expected number")
    return int(v)


def x_int(v):
    n = _num(v) & 0xFFFFFFFF
    return n - (1 << 32) if n & 0x80000000 else n


def x_long(v):
    n = _num(v) & 0xFFFFFFFFFFFFFFFF
    return n - (1 << 64) if n & (1 << 63) else n


def x_double(v):
    if isinstance(v, Missing) or isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ParseFault("expected number")
    return float(v)


def x_bool(v):
    if not isinstance(v, bool):
        raise ParseFault("expected boolean")
    return v


def x_str(v):
    if isinstance(v, Missing):
        raise ParseFault("missing field %r" % v.key)
    if v is not None and not isinstance(v, str):
        raise ParseFault("expected string")
    return v


def as_text(v):
    """JsonNode.asText for a present, non-null node."""
    if isinstance(v, str):
        return v
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return J.java_double(v)
    return ""


def x_elems(v):
    if not isinstance(v, (list, dict)):
        raise ParseFault("expected container")
    return list(v.values()) if isinstance(v, dict) else v


def map_from_json(v):
    if not isinstance(v, dict):
        raise ParseFault("expected object")
    return [(k, x_str(x)) for k, x in v.items()]


METRIC_NAMES = [
    "JVMHeapMemory", "JVMOffHeapMemory", "OnHeapExecutionMemory", "OffHeapExecutionMemory",
    "OnHeapStorageMemory", "OffHeapStorageMemory", "OnHeapUnifiedMemory", "OffHeapUnifiedMemory",
    "DirectPoolMemory", "MappedPoolMemory", "ProcessTreeJVMVMemory", "ProcessTreeJVMRSSMemory",
    "ProcessTreePythonVMemory", "ProcessTreePythonRSSMemory", "ProcessTreeOtherVMemory",
    "ProcessTreeOtherRSSMemory", "MinorGCCount", "MinorGCTime", "MajorGCCount", "MajorGCTime",
    "TotalGCTime", "ConcurrentGCCount", "ConcurrentGCTime",
]


class ExecutorMetrics:
    def __init__(self, values=None):
        self.m = list(values) if values is not None else [-1] + [0] * (len(METRIC_NAMES) - 1)

    def is_set(self):
        return self.m[0] > -1

    def update_peaks(self, other):
        updated = False
        for i, v in enumerate(other.m):
            if v > self.m[i]:
                self.m[i] = v
                updated = True
        return updated

    def get(self, name):
        return self.m[METRIC_NAMES.index(name)]

    def to_json(self):
        return {n: self.m[i] for i, n in enumerate(METRIC_NAMES)}


def executor_metrics_from_json(node):
    node = opt(node)
    vals = []
    for n in METRIC_NAMES:
        v = opt(node.get(n, ABSENT)) if isinstance(node, dict) else None
        vals.append(x_long(v) if v is not None else 0)
    return ExecutorMetrics(vals)


class Acc:
    __slots__ = ("id", "name", "update", "value", "internal", "metadata")

    def __init__(self, id, name, update, value, internal, metadata):
        self.id, self.name, self.update, self.value = id, name, update, value
        self.internal, self.metadata = internal, metadata


def _accum_value(name, v):
    if name is not None and name.startswith("internal.metrics."):
        if isinstance(v, int) and not isinstance(v, bool):
            return x_long(v)
        if isinstance(v, list):
            return ("blocks", v)
        raise ParseFault("unexpected accumulator value")
    return as_text(v)


def acc_from_json(node):
    aid = x_long(g(node, "ID"))
    name = opt(g(node, "Name"))
    name = as_text(name) if name is not None else None
    upd = opt(g(node, "Update"))
    val = opt(g(node, "Value"))
    upd = _accum_value(name, upd) if upd is not None else None
    val = _accum_value(name, val) if val is not None else None
    internal = opt(g(node, "Internal"))
    internal = x_bool(internal) if internal is not None else False
    md = opt(g(node, "Metadata"))
    return Acc(aid, name, upd, val, internal, as_text(md) if md is not None else None)


def acc_to_string(v):
    if isinstance(v, tuple) and v and v[0] == "blocks":
        lst = v[1]
        items = ["(%s,%s)" % (b.get("Block ID"), "BlockStatus(...)") for b in lst]
        if len(lst) > 5:
            return "[" + ",".join(items[:5]) + ",... %d more items]" % (len(lst) - 5)
        return "[" + ", ".join(items) + "]"
    if isinstance(v, int):
        return str(v)
    return v


class StorageLevel:
    def __init__(self, use_disk, use_memory, use_off_heap, deserialized, replication):
        self.use_disk, self.use_memory, self.use_off_heap = use_disk, use_memory, use_off_heap
        self.deserialized, self.replication = deserialized, replication

    def is_valid(self):
        return (self.use_memory or self.use_disk) and self.replication > 0

    def description(self):
        r = ""
        r += "Disk " if self.use_disk else ""
        if self.use_memory:
            r += "Memory (off heap) " if self.use_off_heap else "Memory "
        r += "Deserialized " if self.deserialized else "Serialized "
        r += "%dx Replicated" % self.replication
        return r


def storage_level_from_json(node):
    use_disk = x_bool(g(node, "Use Disk"))
    use_mem = x_bool(g(node, "Use Memory"))
    off = opt(g(node, "Use Off Heap"))
    off = x_bool(off) if off is not None else False
    deser = x_bool(g(node, "Deserialized"))
    rep = x_int(g(node, "Replication"))
    return StorageLevel(use_disk, use_mem, off, deser, rep)


class RDDInfo:
    pass


def rdd_info_from_json(node):
    r = RDDInfo()
    r.id = x_int(g(node, "RDD ID"))
    r.name = x_str(g(node, "Name"))
    r.storage_level = storage_level_from_json(g(node, "Storage Level"))
    r.num_partitions = x_int(g(node, "Number of Partitions"))
    x_int(g(node, "Number of Cached Partitions"))
    x_long(g(node, "Memory Size"))
    x_long(g(node, "Disk Size"))
    return r


class StageInfo:
    pass


def stage_info_from_json(node):
    s = StageInfo()
    s.stage_id = x_int(g(node, "Stage ID"))
    a = opt(g(node, "Stage Attempt ID"))
    s.attempt = x_int(a) if a is not None else 0
    s.name = x_str(g(node, "Stage Name"))
    s.num_tasks = x_int(g(node, "Number of Tasks"))
    s.rdd_infos = [rdd_info_from_json(r) for r in x_elems(g(node, "RDD Info"))]
    d = opt(g(node, "Details"))
    s.details = as_text(d) if d is not None else ""
    st = opt(g(node, "Submission Time"))
    s.submission_time = x_long(st) if st is not None else None
    ct = opt(g(node, "Completion Time"))
    s.completion_time = x_long(ct) if ct is not None else None
    fr = opt(g(node, "Failure Reason"))
    s.failure_reason = as_text(fr) if fr is not None else None
    accs = opt(g(node, "Accumulables"))
    accs = [acc_from_json(x) for x in x_elems(accs)] if accs is not None else []
    sp = opt(g(node, "Shuffle Push Enabled"))
    s.push_enabled = x_bool(sp) if sp is not None else False
    sm = opt(g(node, "Shuffle Push Mergers Count"))
    s.mergers = x_int(sm) if sm is not None else 0
    rp = opt(g(node, "Resource Profile Id"))
    s.rp_id = x_int(rp) if rp is not None else 0
    s.accumulables = {}
    for acc in accs:
        s.accumulables[acc.id] = acc
    return s


def placeholder_stage(sid):
    s = StageInfo()
    s.stage_id, s.attempt, s.name, s.num_tasks = sid, 0, "unknown", 0
    s.rdd_infos, s.details, s.submission_time, s.completion_time = [], "unknown", None, None
    s.failure_reason, s.push_enabled, s.mergers, s.rp_id, s.accumulables = None, False, 0, 0, {}
    return s


LOCALITIES = {"PROCESS_LOCAL", "NODE_LOCAL", "NO_PREF", "RACK_LOCAL", "ANY"}


class TaskInfo:
    @property
    def finished(self):
        return self.finish_time != 0

    @property
    def successful(self):
        return self.finished and not self.failed and not self.killed

    @property
    def getting_result(self):
        return self.getting_result_time != 0

    @property
    def status(self):
        if not self.finished:
            return "GET RESULT" if self.getting_result else "RUNNING"
        if self.failed:
            return "FAILED"
        if self.killed:
            return "KILLED"
        return "SUCCESS"

    @property
    def duration(self):
        if not self.finished:
            raise RuntimeError("duration called on an unfinished task")
        return self.finish_time - self.launch_time


def task_info_from_json(node):
    t = TaskInfo()
    t.task_id = x_long(g(node, "Task ID"))
    t.index = x_int(g(node, "Index"))
    a = opt(g(node, "Attempt"))
    t.attempt = x_int(a) if a is not None else 1
    p = opt(g(node, "Partition ID"))
    t.partition_id = x_int(p) if p is not None else -1
    t.launch_time = x_long(g(node, "Launch Time"))
    t.executor_id = x_str(g(node, "Executor ID"))
    t.host = x_str(g(node, "Host"))
    loc = x_str(g(node, "Locality"))
    if loc not in LOCALITIES:
        raise ParseFault("unknown locality %r" % loc)
    t.locality = loc
    sp = opt(g(node, "Speculative"))
    t.speculative = x_bool(sp) if sp is not None else False
    t.getting_result_time = x_long(g(node, "Getting Result Time"))
    t.finish_time = x_long(g(node, "Finish Time"))
    t.failed = x_bool(g(node, "Failed"))
    k = opt(g(node, "Killed"))
    t.killed = x_bool(k) if k is not None else False
    accs = opt(g(node, "Accumulables"))
    t.accumulables = [acc_from_json(x) for x in x_elems(accs)] if accs is not None else []
    return t


# The v1.TaskMetrics field order, flattened.
TM_FIELDS = [
    "executorDeserializeTime", "executorDeserializeCpuTime", "executorRunTime", "executorCpuTime",
    "resultSize", "jvmGcTime", "resultSerializationTime", "memoryBytesSpilled", "diskBytesSpilled",
    "peakExecutionMemory", "inputBytesRead", "inputRecordsRead", "outputBytesWritten",
    "outputRecordsWritten", "shuffleRemoteBlocksFetched", "shuffleLocalBlocksFetched",
    "shuffleFetchWaitTime", "shuffleRemoteBytesRead", "shuffleRemoteBytesReadToDisk",
    "shuffleLocalBytesRead", "shuffleRecordsRead", "shuffleCorruptMergedBlockChunks",
    "shuffleMergedFetchFallbackCount", "shuffleMergedRemoteBlocksFetched",
    "shuffleMergedLocalBlocksFetched", "shuffleMergedRemoteChunksFetched",
    "shuffleMergedLocalChunksFetched", "shuffleMergedRemoteBytesRead", "shuffleMergedLocalBytesRead",
    "shuffleRemoteReqsDuration", "shuffleMergedRemoteReqsDuration", "shuffleBytesWritten",
    "shuffleWriteTime", "shuffleRecordsWritten",
]
TM_INDEX = {n: i for i, n in enumerate(TM_FIELDS)}


def metrics_from_json(node):
    """Return a TM_FIELDS-ordered list, or None when the record has no metrics."""
    m = [0] * len(TM_FIELDS)
    if isinstance(node, Missing) or node is None:
        return m  # TaskMetrics.empty: replay never sees a null metrics object

    def L(n, key, default=ABSENT):
        v = g(node if n is None else n, key)
        if default is not ABSENT and opt(v) is None:
            return default
        return x_long(v)
    m[TM_INDEX["executorDeserializeTime"]] = L(None, "Executor Deserialize Time")
    m[TM_INDEX["executorDeserializeCpuTime"]] = L(None, "Executor Deserialize CPU Time", 0)
    m[TM_INDEX["executorRunTime"]] = L(None, "Executor Run Time")
    m[TM_INDEX["executorCpuTime"]] = L(None, "Executor CPU Time", 0)
    m[TM_INDEX["peakExecutionMemory"]] = L(None, "Peak Execution Memory", 0)
    L(None, "Peak On Heap Execution Memory", 0)
    L(None, "Peak Off Heap Execution Memory", 0)
    m[TM_INDEX["resultSize"]] = L(None, "Result Size")
    m[TM_INDEX["jvmGcTime"]] = L(None, "JVM GC Time")
    m[TM_INDEX["resultSerializationTime"]] = L(None, "Result Serialization Time")
    m[TM_INDEX["memoryBytesSpilled"]] = L(None, "Memory Bytes Spilled")
    m[TM_INDEX["diskBytesSpilled"]] = L(None, "Disk Bytes Spilled")
    rj = opt(g(node, "Shuffle Read Metrics"))
    if rj is not None:
        m[TM_INDEX["shuffleRemoteBlocksFetched"]] = x_int(g(rj, "Remote Blocks Fetched"))
        m[TM_INDEX["shuffleLocalBlocksFetched"]] = x_int(g(rj, "Local Blocks Fetched"))
        m[TM_INDEX["shuffleRemoteBytesRead"]] = L(rj, "Remote Bytes Read")
        v = opt(g(rj, "Remote Bytes Read To Disk"))
        if v is not None:
            m[TM_INDEX["shuffleRemoteBytesReadToDisk"]] = x_long(v)
        m[TM_INDEX["shuffleLocalBytesRead"]] = L(rj, "Local Bytes Read", 0)
        m[TM_INDEX["shuffleFetchWaitTime"]] = L(rj, "Fetch Wait Time")
        m[TM_INDEX["shuffleRecordsRead"]] = L(rj, "Total Records Read", 0)
        m[TM_INDEX["shuffleRemoteReqsDuration"]] = L(rj, "Remote Requests Duration", 0)
        pj = opt(g(rj, "Push Based Shuffle"))
        if pj is not None:
            for key, f in [("Corrupt Merged Block Chunks", "shuffleCorruptMergedBlockChunks"),
                           ("Merged Fetch Fallback Count", "shuffleMergedFetchFallbackCount"),
                           ("Merged Remote Blocks Fetched", "shuffleMergedRemoteBlocksFetched"),
                           ("Merged Local Blocks Fetched", "shuffleMergedLocalBlocksFetched"),
                           ("Merged Remote Chunks Fetched", "shuffleMergedRemoteChunksFetched"),
                           ("Merged Local Chunks Fetched", "shuffleMergedLocalChunksFetched"),
                           ("Merged Remote Bytes Read", "shuffleMergedRemoteBytesRead"),
                           ("Merged Local Bytes Read", "shuffleMergedLocalBytesRead"),
                           ("Merged Remote Requests Duration", "shuffleMergedRemoteReqsDuration")]:
                m[TM_INDEX[f]] = L(pj, key, 0)
    wj = opt(g(node, "Shuffle Write Metrics"))
    if wj is not None:
        m[TM_INDEX["shuffleBytesWritten"]] = L(wj, "Shuffle Bytes Written")
        m[TM_INDEX["shuffleRecordsWritten"]] = L(wj, "Shuffle Records Written", 0)
        m[TM_INDEX["shuffleWriteTime"]] = L(wj, "Shuffle Write Time")
    oj = opt(g(node, "Output Metrics"))
    if oj is not None:
        m[TM_INDEX["outputBytesWritten"]] = L(oj, "Bytes Written")
        m[TM_INDEX["outputRecordsWritten"]] = L(oj, "Records Written", 0)
    ij = opt(g(node, "Input Metrics"))
    if ij is not None:
        m[TM_INDEX["inputBytesRead"]] = L(ij, "Bytes Read")
        m[TM_INDEX["inputRecordsRead"]] = L(ij, "Records Read", 0)
    ub = opt(g(node, "Updated Blocks"))
    if ub is not None:
        for b in x_elems(ub):
            x_str(g(b, "Block ID"))
    return m


def stack_trace_from_json(node):
    node = opt(node)
    out = []
    if node is None:
        return out
    for line in x_elems(node):
        dc = x_str(g(line, "Declaring Class"))
        mn = x_str(g(line, "Method Name"))
        fn = opt(g(line, "File Name"))
        fn = x_str(fn) if fn is not None else None
        ln = x_int(g(line, "Line Number"))
        out.append((dc, mn, fn, ln))
    return out


def stack_element_str(e):
    dc, mn, fn, ln = e
    if ln == -2:
        loc = "Native Method"
    elif fn is not None and ln >= 0:
        loc = "%s:%d" % (fn, ln)
    elif fn is not None:
        loc = fn
    else:
        loc = "Unknown Source"
    return "%s.%s(%s)" % (dc, mn, loc)


class Reason:
    def __init__(self, kind, **kw):
        self.kind = kind
        self.__dict__.update(kw)

    def error_string(self):
        k = self.kind
        if k == "TaskKilled":
            return "TaskKilled (%s)" % self.reason
        if k == "TaskCommitDenied":
            return ("TaskCommitDenied (Driver denied task commit) for job: %d, partition: %d, attemptNumber: %d"
                    % (self.job_id, self.partition_id, self.attempt))
        if k == "ExceptionFailure":
            if self.full_stack_trace is not None:
                return self.full_stack_trace
            desc = self.description if self.description is not None else ""
            st = "\n".join("        " + stack_element_str(e) for e in self.stack)
            return "%s: %s\n%s" % (self.class_name, desc, st)
        if k == "FetchFailed":
            bm = ("BlockManagerId(%s, %s, %d, None)" % self.bm) if self.bm else "null"
            mi = "Unknown" if self.map_index == -(1 << 31) else str(self.map_index)
            return ("FetchFailed(%s, shuffleId=%d, mapIndex=%s, mapId=%d, reduceId=%d, message=\n%s\n)"
                    % (bm, self.shuffle_id, mi, self.map_id, self.reduce_id, self.message))
        if k == "ExecutorLostFailure":
            exit_behavior = ("caused by one of the running tasks" if self.exit_caused_by_app
                             else "unrelated to the running tasks")
            return ("ExecutorLostFailure (executor %s exited %s)" % (self.executor_id, exit_behavior)
                    + (" Reason: %s" % self.reason if self.reason is not None else ""))
        if k == "TaskResultLost":
            return "TaskResultLost (result lost from block manager)"
        if k == "Resubmitted":
            return "Resubmitted (resubmitted due to lost executor)"
        if k == "UnknownReason":
            return "UnknownReason"
        return k


def reason_from_json(node):
    r = x_str(g(node, "Reason"))
    if r == "Success":
        return Reason("Success")
    if r == "Resubmitted":
        return Reason("Resubmitted")
    if r == "FetchFailed":
        bmn = opt(g(node, "Block Manager Address"))
        bm = None
        if bmn is not None:
            bm = (x_str(g(bmn, "Executor ID")), x_str(g(bmn, "Host")), x_int(g(bmn, "Port")))
        shuffle_id = x_int(g(node, "Shuffle ID"))
        map_id = x_long(g(node, "Map ID"))
        mi = opt(g(node, "Map Index"))
        map_index = x_int(mi) if mi is not None else -(1 << 31)
        reduce_id = x_int(g(node, "Reduce ID"))
        msg = opt(g(node, "Message"))
        return Reason("FetchFailed", bm=bm, shuffle_id=shuffle_id, map_id=map_id, map_index=map_index,
                      reduce_id=reduce_id, message=as_text(msg) if msg is not None else "Unknown reason")
    if r == "ExceptionFailure":
        cn = x_str(g(node, "Class Name"))
        desc = x_str(g(node, "Description"))
        st = stack_trace_from_json(g(node, "Stack Trace"))
        fst = opt(g(node, "Full Stack Trace"))
        au = opt(g(node, "Accumulator Updates"))
        if au is not None:
            [acc_from_json(x) for x in x_elems(au)]
        else:
            metrics_from_json(g(node, "Metrics"))
        return Reason("ExceptionFailure", class_name=cn, description=desc, stack=st,
                      full_stack_trace=as_text(fst) if fst is not None else None)
    if r == "TaskResultLost":
        return Reason("TaskResultLost")
    if r == "TaskKilled":
        kr = opt(g(node, "Kill Reason"))
        au = opt(g(node, "Accumulator Updates"))
        if au is not None:
            [acc_from_json(x) for x in x_elems(au)]
        return Reason("TaskKilled", reason=as_text(kr) if kr is not None else "unknown reason")
    if r == "TaskCommitDenied":
        j = opt(g(node, "Job ID"))
        p = opt(g(node, "Partition ID"))
        a = opt(g(node, "Attempt Number"))
        return Reason("TaskCommitDenied", job_id=x_int(j) if j is not None else -1,
                      partition_id=x_int(p) if p is not None else -1, attempt=x_int(a) if a is not None else -1)
    if r == "ExecutorLostFailure":
        e = opt(g(node, "Exit Caused By App"))
        ei = opt(g(node, "Executor ID"))
        lr = opt(g(node, "Loss Reason"))
        return Reason("ExecutorLostFailure", exit_caused_by_app=x_bool(e) if e is not None else True,
                      executor_id=as_text(ei) if ei is not None else "Unknown",
                      reason=as_text(lr) if lr is not None else None)
    if r == "UnknownReason":
        return Reason("UnknownReason")
    raise ParseFault("unknown task end reason %r" % r)


def properties_from_json(node):
    node = opt(node)
    if node is None:
        return None
    return dict(map_from_json(node))


SCHED = "org.apache.spark.scheduler."
SQLUI = "org.apache.spark.sql.execution.ui."
# Events Spark writes under their full class name and decodes with Jackson.
JACKSON_EVENTS = {
    SCHED + n for n in [
        "SparkListenerExecutorBlacklisted", "SparkListenerExecutorExcluded",
        "SparkListenerExecutorUnblacklisted", "SparkListenerExecutorUnexcluded",
        "SparkListenerExecutorBlacklistedForStage", "SparkListenerExecutorExcludedForStage",
        "SparkListenerNodeBlacklistedForStage", "SparkListenerNodeExcludedForStage",
        "SparkListenerNodeBlacklisted", "SparkListenerNodeExcluded",
        "SparkListenerNodeUnblacklisted", "SparkListenerNodeUnexcluded",
        "SparkListenerSpeculativeTaskSubmitted", "SparkListenerMiscellaneousProcessAdded",
        "SparkListenerUnschedulableTaskSetAdded", "SparkListenerUnschedulableTaskSetRemoved",
    ]
} | {
    SQLUI + n for n in [
        "SparkListenerSQLExecutionStart", "SparkListenerSQLExecutionEnd",
        "SparkListenerSQLAdaptiveExecutionUpdate", "SparkListenerSQLAdaptiveSQLMetricUpdates",
        "SparkListenerDriverAccumUpdates", "SparkListenerEffectiveSQLConf",
    ]
} | {
    "org.apache.spark.sql.streaming.StreamingQueryListener$QueryStartedEvent",
    "org.apache.spark.sql.streaming.StreamingQueryListener$QueryProgressEvent",
    "org.apache.spark.sql.streaming.StreamingQueryListener$QueryTerminatedEvent",
    "org.apache.spark.sql.streaming.StreamingQueryListener$QueryIdleEvent",
    "org.apache.spark.sql.execution.streaming.StreamingQueryListenerBus$WrappedStreamingListenerEvent",
}

CORE_EVENTS = {
    "SparkListenerStageSubmitted", "SparkListenerStageCompleted", "SparkListenerTaskStart",
    "SparkListenerTaskGettingResult", "SparkListenerTaskEnd", "SparkListenerJobStart",
    "SparkListenerJobEnd", "SparkListenerEnvironmentUpdate", "SparkListenerBlockManagerAdded",
    "SparkListenerBlockManagerRemoved", "SparkListenerUnpersistRDD", "SparkListenerApplicationStart",
    "SparkListenerApplicationEnd", "SparkListenerExecutorAdded", "SparkListenerExecutorRemoved",
    "SparkListenerLogStart", "SparkListenerExecutorMetricsUpdate", "SparkListenerStageExecutorMetrics",
    "SparkListenerBlockUpdated", "SparkListenerResourceProfileAdded",
}


class Unknown(Exception):
    """An event class Spark does not know: dropped, replay continues."""


def decode(node):
    """Return (kind, fields) for one event line, as JsonProtocol.sparkEventFromJson."""
    ev = g(node, "Event")
    if isinstance(ev, Missing):
        raise ParseFault("no Event field")
    ev = as_text(ev) if ev is not None else "null"
    if ev in CORE_EVENTS:
        return ev, globals()["_d_" + ev[len("SparkListener"):]](node)
    if ev in JACKSON_EVENTS:
        return ev.rsplit(".", 1)[-1].split("$")[-1], node
    raise Unknown(ev)


def _d_StageSubmitted(n):
    return {"info": stage_info_from_json(g(n, "Stage Info")), "props": properties_from_json(g(n, "Properties"))}


def _d_StageCompleted(n):
    return {"info": stage_info_from_json(g(n, "Stage Info"))}


def _stage_ids(n):
    sid = x_int(g(n, "Stage ID"))
    a = opt(g(n, "Stage Attempt ID"))
    return sid, x_int(a) if a is not None else 0


def _d_TaskStart(n):
    sid, att = _stage_ids(n)
    return {"sid": sid, "att": att, "info": task_info_from_json(g(n, "Task Info"))}


def _d_TaskGettingResult(n):
    return {"info": task_info_from_json(g(n, "Task Info"))}


def _d_TaskEnd(n):
    sid, att = _stage_ids(n)
    x_str(g(n, "Task Type"))
    reason = reason_from_json(g(n, "Task End Reason"))
    info = task_info_from_json(g(n, "Task Info"))
    em = executor_metrics_from_json(g(n, "Task Executor Metrics"))
    tm = metrics_from_json(g(n, "Task Metrics"))
    return {"sid": sid, "att": att, "reason": reason, "info": info, "em": em, "tm": tm}


def _d_JobStart(n):
    jid = x_int(g(n, "Job ID"))
    st = opt(g(n, "Submission Time"))
    st = x_long(st) if st is not None else -1
    sids = [x_int(x) for x in x_elems(g(n, "Stage IDs"))]
    props = properties_from_json(g(n, "Properties"))
    infos = opt(g(n, "Stage Infos"))
    infos = [stage_info_from_json(x) for x in x_elems(infos)] if infos is not None else \
        [placeholder_stage(s) for s in sids]
    return {"jid": jid, "time": st, "sids": sids, "props": props, "infos": infos}


def _d_JobEnd(n):
    jid = x_int(g(n, "Job ID"))
    ct = opt(g(n, "Completion Time"))
    ct = x_long(ct) if ct is not None else -1
    res = x_str(g(g(n, "Job Result"), "Result"))
    if res == "JobFailed":
        exc = g(g(n, "Job Result"), "Exception")
        m = opt(g(exc, "Message"))
        if m is not None:
            x_str(m)
        stack_trace_from_json(g(exc, "Stack Trace"))
    elif res != "JobSucceeded":
        raise ParseFault("unknown job result")
    return {"jid": jid, "time": ct, "ok": res == "JobSucceeded"}


def _d_EnvironmentUpdate(n):
    hp = opt(g(n, "Hadoop Properties"))
    mp = opt(g(n, "Metrics Properties"))
    return {
        "JVM Information": map_from_json(g(n, "JVM Information")),
        "Spark Properties": map_from_json(g(n, "Spark Properties")),
        "Hadoop Properties": map_from_json(hp) if hp is not None else [],
        "System Properties": map_from_json(g(n, "System Properties")),
        "Metrics Properties": map_from_json(mp) if mp is not None else [],
        "Classpath Entries": map_from_json(g(n, "Classpath Entries")),
    }


def _bm_id(n):
    if opt(n) is None:
        return None
    return (x_str(g(n, "Executor ID")), x_str(g(n, "Host")), x_int(g(n, "Port")))


def _d_BlockManagerAdded(n):
    bm = _bm_id(g(n, "Block Manager ID"))
    mm = x_long(g(n, "Maximum Memory"))
    ts = opt(g(n, "Timestamp"))
    on = opt(g(n, "Maximum Onheap Memory"))
    off = opt(g(n, "Maximum Offheap Memory"))
    return {"bm": bm, "max": mm, "time": x_long(ts) if ts is not None else -1,
            "on": x_long(on) if on is not None else None, "off": x_long(off) if off is not None else None}


def _d_BlockManagerRemoved(n):
    return {"bm": _bm_id(g(n, "Block Manager ID"))}


def _d_UnpersistRDD(n):
    return {"rdd": x_int(g(n, "RDD ID"))}


def _d_ApplicationStart(n):
    name = x_str(g(n, "App Name"))
    aid = opt(g(n, "App ID"))
    t = x_long(g(n, "Timestamp"))
    user = x_str(g(n, "User"))
    att = opt(g(n, "App Attempt ID"))
    dl = opt(g(n, "Driver Logs"))
    da = opt(g(n, "Driver Attributes"))
    return {"name": name, "id": as_text(aid) if aid is not None else None, "time": t, "user": user,
            "attempt": as_text(att) if att is not None else None,
            "driver_logs": J.json_object_map(map_from_json(dl)) if dl is not None else None,
            "driver_attrs": J.json_object_map(map_from_json(da)) if da is not None else None}


def _d_ApplicationEnd(n):
    e = opt(g(n, "ExitCode"))
    if e is not None:
        x_int(e)
    return {"time": x_long(g(n, "Timestamp"))}


def _d_ExecutorAdded(n):
    t = x_long(g(n, "Timestamp"))
    eid = x_str(g(n, "Executor ID"))
    info = g(n, "Executor Info")
    host = x_str(g(info, "Host"))
    cores = x_int(g(info, "Total Cores"))
    logs = J.json_object_map(map_from_json(g(info, "Log Urls")))
    at = opt(g(info, "Attributes"))
    attrs = J.json_object_map(map_from_json(at)) if at is not None else []
    rs = opt(g(info, "Resources"))
    res = []
    if rs is not None:
        if not isinstance(rs, dict):
            raise ParseFault("resources")
        for k, v in rs.items():
            res.append((k, {"name": as_text(v.get("name")), "addresses": [as_text(a) for a in v.get("addresses", [])]}))
    rp = opt(g(info, "Resource Profile Id"))
    return {"time": t, "id": eid, "host": host, "cores": cores, "logs": logs, "attrs": attrs,
            "resources": res, "rp": x_int(rp) if rp is not None else 0}


def _d_ExecutorRemoved(n):
    return {"time": x_long(g(n, "Timestamp")), "id": x_str(g(n, "Executor ID")),
            "reason": x_str(g(n, "Removed Reason"))}


def _d_LogStart(n):
    return {"version": x_str(g(n, "Spark Version"))}


def _d_ExecutorMetricsUpdate(n):
    eid = x_str(g(n, "Executor ID"))
    accs = []
    for m in x_elems(g(n, "Metrics Updated")):
        tid = x_long(g(m, "Task ID"))
        sid = x_int(g(m, "Stage ID"))
        att = x_int(g(m, "Stage Attempt ID"))
        ups = [acc_from_json(x) for x in x_elems(g(m, "Accumulator Updates"))]
        accs.append((tid, sid, att, ups))
    eu = opt(g(n, "Executor Metrics Updated"))
    ex = []
    if eu is not None:
        for m in x_elems(eu):
            ex.append(((x_int(g(m, "Stage ID")), x_int(g(m, "Stage Attempt ID"))),
                       executor_metrics_from_json(g(m, "Executor Metrics"))))
    return {"id": eid, "accs": accs, "execs": ex}


def _d_StageExecutorMetrics(n):
    return {"id": x_str(g(n, "Executor ID")), "sid": x_int(g(n, "Stage ID")),
            "att": x_int(g(n, "Stage Attempt ID")), "em": executor_metrics_from_json(g(n, "Executor Metrics"))}


def _d_BlockUpdated(n):
    b = g(n, "Block Updated Info")
    bm = _bm_id(g(b, "Block Manager ID"))
    bid = x_str(g(b, "Block ID"))
    sl = storage_level_from_json(g(b, "Storage Level"))
    return {"bm": bm, "block": bid, "level": sl, "mem": x_long(g(b, "Memory Size")),
            "disk": x_long(g(b, "Disk Size"))}


def _d_ResourceProfileAdded(n):
    pid = x_int(g(n, "Resource Profile Id"))
    er, tr = [], []
    for k, v in (g(n, "Executor Resource Requests") or {}).items():
        er.append((k, {"resourceName": x_str(g(v, "Resource Name")), "amount": x_long(g(v, "Amount")),
                       "discoveryScript": x_str(g(v, "Discovery Script")), "vendor": x_str(g(v, "Vendor"))}))
    for k, v in (g(n, "Task Resource Requests") or {}).items():
        tr.append((k, {"resourceName": x_str(g(v, "Resource Name")), "amount": J.JDouble(x_double(g(v, "Amount")))}))
    er = J.json_object_map(er, lambda v: J.list_hash([v["resourceName"], v["amount"], v["discoveryScript"],
                                                       v["vendor"]]))
    tr = J.json_object_map(tr, lambda v: J.list_hash([v["resourceName"], float(v["amount"])]))
    return {"id": pid, "exec": er, "task": tr}


# ---------------------------------------------------------------- reading logs

CODECS = {"lz4", "lzf", "snappy", "zstd"}


class LogError(Exception):
    """The input cannot be read as a Spark event log."""


def _open_decoded(path):
    name = os.path.basename(path)
    base = name[:-len(".compact")] if name.endswith(".compact") else name
    base = base[:-len(".inprogress")] if base.endswith(".inprogress") else base
    ext = base.split(".")[1:]
    codec = ext[-1] if ext else None
    with open(path, "rb") as f:
        raw = f.read()
    if codec is None or codec not in CODECS:
        return raw, codec
    if codec == "zstd":
        from compression import zstd
        d = zstd.ZstdDecompressor()
        out = []
        data = raw
        try:
            while data:
                d = zstd.ZstdDecompressor()
                out.append(d.decompress(data))
                data = d.unused_data
                if not d.eof:
                    break
        except zstd.ZstdError:
            pass
        return b"".join(out), codec
    raise LogError("the %s codec is not supported by this prototype" % codec)


def is_rolling_dir(path):
    return os.path.isdir(path) and os.path.basename(path.rstrip("/")).startswith("eventlog_v2_")


class LogSource:
    """One application attempt's event log: a single file or a rolling directory."""

    def __init__(self, path):
        self.path = path
        self.root_name = os.path.basename(path.rstrip("/"))
        if is_rolling_dir(path):
            # Hadoop's LocalFileSystem hides its own ".name.crc" checksum files.
            names = [n for n in os.listdir(path) if not (n.startswith(".") and n.endswith(".crc"))]
            files = [n for n in names if n.startswith("events_")]
            status = [n for n in names if n.startswith("appstatus_")]
            if not files:
                raise LogError("Log directory must contain at least one event log file!")
            if not status:
                raise LogError("Log directory must contain an appstatus file!")

            def idx(n):
                return int(n.split("_")[1]) + (0.1 if n.endswith(".compact") else 0)
            files.sort(key=idx)
            last_compact = max([i for i, n in enumerate(files) if n.endswith(".compact")], default=0)
            files = files[last_compact:]
            idxs = [int(n.split("_")[1]) for n in files]
            if idxs != list(range(idxs[0], idxs[-1] + 1)):
                raise LogError("Found missing event log file, expected indices: %s, actual: %s"
                               % (list(range(idxs[0], idxs[-1] + 1)), idxs))
            self.files = [os.path.join(path, n) for n in files]
            self.all_files = sorted(os.path.join(path, n) for n in names)
            self.completed = not status[0].endswith(".inprogress")
            self.last_index = idxs[-1]
            last = self.files[-1]
        else:
            self.files = [path]
            self.all_files = [path]
            n = self.root_name[:-len(".compact")] if self.root_name.endswith(".compact") else self.root_name
            self.completed = not n.endswith(".inprogress")
            self.last_index = None
            last = path
        st = os.stat(last)
        self.modification_time = st.st_mtime_ns // 1_000_000
        self.file_size = st.st_size

    def lines(self):
        """Yield (file_index, line, is_last_line_of_file) for every line of every file."""
        for fi, f in enumerate(self.files):
            data, _codec = _open_decoded(f)
            parts = data.split(b"\n")
            if parts and parts[-1] == b"":
                parts.pop()
            for i, p in enumerate(parts):
                yield fi, p, i == len(parts) - 1


def parse_line(raw):
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ParseFault("malformed UTF-8") from e
    if text.endswith("\r"):
        text = text[:-1]
    try:
        return json.loads(text)
    except ValueError as e:
        raise JsonFault(str(e)) from e
