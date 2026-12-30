"""Publish one captured evaluation case and distil its ground truth.

Called by capture.sh on the host after the container exits. Reads only what
the driver recorded (construction.json, groups.json, outcomes.jsonl and the
driver's live REST snapshots under driver-api/). It never opens the event log
except to copy it and to hash it.

Writes DEST/ containing:

  events/            the event log exactly as Spark wrote it.
  ground-truth.json  construction facts, driver job and stage records, and
                     facts derived from them with the brief's section 11 rules.
  MANIFEST.json      image, configuration, files and digests.
"""

import argparse
import datetime
import hashlib
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))
import facts as F  # noqa: E402


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rest_ms(text):
    if text is None:
        return None
    dt = datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%S.%fGMT")
    return int(dt.replace(tzinfo=datetime.timezone.utc).timestamp() * 1000)


def distil_stages(stages):
    out = []
    for s in stages:
        tasks = []
        for t in (s.get("tasks") or {}).values():
            tasks.append({
                "task_id": t["taskId"], "index": t["index"], "attempt": t["attempt"],
                "status": t["status"], "duration_ms": t.get("duration"),
                "launch_ms": rest_ms(t.get("launchTime")),
                "speculative": t.get("speculative", False),
                "host": t.get("host"),
            })
        tasks.sort(key=lambda t: t["task_id"])
        sub, comp = rest_ms(s.get("submissionTime")), rest_ms(s.get("completionTime"))
        out.append({
            "stage_id": s["stageId"], "attempt_id": s["attemptId"], "status": s["status"],
            "submission_ms": sub, "completion_ms": comp,
            "duration_ms": (comp - sub) if sub is not None and comp is not None else None,
            "num_tasks": s["numTasks"],
            "input_bytes": s["inputBytes"], "shuffle_read_bytes": s["shuffleReadBytes"],
            "shuffle_write_bytes": s["shuffleWriteBytes"],
            "disk_spill_bytes": s["diskBytesSpilled"], "memory_spill_bytes": s["memoryBytesSpilled"],
            "executor_run_ms": s["executorRunTime"],
            "tasks": tasks,
        })
    out.sort(key=lambda s: (s["stage_id"], s["attempt_id"]))
    return out


def main():
    p = argparse.ArgumentParser()
    for name in ["stage", "dest", "version", "case", "image-tag", "image-digest",
                 "driver-memory", "mode", "flags"]:
        p.add_argument("--" + name, required=True)
    a = p.parse_args()

    stage = a.stage
    src_events = os.path.join(stage, "events")
    names = sorted(n for n in os.listdir(src_events) if not n.startswith("."))
    if len(names) != 1 or names[0].endswith(".inprogress"):
        sys.exit("publish: expected exactly one finished event file, found %r" % names)
    construction = json.load(open(os.path.join(stage, "construction.json"), encoding="utf-8"))
    groups = json.load(open(os.path.join(stage, "groups.json"), encoding="utf-8"))
    outcomes = [json.loads(l) for l in open(os.path.join(stage, "outcomes.jsonl"), encoding="utf-8")]
    stages = json.load(open(os.path.join(stage, "driver-api", "stages.json"), encoding="utf-8"))
    if names[0] != construction["app_id"]:
        sys.exit("publish: event file name differs from the driver's application ID")

    jobs = []
    for g, entries in groups.items():
        for e in entries:
            jobs.append({"job_id": e["job_id"], "group": g, "status": e["status"],
                         "stage_ids": e["stage_ids"]})
    jobs.sort(key=lambda j: j["job_id"])
    stopped = any(o.get("event") == "session-stopped" for o in outcomes)

    truth = {
        "source": ("Driver only: construction flags, job groups and SparkContext.statusTracker, "
                   "and the driver's live status store through its REST API before the session "
                   "stopped. Never derived from the event log file."),
        "case": a.case,
        "spark_version": construction["spark_version"],
        "app_id": construction["app_id"],
        "event_path": "events/" + names[0],
        "construction": construction,
        "session_stopped_cleanly": stopped,
        "group_outcomes": [o for o in outcomes if "group" in o or o.get("event", "").startswith("driver-sleep")],
        "jobs": jobs,
        "stage_attempts": distil_stages(stages),
    }
    truth["facts"] = F.case_facts(truth)
    # Sanity checks on the construction: fail the capture rather than publish
    # a case whose injected cause did not take effect.
    f = truth["facts"]
    checks = {
        "skew": lambda: any(t["stage_id"] in F.group_stage_ids(truth, "aggregate") for t in f["long_task_tails"]),
        "spill": lambda: f["disk_spill_bytes"] > 0,
        # The base aggregate job has two stages; the extra exchange adds a third.
        "shuffle": lambda: any(len(j["stage_ids"]) >= 3 for j in truth["jobs"] if j["group"] == "aggregate"),
        "retry": lambda: f["retried_stage_ids"] and f["failed_task_attempts"] >= 1 and f["jobs_failed"] == 0,
        "speculation": lambda: f["speculative_task_attempts"] >= 1 and f["killed_task_attempts"] >= 1,
    }
    if a.case in checks and not checks[a.case]():
        sys.exit("publish: capture rejected: the injected cause for %s is not visible to the driver" % a.case)
    if not stopped:
        sys.exit("publish: capture rejected: the session did not stop cleanly")

    if os.path.exists(a.dest):
        shutil.rmtree(a.dest)
    os.makedirs(os.path.join(a.dest, "events"))
    shutil.copy2(os.path.join(src_events, names[0]), os.path.join(a.dest, "events", names[0]))
    with open(os.path.join(a.dest, "ground-truth.json"), "w", encoding="utf-8") as fh:
        json.dump(truth, fh, indent=1, sort_keys=True)
        fh.write("\n")
    java_line = open(os.path.join(stage, "java-version.txt"), encoding="utf-8").read().strip()
    manifest = {
        "manifest_version": 1,
        "case": a.case,
        "synthetic": True,
        "captured_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generator": "eval/capture/capture.sh",
        "image": {"tag": a.image_tag, "digest": a.image_digest, "platform": "linux/arm64"},
        "java_version_line": java_line,
        "driver_memory": a.driver_memory,
        "mode": a.mode,
        "workload_flags": a.flags.split() if a.flags else [],
        "placeholder_user": "fixture",
        "placeholder_hosts": ["spark-fixture", "worker-a", "worker-b"] if a.mode == "standalone" else ["spark-fixture"],
        "container_network": "none",
        "files": [],
    }
    for rel in ["events/" + names[0], "ground-truth.json"]:
        full = os.path.join(a.dest, rel)
        manifest["files"].append({"path": rel, "bytes": os.path.getsize(full), "sha256": sha256_file(full)})
    with open(os.path.join(a.dest, "MANIFEST.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=1, sort_keys=True)
        fh.write("\n")


if __name__ == "__main__":
    main()
