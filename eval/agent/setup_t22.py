#!/usr/bin/env python3
"""Prepare the T22 agent runs: plan, prompts, helpers and read-only input copies.

Usage: setup_t22.py [--work DIR] [--header eval/agent/plan.json]
                    [--binary ./bloodpipe] [--binary-record eval/agent/binary.json]

Follows specs/004-captures-scale-evaluation/contracts/evaluation.md (EVL-01 to
EVL-04, research R50). It writes, under DIR (default eval/.out/agent-t22, which
must not exist or be empty):

- plan.json: the header from eval/agent/plan.json, the frozen binary's record,
  and 572 runs (E3): ten repetitions of T01 to T14 and three of T15, for each of
  the arms jq, shs, api and analyse. Run r uses instance (r - 1) mod n, so runs
  1 to 3 are U0's. Repetition is the outer loop; within each task and
  repetition the four arms run one after another, in an order that rotates by
  repetition. Entries keep U0's keys, so proto/agent/measure.py reads them.
- plan.portable.json: the same document with the work directory, the
  repository and the binary written as $WORK, $REPO and $BINARY, for the record
  of the prompts committed before any run (EVL-03).
- prompts/<run-id>.txt: U0's template (proto/agent/setup.py), byte-identical
  across arms outside the Inputs and Allowed tools lines. Those lines are U0's
  for jq and shs, U3's for api (proto/agent/setup_u3.py), and eval/AGENT.md's
  bloodpipe row for analyse.
- inputs/in-<hash>/: read-only copies for the jq and analyse arms, named as U0.
- logs/d-<hash>/: read-only History Server log directories, one per server as
  U0 (the truncated logs share the base run's application ID, so each has its
  own), read by the native History Server (shs) and by bloodpipe serve (api).
- bin/d-<hash>/: one helper directory per arm and log directory. The shs helper
  calls eval/baselines/shs/shs with SHS_URL set to its server; the api helper
  calls eval/baselines/api-blood/api with API_URL and API_LOGDIR; the analyse
  helper runs the frozen binary.

It refuses to run while eval/agent/plan.json's header is a placeholder (T044),
when the binary's SHA-256 differs from eval/agent/binary.json (T039), and when
eval/tasks.json or any input differs from eval/ground-truth.frozen.json. It
starts no agent session, server or binary.
"""

import argparse
import hashlib
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "proto", "agent"))
sys.path.insert(0, os.path.join(REPO, "eval", "lib"))
import inputs as I  # noqa: E402
import setup as U0  # noqa: E402
import setup_u3 as U3  # noqa: E402

ARMS = ["jq", "shs", "api", "analyse"]
REPS = 10
REPS_T15 = 3
SHS_PORT = 18080
API_PORT = 18180
SHS_HELPER = os.path.join("eval", "baselines", "shs", "shs")
API_HELPER = os.path.join("eval", "baselines", "api-blood", "api")
ALLOWED_ANALYSE = ("A shell with the command `{bin}/bloodpipe` (run it with --help for usage) plus jq to process "
                   "its output. Do not read the log files directly; no Python, no other parsers, no History "
                   "Server, no network.")
SHS_SUFFIX = " (the server is at http://127.0.0.1:18080/api/v1)"
API_SUFFIX = " (the api command answers the /api/v1 paths)"


def opaque(ref):
    return "in-" + hashlib.sha256(("t22:" + ref).encode()).hexdigest()[:8]


def opaque_dir(tag):
    return "d-" + hashlib.sha256(("t22:" + tag).encode()).hexdigest()[:8]


def sha_file(path):
    return I._sha_file(path)


def workload(inputs):
    """The second workload is the public inputs and the 3.5.10 capture (eval/tasks.md)."""
    second = any(v.startswith("public:") or v.startswith("case:3.5.10/") for v in inputs.values())
    return "second" if second else "first"


def order(rep):
    k = (rep - 1) % len(ARMS)
    return ARMS[k:] + ARMS[:k]


def build_plan(tasks, frozen):
    plan = []
    for rep in range(1, REPS + 1):
        for tid in sorted(tasks):
            if rep > (REPS_T15 if tid == "T15" else REPS):
                continue
            insts = tasks[tid]["instances"]
            inst = insts[(rep - 1) % len(insts)]
            for pos, arm in enumerate(order(rep)):
                plan.append({"seq": len(plan) + 1, "run_id": "%s-r%d-%s" % (tid, rep, arm), "task": tid,
                             "rep": rep, "tool": arm, "position": pos + 1, "instance": inst["id"],
                             "inputs": inst["inputs"], "workload": workload(inst["inputs"]),
                             "core": tid in U0.CORE, "expected": frozen["instances"][inst["id"]]["expected"]})
    return plan


def used_refs(plan):
    return sorted({v for p in plan for v in p["inputs"].values()})


def group_of(ref, family):
    # Derived logs reuse the base run's app ID, so each gets its own server (U0, U3).
    return "main" if family != "derived" else ref.split(":")[1]


