#!/usr/bin/env python3
"""Prepare the U3 agent arm: the prototype API arm on U0's tasks, instances and prompt.

Usage: setup_u3.py WORKDIR

Writes WORKDIR/plan.json (45 runs: 15 tasks x 3 runs, tool `api`, instance
(r - 1) mod n as in U0), WORKDIR/prompts/<run-id>.txt and the helpers. The prompt
is U0's template (proto/agent/setup.py) with only the tool section changed:
the History Server helper `shs PATH` becomes `api PATH`, which answers the same
REST paths from the logs with the prototype. As in U0, the two truncated logs
share the base run's application ID and so get their own log directory (U0 gave
them their own History Server), each with its own helper directory.
"""

import hashlib
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "eval", "lib"))
import inputs as I  # noqa: E402
import setup as U0  # noqa: E402

RUNS = 3
ALLOWED = ("A shell with the command `{bin}/api PATH`, which answers an HTTP GET of the Spark History "
           "Server 4.1.4 REST API path /api/v1PATH for these logs and prints the response body (for example "
           "`{bin}/api /applications/APP_ID/jobs`), plus jq to process its output. Do not read the log files "
           "directly; no other parsers, no network.")


def opaque(tag):
    return "d-" + hashlib.sha256(("u3:" + tag).encode()).hexdigest()[:8]


def helper(binp, logdir):
    os.makedirs(binp, exist_ok=True)
    proto = os.path.join(binp, "proto")
    if os.path.exists(proto):
        shutil.rmtree(proto)
    os.makedirs(proto)
    for n in ("bloodpipe_proto.py", "shs_api.py", "shs_jackson.py", "shs_replay.py", "shs_sql.py", "shs_status.py"):
        shutil.copy(os.path.join(REPO, "proto", n), proto)
    p = os.path.join(binp, "api")
    with open(p, "w") as f:
        f.write('#!/bin/bash\n# HTTP GET of a Spark History Server REST path, answered from the logs.\n'
                'python3 -I "%s/bloodpipe_proto.py" api "%s" "$1" 2>/dev/null\nexit 0\n' % (proto, logdir))
    os.chmod(p, 0o755)


def main(work):
    tasks = {t["id"]: t for t in json.load(open(os.path.join(REPO, "eval", "tasks.json")))["tasks"]}
    frozen = json.load(open(os.path.join(REPO, "eval", "ground-truth.frozen.json")))
    plan, used = [], set()
    for tid in sorted(tasks):
        insts = tasks[tid]["instances"]
        for r in range(RUNS):
            inst = insts[r % len(insts)]
            used.update(inst["inputs"].values())
            plan.append({"run_id": "%s-r%d-api" % (tid, r + 1), "task": tid, "rep": r + 1, "tool": "api",
                         "instance": inst["id"], "inputs": inst["inputs"], "core": tid in U0.CORE,
                         "expected": frozen["instances"][inst["id"]]["expected"]})
    logs = {"main": os.path.join(work, "logs", opaque("main"))}
    bins = {"main": os.path.join(work, opaque("bin-main"))}
    apps = {}
    for ref in sorted(used):
        r = I.resolve(ref)
        if r["sha256"] != frozen["inputs"][ref]["sha256"]:
            sys.exit("input %s changed" % ref)
        group = "main" if r["family"] != "derived" else ref.split(":")[1]
        if group not in logs:
            logs[group] = os.path.join(work, "logs", opaque(group))
            bins[group] = os.path.join(work, opaque("bin-" + group))
        os.makedirs(logs[group], exist_ok=True)
        name = os.path.basename(r["path"])
        if r["kind"] == "rolling-zstd-dir":
            shutil.copytree(r["path"], os.path.join(logs[group], name), dirs_exist_ok=True)
        else:
            # Same staging as the History Server arm: *.json names lose the extension.
            shutil.copy2(r["path"], os.path.join(logs[group], name[:-5] if name.endswith(".json") else name))
        apps[ref] = (r["app_id"], group)
    for g in logs:
        helper(bins[g], logs[g])
    os.makedirs(os.path.join(work, "prompts"), exist_ok=True)
    for p in plan:
        t = tasks[p["task"]]
        groups = {apps[v][1] for v in p["inputs"].values()}
        assert len(groups) == 1, p["run_id"]
        binp = bins[groups.pop()]
        ins = "; ".join("%s=%s" % (k.replace("LOG", "APP"), apps[v][0]) for k, v in sorted(p["inputs"].items()))
        ins += " (the api command answers the /api/v1 paths)"
        text = U0.PROMPT.format(question=t["question"], inputs=ins, allowed=ALLOWED.format(bin=binp),
                                schema=json.dumps(t["answer"]))
        p["prompt"] = text
        with open(os.path.join(work, "prompts", p["run_id"] + ".txt"), "w") as f:
            f.write(text)
    json.dump({"plan": plan, "apps": {k: v[0] for k, v in apps.items()}}, open(os.path.join(work, "plan.json"), "w"),
              indent=1)
    print("%d runs, %d inputs, log groups: %s" % (len(plan), len(used), ", ".join(sorted(logs))))


if __name__ == "__main__":
    main(sys.argv[1])
