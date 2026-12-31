"""Assemble a captured case and write its MANIFEST.json.

Called by capture.sh on the host after the container exits. Reads the staging
directory written by in-container.sh, checks the capture is what the case
asked for (fails setup otherwise), and writes stage/case/ containing:

  MANIFEST.json      image, runtime, configuration, files and digests, outcomes.
  events/            the event log directory exactly as Spark wrote it.
  expected/          driver-recorded results and job outcomes.
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import sys

EXPECTED_FILES = ["results.json", "job-status.json", "outcomes.jsonl", "runtime.json"]


def fail(msg):
    sys.exit("manifest: capture rejected: " + msg)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse():
    p = argparse.ArgumentParser()
    for name in ["stage", "version", "case", "image-tag", "image-digest", "compress", "codec",
                 "rolling", "max-file-size", "capture-dir"]:
        p.add_argument("--" + name, required=True)
    p.add_argument("--scale", type=int, required=True)
    p.add_argument("--abrupt", type=int, required=True)
    p.add_argument("--min-segments", type=int, required=True)
    p.add_argument("--zstd-level", default="")
    return p.parse_args()


def main():
    a = parse()
    stage = a.stage
    src_events = os.path.join(stage, "events")
    src_expected = os.path.join(stage, "expected")
    case_dir = os.path.join(stage, "case")
    if os.path.exists(case_dir):
        shutil.rmtree(case_dir)
    os.makedirs(case_dir)
    shutil.copytree(src_events, os.path.join(case_dir, "events"), symlinks=True)
    os.makedirs(os.path.join(case_dir, "expected"))
    for name in EXPECTED_FILES:
        src = os.path.join(src_expected, name)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(case_dir, "expected", name))
    leftovers = set(os.listdir(src_expected)) - set(EXPECTED_FILES)
    if leftovers:
        fail("unexpected files in expected/: %s" % sorted(leftovers))

    with open(os.path.join(stage, "decoded.json"), encoding="utf-8") as f:
        decoded = json.load(f)["files"]
    runtime = json.load(open(os.path.join(src_expected, "runtime.json"), encoding="utf-8"))
    java_line = open(os.path.join(stage, "java-version.txt"), encoding="utf-8").read().strip()

    # Requested configuration must equal what the driver saw.
    requested = {
        "spark.eventLog.enabled": "true",
        "spark.eventLog.dir": "file:///work/out/events",
        "spark.eventLog.compress": a.compress,
        "spark.eventLog.compression.codec": a.codec,
        "spark.eventLog.rolling.enabled": a.rolling,
        "spark.eventLog.rolling.maxFileSize": a.max_file_size,
    }
    if runtime["event_log_conf_effective"] != requested:
        fail("effective event log configuration differs from the request: %r"
             % runtime["event_log_conf_effective"])
    if a.zstd_level and runtime["other_conf_effective"].get("spark.io.compression.zstd.level") != a.zstd_level:
        fail("spark.io.compression.zstd.level is not the requested %s" % a.zstd_level)
    if runtime["spark_version"] != a.version:
        fail("container reports Spark %s, expected %s" % (runtime["spark_version"], a.version))

    # Files and layout.
    events_root = os.path.join(case_dir, "events")
    files = []
    for root, dirs, names in os.walk(events_root):
        dirs.sort()
        for name in sorted(names):
            full = os.path.join(root, name)
            if os.path.islink(full):
                fail("symlink in event directory: " + name)
            rel = os.path.relpath(full, events_root)
            entry = {"path": "events/" + rel, "bytes": os.path.getsize(full), "sha256": sha256_file(full)}
            entry.update(decoded.get(rel, {}))
            files.append(entry)
    if not files:
        fail("no event log files were written")
    top = sorted(os.listdir(events_root))
    if len(top) != 1:
        fail("expected one application in the event directory, found %d entries" % len(top))
    app_entry = top[0]
    in_progress = any(f["path"].endswith(".inprogress") for f in files)
    seg_re = re.compile(r"^events_(\d+)_(.+?)(\.(lz4|lzf|snappy|zstd))?$")
    if a.rolling == "true":
        if not app_entry.startswith("eventlog_v2_"):
            fail("rolling case did not produce an eventlog_v2_ directory: " + app_entry)
        segs = sorted(int(m.group(1)) for f in files
                      for m in [seg_re.match(os.path.basename(f["path"]))] if m)
        if len(segs) < 2:
            fail("rolling produced %d segment(s); at least 2 are required" % len(segs))
        if len(segs) < a.min_segments:
            fail("rolling produced %d segments; this case requires %d" % (len(segs), a.min_segments))
        if segs != list(range(1, len(segs) + 1)):
            fail("segment indices are not 1..n: %r" % segs)
        layout = {"kind": "rolling-directory", "directory": "events/" + app_entry, "segments": len(segs)}
    else:
        if not os.path.isfile(os.path.join(events_root, app_entry)):
            fail("single-file case produced a directory: " + app_entry)
        layout = {"kind": "single-file", "file": "events/" + app_entry, "segments": 1}
    layout["in_progress_marker"] = in_progress
    layout["app_id"] = runtime["app_id"]
    if a.abrupt and not in_progress:
        fail("abrupt case has no .inprogress marker; the kill came too late")
    if not a.abrupt and in_progress:
        fail("clean case left an .inprogress marker")
    for f in files:
        if "decode_error" in f and not a.abrupt:
            fail("Spark could not decode %s: %s" % (f["path"], f["decode_error"]))

    # Driver-recorded outcomes.
    outcomes = [json.loads(l) for l in open(os.path.join(src_expected, "outcomes.jsonl"), encoding="utf-8")]
    by_group = {}
    for o in outcomes:
        if o["group"] == "session":
            continue
        g = by_group.setdefault(o["group"], {"group": o["group"], "status": "no-outcome-recorded"})
        if o["event"] == "started":
            g["driver_start_ms"] = o["driver_ms"]
        elif o["event"] == "finished":
            g["status"] = o["status"]
            g["driver_end_ms"] = o["driver_ms"]
            for k in ("row_count", "error_class", "root_cause"):
                if k in o:
                    g[k] = o[k]
    status_path = os.path.join(src_expected, "job-status.json")
    if os.path.exists(status_path):
        js = json.load(open(status_path, encoding="utf-8"))
        for g, entries in js["groups"].items():
            by_group[g]["driver_jobs"] = entries
    session_stopped = any(o["group"] == "session" and o["event"] == "stopped" for o in outcomes)

    groups = sorted(by_group.values(), key=lambda g: g["driver_start_ms"])
    for g in groups:
        if g["group"] == "controlled-failure":
            if g["status"] != "failed" or g.get("root_cause") != "ZeroDivisionError":
                fail("controlled failure did not fail as designed")
        elif g["group"] == "killed-in-flight":
            if g["status"] != "no-outcome-recorded":
                fail("in-flight job finished before the kill")
        elif g["status"] != "succeeded":
            fail("job group %s did not succeed" % g["group"])
    if a.abrupt == 0 and not session_stopped:
        fail("clean case did not record a session stop")

    scripts = {}
    for name in ["capture.sh", "in-container.sh", "job.py", "decode.py", "manifest.py", "scan.py"]:
        scripts["fixtures/capture/" + name] = sha256_file(os.path.join(a.capture_dir, name))
    expected_files = []
    for name in sorted(os.listdir(os.path.join(case_dir, "expected"))):
        full = os.path.join(case_dir, "expected", name)
        expected_files.append({"path": "expected/" + name, "bytes": os.path.getsize(full),
                               "sha256": sha256_file(full)})

    repo, tag = a.image_tag.split(":", 1)
    manifest = {
        "manifest_version": 1,
        "case": a.case,
        "synthetic": True,
        "captured_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "image": {
            "repository": repo,
            "tag": tag,
            "digest": a.image_digest,
            "reference": "%s@%s" % (a.image_tag, a.image_digest),
            "platform": "linux/arm64",
        },
        "runtime": {
            "spark_version": runtime["spark_version"],
            "scala_version": runtime["scala_version"],
            "java_version": runtime["java_version"],
            "java_runtime_version": runtime["java_runtime_version"],
            "java_vendor": runtime["java_vendor"],
            "java_version_line": java_line,
            "python_version": runtime["python_version"],
        },
        "config": {
            "event_log": requested,
            "other": runtime["other_conf_effective"],
            "set_before_session_creation": True,
            "workload_scale": a.scale,
            "abrupt_termination": bool(a.abrupt),
            "placeholder_user": "fixture",
            "placeholder_host": "spark-fixture",
            "container_network": "none",
        },
        "layout": layout,
        "files": files,
        "expected": {
            "files": expected_files,
            "source": "Recorded by the driver (Python action results, exceptions and "
                      "SparkContext.statusTracker), never derived from the event log.",
            "session_stopped_cleanly": session_stopped,
            "job_groups": groups,
        },
        "scripts_sha256": scripts,
        "notes": [
            "Timestamps, application IDs and task timings differ on every capture; "
            "assert on structure, counts and expected rows, not on byte equality with a recapture.",
            "decoded_* values come from Spark's own EventLogFileReader inside the same container.",
        ],
    }
    if a.abrupt:
        manifest["notes"].append(
            "The driver JVM was killed with SIGKILL during the killed-in-flight job; "
            "no application end event, and the last record or frame may be truncated.")
    with open(os.path.join(case_dir, "MANIFEST.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, sort_keys=False)
        f.write("\n")
    print("manifest: %s %s ok: %s, %d file(s), %s" % (
        a.version, a.case, layout["kind"], len(files),
        ", ".join("%s=%d" % (os.path.basename(x["path"]), x["bytes"]) for x in files)))


if __name__ == "__main__":
    main()
