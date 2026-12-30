"""Port of Spark 4.1.4's AppStatusListener and LiveEntity for History Server replay.

Replay runs with live=false, so `liveUpdate` and `maybeUpdate` never write;
entities reach the store only through `update` and the final flush. Snapshots
are taken at write time, except for the few values Spark stores by reference
(peak executor metrics, cached RDD partitions), which are read when served.
"""

import shs_jackson as J
from shs_replay import ExecutorMetrics, TM_FIELDS, TM_INDEX, acc_to_string

MAX_RETAINED_JOBS = 1000
MAX_RETAINED_STAGES = 1000
MAX_RETAINED_TASKS_PER_STAGE = 100000
MAX_RETAINED_DEAD_EXECUTORS = 100
SQL_ID_KEY = "spark.sql.execution.id"
DEFAULT_POOL = "default"


def zero_metrics(default=0):
    return [default] * len(TM_FIELDS)


def add_metrics(a, b, mult=1):
    return [x + y * mult for x, y in zip(a, b)]


def negate(m):
    return [-v - 1 for v in m]


class Store:
    """InMemoryStore plus ElementTrackingStore's count triggers and flush hooks."""

    def __init__(self):
        self.data = {}
        self.triggers = {}
        self.flushers = []

    def kind(self, k):
        return self.data.setdefault(k, {})

    def write(self, kind, key, value, check=False):
        self.kind(kind)[key] = value
        if check and kind in self.triggers:
            limit, fn = self.triggers[kind]
            n = len(self.data[kind])
            if n > limit:
                fn(n)

    def delete(self, kind, key):
        self.kind(kind).pop(key, None)

    def read(self, kind, key):
        d = self.kind(kind)
        if key not in d:
            raise KeyError(key)
        return d[key]

    def values(self, kind):
        return list(self.kind(kind).values())


def accum_infos(accs):
    out = []
    for a in accs:
        if a.internal or a.metadata == "sql":
            continue
        out.append({"id": a.id, "name": a.name,
                    "update": acc_to_string(a.update) if a.update is not None else None,
                    "value": acc_to_string(a.value) if a.value is not None else None})
    return out


class LiveEntity:
    last_write = -1

    def write(self, store, check=False):
        kind, key, value = self.do_update()
        store.write(kind, key, value, check or self.last_write == -1)
        self.last_write = 1


class LiveJob(LiveEntity):
    def __init__(self, jid, name, desc, sub, stage_ids, group, tags, num_tasks, sql_id):
        self.jid, self.name, self.desc, self.sub = jid, name, desc, sub
        self.stage_ids, self.group, self.tags, self.num_tasks, self.sql_id = stage_ids, group, tags, num_tasks, sql_id
        self.active_tasks = self.completed_tasks = self.failed_tasks = self.killed_tasks = 0
        self.completed_indices = set()
        self.killed_summary = []
        self.skipped_tasks = 0
        self.skipped_stages = set()
        self.status = "RUNNING"
        self.completion = None
        self.completed_stages = set()
        self.active_stages = 0
        self.failed_stages = 0

    def do_update(self):
        info = {
            "jobId": self.jid, "name": self.name, "description": self.desc,
            "submissionTime": J.date(self.sub) if self.sub is not None else None,
            "completionTime": J.date(self.completion) if self.completion is not None else None,
            "stageIds": list(self.stage_ids), "jobGroup": self.group, "jobTags": list(self.tags),
            "status": self.status, "numTasks": self.num_tasks, "numActiveTasks": self.active_tasks,
            "numCompletedTasks": self.completed_tasks, "numSkippedTasks": self.skipped_tasks,
            "numFailedTasks": self.failed_tasks, "numKilledTasks": self.killed_tasks,
            "numCompletedIndices": len(self.completed_indices), "numActiveStages": self.active_stages,
            "numCompletedStages": len(self.completed_stages), "numSkippedStages": len(self.skipped_stages),
            "numFailedStages": self.failed_stages,
            "killedTasksSummary": dict(J.scala_map_items(self.killed_summary)),
        }
        return "job", self.jid, {"info": info, "completion_ms": self.completion if self.completion is not None else -1,
                                 "skipped": set(self.skipped_stages), "sql_id": self.sql_id}


def killed_summary(reason, old):
    if reason.kind in ("TaskKilled", "TaskCommitDenied"):
        key = reason.reason if reason.kind == "TaskKilled" else reason.error_string()
        d = dict(old)
        items = list(old)
        if key in d:
            items = [(k, v + 1 if k == key else v) for k, v in items]
        else:
            items.append((key, 1))
        return items
    return old


class LiveTask(LiveEntity):
    def __init__(self, info, sid, att, last_update_time):
        self.info, self.sid, self.att, self.last_update_time = info, sid, att, last_update_time
        self.metrics = zero_metrics(-1)
        self.error = None

    def update_metrics(self, m):
        if m is None:
            return None
        old = self.metrics
        self.metrics = list(m)
        if old[0] >= 0:
            return add_metrics(m, old, -1)
        return list(m)

    def do_update(self):
        info = self.info
        if info.finished:
            duration = info.duration
        else:
            duration = (self.last_update_time if self.last_update_time is not None else 0) - info.launch_time
        has = self.metrics[0] >= 0
        tm = negate(self.metrics) if has and not info.successful else list(self.metrics)
        return "task", info.task_id, {
            "taskId": info.task_id, "index": info.index, "attempt": info.attempt,
            "partitionId": info.partition_id, "launchTime": info.launch_time,
            "resultFetchStart": info.getting_result_time if info.getting_result else -1,
            "duration": duration, "executorId": info.executor_id, "host": info.host,
            "status": info.status, "taskLocality": info.locality, "speculative": info.speculative,
            "accumulatorUpdates": accum_infos(info.accumulables), "errorMessage": self.error,
            "hasMetrics": has, "m": tm, "stage": (self.sid, self.att),
        }


class LiveResourceProfile:
    def __init__(self, rid, er, tr):
        self.id, self.er, self.tr = rid, er, tr


