"""Deterministic PySpark workload for Bloodpipe fixture captures.

Runs inside a pinned Spark container (see capture.sh). The event log settings
arrive as command-line arguments and are applied to the session builder before
the session exists. Expected result rows and job outcomes are recorded by the
driver itself, never derived from the event log.
"""

import argparse
import json
import os
import sys
import threading
import time


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--event-dir", required=True)
    p.add_argument("--expected-dir", required=True)
    p.add_argument("--compress", choices=["true", "false"], required=True)
    p.add_argument("--codec", required=True)
    p.add_argument("--rolling", choices=["true", "false"], required=True)
    p.add_argument("--max-file-size", required=True)
    p.add_argument("--scale", type=int, default=1)
    p.add_argument("--abrupt", action="store_true")
    p.add_argument("--zstd-level", help="spark.io.compression.zstd.level, when set")
    return p.parse_args()


ARGS = parse_args()
EXPECTED = ARGS.expected_dir
OUTCOMES_PATH = os.path.join(EXPECTED, "outcomes.jsonl")


def now_ms():
    return int(time.time() * 1000)


def append_outcome(record):
    line = json.dumps(record, sort_keys=True)
    with open(OUTCOMES_PATH, "a", encoding="utf-8") as f:
        f.write(line + "\n")
        f.flush()
        os.fsync(f.fileno())


def write_json(name, obj):
    path = os.path.join(EXPECTED, name)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, sort_keys=True)
        f.write("\n")


from pyspark import InheritableThread  # noqa: E402
from pyspark.sql import SparkSession  # noqa: E402
from pyspark.sql import functions as F  # noqa: E402

# The event log directory is pre-created by the container script; Spark
# refuses to start if it is missing.
if not os.path.isdir(ARGS.event_dir):
    sys.exit("event log directory does not exist: " + ARGS.event_dir)

EVENT_LOG_CONF = {
    "spark.eventLog.enabled": "true",
    "spark.eventLog.dir": "file://" + ARGS.event_dir,
    "spark.eventLog.compress": ARGS.compress,
    "spark.eventLog.compression.codec": ARGS.codec,
    "spark.eventLog.rolling.enabled": ARGS.rolling,
    "spark.eventLog.rolling.maxFileSize": ARGS.max_file_size,
}
OTHER_CONF = {
    "spark.app.name": "bloodpipe-fixture",
    "spark.master": "local[4,2]",
    "spark.driver.host": "spark-fixture",
    "spark.ui.enabled": "false",
    "spark.sql.shuffle.partitions": "16",
    "spark.sql.session.timeZone": "UTC",
    "spark.scheduler.mode": "FIFO",
}
if ARGS.zstd_level:
    OTHER_CONF["spark.io.compression.zstd.level"] = ARGS.zstd_level

builder = SparkSession.builder
for k, v in {**EVENT_LOG_CONF, **OTHER_CONF}.items():
    builder = builder.config(k, v)
spark = builder.getOrCreate()
sc = spark.sparkContext
jvm = sc._jvm

runtime = {
    "spark_version": spark.version,
    "java_version": jvm.java.lang.System.getProperty("java.version"),
    "java_vendor": jvm.java.lang.System.getProperty("java.vendor"),
    "java_runtime_version": jvm.java.lang.System.getProperty("java.runtime.version"),
    "scala_version": jvm.scala.util.Properties.versionNumberString(),
    "python_version": sys.version.split()[0],
    "app_id": sc.applicationId,
    "master": sc.master,
    "event_log_conf_effective": {k: sc.getConf().get(k) for k in EVENT_LOG_CONF},
    "other_conf_effective": {k: sc.getConf().get(k) for k in OTHER_CONF},
    "scale": ARGS.scale,
    "abrupt": ARGS.abrupt,
}
write_json("runtime.json", runtime)

results = {}
seq = [0]


def run_action(group, description, fn):
    """Run one action under its own job group and record the driver's view."""
    seq[0] += 1
    n = seq[0]
    sc.setJobGroup(group, description)
    start = now_ms()
    append_outcome({"seq": n, "group": group, "event": "started", "driver_ms": start})
    try:
        rows = fn()
        end = now_ms()
        results[group] = rows
        append_outcome({
            "seq": n, "group": group, "event": "finished", "status": "succeeded",
            "driver_ms": end, "row_count": len(rows),
        })
        return rows
    except Exception as e:  # noqa: BLE001 - recording the failure is the point
        end = now_ms()
        msg = str(e)
        cause = "ZeroDivisionError" if "ZeroDivisionError" in msg else None
        append_outcome({
            "seq": n, "group": group, "event": "finished", "status": "failed",
            "driver_ms": end, "error_class": type(e).__name__, "root_cause": cause,
        })
        return None
    finally:
        sc.setLocalProperty("spark.jobGroup.id", None)
        sc.setLocalProperty("spark.job.description", None)


def rows_of(df):
    return [list(r) for r in df.collect()]


# 1. Deterministic range, repartition, and aggregate.
def range_agg():
    df = spark.range(0, 200_000, 1, 8)
    out = (df.repartition(16, F.col("id") % 16)
             .groupBy((F.col("id") % 97).alias("k"))
             .agg(F.count("*").alias("n"), F.sum("id").alias("s"),
                  F.min("id").alias("lo"), F.max("id").alias("hi"))
             .orderBy("k"))
    return rows_of(out)


run_action("range-agg", "range, repartition and aggregate", range_agg)


