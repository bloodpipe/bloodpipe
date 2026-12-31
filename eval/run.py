"""Run the utility evaluation: every task instance with every available tool.

Usage:
  python3 -I eval/run.py [--tools jq,shs,bloodpipe] [--tasks T01,T02] [--projection]
                         [--shs container|native] [--rehearsal | --session ID]

Tools:
  jq         eval/baselines/jq/Txx.sh over the raw log, with jq, grep and zstd.
  shs        eval/baselines/shs/Txx.sh against a Spark History Server REST API,
             one server per input set. With --shs native (slice 004), the
             native History Server from bench/shs-native/lock.json on loopback
             with a 4 GiB heap; Docker is never called. Otherwise the pinned
             Spark 4.1.4 container (no network, --memory 4g, nice, one
             container at a time), the superseded U0 method.
  bloodpipe  eval/baselines/bloodpipe/Txx.sh. Skipped until a bloodpipe binary
             answers `analyse --json` on the idle vector. Set BLOODPIPE to its
             path, or put it on PATH, or build ./bloodpipe.
  --projection  also runs the Bloodpipe recipes against OR1's reference reducer
             (oracle/reduce.py) through eval/baselines/bloodpipe/oracle-shim,
             on plain-file inputs only. This checks the recipes and the size of
             the section 6 output; it is not a Bloodpipe result.

Before anything runs, every input is re-hashed and must match
eval/ground-truth.frozen.json (written by eval/freeze.py). Writes
eval/.out/results.json and eval/.out/results.md.

Slice 004 (EVL-11, SHC-09): bench/idle.py's gate runs before every recipe
run, and every run is also written as a format-2 raw file (arm
`eval-scripted`) with its idle record: eval/.out/scripted-<stamp>.json for
--rehearsal or ad hoc runs, and eval/results/raw/scripted-<stamp>.json only
for a final-session run (--session ID, started by bench/final.sh). The
scripted arms' timings are published only from the final idle session.

A recipe is a sequence of steps separated by blank lines; each step is one
command as an engineer or agent would type it. A step preceded by the comment
`#@discover` is a schema-discovery step and is reported both with and without.
The final step prints one line {"answer": {...}} which is graded field by field
against the frozen expectation.
"""

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(HERE, "lib"))
import inputs as I  # noqa: E402

OUT = os.environ.get("BLOODPIPE_EVAL_OUT") or os.path.join(HERE, ".out")
RAW = os.environ.get("BLOODPIPE_EVAL_RAW") or os.path.join(HERE, "results", "raw")
BENCH = os.path.join(REPO, "bench")
SHS_LOCK = os.environ.get("BLOODPIPE_SHS_LOCK") or os.path.join(BENCH, "shs-native", "lock.json")
SHS_TIMEOUT = int(os.environ.get("BLOODPIPE_EVAL_SHS_TIMEOUT") or 120)
DOCKER = os.environ.get("DOCKER") or shutil.which("docker") or "docker"
SHS_IMAGE = ("apache/spark:4.1.4-scala2.13-java21-python3-ubuntu@"
             "sha256:847f91f8bb2f28d632064dfe632d423020f8fd60b27c7704c0e5bf5b0c6432c7")
SHS_NAME = "bloodpipe-eval-shs"
STEP_TIMEOUT = 600


def tokens(nbytes):
    # Rough estimate for compact JSON and log text: four bytes per token.
    return math.ceil(nbytes / 4)


def parse_recipe(path):
    steps, cur, discover_next = [], [], False
    for line in open(path, encoding="utf-8").read().split("\n") + [""]:
        if line.strip() == "" or line.startswith("#"):
            if cur:
                steps.append({"cmd": "\n".join(cur), "discover": discover_next})
                cur, discover_next = [], False
            if line.strip() == "#@discover":
                discover_next = True
            continue
        cur.append(line)
    return steps