def check_tasks_digest(path, frozen):
    if sha_file(path) != frozen["tasks_json_sha256"]:
        sys.exit("eval/tasks.json differs from eval/ground-truth.frozen.json; refusing to run")


def lock(path):
    for root, dirs, files in os.walk(path, topdown=False):
        for f in files:
            os.chmod(os.path.join(root, f), 0o444)
        os.chmod(root, 0o555)


def stage(work, refs, frozen, resolve=I.resolve):
    res = {}
    for ref in refs:
        r = resolve(ref)
        want = frozen["inputs"].get(ref, {}).get("sha256")
        if r["sha256"] != want:
            sys.exit("input %s differs from eval/ground-truth.frozen.json; refusing to run" % ref)
        res[ref] = r
    groups, seen = {}, {}
    for ref in refs:
        g = groups[ref] = group_of(ref, res[ref]["family"])
        key = (g, res[ref]["app_id"])
        if seen.setdefault(key, ref) != ref:
            sys.exit("inputs %s and %s share application ID %s in one log directory" % (seen[key], ref, key[1]))
    names = ["main"] + sorted({g for g in groups.values()} - {"main"})
    logdirs = {g: os.path.join(work, "logs", opaque_dir("logs-" + g)) for g in names}
    paths = {}
    for ref in refs:
        r = res[ref]
        d = os.path.join(work, "inputs", opaque(ref))
        os.makedirs(d)
        ld = logdirs[groups[ref]]
        os.makedirs(ld, exist_ok=True)
        name = os.path.basename(r["path"])
        if r["kind"] == "rolling-zstd-dir":
            dest = os.path.join(d, "eventlog")
            shutil.copytree(r["path"], dest)
            shutil.copytree(r["path"], os.path.join(ld, name))
            copies = [dest, os.path.join(ld, name)]
        else:
            dest = os.path.join(d, "events.log")
            shutil.copyfile(r["path"], dest)
            # Same staging as U0's History Server arm: *.json names lose the extension.
            logname = os.path.join(ld, name[:-5] if name.endswith(".json") else name)
            shutil.copyfile(r["path"], logname)
            copies = [dest, logname]
        for c in copies:
            if I._digest(c)[0] != r["sha256"]:
                sys.exit("staged copy of %s differs from its source" % ref)
        paths[ref] = dest
    for top in ("inputs", "logs"):
        lock(os.path.join(work, top))
    return {"paths": paths, "apps": {ref: res[ref]["app_id"] for ref in refs}, "groups": groups,
            "logdirs": logdirs, "shs_ports": {g: SHS_PORT + i for i, g in enumerate(names)},
            "api_ports": {g: API_PORT + i for i, g in enumerate(names)},
            "bins": {"shs": {g: os.path.join(work, "bin", opaque_dir("bin-shs-" + g)) for g in names},
                     "api": {g: os.path.join(work, "bin", opaque_dir("bin-api-" + g)) for g in names},
                     "analyse": os.path.join(work, "bin", opaque_dir("bin-analyse"))}}


def write_helper(path, body):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("#!/bin/bash\n" + body)
    os.chmod(path, 0o755)


def helpers(staged, binary):
    for g, d in staged["bins"]["shs"].items():
        write_helper(os.path.join(d, "shs"),
                     "# GET a History Server REST path on the native server for this log directory.\n"
                     'exec env SHS_URL=http://127.0.0.1:%d "%s" "$@"\n'
                     % (staged["shs_ports"][g], os.path.join(REPO, SHS_HELPER)))
    for g, d in staged["bins"]["api"].items():
        write_helper(os.path.join(d, "api"),
                     "# GET a History Server REST path on bloodpipe serve for this log directory.\n"
                     'exec env API_URL=http://127.0.0.1:%d API_LOGDIR="%s" "%s" "$@"\n'
                     % (staged["api_ports"][g], staged["logdirs"][g], os.path.join(REPO, API_HELPER)))
    write_helper(os.path.join(staged["bins"]["analyse"], "bloodpipe"), 'exec "%s" "$@"\n' % binary)


def render(arm, task, inputs, staged):
    groups = {staged["groups"][v] for v in inputs.values()}
    assert len(groups) == 1, inputs
    g = groups.pop()
    paths = "; ".join("%s=%s" % (k, staged["paths"][v]) for k, v in sorted(inputs.items()))
    apps = "; ".join("%s=%s" % (k.replace("LOG", "APP"), staged["apps"][v]) for k, v in sorted(inputs.items()))
    if arm == "jq":
        ins, allowed = paths, U0.ALLOWED["jq"]
    elif arm == "shs":
        port = ":%d/" % staged["shs_ports"][g]
        ins = apps + SHS_SUFFIX.replace(":18080/", port)
        allowed = U0.ALLOWED["shs"].format(bin=staged["bins"]["shs"][g]).replace(":18080/", port)
    elif arm == "api":
        ins, allowed = apps + API_SUFFIX, U3.ALLOWED.format(bin=staged["bins"]["api"][g])
    elif arm == "analyse":
        ins, allowed = paths, ALLOWED_ANALYSE.format(bin=staged["bins"]["analyse"])
    else:
        raise ValueError(arm)
    return U0.PROMPT.format(question=task["question"], inputs=ins, allowed=allowed, schema=json.dumps(task["answer"])), g


