#!/usr/bin/env python3
"""Capture the pinned History Server's answers for every parity request.

Usage: shs_capture.py [--corpus eval|apache] [REF...]

For each input, one fresh History Server 4.1.4 container (FX1's image digest,
--memory 4g, no network, nice, one container at a time) serves only that log,
so `/applications` describes exactly one application. The request list comes
from eval/parity/endpoints.py. Answers go to eval/parity/.out/shs/<slug>.json.
Logs are staged read-only under eval/parity/.out/logs/<slug>/; nothing else
from the host is mounted.
"""

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "eval"))
sys.path.insert(0, os.path.join(REPO, "eval", "lib"))
sys.path.insert(0, HERE)
import run  # noqa: E402  (image digest and container lifecycle)
import inputs as I  # noqa: E402
import endpoints  # noqa: E402
import corpus  # noqa: E402

OUT = os.path.join(HERE, ".out")
NAME = "bloodpipe-parity-shs"

# Runs inside the container: GET each path on stdin, print one JSON line each.
FETCHER = r"""
import sys, json, base64, urllib.request, urllib.error
for line in sys.stdin:
    p = line.rstrip("\n")
    try:
        r = urllib.request.urlopen("http://127.0.0.1:18080/api/v1" + p, timeout=120)
        st, body, ct = r.status, r.read(), r.headers.get("Content-Type")
    except urllib.error.HTTPError as e:
        st, body, ct = e.code, e.read(), e.headers.get("Content-Type")
    print(json.dumps({"path": p, "status": st, "type": ct, "body": base64.b64encode(body).decode()}), flush=True)
"""


def docker(*a, **kw):
    return subprocess.run([run.DOCKER, *a], capture_output=True, text=True, **kw)


def start(logdir, app_id, timeout=150):
    docker("rm", "-f", NAME)
    run.wait_for_quiet()
    opts = ("-Dspark.history.fs.logDirectory=file:/logs -Dspark.history.fs.update.interval=1s "
            "-Dspark.history.ui.port=18080 -Dspark.history.retainedApplications=50")
    cmd = ["run", "-d", "--name", NAME, "--platform", "linux/arm64", "--network", "none",
           "--hostname", "spark-fixture", "--add-host", "spark-fixture:127.0.0.1",
           "-e", "SPARK_LOCAL_IP=127.0.0.1", "-e", "SPARK_LOCAL_HOSTNAME=spark-fixture",
           "--memory", "4g", "--memory-swap", "4g", "--cpus", "2",
           "-e", "SPARK_HISTORY_OPTS=" + opts, "-e", "SPARK_DAEMON_MEMORY=1g", "-e", "SPARK_NO_DAEMONIZE=1",
           "-e", "TZ=UTC",
           "-v", "%s:/logs:ro" % logdir, "--entrypoint", "/opt/spark/bin/spark-class",
           run.SHS_IMAGE, "org.apache.spark.deploy.history.HistoryServer"]
    t0 = time.monotonic()
    subprocess.run(["nice", "-n", "10", run.DOCKER, *cmd], check=True, capture_output=True)
    deadline = t0 + timeout
    listed = []
    while time.monotonic() < deadline:
        got = fetch(["/applications"])
        st, body = got["/applications"][:2]
        if st == 200:
            try:
                listed = [a["id"] for a in json.loads(body)]
            except ValueError:
                listed = []
            if app_id in listed:
                # Let the scan that listed it finish before asking for the UI.
                time.sleep(1.5)
                return True, round((time.monotonic() - t0) * 1000), listed
        if docker("inspect", "-f", "{{.State.Running}}", NAME).stdout.strip() != "true":
            return False, None, ["exited: " + docker("logs", "--tail", "5", NAME).stderr[-400:]]
        time.sleep(0.5)
    return False, None, listed


def fetch(paths):
    if not paths:
        return {}
    p = subprocess.run([run.DOCKER, "exec", "-i", NAME, "python3", "-c", FETCHER],
                       input="\n".join(paths) + "\n", capture_output=True, text=True, timeout=1800)
    out = {}
    for line in p.stdout.splitlines():
        if line.startswith("{"):
            d = json.loads(line)
            out[d["path"]] = (d["status"], base64.b64decode(d["body"]), d.get("type"))
    for q in paths:
        out.setdefault(q, (None, b"", None))
    return out


def stage(item, slug):
    logdir = os.path.join(OUT, "logs", slug)
    if os.path.exists(logdir):
        shutil.rmtree(logdir)
    os.makedirs(logdir)
    src = item["path"]
    name = item["shs_name"]
    if os.path.isdir(src):
        shutil.copytree(src, os.path.join(logdir, name))
    else:
        shutil.copy2(src, os.path.join(logdir, name))
    return logdir, os.path.join(logdir, name)


def capture(item):
    slug = item["slug"]
    logdir, staged = stage(item, slug)
    ok, cold_ms, listed = start(logdir, item["app_id"])
    rec = {"ref": item["ref"], "slug": slug, "app_id": item["app_id"], "staged": os.path.relpath(staged, REPO),
           "loaded": ok, "cold_ms": cold_ms, "listed": listed, "responses": {}}
    try:
        if ok:
            paths = endpoints.plan(fetch)
            got = fetch(paths)
            rec["paths"] = paths
            rec["responses"] = {p: {"status": got[p][0], "type": got[p][2],
                                    "body": base64.b64encode(got[p][1]).decode()} for p in paths}
        else:
            got = fetch(["/applications", "/version"])
            rec["responses"] = {p: {"status": v[0], "type": v[2], "body": base64.b64encode(v[1]).decode()}
                                for p, v in got.items()}
            rec["log_tail"] = docker("logs", "--tail", "60", NAME).stderr[-6000:]
    finally:
        docker("rm", "-f", NAME)
    os.makedirs(os.path.join(OUT, "shs"), exist_ok=True)
    with open(os.path.join(OUT, "shs", slug + ".json"), "w") as f:
        json.dump(rec, f)
    n = len(rec["responses"])
    print("%-50s loaded=%s cold=%s ms requests=%d" % (item["ref"], ok, cold_ms, n), flush=True)
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="eval")
    ap.add_argument("refs", nargs="*")
    a = ap.parse_args()
    items = corpus.items(a.corpus)
    if a.refs:
        items = [i for i in items if i["ref"] in a.refs or i["slug"] in a.refs]
    try:
        for it in items:
            capture(it)
    finally:
        docker("rm", "-f", NAME)


if __name__ == "__main__":
    main()