class LiveExecutor(LiveEntity):
    def __init__(self, eid, add_time):
        self.id = eid
        self.host_port = None
        self.host = None
        self.active = True
        self.total_cores = 0
        self.add_time = add_time
        self.remove_time = None
        self.remove_reason = None
        self.rdd_blocks = 0
        self.memory_used = 0
        self.disk_used = 0
        self.max_tasks = 0
        self.max_memory = 0
        self.total_tasks = self.active_tasks = self.completed_tasks = self.failed_tasks = 0
        self.total_duration = self.total_gc = self.total_input = self.total_shuffle_read = self.total_shuffle_write = 0
        self.excluded = False
        self.excluded_in_stages = set()
        self.logs = []
        self.attrs = []
        self.resources = []
        self.total_on_heap = -1
        self.total_off_heap = 0
        self.used_on_heap = 0
        self.used_off_heap = 0
        self.rp = 0
        self.peak = ExecutorMetrics()

    def has_memory_info(self):
        return self.total_on_heap >= 0

    def hostname(self):
        if self.host is not None:
            return self.host
        hp = self.host_port or ""
        return hp.rsplit(":", 1)[0] if ":" in hp else hp

    def do_update(self):
        mm = None
        if self.total_on_heap >= 0:
            mm = {"usedOnHeapStorageMemory": self.used_on_heap, "usedOffHeapStorageMemory": self.used_off_heap,
                  "totalOnHeapStorageMemory": self.total_on_heap, "totalOffHeapStorageMemory": self.total_off_heap}
        exc = sorted(self.excluded_in_stages)
        info = {
            "id": self.id, "hostPort": self.host_port if self.host_port is not None else self.host,
            "isActive": self.active, "rddBlocks": self.rdd_blocks, "memoryUsed": self.memory_used,
            "diskUsed": self.disk_used, "totalCores": self.total_cores, "maxTasks": self.max_tasks,
            "activeTasks": self.active_tasks, "failedTasks": self.failed_tasks,
            "completedTasks": self.completed_tasks, "totalTasks": self.total_tasks,
            "totalDuration": self.total_duration, "totalGCTime": self.total_gc,
            "totalInputBytes": self.total_input, "totalShuffleRead": self.total_shuffle_read,
            "totalShuffleWrite": self.total_shuffle_write, "isBlacklisted": self.excluded,
            "maxMemory": self.max_memory, "addTime": J.date(self.add_time),
            "removeTime": J.date(self.remove_time) if self.remove_time is not None else None,
            "removeReason": self.remove_reason, "executorLogs": dict(J.scala_map_items(self.logs)),
            "memoryMetrics": mm, "blacklistedInStages": exc,
            "peakMemoryMetrics": self.peak if self.peak.is_set() else None,
            "attributes": dict(J.scala_map_items(self.attrs)),
            "resources": dict(J.scala_map_items(self.resources)),
            "resourceProfileId": self.rp, "isExcluded": self.excluded, "excludedInStages": exc,
        }
        return "executor", self.id, {"info": info}


class LiveExecutorStageSummary(LiveEntity):
    def __init__(self, sid, att, eid):
        self.sid, self.att, self.eid = sid, att, eid
        self.task_time = 0
        self.succeeded = self.failed = self.killed = 0
        self.excluded = False
        self.metrics = zero_metrics(0)
        self.peak = ExecutorMetrics()

    def do_update(self):
        m = self.metrics
        info = {
            "taskTime": self.task_time, "failedTasks": self.failed, "succeededTasks": self.succeeded,
            "killedTasks": self.killed, "inputBytes": m[TM_INDEX["inputBytesRead"]],
            "inputRecords": m[TM_INDEX["inputRecordsRead"]], "outputBytes": m[TM_INDEX["outputBytesWritten"]],
            "outputRecords": m[TM_INDEX["outputRecordsWritten"]],
            "shuffleRead": m[TM_INDEX["shuffleRemoteBytesRead"]] + m[TM_INDEX["shuffleLocalBytesRead"]],
            "shuffleReadRecords": m[TM_INDEX["shuffleRecordsRead"]],
            "shuffleWrite": m[TM_INDEX["shuffleBytesWritten"]],
            "shuffleWriteRecords": m[TM_INDEX["shuffleRecordsWritten"]],
            "memoryBytesSpilled": m[TM_INDEX["memoryBytesSpilled"]],
            "diskBytesSpilled": m[TM_INDEX["diskBytesSpilled"]],
            "isBlacklistedForStage": self.excluded,
            "peakMemoryMetrics": self.peak if self.peak.is_set() else None,
            "isExcludedForStage": self.excluded,
        }
        return "exec_stage", (self.sid, self.att, self.eid), {"info": info, "stage": (self.sid, self.att),
                                                               "eid": self.eid}


class LiveSpeculationSummary(LiveEntity):
    def __init__(self, sid, att):
        self.sid, self.att = sid, att
        self.num = self.active = self.completed = self.failed = self.killed = 0

    def do_update(self):
        return "spec", (self.sid, self.att), {
            "numTasks": self.num, "numActiveTasks": self.active, "numCompletedTasks": self.completed,
            "numFailedTasks": self.failed, "numKilledTasks": self.killed}