def run_step(cmd, env, cwd, timing_file=None):
    if timing_file and os.path.exists(timing_file):
        os.remove(timing_file)
    t0 = time.monotonic()
    p = subprocess.run(["bash", "-c", cmd], env=env, cwd=cwd, capture_output=True, timeout=STEP_TIMEOUT)
    wall = (time.monotonic() - t0) * 1000
    calls, service = 0, 0.0
    if timing_file and os.path.exists(timing_file):
        for line in open(timing_file, encoding="utf-8"):
            calls += 1
            service += float(line.split()[0]) * 1000
    return {"exit": p.returncode, "wall_ms": round(wall, 1), "stdout_bytes": len(p.stdout),
            "stderr_bytes": len(p.stderr), "calls": calls, "service_ms": round(service, 1),
            "stdout": p.stdout, "stderr_tail": p.stderr[-400:].decode("utf-8", "replace")}


def same(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if isinstance(a, list) and isinstance(b, list):
        return sorted(a, key=json.dumps) == sorted(b, key=json.dumps)
    return a == b


def grade(expected, answer):
    if not isinstance(answer, dict):
        return False, {k: {"expected": v, "got": answer, "ok": False} for k, v in expected.items()}
    fields = {k: {"expected": v, "got": answer.get(k), "ok": same(v, answer.get(k))} for k, v in expected.items()}
    return all(f["ok"] for f in fields.values()), fields


def last_answer(stdout):
    for line in reversed(stdout.decode("utf-8", "replace").strip().split("\n")):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line).get("answer")
            except ValueError:
                return None
    return None


def jq_prepare(res, work, var):
    """Raw-log tools need one plain file. Return (path, prepare step or None)."""
    if res["kind"] != "rolling-zstd-dir":
        return res["path"], None
    dest = os.path.join(work, var + ".jsonl")
    cmd = ('for f in $(ls "%s"/events_* | sort -t_ -k2,2n); do zstd -dc "$f"; done > "%s"'
           % (res["path"], dest))
    return dest, cmd


def run_instance(tool, recipe, inst, resmap, env_base, work, timing_file=None, extra_prepare=None):
    env = dict(env_base)
    prepare = list(extra_prepare or [])
    for var, ref in inst["inputs"].items():
        r = resmap[ref]
        if tool in ("jq", "proto"):
            path, step = jq_prepare(r, work, var)
            if step:
                prepare.append(step)
        else:
            path = r["path"]
        env[var] = path
        env[var.replace("LOG", "APP")] = r["app_id"] or ""
    steps = [{"cmd": c, "discover": False, "prepare": True} for c in prepare] + \
            [dict(s, prepare=False) for s in parse_recipe(recipe)]
    results = []
    for s in steps:
        r = run_step(s["cmd"], env, work, timing_file)
        r.update(discover=s["discover"], prepare=s["prepare"])
        results.append(r)
    answer = last_answer(results[-1]["stdout"])
    ok, fields = grade(inst["expected"], answer)
    core = [r for r in results if not r["discover"]]
    rec = {
        "tool": tool, "instance": inst["id"], "task": inst["task"], "correct": ok, "fields": fields,
        "answer": answer,
        "steps": len(results), "steps_excl_discover": len(core),
        "calls": sum(r["calls"] for r in results),
        "wall_ms": round(sum(r["wall_ms"] for r in results), 1),
        "wall_ms_excl_discover": round(sum(r["wall_ms"] for r in core), 1),
        "service_ms": round(sum(r["service_ms"] for r in results), 1),
        "output_bytes": sum(r["stdout_bytes"] + r["stderr_bytes"] for r in results),
        "output_bytes_excl_discover": sum(r["stdout_bytes"] + r["stderr_bytes"] for r in core),
        "exits": [r["exit"] for r in results],
        "stderr_tail": results[-1]["stderr_tail"],
    }
    rec["est_tokens"] = tokens(rec["output_bytes"])
    rec["est_tokens_excl_discover"] = tokens(rec["output_bytes_excl_discover"])
    return rec


# ---------------------------------------------------------------------------
# Spark History Server lifecycle.

def docker(*args, check=True, capture=True):
    return subprocess.run([DOCKER, *args], check=check, capture_output=capture, text=True)


def wait_for_quiet():
    while True:
        p = docker("ps", "--format", "{{.Image}} {{.Names}}")
        busy = [l for l in p.stdout.splitlines() if l.startswith("apache/spark")]
        if not busy:
            return
        print("  waiting for another Spark container: %s" % busy[0], flush=True)
        time.sleep(5)


