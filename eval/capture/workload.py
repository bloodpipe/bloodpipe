"""PySpark workload for the Bloodpipe utility evaluation cases.

Runs inside a pinned Spark container (see eval/capture/capture.sh). Every case
runs the same core workload, W, and injects at most one known cause on top:

  prepare    write a deterministic Parquet dataset (setup job).
  aggregate  read it, repartition by key with no map-side combine, hash each
             row twenty times, then aggregate per key.
  sort       read it and sort globally into the no-op sink.

Injected causes, one per case, are selected by flags. Ground truth is recorded
by the driver, never by reading the event log: the driver's own job groups and
statusTracker, and the driver's live status store through its REST API
(spark.ui.enabled=true on the loopback interface), which is fed by the
listener bus in memory, not by the event log file.
"""

import argparse
import glob
import json
import os
import sys
import time
import urllib.request


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--case", required=True)
    p.add_argument("--event-dir", required=True)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--master", default="local[4,2]")
    p.add_argument("--rows", type=int, default=2_000_000)
    p.add_argument("--skew", action="store_true")
    p.add_argument("--extra-shuffle", action="store_true")
    p.add_argument("--sleep-ms", type=int, default=0)
    p.add_argument("--memory-fraction", default=None)
    p.add_argument("--retry", action="store_true")
    p.add_argument("--speculation", action="store_true")
    return p.parse_args()


A = parse_args()
OUT = A.out_dir
os.makedirs(os.path.join(OUT, "driver-api"), exist_ok=True)
OUTCOMES = os.path.join(OUT, "outcomes.jsonl")


def now_ms():
    return int(time.time() * 1000)


def record(obj):
    with open(OUTCOMES, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, sort_keys=True) + "\n")


def write_json(name, obj):
    with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1, sort_keys=True)
        f.write("\n")


from pyspark import TaskContext  # noqa: E402
from pyspark.sql import SparkSession  # noqa: E402
from pyspark.sql import functions as F  # noqa: E402

if not os.path.isdir(A.event_dir):
    sys.exit("event log directory does not exist: " + A.event_dir)

CONF = {
    "spark.eventLog.enabled": "true",
    "spark.eventLog.dir": "file://" + A.event_dir,
    "spark.eventLog.compress": "false",
    "spark.eventLog.rolling.enabled": "false",
    "spark.app.name": "bloodpipe-eval",
    "spark.master": A.master,
    "spark.driver.host": "spark-fixture",
    "spark.ui.enabled": "true",
    "spark.ui.port": "4040",
    "spark.ui.retainedTasks": "1000000",
    "spark.sql.shuffle.partitions": "8",
    "spark.sql.adaptive.enabled": "false",
    "spark.sql.session.timeZone": "UTC",
    "spark.scheduler.mode": "FIFO",
    "spark.local.dir": "/tmp/spark-local",
}
if A.memory_fraction is not None:
    CONF["spark.memory.fraction"] = A.memory_fraction
if A.speculation:
    CONF.update({
        "spark.speculation": "true",
        "spark.speculation.interval": "200ms",
        "spark.speculation.multiplier": "1.5",
        "spark.speculation.quantile": "0.5",
        "spark.speculation.minTaskRuntime": "500ms",
        "spark.executor.memory": "512m",
        "spark.executor.cores": "2",
        "spark.cores.max": "4",
    })

builder = SparkSession.builder
for k, v in CONF.items():
    builder = builder.config(k, v)
spark = builder.getOrCreate()
sc = spark.sparkContext
jvm = sc._jvm

PARTITIONS = 8
HOT_KEY = 0
# Spark's HashPartitioning: pmod(Murmur3Hash(long key, seed 42), partitions).
# Computed in the driver JVM without running a job.
HOT_PARTITION = None
if A.skew:
    _h = jvm.org.apache.spark.unsafe.hash.Murmur3_x86_32.hashLong(HOT_KEY, 42)
    HOT_PARTITION = ((_h % PARTITIONS) + PARTITIONS) % PARTITIONS

construction = {
    "case": A.case,
    "spark_version": spark.version,
    "app_id": sc.applicationId,
    "master": A.master,
    "rows": A.rows,
    "skew": A.skew,
    "hot_key": HOT_KEY if A.skew else None,
    "hot_partition_index": HOT_PARTITION if A.skew else None,
    "extra_shuffle": A.extra_shuffle,
    "driver_sleep_ms": A.sleep_ms,
    "retry": A.retry,
    "speculation": A.speculation,
    "settings": {k: sc.getConf().get(k) for k in sorted(CONF) if k != "spark.eventLog.dir"},
    "driver_memory": sc.getConf().get("spark.driver.memory", "1g"),
}

seq = [0]


def run_action(group, fn):
    seq[0] += 1
    sc.setJobGroup(group, group)
    start = now_ms()
    record({"seq": seq[0], "group": group, "event": "started", "driver_ms": start})
    status = "succeeded"
    err = None
    try:
        fn()
    except Exception as e:  # noqa: BLE001 - the outcome is what we record
        status, err = "failed", type(e).__name__
    record({"seq": seq[0], "group": group, "event": "finished", "status": status,
            "driver_ms": now_ms(), "error_class": err})
    sc.setLocalProperty("spark.jobGroup.id", None)
    sc.setLocalProperty("spark.job.description", None)