STAGE_METRIC_FIELDS = [
    ("executorDeserializeTime", "executorDeserializeTime"),
    ("executorDeserializeCpuTime", "executorDeserializeCpuTime"),
    ("executorRunTime", "executorRunTime"), ("executorCpuTime", "executorCpuTime"),
    ("resultSize", "resultSize"), ("jvmGcTime", "jvmGcTime"),
    ("resultSerializationTime", "resultSerializationTime"), ("memoryBytesSpilled", "memoryBytesSpilled"),
    ("diskBytesSpilled", "diskBytesSpilled"), ("peakExecutionMemory", "peakExecutionMemory"),
    ("inputBytes", "inputBytesRead"), ("inputRecords", "inputRecordsRead"),
    ("outputBytes", "outputBytesWritten"), ("outputRecords", "outputRecordsWritten"),
    ("shuffleRemoteBlocksFetched", "shuffleRemoteBlocksFetched"),
    ("shuffleLocalBlocksFetched", "shuffleLocalBlocksFetched"),
    ("shuffleFetchWaitTime", "shuffleFetchWaitTime"), ("shuffleRemoteBytesRead", "shuffleRemoteBytesRead"),
    ("shuffleRemoteBytesReadToDisk", "shuffleRemoteBytesReadToDisk"),
    ("shuffleLocalBytesRead", "shuffleLocalBytesRead"), ("shuffleReadBytes", None),
    ("shuffleReadRecords", "shuffleRecordsRead"),
    ("shuffleCorruptMergedBlockChunks", "shuffleCorruptMergedBlockChunks"),
    ("shuffleMergedFetchFallbackCount", "shuffleMergedFetchFallbackCount"),
    ("shuffleMergedRemoteBlocksFetched", "shuffleMergedRemoteBlocksFetched"),
    ("shuffleMergedLocalBlocksFetched", "shuffleMergedLocalBlocksFetched"),
    ("shuffleMergedRemoteChunksFetched", "shuffleMergedRemoteChunksFetched"),
    ("shuffleMergedLocalChunksFetched", "shuffleMergedLocalChunksFetched"),
    ("shuffleMergedRemoteBytesRead", "shuffleMergedRemoteBytesRead"),
    ("shuffleMergedLocalBytesRead", "shuffleMergedLocalBytesRead"),
    ("shuffleRemoteReqsDuration", "shuffleRemoteReqsDuration"),
    ("shuffleMergedRemoteReqsDuration", "shuffleMergedRemoteReqsDuration"),
    ("shuffleWriteBytes", "shuffleBytesWritten"), ("shuffleWriteTime", "shuffleWriteTime"),
    ("shuffleWriteRecords", "shuffleRecordsWritten"),
]


class LiveStage(LiveEntity):
    def __init__(self, info):
        self.info = info
        self.jobs = []
        self.job_ids = set()
        self.status = "PENDING"
        self.description = None
        self.pool = DEFAULT_POOL
        self.active_tasks = self.completed_tasks = self.failed_tasks = self.killed_tasks = 0
        self.completed_indices = set()
        self.killed_summary = []
        self.first_launch = None
        self.locality = []
        self.metrics = zero_metrics(0)
        self.exec_summaries = {}
        self.active_per_exec = {}
        self.excluded_execs = set()
        self.peak = ExecutorMetrics()
        self._spec = None
        self.saved_tasks = 0
        self.cleaning = False

    @property
    def spec(self):
        if self._spec is None:
            self._spec = LiveSpeculationSummary(self.info.stage_id, self.info.attempt)
        return self._spec

    def exec_summary(self, eid):
        if eid not in self.exec_summaries:
            self.exec_summaries[eid] = LiveExecutorStageSummary(self.info.stage_id, self.info.attempt, eid)
        return self.exec_summaries[eid]

    def to_api(self):
        i = self.info
        m = self.metrics
        d = {"status": self.status, "stageId": i.stage_id, "attemptId": i.attempt, "numTasks": i.num_tasks,
             "numActiveTasks": self.active_tasks, "numCompleteTasks": self.completed_tasks,
             "numFailedTasks": self.failed_tasks, "numKilledTasks": self.killed_tasks,
             "numCompletedIndices": len(self.completed_indices),
             "submissionTime": J.date(i.submission_time) if i.submission_time is not None else None,
             "firstTaskLaunchedTime": J.date(self.first_launch) if self.first_launch is not None else None,
             "completionTime": J.date(i.completion_time) if i.completion_time is not None else None,
             "failureReason": i.failure_reason}
        for out, src in STAGE_METRIC_FIELDS:
            if src is None:
                d[out] = m[TM_INDEX["shuffleLocalBytesRead"]] + m[TM_INDEX["shuffleRemoteBytesRead"]]
            else:
                d[out] = m[TM_INDEX[src]]
        accs = [i.accumulables[k] for k in J.mutable_hashmap_order(list(i.accumulables))]
        d.update({"name": i.name, "description": self.description, "details": i.details,
                  "schedulingPool": self.pool, "rddIds": [r.id for r in i.rdd_infos],
                  "accumulatorUpdates": accum_infos(accs),
                  "tasks": None, "executorSummary": None, "speculationSummary": None,
                  "killedTasksSummary": dict(J.scala_map_items(self.killed_summary)),
                  "resourceProfileId": i.rp_id,
                  "peakExecutorMetrics": self.peak if self.peak.is_set() else None,
                  "taskMetricsDistributions": None, "executorMetricsDistributions": None,
                  "isShufflePushEnabled": i.push_enabled, "shuffleMergersCount": i.mergers})
        return d

    def do_update(self):
        info = self.to_api()
        ct = self.info.completion_time
        return "stage", (self.info.stage_id, self.info.attempt), {
            "info": info, "job_ids": set(self.job_ids), "locality": list(self.locality),
            "completion_ms": ct if ct is not None else -1}


class LiveRDDPartition:
    def __init__(self, block, rdd_level):
        self.block = block
        self.rdd_level = rdd_level
        self.value = None
        self.update([], 0, 0)

    def update(self, executors, mem, disk):
        from shs_replay import StorageLevel
        lv = StorageLevel(disk > 0, mem > 0, self.rdd_level.use_off_heap,
                          self.rdd_level.deserialized if mem > 0 else False, len(executors))
        self.value = {"blockName": self.block, "storageLevel": lv.description(), "memoryUsed": mem,
                      "diskUsed": disk, "executors": list(executors)}

    @property
    def executors(self):
        return self.value["executors"]


class LiveRDDDistribution:
    def __init__(self, ex):
        self.ex = ex
        self.memory_used = self.disk_used = self.on_heap = self.off_heap = 0
        self.last = None

    def to_api(self):
        if self.last is None:
            ex = self.ex
            hm = ex.has_memory_info()
            self.last = {"address": ex.host_port if ex.host_port is not None else ex.host,
                         "memoryUsed": self.memory_used, "memoryRemaining": ex.max_memory - ex.memory_used,
                         "diskUsed": self.disk_used,
                         "onHeapMemoryUsed": self.on_heap if hm else None,
                         "offHeapMemoryUsed": self.off_heap if hm else None,
                         "onHeapMemoryRemaining": ex.total_on_heap - ex.used_on_heap if hm else None,
                         "offHeapMemoryRemaining": ex.total_off_heap - ex.used_off_heap if hm else None}
        return self.last