def shs_stage_logs(refs, resmap, logdir):
    """Copy inputs into a fresh history directory. Returns rename steps an agent would need."""
    if os.path.exists(logdir):
        shutil.rmtree(logdir)
    os.makedirs(logdir)
    renames = []
    for ref in refs:
        r = resmap[ref]
        name = os.path.basename(r["path"])
        if r["kind"] == "rolling-zstd-dir":
            shutil.copytree(r["path"], os.path.join(logdir, name))
            continue
        if name.endswith(".json"):
            # The History Server reads a trailing extension as a codec name, so a
            # log named *.json is not loadable until it is renamed.
            renames.append('cp -f "%s" "$SHS_LOGDIR/%s"' % (r["path"], name[:-5]))
            name = name[:-5]
        shutil.copy2(r["path"], os.path.join(logdir, name))
    return renames


def shs_start(logdir, app_ids, timing_file):
    docker("rm", "-f", SHS_NAME, check=False)
    wait_for_quiet()
    opts = ("-Dspark.history.fs.logDirectory=file:/logs -Dspark.history.fs.update.interval=1s "
            "-Dspark.history.ui.port=18080 -Dspark.history.retainedApplications=50")
    cmd = ["run", "-d", "--name", SHS_NAME, "--platform", "linux/arm64", "--network", "none",
           # With no network the server must resolve its own host name locally.
           "--hostname", "spark-fixture", "--add-host", "spark-fixture:127.0.0.1",
           "-e", "SPARK_LOCAL_IP=127.0.0.1", "-e", "SPARK_LOCAL_HOSTNAME=spark-fixture",
           "--memory", "4g", "--memory-swap", "4g", "--cpus", "2",
           "-e", "SPARK_HISTORY_OPTS=" + opts, "-e", "SPARK_DAEMON_MEMORY=1g", "-e", "SPARK_NO_DAEMONIZE=1",
           "-v", "%s:/logs:ro" % logdir, "--entrypoint", "/opt/spark/bin/spark-class",
           SHS_IMAGE, "org.apache.spark.deploy.history.HistoryServer"]
    env = dict(os.environ, SHS_CONTAINER=SHS_NAME)
    t0 = time.monotonic()
    subprocess.run(["nice", "-n", "10", DOCKER, *cmd], check=True, capture_output=True)
    shs = os.path.join(HERE, "baselines", "shs", "shs")
    listed, deadline = set(), time.monotonic() + 120
    while time.monotonic() < deadline:
        p = subprocess.run([shs, "/applications"], env=env, capture_output=True)
        try:
            listed = {a["id"] for a in json.loads(p.stdout)}
        except ValueError:
            listed = set()
        if set(app_ids) <= listed:
            break
        state = docker("inspect", "-f", "{{.State.Running}}", SHS_NAME, check=False).stdout.strip()
        if state != "true":
            tail = docker("logs", "--tail", "5", SHS_NAME, check=False)
            raise SystemExit("the History Server exited during start-up:\n" + tail.stdout + tail.stderr)
        time.sleep(0.25)
    t_listed = time.monotonic()
    for a in sorted(set(app_ids) & listed):
        subprocess.run([shs, "/applications/%s/jobs" % a], env=env, capture_output=True)
    t_ready = time.monotonic()
    return {"cold_to_listed_ms": round((t_listed - t0) * 1000), "cold_to_replayed_ms": round((t_ready - t0) * 1000),
            "listed": sorted(listed), "missing": sorted(set(app_ids) - listed)}


def shs_stop():
    docker("rm", "-f", SHS_NAME, check=False)