DATA = "file:///tmp/eval-data"


def prepare():
    df = spark.range(0, A.rows, 1, PARTITIONS)
    if A.skew:
        k = F.when(F.col("id") % 10 < 8, F.lit(HOT_KEY).cast("long")).otherwise(F.col("id") % 1000)
    else:
        k = F.col("id") % 1000
    df = df.withColumn("k", k).withColumn("v", (F.col("id") * 7919) % 1000003)
    df.write.mode("overwrite").parquet(DATA)


def aggregate():
    df = spark.read.parquet(DATA)
    aggs = []
    if A.extra_shuffle:
        # Two adjacent repartitions collapse into one in the optimiser, so the
        # extra exchange carries a column that is used later and cannot be
        # pruned (spark_partition_id is nondeterministic).
        df = df.repartition(PARTITIONS, "id").withColumn("p", F.spark_partition_id())
        aggs.append(F.max("p").alias("p"))
    # Twenty chained hashes per row, so per-row work, not task overhead,
    # dominates task time and a hot partition is visible on an idle machine.
    h = F.col("id").cast("string")
    for _ in range(20):
        h = F.sha2(h, 256)
    out = (df.repartition(PARTITIONS, "k")
             .withColumn("h", h)
             .groupBy("k")
             .agg(F.count("*").alias("n"), F.sum(F.crc32("h")).alias("c"), *aggs))
    out.collect()


def sort():
    spark.read.parquet(DATA).orderBy("v").write.format("noop").mode("overwrite").save()


run_action("prepare", prepare)
run_action("aggregate", aggregate)
if A.sleep_ms:
    record({"event": "driver-sleep", "ms": A.sleep_ms, "driver_ms": now_ms()})
    time.sleep(A.sleep_ms / 1000.0)
    record({"event": "driver-sleep-end", "driver_ms": now_ms()})
run_action("sort", sort)

if A.retry:
    def flaky():
        def fn(it):
            tc = TaskContext.get()
            if tc.partitionId() == 3 and tc.attemptNumber() == 0:
                raise RuntimeError("injected failure on the first attempt of partition 3")
            return it
        sc.parallelize(range(80), 8).mapPartitions(fn).count()

    run_action("flaky-task", flaky)

    reuse = sc.parallelize(range(200_000), 8).map(lambda x: (x % 100, 1)).reduceByKey(lambda a, b: a + b, 8)
    run_action("reuse-first", reuse.count)
    removed = 0
    for path in glob.glob("/tmp/spark-local/*/*/shuffle_*"):
        os.remove(path)
        removed += 1
    construction["shuffle_files_removed_before_reuse_second"] = removed
    run_action("reuse-second", reuse.count)

if A.speculation:
    def straggler():
        def fn(it):
            tc = TaskContext.get()
            if tc.partitionId() == 0 and tc.attemptNumber() == 0:
                time.sleep(12)
            else:
                time.sleep(1)
            return it
        sc.parallelize(range(80), 8).mapPartitions(fn).count()

    run_action("straggler", straggler)


def collect_groups():
    tracker = sc.statusTracker()
    groups = sorted(set(json.loads(l)["group"] for l in open(OUTCOMES, encoding="utf-8") if '"group"' in l))
    for _ in range(200):
        out, pending = {}, False
        for g in groups:
            entries = []
            for j in sorted(tracker.getJobIdsForGroup(g)):
                info = tracker.getJobInfo(j)
                st = info.status if info is not None else "UNKNOWN"
                if st in ("RUNNING", "UNKNOWN"):
                    pending = True
                entries.append({"job_id": j, "status": st,
                                "stage_ids": sorted(info.stageIds) if info is not None else []})
            out[g] = entries
        if not pending:
            return out
        time.sleep(0.1)
    return out


def api(path):
    base = sc.uiWebUrl.rstrip("/")
    with urllib.request.urlopen(base + "/api/v1/applications/" + sc.applicationId + path, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


groups = collect_groups()
# The live status store is fed asynchronously by the listener bus; wait until
# every stage attempt it knows about is terminal and the counts are stable.
snapshot = None
for _ in range(100):
    time.sleep(0.5)
    stages = api("/stages?details=true")
    jobs = api("/jobs")
    # A killed speculative original stays RUNNING until its executor reports
    # back, which can be after the job has finished.
    if all(s["status"] not in ("ACTIVE", "PENDING") for s in stages) and \
            all(j["status"] != "RUNNING" for j in jobs) and \
            all(t["status"] != "RUNNING" for s in stages for t in (s.get("tasks") or {}).values()):
        key = json.dumps([stages, jobs], sort_keys=True)
        if snapshot == key:
            break
        snapshot = key
with open(os.path.join(OUT, "driver-api", "stages.json"), "w", encoding="utf-8") as f:
    json.dump(stages, f)
with open(os.path.join(OUT, "driver-api", "jobs.json"), "w", encoding="utf-8") as f:
    json.dump(jobs, f)

write_json("construction.json", construction)
write_json("groups.json", groups)
spark.stop()
record({"event": "session-stopped", "driver_ms": now_ms()})