class LiveRDD(LiveEntity):
    def __init__(self, info, level):
        self.info, self.level = info, level
        self.memory_used = self.disk_used = 0
        self.partitions = {}
        self.partition_seq = []  # live list, stored by reference as Spark does
        self.distributions = {}

    def partition(self, block):
        if block not in self.partitions:
            p = LiveRDDPartition(block, self.level)
            self.partitions[block] = p
            self.partition_seq.append(p)
        return self.partitions[block]

    def remove_partition(self, block):
        p = self.partitions.pop(block, None)
        if p is not None:
            self.partition_seq.remove(p)

    def distribution(self, ex):
        if ex.id not in self.distributions:
            self.distributions[ex.id] = LiveRDDDistribution(ex)
        return self.distributions[ex.id]

    def do_update(self):
        dists = [self.distributions[k].to_api() for k in J.mutable_hashmap_order(list(self.distributions))] \
            if self.distributions else None
        info = {"id": self.info.id, "name": self.info.name, "numPartitions": self.info.num_partitions,
                "numCachedPartitions": len(self.partitions), "storageLevel": self.level.description(),
                "memoryUsed": self.memory_used, "diskUsed": self.disk_used, "dataDistribution": dists,
                "partitions": self.partition_seq}
        return "rdd", self.info.id, {"info": info}


class LiveMiscProcess(LiveEntity):
    def __init__(self, pid, t):
        self.id, self.add_time = pid, t
        self.host_port = None
        self.active = True
        self.cores = 0
        self.logs = []

    def do_update(self):
        return "process", self.id, {"info": {
            "id": self.id, "hostPort": self.host_port, "isActive": self.active, "totalCores": self.cores,
            "addTime": J.date(self.add_time), "removeTime": None,
            "processLogs": dict(J.scala_map_items(self.logs))}}


def _max0(old, delta):
    return max(0, old + delta)