class NativeShs:
    """The native History Server for one input set (slice 004 R50): the lock's command, a 4 GiB heap,
    loopback only, a fresh configuration; its cold start is recorded apart from session times."""

    def __init__(self, logdir):
        sys.path.insert(0, BENCH)
        import native  # noqa: E402
        self.native = native
        self.lock = native.load_lock(SHS_LOCK)
        plat = native.platform_key()
        root = os.path.join(BENCH, ".out", "shs-native", plat)
        self.spark = os.environ.get("BLOODPIPE_SPARK_HOME") or os.path.join(root, "spark")
        java = os.environ.get("BLOODPIPE_JAVA_HOME")
        if not java:
            mac = os.path.join(root, "jdk", "Contents", "Home")
            java = mac if os.path.isdir(mac) else os.path.join(root, "jdk")
        self.java, self.plat, self.logdir = java, plat, logdir

    def start(self, app_ids, env_base):
        n = self.native
        os.makedirs(os.path.join(OUT, "tmp"), exist_ok=True)
        import tempfile
        self.base = tempfile.mkdtemp(prefix="eval-shs-", dir=os.path.join(OUT, "tmp"))
        self.port = n.free_port()
        dirs, _ = n.run_dirs(self.base, "memory", self.lock.get("config") or {}, self.logdir, self.port)
        mem = ((self.lock.get("config") or {}).get("eval_environment") or {}).get("SPARK_DAEMON_MEMORY", "4g")
        argv = n.command(self.lock, self.plat, self.spark, self.java, dirs["conf"], mem)
        env = n.env_for(self.java, self.spark, dirs["conf"], dirs["home"], mem)
        self.server = n.Server(argv, env, os.path.join(self.base, "server.log"))
        self.server.start()
        url = "http://127.0.0.1:%d" % self.port
        shs = os.path.join(HERE, "baselines", "shs", "shs")
        henv = dict(env_base, SHS_URL=url)
        listed, deadline = set(), time.monotonic() + SHS_TIMEOUT
        while time.monotonic() < deadline and self.server.alive():
            p = subprocess.run([shs, "/applications"], env=henv, capture_output=True)
            try:
                listed = {a["id"] for a in json.loads(p.stdout)}
            except (ValueError, TypeError, KeyError):
                listed = set()
            if set(app_ids) <= listed:
                break
            time.sleep(0.25)
        t_listed = self.server.elapsed()
        for a in sorted(set(app_ids) & listed):
            subprocess.run([shs, "/applications/%s/jobs" % a], env=henv, capture_output=True)
        lst = n.listeners(self.server.pgid) or []
        bad = [l for l in lst if not n.loopback(l[0])]
        if bad:
            self.stop()
            raise SystemExit("the native History Server listened beyond loopback: %s" % bad)
        return url, {"server": "native", "cold_to_listed_ms": round(t_listed * 1000),
                     "cold_to_replayed_ms": round(self.server.elapsed() * 1000), "listed": sorted(listed),
                     "missing": sorted(set(app_ids) - listed), "heap": mem}

    def stop(self):
        if getattr(self, "server", None):
            self.server.stop()
            self.server = None
        shutil.rmtree(getattr(self, "base", ""), ignore_errors=True)


class Gate:
    """bench/idle.py's gate before every recipe run, and the host check (SHC-09)."""

    def __init__(self, rehearsal):
        sys.path.insert(0, BENCH)
        import idle  # noqa: E402
        import host  # noqa: E402
        self.idle, self.host, self.rehearsal = idle, host, rehearsal
        pin = os.environ.get("BLOODPIPE_HOST_PIN") or (
            os.path.join(BENCH, "hosts", "macos-reference.json") if sys.platform == "darwin" else None)
        self.pin_name = os.path.basename(pin) if pin and os.path.exists(pin) else None
        self.pinned = host.load_pin(pin) if self.pin_name else None
        # Linux runners are not pinned hardware (E1): nothing to match there.
        self.unpinned = pin is None
        self.host_match = self.unpinned or self.pinned is not None

    def record(self):
        return self.host.collect()

    def before(self):
        rec = self.idle.gate(rehearsal=self.rehearsal)
        ok = self.unpinned or (self.pinned is not None and self.host.match(self.pinned, self.host.collect())[0])
        if not ok:
            self.host_match = False
        return rec, ok