def render_prompts(plan, tasks, staged):
    for p in plan:
        p["prompt"], p["log_group"] = render(p["tool"], tasks[p["task"]], p["inputs"], staged)
        p["prompt_sha256"] = hashlib.sha256(p["prompt"].encode()).hexdigest()


def load_header(path):
    try:
        h = json.load(open(path, encoding="utf-8"))["header"]
    except (OSError, ValueError, KeyError, TypeError):
        sys.exit("%s has no header; task T044 records it before any run" % path)
    d, gate = h.get("decisions") or {}, h.get("gate") or {}
    ok = (h.get("status") not in (None, "placeholder") and isinstance(h.get("model"), str) and h["model"].strip()
          and all(isinstance(d.get(k), str) and d[k].strip() for k in ("E2", "E3"))
          and gate.get("001c_merged") is True and gate.get("binary_has_serve") is True)
    if not ok:
        sys.exit("%s's header is a placeholder or incomplete (model, decisions E2 and E3, gate checks); "
                 "task T044 records it before any run" % path)
    return h


def check_binary(binary, record_path):
    try:
        rec = json.load(open(record_path, encoding="utf-8"))
    except (OSError, ValueError):
        sys.exit("%s is missing; task T039 freezes the binary first" % record_path)
    if not os.path.isfile(binary) or sha_file(binary) != rec.get("sha256"):
        sys.exit("%s does not match the frozen binary in %s" % (binary, record_path))
    return rec


def prepare(work, header_path, binary, binary_record, frozen=None, resolve=I.resolve,
            tasks_path=os.path.join(REPO, "eval", "tasks.json")):
    if os.path.exists(work) and os.listdir(work):
        sys.exit("%s is not empty; use a fresh directory" % work)
    header = load_header(header_path)
    binary = os.path.abspath(binary)
    rec = check_binary(binary, binary_record)
    if frozen is None:
        frozen = json.load(open(os.path.join(REPO, "eval", "ground-truth.frozen.json"), encoding="utf-8"))
    check_tasks_digest(tasks_path, frozen)
    tasks = {t["id"]: t for t in json.load(open(tasks_path, encoding="utf-8"))["tasks"]}
    plan = build_plan(tasks, frozen)
    work = os.path.abspath(work)
    staged = stage(work, used_refs(plan), frozen, resolve)
    helpers(staged, binary)
    render_prompts(plan, tasks, staged)
    os.makedirs(os.path.join(work, "prompts"))
    for p in plan:
        with open(os.path.join(work, "prompts", p["run_id"] + ".txt"), "w") as f:
            f.write(p["prompt"])
    servers = {arm: {g: {"port": staged[arm + "_ports"][g], "logdir": staged["logdirs"][g],
                         "helper_dir": staged["bins"][arm][g]} for g in staged["logdirs"]} for arm in ("shs", "api")}
    doc = {"header": header, "binary": rec, "tasks_json_sha256": frozen["tasks_json_sha256"],
           "template": "proto/agent/setup.py PROMPT; tool sections: jq and shs from proto/agent/setup.py, "
                       "api from proto/agent/setup_u3.py, analyse from eval/AGENT.md's bloodpipe row",
           "instance_rule": "run r uses instance (r - 1) mod n", "arms": ARMS, "servers": servers,
           "bins": staged["bins"], "apps": staged["apps"], "paths": staged["paths"], "plan": plan}
    text = json.dumps(doc, indent=1) + "\n"
    with open(os.path.join(work, "plan.json"), "w") as f:
        f.write(text)
    for old, new in ((binary, "$BINARY"), (work, "$WORK"), (REPO, "$REPO")):
        text = text.replace(old, new)
    with open(os.path.join(work, "plan.portable.json"), "w") as f:
        f.write(text)
    print("%d runs, %d inputs, log directories: %s" % (len(plan), len(staged["paths"]),
                                                      ", ".join(sorted(staged["logdirs"]))))
    return doc


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--work", default=os.path.join(REPO, "eval", ".out", "agent-t22"))
    ap.add_argument("--header", default=os.path.join(HERE, "plan.json"))
    ap.add_argument("--binary", default=os.path.join(REPO, "bloodpipe"))
    ap.add_argument("--binary-record", default=os.path.join(HERE, "binary.json"))
    a = ap.parse_args(argv)
    prepare(a.work, a.header, a.binary, a.binary_record)


if __name__ == "__main__":
    main()