class AppStatusListener:
    def __init__(self, store, last_update_time):
        self.store = store
        self.last_update_time = last_update_time
        self.spark_version = "4.1.4"
        self.app_info = None
        self.default_cpus = 1
        self.live_stages = {}
        self.live_jobs = {}
        self.live_execs = {}
        self.dead_execs = {}
        self.live_tasks = {}
        self.live_rdds = {}
        self.pools = {}
        self.live_rps = {}
        self.live_misc = {}
        self.active_exec_count = 0
        store.triggers["executor"] = (MAX_RETAINED_DEAD_EXECUTORS, self.cleanup_executors)
        store.triggers["job"] = (MAX_RETAINED_JOBS, self.cleanup_jobs)
        store.triggers["stage"] = (MAX_RETAINED_STAGES, self.cleanup_stages)
        store.flushers.append(self.flush)

    # Live entities are only written by `update` during replay.
    def update(self, e, last=False):
        e.write(self.store, last)

    def flush(self):
        for st in list(self.live_stages.values()):
            self.update(st)
            for es in list(st.exec_summaries.values()):
                self.update(es)
        for x in list(self.live_jobs.values()) + list(self.live_execs.values()) + \
                list(self.live_tasks.values()) + list(self.live_rdds.values()):
            self.update(x)
        for p in self.pools.values():
            self.store.write("pool", p[0], sorted(p[1]))

    def handle(self, kind, ev):
        fn = getattr(self, "on_" + kind, None)
        if fn is not None:
            fn(ev)

    def on_SparkListenerLogStart(self, ev):
        self.spark_version = ev["version"]

    def on_SparkListenerMiscellaneousProcessAdded(self, node):
        pid = node["processId"]
        info = node["info"]
        p = self.live_misc.get(pid)
        if p is None:
            p = self.live_misc[pid] = LiveMiscProcess(pid, int(node["time"]))
        p.logs = list(info.get("logUrlInfo", {}).items())
        p.host_port = info.get("hostPort")
        p.active = True
        p.cores = int(info.get("cores", 0))
        self.update(p)

    def on_SparkListenerApplicationStart(self, ev):
        if ev["id"] is None:
            raise AssertionError("Application without IDs are not supported.")
        att = {"attemptId": ev["attempt"], "startTime": ev["time"], "endTime": -1, "lastUpdated": ev["time"],
               "duration": -1, "sparkUser": ev["user"], "completed": False, "appSparkVersion": self.spark_version}
        self.app_info = {"id": ev["id"], "name": ev["name"], "attempts": [att]}
        self.store.write("appinfo", ev["id"], self.app_info)
        if ev["driver_logs"] is not None:
            d = self.live_execs.get("driver")
            if d is not None:
                d.logs = ev["driver_logs"]
                d.attrs = ev["driver_attrs"] or []
                self.update(d)

    def on_SparkListenerResourceProfileAdded(self, ev):
        self.live_rps[ev["id"]] = LiveResourceProfile(ev["id"], ev["exec"], ev["task"])
        self.store.write("rp", ev["id"], {"id": ev["id"], "executorResources": dict(J.scala_map_items(ev["exec"])),
                                          "taskResources": dict(J.scala_map_items(ev["task"]))})

    def on_SparkListenerEnvironmentUpdate(self, ev):
        jvm = dict(ev["JVM Information"])
        self.store.write("env", "env", {
            "runtime": {"javaVersion": jvm.get("Java Version"), "javaHome": jvm.get("Java Home"),
                        "scalaVersion": jvm.get("Scala Version")},
            "sparkProperties": ev["Spark Properties"], "hadoopProperties": ev["Hadoop Properties"],
            "systemProperties": ev["System Properties"], "metricsProperties": ev["Metrics Properties"],
            "classpathEntries": ev["Classpath Entries"]})
        cpus = dict(ev["Spark Properties"]).get("spark.task.cpus")
        if cpus is not None:
            self.default_cpus = int(cpus)

    def on_SparkListenerApplicationEnd(self, ev):
        old = self.app_info["attempts"][0]
        att = dict(old, endTime=ev["time"], lastUpdated=ev["time"], duration=ev["time"] - old["startTime"],
                   completed=True)
        self.app_info = {"id": self.app_info["id"], "name": self.app_info["name"], "attempts": [att]}
        self.store.write("appinfo", self.app_info["id"], self.app_info)

    def get_or_create_exec(self, eid, t):
        if eid not in self.live_execs:
            self.active_exec_count += 1
            self.live_execs[eid] = LiveExecutor(eid, t)
        return self.live_execs[eid]

    def on_SparkListenerExecutorAdded(self, ev):
        ex = self.get_or_create_exec(ev["id"], ev["time"])
        ex.host = ev["host"]
        ex.active = True
        ex.total_cores = ev["cores"]
        rp = self.live_rps.get(ev["rp"])
        cpus = self.default_cpus
        if rp is not None:
            t = dict(rp.tr).get("cpus")
            if t is not None:
                cpus = int(t["amount"])
        ex.max_tasks = int(ev["cores"] / cpus) if cpus else 0
        ex.logs = ev["logs"]
        ex.resources = ev["resources"]
        ex.attrs = ev["attrs"]
        ex.rp = ev["rp"]

    def on_SparkListenerExecutorRemoved(self, ev):
        ex = self.live_execs.pop(ev["id"], None)
        if ex is None:
            return
        self.active_exec_count = max(0, self.active_exec_count - 1)
        ex.active = False
        ex.remove_time = ev["time"]
        ex.remove_reason = ev["reason"]
        self.update(ex, last=True)
        for rdd in self.live_rdds.values():
            if rdd.distributions.pop(ex.id, None) is not None:
                self.update(rdd)
        for rdd in self.live_rdds.values():
            for part in [p for p in list(rdd.partitions.values()) if ev["id"] in p.executors]:
                n = len(part.executors)
                if n == 1:
                    rdd.remove_partition(part.block)
                    rdd.memory_used = _max0(rdd.memory_used, -part.value["memoryUsed"])
                    rdd.disk_used = _max0(rdd.disk_used, -part.value["diskUsed"])
                else:
                    mu, du = part.value["memoryUsed"], part.value["diskUsed"]
                    rdd.memory_used = _max0(rdd.memory_used, -(mu // n))
                    rdd.disk_used = _max0(rdd.disk_used, -(du // n))
                    part.update([e for e in part.executors if e != ev["id"]], _max0(mu, -(mu // n)),
                                _max0(du, -(du // n)))
            self.update(rdd)
        if self._exec_active_for_live_stages(ex):
            self.dead_execs[ev["id"]] = ex

    def _exec_active_for_live_stages(self, ex):
        return any((s.info.submission_time or 0) < ex.remove_time for s in self.live_stages.values())

    def _exec_exclusion(self, ex, excluded):
        if ex.excluded != excluded:
            ex.excluded = excluded

    def on_SparkListenerExecutorBlacklisted(self, n):
        ex = self.live_execs.get(n.get("executorId"))
        if ex:
            self._exec_exclusion(ex, True)
    on_SparkListenerExecutorExcluded = on_SparkListenerExecutorBlacklisted

    def on_SparkListenerExecutorUnblacklisted(self, n):
        ex = self.live_execs.get(n.get("executorId"))
        if ex:
            self._exec_exclusion(ex, False)
    on_SparkListenerExecutorUnexcluded = on_SparkListenerExecutorUnblacklisted

    def _node_excluded(self, host, excluded):
        for ex in self.live_execs.values():
            if ex.hostname() == host and ex.id != "driver":
                self._exec_exclusion(ex, excluded)

    def on_SparkListenerNodeBlacklisted(self, n):
        self._node_excluded(n.get("hostId"), True)
    on_SparkListenerNodeExcluded = on_SparkListenerNodeBlacklisted

    def on_SparkListenerNodeUnblacklisted(self, n):
        self._node_excluded(n.get("hostId"), False)
    on_SparkListenerNodeUnexcluded = on_SparkListenerNodeUnblacklisted

    def _set_stage_excluded(self, stage, eids):
        for eid in eids:
            stage.exec_summary(eid).excluded = True
        stage.excluded_execs |= set(eids)

    def on_SparkListenerExecutorBlacklistedForStage(self, n):
        sid, att, eid = int(n["stageId"]), int(n["stageAttemptId"]), n["executorId"]
        st = self.live_stages.get((sid, att))
        if st:
            self._set_stage_excluded(st, [eid])
        ex = self.live_execs.get(eid)
        if ex:
            ex.excluded_in_stages.add(sid)
    on_SparkListenerExecutorExcludedForStage = on_SparkListenerExecutorBlacklistedForStage

    def on_SparkListenerNodeBlacklistedForStage(self, n):
        sid, att, host = int(n["stageId"]), int(n["stageAttemptId"]), n["hostId"]
        st = self.live_stages.get((sid, att))
        if st:
            self._set_stage_excluded(st, [e.id for e in self.live_execs.values()
                                          if e.host == host and e.id != "driver"])
        for ex in self.live_execs.values():
            if ex.hostname() == host and ex.id != "driver":
                ex.excluded_in_stages.add(sid)
    on_SparkListenerNodeExcludedForStage = on_SparkListenerNodeBlacklistedForStage

    def get_or_create_stage(self, info):
        key = (info.stage_id, info.attempt)
        st = self.live_stages.get(key)
        if st is None:
            st = self.live_stages[key] = LiveStage(info)
        st.info = info
        return st

    def on_SparkListenerJobStart(self, ev):
        missing = [s for s in ev["infos"] if s.completion_time is None]
        num_tasks = sum(s.num_tasks for s in missing)
        last = sorted(ev["infos"], key=lambda s: s.stage_id)
        name = last[-1].name if last else ""
        props = ev["props"]
        desc = props.get("spark.job.description") if props is not None else None
        group = props.get("spark.jobGroup.id") if props is not None else None
        tags = props.get("spark.job.tags") if props is not None else None
        tags = sorted({t for t in tags.split(",") if t}) if tags is not None else []
        sql = props.get(SQL_ID_KEY) if props is not None else None
        job = LiveJob(ev["jid"], name, desc, ev["time"] if ev["time"] > 0 else None, ev["sids"], group, tags,
                      num_tasks, int(sql) if sql is not None else None)
        self.live_jobs[ev["jid"]] = job
        for info in ev["infos"]:
            st = self.get_or_create_stage(info)
            st.jobs.append(job)
            st.job_ids.add(ev["jid"])

    def on_SparkListenerJobEnd(self, ev):
        job = self.live_jobs.pop(ev["jid"], None)
        if job is None:
            return
        for key in list(self.live_stages):
            st = self.live_stages[key]
            if key[0] in job.stage_ids and st.status == "PENDING":
                st.status = "SKIPPED"
                job.skipped_stages.add(st.info.stage_id)
                job.skipped_tasks += st.info.num_tasks
                pool = self.pools.get(st.pool)
                if pool is not None:
                    pool[1].discard(st.info.stage_id)
                del self.live_stages[key]
                self.update(st, last=True)
        job.status = "SUCCEEDED" if ev["ok"] else "FAILED"
        job.completion = ev["time"] if ev["time"] > 0 else None
        self.update(job, last=True)

    def on_SparkListenerStageSubmitted(self, ev):
        st = self.get_or_create_stage(ev["info"])
        st.status = "ACTIVE"
        props = ev["props"]
        st.pool = (props or {}).get("spark.scheduler.pool") or DEFAULT_POOL
        if props is not None and props.get("spark.scheduler.pool") is None:
            st.pool = DEFAULT_POOL
        st.jobs = [j for j in self.live_jobs.values() if ev["info"].stage_id in j.stage_ids]
        st.job_ids = {j.jid for j in st.jobs}
        st.description = props.get("spark.job.description") if props is not None else None
        for j in st.jobs:
            j.completed_stages.discard(ev["info"].stage_id)
            j.active_stages += 1
        pool = self.pools.setdefault(st.pool, (st.pool, set()))
        pool[1].add(ev["info"].stage_id)
        for r in ev["info"].rdd_infos:
            if r.storage_level.is_valid() and r.id not in self.live_rdds:
                self.live_rdds[r.id] = LiveRDD(r, r.storage_level)

    def on_SparkListenerTaskStart(self, ev):
        info = ev["info"]
        task = LiveTask(info, ev["sid"], ev["att"], self.last_update_time)
        self.live_tasks[info.task_id] = task
        st = self.live_stages.get((ev["sid"], ev["att"]))
        if st is not None:
            if info.speculative:
                st.spec.active += 1
                st.spec.num += 1
                self.update(st.spec)
            st.active_tasks += 1
            st.first_launch = info.launch_time if st.first_launch is None else min(st.first_launch, info.launch_time)
            loc = dict(st.locality)
            if info.locality in loc:
                st.locality = [(k, v + 1 if k == info.locality else v) for k, v in st.locality]
            else:
                st.locality = st.locality + [(info.locality, 1)]
            st.active_per_exec[info.executor_id] = st.active_per_exec.get(info.executor_id, 0) + 1
            for j in st.jobs:
                j.active_tasks += 1
            st.saved_tasks += 1
            if st.saved_tasks > MAX_RETAINED_TASKS_PER_STAGE and not st.cleaning:
                st.cleaning = True
                self.cleanup_tasks(st)
        ex = self.live_execs.get(info.executor_id)
        if ex is not None:
            ex.active_tasks += 1
            ex.total_tasks += 1

    def on_SparkListenerTaskGettingResult(self, ev):
        pass

    def on_SparkListenerTaskEnd(self, ev):
        info = ev["info"]
        if info is None:
            return
        reason = ev["reason"]
        delta = None
        task = self.live_tasks.pop(info.task_id, None)
        if task is not None:
            task.info = info
            if reason.kind == "Success":
                err = None
            elif reason.kind == "TaskKilled":
                err = reason.reason
            else:
                err = reason.error_string()
            task.error = err
            delta = task.update_metrics(ev["tm"])
            self.update(task, last=True)
        k = reason.kind
        if k == "Success":
            cd, fd, kd, ad = 1, 0, 0, 1
        elif k in ("TaskKilled", "TaskCommitDenied"):
            cd, fd, kd, ad = 0, 0, 1, 1
        elif k == "Resubmitted":
            cd, fd, kd, ad = 0, 1, 0, 0
        else:
            cd, fd, kd, ad = 0, 1, 0, 1
        st = self.live_stages.get((ev["sid"], ev["att"]))
        if st is not None:
            if delta is not None:
                st.metrics = add_metrics(st.metrics, delta)
            st.active_tasks -= ad
            st.completed_tasks += cd
            if cd > 0:
                st.completed_indices.add(info.index)
            st.failed_tasks += fd
            st.killed_tasks += kd
            if kd > 0:
                st.killed_summary = killed_summary(reason, st.killed_summary)
            st.active_per_exec[info.executor_id] = st.active_per_exec.get(info.executor_id, 0) - ad
            st.peak.update_peaks(ev["em"])
            st.exec_summary(info.executor_id).peak.update_peaks(ev["em"])
            remove = st.active_tasks == 0 and st.status in ("COMPLETE", "FAILED")
            if remove:
                self.update(st, last=True)
            task_index = (ev["sid"] << 32) | (info.index & 0xFFFFFFFF)
            for j in st.jobs:
                j.active_tasks -= ad
                j.completed_tasks += cd
                if cd > 0:
                    j.completed_indices.add(task_index)
                j.failed_tasks += fd
                j.killed_tasks += kd
                if kd > 0:
                    j.killed_summary = killed_summary(reason, j.killed_summary)
                if remove:
                    self.update(j)
            es = st.exec_summary(info.executor_id)
            if k != "Resubmitted":
                es.task_time += info.duration
            es.succeeded += cd
            es.failed += fd
            es.killed += kd
            if delta is not None:
                es.metrics = add_metrics(es.metrics, delta)
            if st.active_per_exec.get(info.executor_id, 0) == 0:
                self.update(es)
            if info.speculative:
                st.spec.active -= ad
                st.spec.completed += cd
                st.spec.failed += fd
                st.spec.killed += kd
                self.update(st.spec)
            if not st.cleaning and st.saved_tasks > MAX_RETAINED_TASKS_PER_STAGE:
                st.cleaning = True
                self.cleanup_tasks(st)
            if remove:
                self.live_stages.pop((ev["sid"], ev["att"]), None)
        ex = self.live_execs.get(info.executor_id)
        if ex is not None:
            ex.active_tasks -= ad
            ex.completed_tasks += cd
            ex.failed_tasks += fd
            ex.peak.update_peaks(ev["em"])
            if k != "Resubmitted":
                ex.total_duration += info.duration
                tm = ev["tm"]
                if tm is not None:
                    ex.total_gc += tm[TM_INDEX["jvmGcTime"]]
                    ex.total_input += tm[TM_INDEX["inputBytesRead"]]
                    ex.total_shuffle_read += tm[TM_INDEX["shuffleLocalBytesRead"]] + tm[TM_INDEX["shuffleRemoteBytesRead"]]
                    ex.total_shuffle_write += tm[TM_INDEX["shuffleBytesWritten"]]
            if ex.active_tasks == 0:
                self.update(ex)

    def on_SparkListenerStageCompleted(self, ev):
        info = ev["info"]
        key = (info.stage_id, info.attempt)
        st = self.live_stages.get(key)
        if st is not None:
            st.info = info
            for es in list(st.exec_summaries.values()):
                self.update(es)
            if info.failure_reason is not None:
                st.status = "FAILED"
            elif info.submission_time is not None:
                st.status = "COMPLETE"
            else:
                st.status = "SKIPPED"
            for j in st.jobs:
                if st.status == "COMPLETE":
                    j.completed_stages.add(info.stage_id)
                elif st.status == "SKIPPED":
                    j.skipped_stages.add(info.stage_id)
                    j.skipped_tasks += info.num_tasks
                else:
                    j.failed_stages += 1
                j.active_stages -= 1
            pool = self.pools.get(st.pool)
            if pool is not None:
                pool[1].discard(info.stage_id)
            for eid in st.excluded_execs:
                ex = self.live_execs.get(eid)
                if ex is not None:
                    ex.excluded_in_stages.discard(info.stage_id)
            remove = st.active_tasks == 0
            self.update(st, last=remove)
            if remove:
                del self.live_stages[key]
        self.dead_execs = {k: v for k, v in self.dead_execs.items() if self._exec_active_for_live_stages(v)}

    def on_SparkListenerBlockManagerAdded(self, ev):
        bm = ev["bm"]
        ex = self.get_or_create_exec(bm[0], ev["time"])
        ex.host_port = "%s:%d" % (bm[1], bm[2])
        if ev["on"] is not None:
            ex.total_on_heap = ev["on"]
            ex.total_off_heap = ev["off"]
            ex.used_on_heap = 0
            ex.used_off_heap = 0
        ex.active = True
        ex.max_memory = ev["max"]

    def on_SparkListenerUnpersistRDD(self, ev):
        rdd = self.live_rdds.pop(ev["rdd"], None)
        if rdd is not None:
            for part in rdd.partitions.values():
                for eid in part.executors:
                    ex = self.live_execs.get(eid)
                    if ex is not None:
                        ex.rdd_blocks -= 1
            for eid, dist in rdd.distributions.items():
                ex = self.live_execs.get(eid)
                if ex is not None:
                    if ex.has_memory_info():
                        if rdd.level.use_off_heap:
                            ex.used_off_heap = _max0(ex.used_off_heap, -dist.off_heap)
                        else:
                            ex.used_on_heap = _max0(ex.used_on_heap, -dist.on_heap)
                    ex.memory_used = _max0(ex.memory_used, -dist.memory_used)
                    ex.disk_used = _max0(ex.disk_used, -dist.disk_used)
        self.store.delete("rdd", ev["rdd"])

    def on_SparkListenerExecutorMetricsUpdate(self, ev):
        for tid, sid, att, ups in ev["accs"]:
            task = self.live_tasks.get(tid)
            if task is None:
                continue
            m = metrics_from_accums(ups)
            delta = task.update_metrics(m)
            st = self.live_stages.get((sid, att))
            if st is not None:
                st.metrics = add_metrics(st.metrics, delta)
                es = st.exec_summary(ev["id"])
                es.metrics = add_metrics(es.metrics, delta)
        for key, peaks in ev["execs"]:
            ex = self.live_execs.get(ev["id"])
            if ex is not None and ex.peak.update_peaks(peaks):
                self.update(ex)
            self._stage_peaks(key[0], key[1], ev["id"], peaks)

    def on_SparkListenerStageExecutorMetrics(self, ev):
        ex = self.live_execs.get(ev["id"]) or self.dead_execs.get(ev["id"])
        if ex is not None and ex.peak.update_peaks(ev["em"]):
            self.update(ex)
        self._stage_peaks(ev["sid"], ev["att"], ev["id"], ev["em"])

    def _stage_peaks(self, sid, att, eid, em):
        st = self.live_stages.get((sid, att))
        if st is not None:
            if st.peak.update_peaks(em):
                self.update(st)
            es = st.exec_summary(eid)
            if es.peak.update_peaks(em):
                self.update(es)

    def on_SparkListenerBlockUpdated(self, ev):
        block = ev["block"]
        if block.startswith("rdd_"):
            parts = block.split("_")
            if len(parts) == 3 and parts[1].isdigit() and parts[2].isdigit():
                self._update_rdd_block(ev, int(parts[1]))
        elif block.startswith("broadcast_"):
            ex = self.live_execs.get(ev["bm"][0])
            if ex is not None:
                lv = ev["level"]
                dd = ev["disk"] * (1 if lv.use_disk else -1)
                md = ev["mem"] * (1 if lv.use_memory else -1)
                self._exec_mem_disk(ex, lv, md, dd)
        elif block.startswith("input-"):
            pass  # stream blocks are not part of the REST API

    def _exec_mem_disk(self, ex, lv, md, dd):
        if ex.has_memory_info():
            if lv.use_off_heap:
                ex.used_off_heap = _max0(ex.used_off_heap, md)
            else:
                ex.used_on_heap = _max0(ex.used_on_heap, md)
        ex.memory_used = _max0(ex.memory_used, md)
        ex.disk_used = _max0(ex.disk_used, dd)

    def _update_rdd_block(self, ev, rdd_id):
        eid = ev["bm"][0]
        lv = ev["level"]
        dd = ev["disk"] * (1 if lv.use_disk else -1)
        md = ev["mem"] * (1 if lv.use_memory else -1)
        ex = self.live_execs.get(eid)
        rbd = 0
        if ex is not None:
            self._exec_mem_disk(ex, lv, md, dd)
        rdd = self.live_rdds.get(rdd_id)
        if rdd is not None:
            part = rdd.partition(ev["block"])
            if lv.is_valid():
                cur = part.executors
                if eid in cur:
                    execs = cur
                else:
                    rbd = 1
                    execs = cur + [eid]
            else:
                rbd = -1
                execs = [e for e in part.executors if e != eid]
            if execs:
                part.update(execs, _max0(part.value["memoryUsed"], md), _max0(part.value["diskUsed"], dd))
            else:
                rdd.remove_partition(ev["block"])
            if ex is not None:
                if ex.rdd_blocks + rbd > 0:
                    dist = rdd.distribution(ex)
                    dist.memory_used = _max0(dist.memory_used, md)
                    dist.disk_used = _max0(dist.disk_used, dd)
                    if ex.has_memory_info():
                        if lv.use_off_heap:
                            dist.off_heap = _max0(dist.off_heap, md)
                        else:
                            dist.on_heap = _max0(dist.on_heap, md)
                    dist.last = None
                else:
                    rdd.distributions.pop(ex.id, None)
                for other in self.live_rdds.values():
                    if other.info.id != rdd_id and ex.id in other.distributions:
                        other.distributions[ex.id].last = None
                        self.update(other)
            rdd.memory_used = _max0(rdd.memory_used, md)
            rdd.disk_used = _max0(rdd.disk_used, dd)
            self.update(rdd)
        if ex is not None:
            ex.rdd_blocks += rbd

    # ------------------------------------------------------------ retention

    @staticmethod
    def _to_remove(size, retained):
        return max(retained // 10, size - retained) if size > retained else 0

    def cleanup_executors(self, count):
        dead = count - self.active_exec_count
        if dead > MAX_RETAINED_DEAD_EXECUTORS:
            n = self._to_remove(dead, MAX_RETAINED_DEAD_EXECUTORS)
            inactive = sorted([e for e in self.store.values("executor") if not e["info"]["isActive"]],
                              key=lambda e: J.java_str_key(e["info"]["id"]))
            for e in inactive[:n]:
                self.store.delete("executor", e["info"]["id"])

    def cleanup_jobs(self, count):
        n = self._to_remove(count, MAX_RETAINED_JOBS)
        if n <= 0:
            return
        jobs = sorted(self.store.values("job"), key=lambda j: (j["completion_ms"], j["info"]["jobId"]))
        jobs = [j for j in jobs if j["completion_ms"] >= 0 and j["info"]["status"] not in ("RUNNING", "UNKNOWN")]
        for j in jobs[:n]:
            self.store.delete("job", j["info"]["jobId"])

    def cleanup_stages(self, count):
        n = self._to_remove(count, MAX_RETAINED_STAGES)
        if n <= 0:
            return
        cands = [s for s in self.store.values("stage") if s["info"]["status"] not in ("ACTIVE", "PENDING")]
        cands.sort(key=lambda s: s["completion_ms"])
        keys = [(s["info"]["stageId"], s["info"]["attemptId"]) for s in cands[:n]]
        for k in keys:
            self.store.delete("stage", k)
        ks = set(keys)
        for k, v in list(self.store.kind("exec_stage").items()):
            if v["stage"] in ks:
                self.store.delete("exec_stage", k)
        for k, v in list(self.store.kind("task").items()):
            if v["stage"] in ks:
                self.store.delete("task", k)

    def cleanup_tasks(self, st):
        n = self._to_remove(st.saved_tasks, MAX_RETAINED_TASKS_PER_STAGE)
        if n > 0:
            key = (st.info.stage_id, st.info.attempt)
            tasks = [t for t in self.store.values("task") if t["stage"] == key]
            tasks.sort(key=lambda t: (t["launchTime"] + t["duration"], t["taskId"]))
            for t in tasks[:n]:
                self.store.delete("task", t["taskId"])
            st.saved_tasks -= len(tasks[:n])
        st.cleaning = False


ACC_TO_FIELD = {
    "internal.metrics.executorDeserializeTime": "executorDeserializeTime",
    "internal.metrics.executorDeserializeCpuTime": "executorDeserializeCpuTime",
    "internal.metrics.executorRunTime": "executorRunTime",
    "internal.metrics.executorCpuTime": "executorCpuTime",
    "internal.metrics.resultSize": "resultSize",
    "internal.metrics.jvmGCTime": "jvmGcTime",
    "internal.metrics.resultSerializationTime": "resultSerializationTime",
    "internal.metrics.memoryBytesSpilled": "memoryBytesSpilled",
    "internal.metrics.diskBytesSpilled": "diskBytesSpilled",
    "internal.metrics.peakExecutionMemory": "peakExecutionMemory",
    "internal.metrics.input.bytesRead": "inputBytesRead",
    "internal.metrics.input.recordsRead": "inputRecordsRead",
    "internal.metrics.output.bytesWritten": "outputBytesWritten",
    "internal.metrics.output.recordsWritten": "outputRecordsWritten",
    "internal.metrics.shuffle.read.remoteBlocksFetched": "shuffleRemoteBlocksFetched",
    "internal.metrics.shuffle.read.localBlocksFetched": "shuffleLocalBlocksFetched",
    "internal.metrics.shuffle.read.fetchWaitTime": "shuffleFetchWaitTime",
    "internal.metrics.shuffle.read.remoteBytesRead": "shuffleRemoteBytesRead",
    "internal.metrics.shuffle.read.remoteBytesReadToDisk": "shuffleRemoteBytesReadToDisk",
    "internal.metrics.shuffle.read.localBytesRead": "shuffleLocalBytesRead",
    "internal.metrics.shuffle.read.recordsRead": "shuffleRecordsRead",
    "internal.metrics.shuffle.read.remoteReqsDuration": "shuffleRemoteReqsDuration",
    "internal.metrics.shuffle.write.bytesWritten": "shuffleBytesWritten",
    "internal.metrics.shuffle.write.writeTime": "shuffleWriteTime",
    "internal.metrics.shuffle.write.recordsWritten": "shuffleRecordsWritten",
}


def metrics_from_accums(ups):
    """TaskMetrics.fromAccumulatorInfos: metric values from internal accumulator updates."""
    m = zero_metrics(0)
    for a in ups:
        f = ACC_TO_FIELD.get(a.name)
        if f is not None and isinstance(a.update, int):
            m[TM_INDEX[f]] = a.update
    return m