def gated(gate, tool, inst, run):
    """Run one recipe after the idle gate; an unrun or mismatched run is recorded, never timed."""
    idle_rec, host_ok = gate.before()
    if not idle_rec["accepted"]:
        rec = {"tool": tool, "instance": inst["id"], "task": inst["task"], "correct": False, "steps": 0,
               "wall_ms": None, "output_bytes": 0, "state": "incomplete", "fields": {}}
    elif not host_ok and not gate.rehearsal:
        rec = {"tool": tool, "instance": inst["id"], "task": inst["task"], "correct": False, "steps": 0,
               "wall_ms": None, "output_bytes": 0, "state": "failed", "reason": "host_mismatch", "fields": {}}
    else:
        rec = run()
        rec["state"] = "validated"
    rec["idle"] = idle_rec
    return rec


def write_raw(doc, gate, a):
    """The format-2 raw file of the scripted arms (arm eval-scripted)."""
    final = bool(a.session) and not a.rehearsal
    d = RAW if final else OUT
    os.makedirs(d, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    raw = {"format": 2, "arm": "eval-scripted", "session": a.session if final else "rehearsal",
           "shs": a.shs, "host": gate.record(), "host_record": gate.pin_name, "host_match": gate.host_match,
           "frozen_utc": doc["frozen_utc"], "ran_utc": doc["ran_utc"], "skipped": doc["skipped"],
           "shs_cold_starts": doc["shs_cold_starts"],
           "runs": [{k: v for k, v in r.items() if k not in ("stderr_tail",)} for r in doc["results"]]}
    path = os.path.join(d, "scripted-%s.json" % stamp)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(raw, f, indent=1)
        f.write("\n")
    return path


# ---------------------------------------------------------------------------

def bloodpipe_binary():
    cands = [os.environ.get("BLOODPIPE"), shutil.which("bloodpipe"), os.path.join(REPO, "bloodpipe")]
    idle = os.path.join(REPO, "oracle", "vectors", "idle", "events.jsonl")
    for c in cands:
        if not c or not os.path.isfile(c) or not os.access(c, os.X_OK):
            continue
        p = subprocess.run([c, "analyse", idle, "--json"], capture_output=True, timeout=60)
        try:
            if p.returncode == 0 and json.loads(p.stdout)["status"] == "complete":
                return c, None
        except (ValueError, KeyError, TypeError):
            pass
        return None, "%s does not answer `analyse --json` yet (exit %d)" % (os.path.relpath(c, REPO), p.returncode)
    return None, "no bloodpipe binary found"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tools", default="jq,shs,bloodpipe")
    ap.add_argument("--tasks", default="")
    ap.add_argument("--projection", action="store_true")
    ap.add_argument("--shs", choices=["container", "native"], default="container",
                    help="native: the History Server from bench/shs-native/lock.json (slice 004)")
    ap.add_argument("--rehearsal", action="store_true", help="record the idle gate without refusing; never published")
    ap.add_argument("--session", default=None, help="the final session's ID (bench/final.sh)")
    a = ap.parse_args()
    gate = Gate(a.rehearsal)
    tools = a.tools.split(",")
    want = set(a.tasks.split(",")) if a.tasks else None

    tasks = {t["id"]: t for t in json.load(open(os.path.join(HERE, "tasks.json"), encoding="utf-8"))["tasks"]}
    frozen = json.load(open(os.path.join(HERE, "ground-truth.frozen.json"), encoding="utf-8"))
    resmap = {}
    for ref, f in frozen["inputs"].items():
        r = I.resolve(ref)
        if r["sha256"] != f["sha256"]:
            sys.exit("input %s changed after the ground truth was frozen; refusing to run" % ref)
        resmap[ref] = r
    instances = []
    for iid, inst in sorted(frozen["instances"].items()):
        t = tasks[inst["task"]]
        if t.get("agent_only") or (want and inst["task"] not in want):
            continue
        instances.append(dict(inst, id=iid))

    os.makedirs(OUT, exist_ok=True)
    work = os.path.join(OUT, "work-run")
    os.makedirs(work, exist_ok=True)
    # The recipes' PATH: the shs helper, then the directories holding the
    # tools they need, then the system directories.
    tool_dirs = []
    for t in ["jq", "zstd", "python3"] + (["docker"] if a.shs == "container" else []):
        w = shutil.which(t)
        if w and os.path.dirname(w) not in tool_dirs:
            tool_dirs.append(os.path.dirname(w))
    env_base = {"PATH": os.pathsep.join([os.path.join(HERE, "baselines", "shs")] + tool_dirs + ["/usr/bin", "/bin"]),
                "LC_ALL": "C", "HOME": work, "SHS_CONTAINER": SHS_NAME}
    # Recipes run with a scratch HOME, so the Docker CLI cannot find its
    # context (Colima or Docker Desktop keep the socket under the real home).
    if a.shs == "container":
        host = os.environ.get("DOCKER_HOST") or docker(
            "context", "inspect", "--format", "{{.Endpoints.docker.Host}}", check=False).stdout.strip()
        if host:
            env_base["DOCKER_HOST"] = host
    results, skipped, cold = [], {}, []

    if "jq" in tools:
        print("== jq", flush=True)
        for inst in instances:
            rec = gated(gate, "jq", inst, lambda: run_instance(
                "jq", os.path.join(HERE, "baselines", "jq", inst["task"] + ".sh"), inst, resmap, env_base, work))
            results.append(rec)
            print("  %-22s %s" % (inst["id"], "ok" if rec["correct"] else "WRONG"), flush=True)

    if "proto" in tools:
        # U0 only: the throwaway prototype, with the same decompression step as jq.
        print("== proto", flush=True)
        env = dict(env_base, PROTO=os.path.join(HERE, "baselines", "proto", "proto"))
        for inst in instances:
            rec = gated(gate, "proto", inst, lambda: run_instance(
                "proto", os.path.join(HERE, "baselines", "proto", inst["task"] + ".sh"), inst, resmap, env, work))
            results.append(rec)
            print("  %-22s %s" % (inst["id"], "ok" if rec["correct"] else "WRONG"), flush=True)

    bp, why = bloodpipe_binary()
    runs = []
    if "bloodpipe" in tools:
        if bp:
            runs.append(("bloodpipe", bp, None))
        else:
            skipped["bloodpipe"] = why
    if a.projection:
        runs.append(("projection", os.path.join(HERE, "baselines", "bloodpipe", "oracle-shim"), "plain-only"))
    for name, cmd, limit in runs:
        print("== %s" % name, flush=True)
        env = dict(env_base, BLOODPIPE=cmd)
        for inst in instances:
            if limit and any(resmap[r]["kind"] != "plain-file" for r in inst["inputs"].values()):
                skipped.setdefault(name + " instances", []).append(inst["id"])
                continue
            rec = gated(gate, name, inst, lambda: run_instance(
                name, os.path.join(HERE, "baselines", "bloodpipe", inst["task"] + ".sh"), inst, resmap, env, work))
            results.append(rec)
            print("  %-22s %s" % (inst["id"], "ok" if rec["correct"] else "WRONG"), flush=True)

    if "shs" in tools:
        print("== shs", flush=True)
        sets = {}
        for inst in instances:
            sets.setdefault(tuple(sorted(set(inst["inputs"].values()))), []).append(inst)
        timing = os.path.join(work, "shs-timing.txt")
        try:
            for n, (refs, insts) in enumerate(sorted(sets.items())):
                logdir = os.path.join(OUT, "shs-logs", "set-%02d" % n)
                renames = shs_stage_logs(refs, resmap, logdir)
                env = dict(env_base, SHS_TIMING=timing, SHS_LOGDIR=logdir)
                if a.shs == "native":
                    server = NativeShs(logdir)
                    url, c = server.start([resmap[r]["app_id"] for r in refs], env_base)
                    env["SHS_URL"] = url
                else:
                    server = None
                    c = shs_start(logdir, [resmap[r]["app_id"] for r in refs], timing)
                c.update(inputs=list(refs), set=n)
                cold.append(c)
                print("  set %d %s: cold %d ms to listed, %d ms to replayed%s" % (
                    n, ",".join(refs), c["cold_to_listed_ms"], c["cold_to_replayed_ms"],
                    " MISSING " + ",".join(c["missing"]) if c["missing"] else ""), flush=True)
                try:
                    for inst in insts:
                        rec = gated(gate, "shs", inst, lambda: run_instance(
                            "shs", os.path.join(HERE, "baselines", "shs", inst["task"] + ".sh"),
                            inst, resmap, env, work, timing, extra_prepare=renames))
                        rec["shs_cold_to_replayed_ms"] = c["cold_to_replayed_ms"]
                        results.append(rec)
                        print("  %-22s %s" % (inst["id"], "ok" if rec["correct"] else "WRONG"), flush=True)
                finally:
                    if server:
                        server.stop()
                    else:
                        shs_stop()
        finally:
            if a.shs == "container":
                shs_stop()

    doc = {"frozen_utc": frozen["frozen_utc"], "ran_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "skipped": skipped, "shs_cold_starts": cold, "results": results}
    with open(os.path.join(OUT, "results.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, sort_keys=True)
    with open(os.path.join(OUT, "results.md"), "w", encoding="utf-8") as f:
        f.write(render(doc, tasks))
    raw = write_raw(doc, gate, a)
    print("wrote eval/.out/results.json, eval/.out/results.md and %s" % os.path.relpath(raw, REPO))


def render(doc, tasks):
    # Runs the idle gate left unrun (incomplete) or a host mismatch stopped are listed in the raw file only.
    doc = dict(doc, results=[r for r in doc["results"] if r.get("state", "validated") == "validated"])
    tools = []
    for r in doc["results"]:
        if r["tool"] not in tools:
            tools.append(r["tool"])
    out = ["# Utility evaluation results", "",
           "Ground truth frozen %s; run %s. Wall time is host time per instance, warm for the History "
           "Server (its cold start is listed separately). Tokens are output bytes divided by four. "
           "Values in brackets exclude schema-discovery steps." % (doc["frozen_utc"], doc["ran_utc"]), ""]
    if doc["skipped"]:
        out += ["Skipped:", ""] + ["- %s: %s." % (k, v if isinstance(v, str) else ", ".join(v)) for k, v in doc["skipped"].items()] + [""]
    out += ["## Per task", "", "The table below totals each tool over each task's instances:", "",
            "| Task | Tool | Correct | Steps | Calls | Wall ms | Output bytes | Est. tokens |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for tid in sorted(tasks):
        for tool in tools:
            rs = [r for r in doc["results"] if r["task"] == tid and r["tool"] == tool]
            if not rs:
                continue
            out.append("| %s | %s | %d/%d | %d (%d) | %d | %.0f (%.0f) | %d (%d) | %d (%d) |" % (
                tid, tool, sum(r["correct"] for r in rs), len(rs),
                sum(r["steps"] for r in rs), sum(r["steps_excl_discover"] for r in rs),
                sum(r["calls"] for r in rs),
                sum(r["wall_ms"] for r in rs), sum(r["wall_ms_excl_discover"] for r in rs),
                sum(r["output_bytes"] for r in rs), sum(r["output_bytes_excl_discover"] for r in rs),
                sum(r["est_tokens"] for r in rs), sum(r["est_tokens_excl_discover"] for r in rs)))
    out += ["", "## Per instance", "", "The table below lists every graded run:", "",
            "| Instance | Tool | Correct | Steps | Calls | Wall ms | Output bytes | Wrong fields |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in sorted(doc["results"], key=lambda r: (r["instance"], r["tool"])):
        wrong = ", ".join("%s: got %s, expected %s" % (k, json.dumps(v["got"]), json.dumps(v["expected"]))
                          for k, v in r["fields"].items() if not v["ok"])
        out.append("| %s | %s | %s | %d | %d | %.0f | %d | %s |" % (
            r["instance"], r["tool"], "yes" if r["correct"] else "no", r["steps"], r["calls"],
            r["wall_ms"], r["output_bytes"], wrong.replace("|", "\\|") or "None."))
    if doc["shs_cold_starts"]:
        out += ["", "## History Server cold starts", "",
                "The table below lists each fresh server, from `docker run` to the applications being listed and replayed:", "",
                "| Set | Inputs | To listed ms | To replayed ms | Not listed |", "| --- | --- | --- | --- | --- |"]
        for c in doc["shs_cold_starts"]:
            out.append("| %d | %s | %d | %d | %s |" % (c["set"], ", ".join(c["inputs"]), c["cold_to_listed_ms"],
                                                      c["cold_to_replayed_ms"], ", ".join(c["missing"]) or "None."))
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    main()