# 2. Skewed key distribution: 90 per cent of rows share key 0.
def skewed_df():
    df = spark.range(0, 1_000_000, 1, 8)
    k = F.when(F.col("id") % 100 < 90, F.lit(0)).otherwise(F.col("id") % 50)
    return df.withColumn("k", k).repartition(8, "k")


def skew_agg():
    out = (skewed_df()
           .withColumn("h", F.sha2(F.col("id").cast("string"), 256))
           .groupBy("k")
           .agg(F.count("*").alias("n"), F.sum("id").alias("s"),
                F.countDistinct("h").alias("distinct_h"))
           .orderBy("k"))
    return rows_of(out)


def skew_partitions():
    out = (skewed_df()
           .groupBy(F.spark_partition_id().alias("partition"))
           .count()
           .orderBy("partition"))
    return rows_of(out)


run_action("skew-agg", "skewed key aggregate", skew_agg)
run_action("skew-partitions", "rows per partition after skewed repartition", skew_partitions)


# 3. Materialise: write, then read back.
MATERIALISE_PATH = "file:///tmp/bloodpipe-materialise"


def materialise_write():
    df = spark.range(0, 100_000, 1, 4).withColumn("bucket", F.col("id") % 10)
    df.write.mode("overwrite").parquet(MATERIALISE_PATH)
    return []


def materialise_read():
    df = spark.read.parquet(MATERIALISE_PATH)
    out = df.groupBy("bucket").agg(F.count("*").alias("n"), F.sum("id").alias("s")).orderBy("bucket")
    return rows_of(out)


run_action("materialise-write", "write parquet", materialise_write)
run_action("materialise-read", "read parquet back and aggregate", materialise_read)


# 4. Overlapping jobs: two threads submit slow jobs at the same moment.
overlap_windows = {}
barrier = threading.Barrier(2)


def slow_job(group, offset):
    def fn():
        rdd = sc.parallelize(range(offset, offset + 40), 4)
        return sorted([[x] for x in rdd.map(lambda x: (time.sleep(0.15), x * x)[1]).collect()])

    def body():
        barrier.wait()
        start = now_ms()
        run_action(group, "overlapping slow job", fn)
        overlap_windows[group] = (start, now_ms())

    return body


threads = [InheritableThread(target=slow_job("overlap-a", 0)),
           InheritableThread(target=slow_job("overlap-b", 1000))]
for t in threads:
    t.start()
for t in threads:
    t.join()
(a0, a1), (b0, b1) = overlap_windows["overlap-a"], overlap_windows["overlap-b"]
overlapped = a0 < b1 and b0 < a1
if not overlapped:
    sys.exit("overlap jobs did not overlap in driver time; capture rejected")


# 5. Controlled failure: element 5 always raises, so both attempts fail.
def failing_job():
    rdd = sc.parallelize(range(8), 4)
    return [[x] for x in rdd.map(lambda x: 1 // (x - 5)).collect()]


run_action("controlled-failure", "deliberate ZeroDivisionError", failing_job)


# 6. Bulk jobs: enough task events to give rolling logs several segments.
def bulk(i):
    def fn():
        df = spark.range(0, 64_000, 1, 64)
        out = df.groupBy(((F.col("id") + i) % 13).alias("k")).count().orderBy("k")
        return rows_of(out)
    return fn


for i in range(ARGS.scale):
    run_action("bulk-%03d" % i, "bulk job %d" % i, bulk(i))

if ARGS.abrupt:
    # Signal the container script, then start a long job that it kills.
    with open(os.path.join(EXPECTED, "kill-point"), "w") as f:
        f.write("ready\n")
    # Many short tasks, so task events stream into the log between the
    # stage-level flushes and the kill can land inside a record or frame.
    def endless():
        rdd = sc.parallelize(range(20_000), 20_000)
        return [[x] for x in rdd.map(lambda x: (time.sleep(0.002), x)[1]).collect()]
    seq[0] += 1
    sc.setJobGroup("killed-in-flight", "long job killed mid-run")
    append_outcome({"seq": seq[0], "group": "killed-in-flight", "event": "started", "driver_ms": now_ms()})
    try:
        endless()
    except BaseException:  # noqa: BLE001
        # The JVM was killed under us; the gateway error is not a job outcome.
        os._exit(3)
    sys.exit("abrupt mode: the driver should have been killed before this point")


# Driver-side status for every job group, collected before the session stops.
def collect_job_status():
    tracker = sc.statusTracker()
    groups = sorted(set(json.loads(l)["group"] for l in open(OUTCOMES_PATH, encoding="utf-8")))
    for _ in range(100):
        status = {}
        pending = False
        for g in groups:
            ids = sorted(tracker.getJobIdsForGroup(g))
            entries = []
            for j in ids:
                info = tracker.getJobInfo(j)
                st = info.status if info is not None else "UNKNOWN"
                if st in ("RUNNING", "UNKNOWN"):
                    pending = True
                entries.append({"job_id": j, "status": st})
            status[g] = entries
        if not pending:
            return status
        time.sleep(0.1)
    return status


job_status = collect_job_status()
write_json("results.json", results)
write_json("job-status.json", {
    "source": "SparkContext.statusTracker on the driver, keyed by job group",
    "groups": job_status,
    "overlap": {"overlap-a": list(overlap_windows["overlap-a"]),
                "overlap-b": list(overlap_windows["overlap-b"]),
                "overlapped": overlapped},
})
spark.stop()
append_outcome({"seq": seq[0] + 1, "group": "session", "event": "stopped", "driver_ms": now_ms()})
