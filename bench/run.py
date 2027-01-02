#!/usr/bin/env python3
"""Bloodpipe scale benchmark harness (brief section 14). Python standard library and Docker.

Usage:
    run.py host                               print the host facts recorded with every run
    run.py validate CASE [--variant V]        load a generated log in the pinned History Server
                                              and check its counts against expected.json
    run.py shs CASE [--variant V] [options]   arm (a): the History Server, cold start and warm retrieval
    run.py bloodpipe CASE [--mode api|analyse] [--bin PATH] [options]
                                              arm (b): the Bloodpipe binary; skipped until it answers
    run.py proto CASE [options]               arm (c): proto/bloodpipe_proto.py api, a non-claim reference

CASE is a generator case (bench/gen/generate.py list) that has been generated.
V is plain, zstd or rolling. Results go to bench/.out/runs/<stamp>-<arm>-<case>-<variant>/.
See bench/README.md for the method and the honesty rules.
"""

import argparse
import base64
import datetime
import hashlib
import json
import os
import platform
import re
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import host as hostrec  # noqa: E402
import idle  # noqa: E402
import native  # noqa: E402
import stopping  # noqa: E402
import zstd_window  # noqa: E402
OUT = os.environ.get("BLOODPIPE_BENCH_OUT") or os.path.join(HERE, ".out")
GEN = os.path.join(OUT, "gen")
LOCK = os.path.join(HERE, "shs-native", "lock.json")
NATIVE_OUT = os.path.join(HERE, ".out", "shs-native")
DOCKER = os.environ.get("DOCKER") or shutil.which("docker") or "docker"

# FX1's pinned image (fixtures/README.md), the same one eval/run.py uses.
SHS_IMAGE = ("apache/spark:4.1.4-scala2.13-java21-python3-ubuntu@"
             "sha256:847f91f8bb2f28d632064dfe632d423020f8fd60b27c7704c0e5bf5b0c6432c7")
SHS_NAME = "bloodpipe-bench-shs"
STAGE_NAME = "bloodpipe-bench-stage"
VOLUME_PREFIX = "bloodpipe-bench-logs-"

# The fixed query set. {app}, {s} and {a} come from the case's expected.json;
# {s}/{a} is the stage attempt with the most terminal task attempts.
QUERIES = [
    ("Q01", "applications", "/applications"),
    ("Q02", "application", "/applications/{app}"),
    ("Q03", "jobs", "/applications/{app}/jobs"),
    ("Q04", "stages", "/applications/{app}/stages"),
    ("Q05", "all executors", "/applications/{app}/allexecutors"),
    ("Q06", "environment", "/applications/{app}/environment"),
    ("Q07", "largest stage attempt", "/applications/{app}/stages/{s}/{a}?details=false"),
    ("Q08", "task summary", "/applications/{app}/stages/{s}/{a}/taskSummary"),
    ("Q09", "five slowest tasks", "/applications/{app}/stages/{s}/{a}/taskList?sortBy=-runtime&length=5"),
    ("Q10", "SQL executions", "/applications/{app}/sql?details=false&length=1000000"),
]
FIRST = "Q04"  # The first answer: needs the full replay in the History Server.

# Fields the History Server fills from the file system or the clock, not from
# the log. They are dropped before answers are compared.
VOLATILE = {"lastUpdated", "lastUpdatedEpoch"}

# Runs inside the History Server container: one JSON command per stdin line,
# one JSON reply per stdout line. Times are taken in the container, so the
# docker exec round trip is not counted in per-request latencies.
FETCHER = r'''
import base64, json, os, sys, time, urllib.error, urllib.request
BASE = "http://127.0.0.1:18080/api/v1"
def get(p):
    t = time.monotonic()
    try:
        r = urllib.request.urlopen(BASE + p, timeout=7200)
        st, body = r.status, r.read()
    except urllib.error.HTTPError as e:
        st, body = e.code, e.read()
    except Exception as e:
        return {"path": p, "status": None, "error": repr(e)[:300], "ms": (time.monotonic() - t) * 1000}
    return {"path": p, "status": st, "ms": (time.monotonic() - t) * 1000, "bytes": len(body),
            "body": base64.b64encode(body).decode()}
def status(pid):
    out = {}
    try:
        for l in open("/proc/%s/status" % pid):
            k = l.split(":")[0]
            if k in ("VmRSS", "VmHWM", "Name"):
                out[k] = l.split()[1] if k == "Name" else int(l.split()[1]) * 1024
    except OSError:
        pass
    return out
def java():
    for d in os.listdir("/proc"):
        if d.isdigit():
            try:
                c = open("/proc/%s/cmdline" % d, "rb").read().split(b"\0")
            except OSError:
                continue
            if any(x.endswith(b"HistoryServer") for x in c) and c and c[0].endswith(b"java"):
                return d, [x.decode() for x in c if x]
    return None, []
def cg(name):
    try:
        return open("/sys/fs/cgroup/" + name).read()
    except OSError:
        return None
print(json.dumps({"ready": True, "t": time.monotonic()}), flush=True)
for line in sys.stdin:
    c = json.loads(line)
    if c["op"] == "wait_listed":
        t, n, ok = time.monotonic(), 0, False
        while time.monotonic() - t < c["timeout"]:
            n += 1
            try:
                body = urllib.request.urlopen(BASE + "/applications", timeout=10).read()
                if any(a.get("id") == c["app"] for a in json.loads(body)):
                    ok = True
                    break
            except Exception:
                pass
            time.sleep(0.05)
        print(json.dumps({"listed": ok, "ms": (time.monotonic() - t) * 1000, "polls": n}), flush=True)
    elif c["op"] == "get":
        print(json.dumps(get(c["path"])), flush=True)
    elif c["op"] == "mem":
        pid, cmd = java()
        stat = {}
        for l in (cg("memory.stat") or "").splitlines():
            k, v = l.split()
            if k in ("anon", "file", "kernel", "sock", "shmem"):
                stat[k] = int(v)
        print(json.dumps({"java_pid": pid, "java": status(pid) if pid else {}, "java_cmdline": cmd,
                          "fetcher": status("self"), "cgroup_current": int((cg("memory.current") or "0").strip()),
                          "cgroup_peak": int((cg("memory.peak") or "0").strip() or 0), "cgroup_max": (cg("memory.max") or "").strip(),
                          "cgroup_stat": stat, "cgroup_events": cg("memory.events")}), flush=True)
'''

# Samples the container's cgroup every 250 ms; runs inside the container.
SAMPLER = (r'while :; do set -- $(grep -E "^(anon|file) " /sys/fs/cgroup/memory.stat | tr "\n" " "); '
           r'echo "$(date +%s%N) $(cat /sys/fs/cgroup/memory.current) $2 $4"; sleep 0.25; done')


# ------------------------------------------------------------------ helpers

def started_utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="microseconds")


def now_stamp():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def sh(*cmd, check=False, timeout=60):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None if not check else sys.exit("%s: %s" % (cmd[0], e))
    if check and p.returncode:
        sys.exit("%s failed: %s" % (" ".join(cmd), p.stderr.strip()[-500:]))
    return p.stdout.strip() if p.returncode == 0 else None


def docker(*a, check=False, timeout=600):
    p = subprocess.run([DOCKER, *a], capture_output=True, text=True, timeout=timeout)
    if check and p.returncode:
        raise RuntimeError("docker %s: %s" % (" ".join(a[:3]), p.stderr.strip()[-800:]))
    return p


def summarise(xs):
    xs = [x for x in xs if x is not None]
    if not xs:
        return None
    return {"n": len(xs), "median": statistics.median(xs), "min": min(xs), "max": max(xs)}


def canonical(body):
    """Parse a JSON answer, drop volatile fields, and serialise it canonically."""
    def strip(o):
        if isinstance(o, dict):
            return {k: strip(v) for k, v in o.items() if k not in VOLATILE}
        if isinstance(o, list):
            return [strip(v) for v in o]
        return o
    return json.dumps(strip(json.loads(body)), sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def scrub(text):
    """Keep host paths out of published results: the repository and home become placeholders."""
    if not isinstance(text, str):
        return text
    return text.replace(REPO, "<repo>").replace(os.path.expanduser("~"), "<home>")


def digest(s):
    return hashlib.sha256(s.encode("utf-8") if isinstance(s, str) else s).hexdigest()


def load_case(case):
    root = os.path.join(GEN, case)
    try:
        man = json.load(open(os.path.join(root, "manifest.json")))
        exp = json.load(open(os.path.join(root, "expected.json")))
    except OSError:
        sys.exit("case %s has not been generated: run bench/gen/generate.py %s" % (case, case))
    return root, man, exp


def variant_entry(man, variant):
    for o in man["outputs"]:
        if o["variant"] == variant:
            return o
    sys.exit("case %s has no %s variant" % (man["case"], variant))


def log_path(man, variant):
    """The path a CLI is given: the file, or the rolling directory."""
    o = variant_entry(man, variant)
    return os.path.join(HERE, o["directory"] if "directory" in o else o["files"][0]["path"])


def queries(exp):
    la = exp["largest_stage_attempt"]
    return [(qid, name, path.format(app=exp["app_id"], s=la["stage_id"], a=la["attempt_id"]))
            for qid, name, path in QUERIES]


# ------------------------------------------------------------------ host facts

def pinned_path():
    """The pinned record for this platform (HST-06); Linux runners have none (E1)."""
    if os.environ.get("BLOODPIPE_HOST_PIN"):
        return os.environ["BLOODPIPE_HOST_PIN"]
    return os.path.join(HERE, "hosts", "macos-reference.json") if sys.platform == "darwin" else None


def host_record():
    """(record, pinned file name, match, differing fields) for this host, now."""
    rec = hostrec.collect(free_path=OUT if os.path.isdir(OUT) else HERE)
    path = pinned_path()
    if not path:
        # Linux runners are secondary and not pinned hardware (E1): there is nothing to match.
        return rec, None, True, []
    if not os.path.exists(path):
        return rec, None, False, ["no pinned host record"]
    ok, diffs = hostrec.match(hostrec.load_pin(path), rec)
    return rec, os.path.basename(path), ok, diffs


def host_facts():
    f = {"recorded_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
         "platform": platform.platform(), "machine": platform.machine(), "python": sys.version.split()[0],
         "load_average": [round(x, 2) for x in os.getloadavg()], "cpu_count": os.cpu_count()}
    if sys.platform == "darwin":
        q = lambda k: sh("sysctl", "-n", k)
        f.update(cpu=q("machdep.cpu.brand_string"), model=q("hw.model"),
                 performance_cores=q("hw.perflevel0.physicalcpu"), efficiency_cores=q("hw.perflevel1.physicalcpu"),
                 memory_bytes=int(q("hw.memsize") or 0),
                 os=" ".join(filter(None, [sh("sw_vers", "-productName"), sh("sw_vers", "-productVersion"),
                                           sh("sw_vers", "-buildVersion")])),
                 kernel=sh("uname", "-r"))
        batt = sh("pmset", "-g", "batt") or ""
        m = re.search(r"Now drawing from '([^']+)'", batt)
        f["power_source"] = m.group(1) if m else None
        pm = sh("pmset", "-g") or ""
        m = re.search(r"lowpowermode\s+(\d)", pm)
        f["low_power_mode"] = (m.group(1) == "1") if m else None
        disk = sh("diskutil", "info", "/") or ""
        for key, label in (("storage_solid_state", "Solid State"), ("storage_protocol", "Protocol"),
                           ("storage_file_system", "File System Personality")):
            m = re.search(r"%s:\s+(.+)" % re.escape(label), disk)
            f[key] = m.group(1).strip() if m else None
        vm = sh("vm_stat") or ""
        m = re.search(r"page size of (\d+)", vm)
        if m:
            pg = int(m.group(1))
            free = sum(int(x) for x in re.findall(r"Pages (?:free|speculative):\s+(\d+)", vm))
            f["memory_free_bytes_approx"] = free * pg
    else:
        try:
            cpu = open("/proc/cpuinfo").read()
            m = re.search(r"model name\s*:\s*(.+)", cpu)
            f["cpu"] = m.group(1) if m else None
            mem = open("/proc/meminfo").read()
            f["memory_bytes"] = int(re.search(r"MemTotal:\s+(\d+)", mem).group(1)) * 1024
            f["memory_available_bytes"] = int(re.search(r"MemAvailable:\s+(\d+)", mem).group(1)) * 1024
            osr = dict(l.split("=", 1) for l in open("/etc/os-release").read().splitlines() if "=" in l)
            f["os"] = osr.get("PRETTY_NAME", "").strip('"')
        except OSError:
            pass
        f["kernel"] = sh("uname", "-r")
        f["governor"] = sh("cat", "/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor")
    st = shutil.disk_usage(OUT if os.path.isdir(OUT) else HERE)
    f["out_dir_free_bytes"] = st.free
    return f


def docker_facts():
    f = {"image": SHS_IMAGE}
    v = docker("version", "--format", "{{json .}}")
    if v.returncode == 0:
        d = json.loads(v.stdout)
        f["docker_server"] = d.get("Server", {}).get("Version")
        f["docker_client"] = d.get("Client", {}).get("Version")
    i = docker("info", "--format", "{{json .}}")
    if i.returncode == 0:
        d = json.loads(i.stdout)
        f.update(vm_cpus=d.get("NCPU"), vm_memory_bytes=d.get("MemTotal"), vm_os=d.get("OperatingSystem"),
                 vm_kernel=d.get("KernelVersion"), docker_name=d.get("Name"), cgroup_version=d.get("CgroupVersion"))
    ctx = docker("context", "show")
    f["docker_context"] = ctx.stdout.strip() if ctx.returncode == 0 else None
    if f.get("docker_context", "").startswith("colima") and shutil.which("colima"):
        cl = sh("colima", "list", "--json")
        if cl:
            for line in cl.splitlines():
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("name") == f["docker_context"].replace("colima-", "") or \
                        (f["docker_context"] == "colima" and d.get("name") == "default"):
                    f["colima"] = {k: d.get(k) for k in ("name", "status", "arch", "cpus", "memory", "disk", "runtime")}
        f["vm_home_mount"] = "sshfs (logs are staged into a Docker volume on the VM's disk instead)"
    others = docker("ps", "--format", "{{.Names}}")
    f["other_running_containers"] = len([l for l in others.stdout.splitlines() if l and not l.startswith("bloodpipe-bench")])
    return f


# ------------------------------------------------------------------ History Server arm

def wait_for_quiet():
    """One Spark container at a time on this machine: wait for any other to finish."""
    waited = 0
    while True:
        p = docker("ps", "--format", "{{.Image}} {{.Names}}")
        busy = [l for l in p.stdout.splitlines() if l.startswith("apache/spark") and SHS_NAME not in l]
        if not busy:
            return waited
        if waited % 60 == 0:
            print("  waiting for another Spark container: %s" % busy[0].split()[-1], flush=True)
        time.sleep(5)
        waited += 5


def stage_volume(man, variant):
    """Copy one log into a fresh Docker volume on the VM's own disk (untimed)."""
    vol = VOLUME_PREFIX + man["case"] + "-" + variant
    docker("volume", "rm", "-f", vol)
    docker("volume", "create", vol, check=True)
    src = os.path.dirname(log_path(man, variant))
    # Only the variant's own directory is mounted, read-only; it holds the one log.
    docker("rm", "-f", STAGE_NAME)
    t = time.monotonic()
    docker("run", "--rm", "--name", STAGE_NAME, "--network", "none", "--memory", "512m", "--user", "0",
           "-v", "%s:/src:ro" % src, "-v", "%s:/logs" % vol, "--entrypoint", "sh", SHS_IMAGE,
           "-c", "cp -R /src/. /logs/ && chmod -R a+rX /logs && sync", check=True, timeout=7200)
    return vol, time.monotonic() - t


class Container:
    def __init__(self, vol, cfg):
        self.vol, self.cfg = vol, cfg
        self.samples, self.stats = [], []
        self.stop = threading.Event()

    def opts(self):
        o = ["-Dspark.history.fs.logDirectory=file:/logs", "-Dspark.history.fs.update.interval=1s",
             "-Dspark.history.ui.port=18080", "-Dspark.history.retainedApplications=50",
             "-Dspark.history.fs.cleaner.enabled=false"]
        if self.cfg["store"] == "disk":
            o.append("-Dspark.history.store.path=/tmp/shs-store")
        return " ".join(o)

    def start(self):
        docker("rm", "-f", SHS_NAME)
        cmd = ["run", "-d", "--name", SHS_NAME, "--platform", "linux/arm64", "--network", "none",
               "--hostname", "spark-fixture", "--add-host", "spark-fixture:127.0.0.1",
               "-e", "SPARK_LOCAL_IP=127.0.0.1", "-e", "SPARK_LOCAL_HOSTNAME=spark-fixture",
               "--memory", self.cfg["mem"], "--memory-swap", self.cfg["mem"], "--cpus", str(self.cfg["cpus"]),
               "-e", "SPARK_HISTORY_OPTS=" + self.opts(), "-e", "SPARK_DAEMON_MEMORY=" + self.cfg["heap"],
               "-e", "SPARK_NO_DAEMONIZE=1", "-e", "TZ=UTC", "-v", "%s:/logs:ro" % self.vol,
               "--entrypoint", "/usr/bin/nice", SHS_IMAGE, "-n", str(self.cfg["nice"]),
               "/opt/spark/bin/spark-class", "org.apache.spark.deploy.history.HistoryServer"]
        self.t0 = time.monotonic()
        docker(*cmd, check=True)
        self.t_running = time.monotonic()
        self.fetcher = subprocess.Popen([DOCKER, "exec", "-i", SHS_NAME, "python3", "-u", "-c", FETCHER],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        hello = json.loads(self.fetcher.stdout.readline())
        assert hello.get("ready")
        self.t_fetcher = time.monotonic()
        self.sampler = subprocess.Popen([DOCKER, "exec", SHS_NAME, "sh", "-c", SAMPLER],
                                        stdout=subprocess.PIPE, text=True, bufsize=1)
        threading.Thread(target=self._read_samples, daemon=True).start()
        threading.Thread(target=self._docker_stats, daemon=True).start()

    def _read_samples(self):
        for line in self.sampler.stdout:
            p = line.split()
            if len(p) == 4:
                self.samples.append([int(p[0]) // 1_000_000, int(p[1]), int(p[2]), int(p[3])])

    def _docker_stats(self):
        while not self.stop.is_set():
            p = docker("stats", "--no-stream", "--format", "{{json .}}", SHS_NAME, timeout=30)
            if p.returncode == 0 and p.stdout.strip():
                try:
                    d = json.loads(p.stdout)
                    self.stats.append([round(time.monotonic() - self.t0, 2), d.get("MemUsage"), d.get("CPUPerc")])
                except ValueError:
                    pass
            self.stop.wait(0.5)

    def call(self, **cmd):
        self.fetcher.stdin.write(json.dumps(cmd) + "\n")
        line = self.fetcher.stdout.readline()
        if not line:
            raise RuntimeError("fetcher exited; container log: " + docker("logs", "--tail", "20", SHS_NAME).stderr[-1500:])
        return json.loads(line)

    def close(self):
        self.stop.set()
        for p in (getattr(self, "fetcher", None), getattr(self, "sampler", None)):
            if p and p.poll() is None:
                p.kill()
        docker("rm", "-f", SHS_NAME)


def parse_mem_usage(s):
    """docker stats MemUsage "1.2GiB / 2.5GiB" -> bytes of the first figure."""
    if not s:
        return None
    m = re.match(r"([\d.]+)\s*([KMGT]?i?B)", s)
    if not m:
        return None
    mult = {"B": 1, "KiB": 2**10, "MiB": 2**20, "GiB": 2**30, "TiB": 2**40, "kB": 1e3, "MB": 1e6, "GB": 1e9}
    return int(float(m.group(1)) * mult.get(m.group(2), 1))


def validate_answers(exp, got, qs):
    """Check the History Server's answers against what the generator intended."""
    errs = []
    body = {}
    for qid, name, path in qs:
        r = got.get(qid)
        if not r or r.get("status") != 200:
            errs.append("%s %s: status %s %s" % (qid, path, r and r.get("status"), r and r.get("error", "")))
            continue
        try:
            body[qid] = json.loads(base64.b64decode(r["body"]))
        except ValueError:
            errs.append("%s: not JSON" % qid)
    if errs:
        return errs
    apps = [a for a in body["Q01"] if a.get("id") == exp["app_id"]]
    if len(apps) != 1 or not apps[0]["attempts"][0].get("completed"):
        errs.append("Q01: application not listed as completed")
    jobs = {j["jobId"]: j["status"] for j in body["Q03"]}
    want_jobs = {j["job_id"]: j["status"] for j in exp["jobs"]}
    if jobs != want_jobs:
        errs.append("Q03: jobs differ: %d listed, %d intended" % (len(jobs), len(want_jobs)))
    stages = {(s["stageId"], s["attemptId"]): s for s in body["Q04"]}
    want = {(s["stage_id"], s["attempt_id"]): s for s in exp["stages"]}
    if set(stages) != set(want):
        errs.append("Q04: %d stage attempts listed, %d intended" % (len(stages), len(want)))
    fields = [("status", "status"), ("num_tasks", "numTasks"), ("complete", "numCompleteTasks"),
              ("failed", "numFailedTasks"), ("killed", "numKilledTasks"), ("executor_run_ms", "executorRunTime"),
              ("shuffle_write_bytes", "shuffleWriteBytes"), ("shuffle_read_bytes", "shuffleReadBytes"),
              ("memory_spill_bytes", "memoryBytesSpilled"), ("disk_spill_bytes", "diskBytesSpilled")]
    bad = 0
    for k, w in want.items():
        s = stages.get(k)
        if not s:
            continue
        for ek, sk in fields:
            if ek in w and s.get(sk) != w[ek]:
                bad += 1
                if bad <= 5:
                    errs.append("Q04: stage %d.%d %s = %r, intended %r" % (k[0], k[1], sk, s.get(sk), w[ek]))
    total = sum(s["numCompleteTasks"] + s["numFailedTasks"] + s["numKilledTasks"] for s in body["Q04"])
    if total != exp["totals"]["terminal_attempts"]:
        errs.append("Q04: %d terminal task attempts, intended %d" % (total, exp["totals"]["terminal_attempts"]))
    if len(body["Q05"]) != exp["executors"]:
        errs.append("Q05: %d executors, intended %d" % (len(body["Q05"]), exp["executors"]))
    la = exp["largest_stage_attempt"]
    q7 = body["Q07"]
    if (q7.get("stageId"), q7.get("attemptId")) != (la["stage_id"], la["attempt_id"]):
        errs.append("Q07: wrong stage attempt")
    q9 = body["Q09"]
    if len(q9) != min(5, want[(la["stage_id"], la["attempt_id"])]["terminal_attempts"]) or \
            [t["duration"] for t in q9] != sorted((t["duration"] for t in q9), reverse=True):
        errs.append("Q09: not the five slowest tasks in order")
    if len(body["Q10"]) != exp["sql_executions"]:
        errs.append("Q10: %d SQL executions, intended %d" % (len(body["Q10"]), exp["sql_executions"]))
    return errs


def shs_once(vol, exp, cfg, rep, kind):
    qs = queries(exp)
    c = Container(vol, cfg)
    rec = {"rep": rep, "kind": kind, "load_before": [round(x, 2) for x in os.getloadavg()]}
    try:
        c.start()
        rec["docker_run_ms"] = round((c.t_running - c.t0) * 1000, 1)
        rec["fetcher_ready_ms"] = round((c.t_fetcher - c.t0) * 1000, 1)
        lst = c.call(op="wait_listed", app=exp["app_id"], timeout=cfg["timeout"])
        rec["listed"] = lst["listed"]
        rec["listed_ms"] = round((time.monotonic() - c.t0) * 1000, 1)
        if not lst["listed"]:
            rec["error"] = "not listed within %d s" % cfg["timeout"]
            rec["container_log_tail"] = docker("logs", "--tail", "40", SHS_NAME).stderr[-4000:]
            return rec, None
        first_path = dict((q[0], q[2]) for q in qs)[FIRST]
        r = c.call(op="get", path=first_path)
        rec["cold_first_answer_ms"] = round((time.monotonic() - c.t0) * 1000, 1)
        rec["first_answer_request_ms"] = round(r["ms"], 1)
        answers = {FIRST: r}
        rec["first_pass_ms"] = {FIRST: round(r["ms"], 1)}
        for qid, _, path in qs:
            if qid == FIRST:
                continue
            a = c.call(op="get", path=path)
            answers[qid] = a
            rec["first_pass_ms"][qid] = round(a["ms"], 1)
        rec["cold_all_answers_ms"] = round((time.monotonic() - c.t0) * 1000, 1)
        errs = validate_answers(exp, answers, qs)
        canon = {}
        for qid, a in answers.items():
            if a.get("status") == 200:
                canon[qid] = canonical(base64.b64decode(a["body"]))
        warm = {qid: [] for qid, _, _ in qs}
        for _ in range(cfg["warm_passes"]):
            for qid, _, path in qs:
                a = c.call(op="get", path=path)
                warm[qid].append(round(a["ms"], 1))
                if a.get("status") != 200 or canonical(base64.b64decode(a["body"])) != canon.get(qid):
                    errs.append("%s: warm answer differs from the first answer" % qid)
        rec["warm_ms"] = warm
        mem = c.call(op="mem")
        rec["memory"] = {
            "cgroup_peak_bytes": mem["cgroup_peak"], "cgroup_current_bytes": mem["cgroup_current"],
            "cgroup_max": mem["cgroup_max"], "cgroup_stat": mem["cgroup_stat"],
            "cgroup_oom_events": mem["cgroup_events"],
            "jvm_peak_rss_bytes": mem["java"].get("VmHWM"), "jvm_rss_bytes": mem["java"].get("VmRSS"),
            "fetcher_peak_rss_bytes": mem["fetcher"].get("VmHWM"),
            "sampled_peak_cgroup_bytes": max((s[1] for s in c.samples), default=None),
            "sampled_peak_anon_bytes": max((s[2] for s in c.samples), default=None),
            "docker_stats_peak_bytes": max((parse_mem_usage(s[1]) or 0 for s in c.stats), default=None),
            "docker_stats_samples": len(c.stats), "cgroup_samples": len(c.samples)}
        rec["jvm_cmdline"] = mem["java_cmdline"]
        rec["validated"] = not errs
        rec["validation_errors"] = errs[:20]
        if errs:
            logs = docker("logs", SHS_NAME).stderr
            rec["container_log_errors"] = [l[:400] for l in logs.splitlines()
                                           if "Error" in l or "Exception" in l][:20]
            for qid, a in answers.items():
                if a.get("status") not in (200, None) and a.get("body"):
                    rec.setdefault("error_bodies", {})[qid] = base64.b64decode(a["body"]).decode("utf-8", "replace")[:600]
        rec["answers"] = {qid: {"path": answers[qid]["path"], "status": answers[qid].get("status"),
                                "bytes": answers[qid].get("bytes"),
                                "canonical_sha256": digest(canon[qid]) if qid in canon else None}
                          for qid, _, _ in qs}
        rec["samples"] = c.samples
        rec["docker_stats"] = c.stats
        return rec, canon
    except Exception as e:  # recorded, never hidden
        rec["error"] = repr(e)[:2000]
        rec["container_log_tail"] = docker("logs", "--tail", "40", SHS_NAME).stderr[-4000:]
        st = docker("inspect", "-f", "{{.State.OOMKilled}} {{.State.ExitCode}}", SHS_NAME)
        rec["container_state"] = st.stdout.strip()
        return rec, None
    finally:
        c.close()


def run_shs(a, validate_only=False):
    root, man, exp = load_case(a.case)
    cfg = {"heap": a.heap, "mem": a.mem, "cpus": a.cpus, "store": a.store, "nice": a.nice,
           "warm_passes": 0 if validate_only else a.warm_passes, "timeout": a.timeout}
    reps = 1 if validate_only else 1 + a.reps
    run_dir = make_run_dir("validate" if validate_only else "shs", a.case, a.variant)
    print("History Server, %s/%s: %d run(s), heap %s, container cap %s, %s CPUs, %s store" % (
        a.case, a.variant, reps, a.heap, a.mem, a.cpus, a.store), flush=True)
    waited = wait_for_quiet()
    vol, stage_s = stage_volume(man, a.variant)
    results = {"arm": "shs", "case": a.case, "variant": a.variant, "config": cfg, "image": SHS_IMAGE,
               "spark_history_opts": Container(vol, cfg).opts(), "log": log_summary(man, a.variant),
               "host": host_facts(), "docker": docker_facts(), "staging_seconds": round(stage_s, 1),
               "waited_for_other_spark_s": waited, "queries": queries(exp), "runs": []}
    ref = None
    try:
        for i in range(reps):
            wait_for_quiet()
            kind = "first" if i == 0 else "warm"
            rec, canon = shs_once(vol, exp, cfg, i, kind)
            results["runs"].append(rec)
            ok = rec.get("validated")
            print("  run %d (%s): listed %s ms, first answer %s ms, all %s ms, JVM peak %s, cgroup peak %s, %s" % (
                i, kind, rec.get("listed_ms"), rec.get("cold_first_answer_ms"), rec.get("cold_all_answers_ms"),
                mib(rec.get("memory", {}).get("jvm_peak_rss_bytes")), mib(rec.get("memory", {}).get("cgroup_peak_bytes")),
                "valid" if ok else "INVALID: %s" % (rec.get("error") or rec.get("validation_errors"))), flush=True)
            if ok and ref is None:
                ref = canon
                save_reference(a.case, a.variant, exp, canon)
            if not ok and i == 0:
                break
    finally:
        docker("volume", "rm", "-f", vol)
    results["summary"] = summarise_shs(results["runs"])
    write_results(run_dir, results)
    return results


def save_reference(case, variant, exp, canon):
    d = os.path.join(OUT, "answers")
    os.makedirs(d, exist_ok=True)
    qs = queries(exp)
    ref = {"case": case, "variant": variant, "app_id": exp["app_id"],
           "answers": {qid: {"path": path, "canonical": canon[qid], "canonical_sha256": digest(canon[qid])}
                       for qid, _, path in qs if qid in canon}}
    with open(os.path.join(d, "%s-%s.json" % (case, variant)), "w") as f:
        json.dump(ref, f)


def load_reference(case, variant):
    d = os.path.join(OUT, "answers")
    for v in (variant, "plain", "zstd", "rolling"):
        p = os.path.join(d, "%s-%s.json" % (case, v))
        if os.path.exists(p):
            return json.load(open(p))
    return None


def summarise_shs(runs):
    ok = [r for r in runs if r.get("validated")]
    first = [r for r in ok if r["kind"] == "first"]
    warm = [r for r in ok if r["kind"] == "warm"]
    s = {"valid_runs": len(ok), "invalid_runs": len(runs) - len(ok)}
    for label, rs in (("first", first), ("warm", warm)):
        s[label] = {
            "listed_ms": summarise([r["listed_ms"] for r in rs]),
            "cold_first_answer_ms": summarise([r["cold_first_answer_ms"] for r in rs]),
            "cold_all_answers_ms": summarise([r["cold_all_answers_ms"] for r in rs]),
            "jvm_peak_rss_bytes": summarise([r["memory"]["jvm_peak_rss_bytes"] for r in rs]),
            "cgroup_peak_bytes": summarise([r["memory"]["cgroup_peak_bytes"] for r in rs]),
            "docker_stats_peak_bytes": summarise([r["memory"]["docker_stats_peak_bytes"] for r in rs]),
        }
    if ok:
        s["warm_retrieval_ms"] = {qid: summarise([x for r in ok for x in r["warm_ms"][qid]]) for qid in ok[0]["warm_ms"]}
        s["first_pass_ms"] = {qid: summarise([r["first_pass_ms"][qid] for r in ok]) for qid in ok[0]["first_pass_ms"]}
    return s


# ------------------------------------------------------------------ format 2: sessions, idle gate, host match, resume

TERMINAL = ("validated", "failed_validation", "failed", "incomplete")


def atomic_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, indent=1)
        f.write("\n")
    os.replace(tmp, path)


class Progress:
    """--resume PROGRESS: per cell, its run directory and completed repetitions (SCL-10, HST-05)."""

    def __init__(self, path):
        self.path = path
        self.data = {"format": 1, "cells": {}}
        if path and os.path.exists(path):
            with open(path) as f:
                self.data = json.load(f)

    def cell(self, key):
        return self.data["cells"].get(key)

    def update(self, key, run_dir, rep):
        if not self.path:
            return
        c = self.data["cells"].setdefault(key, {"run_dir": os.path.relpath(run_dir, OUT), "done": []})
        if rep not in c["done"]:
            c["done"].append(rep)
        atomic_json(self.path, self.data)


def gate_repetition(a, allow_pids=()):
    """The idle record and the host check before one repetition; (idle, host_ok, differs)."""
    rec = idle.gate(rehearsal=a.rehearsal, allow_pids=allow_pids)
    _, _, ok, diffs = host_record()
    return rec, ok, diffs


def session_name(a):
    return "rehearsal" if a.rehearsal else (a.session or "final")


def stop_after_hook(done_now):
    """Test hook: stop the process after N repetitions, as a kill would (bench/run_tests.py)."""
    n = os.environ.get("BLOODPIPE_TEST_STOP_AFTER")
    if n and done_now >= int(n):
        sys.exit(75)


# ------------------------------------------------------------------ the stopping rule (research R53)

MIB_ = 2 ** 20
TIMED_BUDGETS = {"n100k": (5000, 192 * MIB_), "n1m": (60000, 256 * MIB_), "hot1m": (60000, 256 * MIB_)}


def warm_validated(results):
    return [r for r in results["repetitions"] if r.get("kind") == "warm" and r.get("state") == "validated"]


def partner_shs(case, variant, session):
    """The History Server memory cell of the same case, variant and session, for an api cell run on its own
    (rehearsals; in the final session api runs in its pair, and on its own only after an in-memory failure,
    when this finds no validated warm run, so the cell has no verdict)."""
    best = None
    for d in os.listdir(os.path.join(OUT, "runs")) if os.path.isdir(os.path.join(OUT, "runs")) else []:
        if "-shs-native-%s-%s-memory" % (case, variant) not in d:
            continue
        try:
            r = json.load(open(os.path.join(OUT, "runs", d, "results.json")))
        except (OSError, ValueError):
            continue
        if r.get("case") == case and r.get("variant") == variant and r.get("session") == session and \
                r.get("configuration") == "memory" and (best is None or r.get("started_utc", "") > best.get("started_utc", "")):
            best = r
    return best


def cell_specs(results):
    """The verdicts this cell contributes to, with its validated warm figures (contracts/stopping-rule.md).
    An unpinned host (a Linux runner, E1) publishes per-runner medians and spreads and no verdict, so none,
    and such a cell runs all 10."""
    arm, case = results["arm"], results["case"]
    warm = warm_validated(results)
    if pinned_path() is None:
        return []
    if arm == "shs-native":
        if results.get("configuration") == "memory":
            return [{"name": "criteria_6_7", "kind": "pending",
                     "why": "run on its own, its figures are the denominators of criteria 6 and 7 for an api cell run "
                            "apart; the final session runs it in a pair instead"}]
        return []
    if arm == "bloodpipe-analyse":
        if results.get("capture"):
            dec = (results.get("log") or {}).get("decoded_bytes")
            return [{"name": "budget_time", "kind": "median_le", "sample": [r["wall_ms"] for r in warm],
                     "threshold": 500}] if dec is not None and dec < 5 * MIB_ else []
        if case in TIMED_BUDGETS:
            t, m = TIMED_BUDGETS[case]
            m += zstd_window.allowance((results.get("log") or {}).get("zstd_max_window_bytes"))
            return [{"name": "budget_time", "kind": "median_le", "sample": [r["wall_ms"] for r in warm], "threshold": t},
                    {"name": "budget_rss", "kind": "max_le", "threshold": m,
                     # bench/report.py judges the peak budget on the largest peak of every summarised run.
                     "sample": [r["peak_rss_bytes"] for r in results["repetitions"] if r.get("state") == "validated"]}]
        return []
    if arm == "bloodpipe-api" and not results.get("capture"):
        p = partner_shs(case, results["variant"], results["session"])
        pw = warm_validated(p) if p else []
        if not pw:
            return []
        results.setdefault("partner", {"arm": p["arm"], "started_utc": p.get("started_utc"),
                                       "configuration": p.get("configuration")})
        return [{"name": "criterion_6", "kind": "ratio_le", "numerator": [r["wall_ms"] for r in warm],
                 "denominator": [r["first_answer_s"] * 1000 for r in pw], "threshold": 0.1},
                {"name": "criterion_7", "kind": "ratio_le", "numerator": [r["peak_rss_bytes"] for r in warm],
                 "denominator": [r["memory"]["jvm_peak_rss_bytes"] for r in pw], "threshold": 0.25}]
    if arm == "bloodpipe-diff":
        # bench/report.py judges SO-23 on every summarised run, the first included.
        runs = [r for r in results["repetitions"] if r.get("state") == "validated"]
        return [{"name": "so23", "kind": "each_le",
                 "pairs": [(r["peak_rss_bytes"], max(r["sides"]["baseline"]["peak_rss_bytes"] or 0,
                                                     r["sides"]["candidate"]["peak_rss_bytes"] or 0) + 8 * MIB_)
                           for r in runs]}]
    return []


def stop_now(results, key, max_warm):
    """Evaluate the rule on the cell's warm repetitions so far; record it; True when the cell stops."""
    warm = [r for r in results["repetitions"] if r.get("kind") == "warm"]
    first = next((r for r in results["repetitions"] if r.get("kind") == "first"), None)
    if first is None or first.get("state") != "validated":
        results["stopping"] = stopping.record(key, len(warm), "the first run did not validate, so the cell stops",
                                              [], [], max_warm=max_warm)
        return True
    if any(r.get("state") != "validated" for r in warm):
        results["stopping"] = stopping.record(
            key, len(warm), "a warm repetition did not validate, so the cell is not full protocol and runs "
                            "to its maximum", [], [], max_warm=max_warm)
        return len(warm) >= max_warm
    specs = cell_specs(results)
    stop, reason, ev = stopping.decide(key, len(warm), specs, max_warm=max_warm)
    results["stopping"] = stopping.record(key, len(warm), reason, ev, specs, max_warm=max_warm)
    if results.get("partner"):
        results["stopping"]["partner"] = results["partner"]
    return stop


# ------------------------------------------------------------------ History Server arm, native

def native_homes(lock_path):
    plat = native.platform_key()
    root = os.path.join(NATIVE_OUT, plat)
    spark = os.environ.get("BLOODPIPE_SPARK_HOME") or os.path.join(root, "spark")
    java = os.environ.get("BLOODPIPE_JAVA_HOME")
    if not java:
        mac = os.path.join(root, "jdk", "Contents", "Home")
        java = mac if os.path.isdir(mac) else os.path.join(root, "jdk")
    if not os.environ.get("BLOODPIPE_SPARK_HOME"):
        p = subprocess.run([sys.executable, "-I", os.path.join(HERE, "shs-native", "fetch.py"), "verify",
                            "--lock", lock_path], capture_output=True, text=True)
        if p.returncode:
            sys.exit("the native History Server does not verify against the lock: %s" % p.stderr.strip())
    return plat, spark, java


def case_files(man, variant):
    """(source, relative name) for every file of a variant, for hard-link staging."""
    o = variant_entry(man, variant)
    files = []
    if "directory" in o:
        d = os.path.join(HERE, o["directory"])
        top = os.path.basename(d.rstrip("/"))
        for n in sorted(os.listdir(d)):
            files.append((os.path.join(d, n), os.path.join(top, n)))
    else:
        for f in o["files"]:
            src = os.path.join(HERE, f["path"])
            files.append((src, os.path.basename(src)))
    return files


def stage_case(case_root, man, variant):
    """A fresh directory on the generated case's volume holding hard links to the variant (SHC-03)."""
    dest = os.path.join(case_root, ".stage-%s-%s-%d" % (variant, now_stamp(), os.getpid()))
    try:
        return native.stage_links(case_files(man, variant), dest)
    except native.CrossVolume as e:
        sys.exit("staging refused: %s" % e)


def shs_native_once(a, cfg, exp, history, rep, kind):
    """One cold start of the native History Server: listed, Q04, Q01 to Q10, warm passes, stop."""
    qs = queries(exp)
    base = tempfile.mkdtemp(prefix="shs-run-", dir=os.path.join(OUT, "tmp"))
    port = native.free_port()
    dirs, props = native.run_dirs(base, cfg["configuration"], cfg["lock"]["config"], history, port)
    argv = native.command(cfg["lock"], cfg["platform"], cfg["spark_home"], cfg["java_home"], dirs["conf"],
                          cfg.get("daemon_memory"))
    env = native.env_for(cfg["java_home"], cfg["spark_home"], dirs["conf"], dirs["home"], cfg["daemon_memory"])
    vals = native.private_values(temps={tempfile.gettempdir(), os.path.realpath(tempfile.gettempdir()),
                                        os.environ.get("TMPDIR", ""), OUT, os.path.realpath(OUT)})
    rec = {"rep": rep, "kind": kind, "run_config": native.scrub_obj({"properties": props, "argv": argv,
                                                                     "environment": {k: env[k] for k in (
                                                                         "SPARK_DAEMON_MEMORY", "SPARK_LOCAL_IP", "TZ")}},
                                                                    vals)}
    srv = native.Server(argv, env, os.path.join(base, "server.log"), nice=cfg["nice"])
    url = "http://127.0.0.1:%d/api/v1" % port
    answers = {}

    def fail(state, why, reason=None):
        rec["state"] = state
        rec["error"] = native.scrub(why, vals)
        if reason:
            rec["reason"] = reason

    try:
        srv.start()
        listed = False
        while srv.elapsed() < cfg["timeout"]:
            if not srv.alive():
                break
            r = native.json_get(url + "/applications", timeout=10)
            if r["status"] == 200:
                try:
                    if any(x.get("id") == exp["app_id"] for x in json.loads(r["body"])):
                        listed = True
                        break
                except ValueError:
                    pass
            time.sleep(0.05)
        rec["listed_s"] = round(srv.elapsed(), 3)
        if not listed:
            last = "last poll: status %s%s" % (r.get("status"), ", %s" % r["error"] if r.get("error") else "") \
                if "r" in locals() else "never polled"
            fail("failed", ("server exited before listing the application" if not srv.alive()
                            else "not listed within %d s" % cfg["timeout"]) + " (%s)" % last)
            return rec, None
        rec["listeners"] = native.listeners(srv.pgid) or []
        bad = [l for l in rec["listeners"] if not native.loopback(l[0])]
        if bad or not rec["listeners"]:
            fail("failed", "listener not on loopback: %s" % bad if bad else "no listener found",
                 "non_loopback_listener")
            return rec, None
        paths = dict((q[0], q[2]) for q in qs)
        rec["first_pass_ms"] = {}
        for qid in [FIRST] + [q for q, _, _ in qs if q != FIRST]:
            r = native.json_get(url + paths[qid])
            answers[qid] = {"path": paths[qid], "status": r["status"], "error": r.get("error"),
                            "body": base64.b64encode(r["body"]).decode(), "bytes": r.get("bytes")}
            rec["first_pass_ms"][qid] = round(r["ms"], 1)
            if qid == FIRST:
                rec["first_answer_s"] = round(srv.elapsed(), 3)
        rec["all_answers_s"] = round(srv.elapsed(), 3)
        bad_status = [q for q, x in answers.items() if x["status"] != 200]
        if bad_status:
            fail("failed", "HTTP %s on %s" % (answers[bad_status[0]]["status"], ", ".join(sorted(bad_status))))
            return rec, None
        errs = validate_answers(exp, answers, qs)
        canon = {qid: canonical(base64.b64decode(x["body"])) for qid, x in answers.items()}
        warm = {qid: [] for qid, _, _ in qs}
        for _ in range(cfg["warm_passes"]):
            for qid, _, path in qs:
                r = native.json_get(url + path)
                warm[qid].append(round(r["ms"], 1))
                if r["status"] != 200 or canonical(r["body"]) != canon.get(qid):
                    errs.append("%s: warm answer differs from the first answer" % qid)
        rec["warm_ms"] = warm
        rec["answers"] = {qid: {"path": answers[qid]["path"], "status": answers[qid]["status"],
                                "bytes": answers[qid]["bytes"], "canonical_sha256": digest(canon[qid])}
                          for qid, _, _ in qs}
        rec["validation_errors"] = errs[:20]
        rec["state"] = "failed_validation" if errs else "validated"
        return rec, (None if errs else canon)
    except Exception as e:  # recorded, never hidden
        fail("failed", repr(e)[:2000])
        return rec, None
    finally:
        killed = srv.stop() if hasattr(srv, "proc") else False
        rec["stopped"] = "killed" if killed else "sigterm"
        log = srv.log_text()
        t = parse_time(log)
        rec["memory"] = {"jvm_peak_rss_bytes": t.get("peak_rss_bytes"),
                         "jvm_peak_footprint_bytes": t.get("peak_footprint_bytes"),
                         "tree_peak_rss_bytes": max(srv.samples, default=None), "tree_samples": len(srv.samples)}
        if rec.get("state") != "validated":
            rec["log_tail"] = native.scrub(native.tail(strip_time(log)), vals)
        if cfg["configuration"] == "disk":
            rec["store_bytes"] = ScratchWatch(dirs["store"]).size()
        shutil.rmtree(base, ignore_errors=True)


class NativeCell:
    """One native History Server cell (arm, case, variant, configuration), one repetition at a time."""

    def __init__(self, a, configuration, stage=None):
        self.a = a
        self.root, self.man, self.exp = load_case(a.case)
        os.makedirs(os.path.join(OUT, "tmp"), exist_ok=True)
        lock = native.load_lock(a.lock)
        plat, spark, java = native_homes(a.lock)
        daemon = a.daemon_memory or (lock.get("config", {}).get("environment", {}).get("SPARK_DAEMON_MEMORY") or "2g")
        self.cfg = {"configuration": configuration, "lock": lock, "platform": plat, "spark_home": spark,
                    "java_home": java, "daemon_memory": daemon, "nice": a.nice, "timeout": a.timeout,
                    "warm_passes": a.warm_passes}
        self.key = "shs-native/%s/%s/%s" % (a.case, a.variant, configuration)
        self.prog = Progress(a.resume)
        prev = self.prog.cell(self.key)
        self.reps = 1 + a.reps
        if prev:
            self.run_dir = os.path.join(OUT, prev["run_dir"])
            self.results = json.load(open(os.path.join(self.run_dir, "results.json")))
            self.done = set(prev["done"])
        else:
            self.run_dir = make_run_dir("shs-native", a.case, a.variant + "-" + configuration)
            rec, name, ok, _ = host_record()
            self.results = {"format": 2, "started_utc": started_utc(), "arm": "shs-native", "case": a.case,
                            "variant": a.variant, "configuration": configuration, "session": session_name(a),
                            "host": rec, "host_record": name, "host_match": ok,
                            "native_lock": {"sha256": native.lock_digest(a.lock), "configuration": configuration},
                            "config": {k: self.cfg[k] for k in ("daemon_memory", "nice", "timeout", "warm_passes",
                                                                "platform")},
                            "log": log_summary(self.man, a.variant), "queries": queries(self.exp), "repetitions": []}
            self.done = set()
        self.own_stage = stage is None
        self.history = stage
        print("native History Server, %s/%s (%s): up to %d run(s), heap %s, %s session" % (
            a.case, a.variant, configuration, self.reps - len(self.done), daemon, session_name(a)), flush=True)

    def complete(self):
        return len(self.done) >= self.reps

    def run_rep(self, i):
        a = self.a
        if self.history is None:
            self.history = stage_case(self.root, self.man, a.variant)
        kind = "first" if i == 0 else "warm"
        idle_rec, host_ok, diffs = gate_repetition(a)
        t_start = started_utc()
        if not host_ok:
            self.results["host_match"] = False
        if not idle_rec["accepted"]:
            rec = {"rep": i, "kind": kind, "state": "incomplete"}
        elif not host_ok:
            rec = {"rep": i, "kind": kind, "state": "failed", "reason": "host_mismatch", "host_differs": diffs}
        else:
            rec, canon = shs_native_once(a, self.cfg, self.exp, self.history, i, kind)
            if rec["state"] == "validated" and load_reference_exact(a.case, a.variant) is None:
                save_reference(a.case, a.variant, self.exp, canon)
        rec["idle"] = idle_rec
        rec["started_utc"] = t_start
        self.results["repetitions"].append(rec)
        self.results["repetitions"].sort(key=lambda r: r["rep"])
        self.results["summary"] = summarise_native(self.results["repetitions"])
        write_results(self.run_dir, self.results, quiet=True)
        self.prog.update(self.key, self.run_dir, i)
        self.done.add(i)
        m = rec.get("memory") or {}
        print("  shs run %d (%s): listed %s s, first answer %s s, all %s s, JVM peak %s, tree peak %s, %s" % (
            i, kind, rec.get("listed_s"), rec.get("first_answer_s"), rec.get("all_answers_s"),
            mib(m.get("jvm_peak_rss_bytes")), mib(m.get("tree_peak_rss_bytes")),
            rec["state"] + ("" if rec["state"] == "validated" else ": %s" % (
                rec.get("reason") or rec.get("error") or rec.get("validation_errors")))), flush=True)
        return rec

    @staticmethod
    def ends_cell(rec, i):
        return rec["state"] != "validated" and (i == 0 or rec.get("reason") in ("non_loopback_listener", "host_mismatch"))

    def close(self):
        if self.own_stage and self.history:
            shutil.rmtree(self.history, ignore_errors=True)

    def finish(self):
        write_results(self.run_dir, self.results)
        return self.results


def run_shs_native(a, configuration):
    cell = NativeCell(a, configuration)
    if cell.complete():
        print("%s: complete, nothing to resume" % cell.key, flush=True)
        return cell.results
    ran = 0
    try:
        for i in range(cell.reps):
            if i in cell.done:
                continue
            if i >= 1 and stop_now(cell.results, cell.key, a.reps):
                break
            rec = cell.run_rep(i)
            ran += 1
            if cell.ends_cell(rec, i):
                break
            stop_after_hook(ran)
    finally:
        cell.close()
    stop_now(cell.results, cell.key, a.reps)
    return cell.finish()


def load_reference_exact(case, variant):
    p = os.path.join(OUT, "answers", "%s-%s.json" % (case, variant))
    return json.load(open(p)) if os.path.exists(p) else None


def summarise_native(reps):
    ok = [r for r in reps if r.get("state") == "validated"]
    s = {state: sum(1 for r in reps if r.get("state") == state) for state in TERMINAL}
    for label, rs in (("first", [r for r in ok if r["kind"] == "first"]), ("warm", [r for r in ok if r["kind"] == "warm"])):
        s[label] = {k: summarise([r.get(k) for r in rs]) for k in ("listed_s", "first_answer_s", "all_answers_s")}
        s[label]["jvm_peak_rss_bytes"] = summarise([(r.get("memory") or {}).get("jvm_peak_rss_bytes") for r in rs])
        s[label]["tree_peak_rss_bytes"] = summarise([(r.get("memory") or {}).get("tree_peak_rss_bytes") for r in rs])
    return s


def run_shs_native_cells(a):
    """The memory configuration, then the disk configuration after an in-memory failure (SHC-06)."""
    if a.config:
        r = run_shs_native(a, a.config)
        return [r]
    r = run_shs_native(a, "memory")
    out = [r]
    first = next((x for x in r["repetitions"] if x["rep"] == 0), {})
    if first.get("state") == "failed" and first.get("reason") not in ("host_mismatch", "non_loopback_listener"):
        print("  the in-memory store failed on the first run; measuring the disk store", flush=True)
        out.append(run_shs_native(a, "disk"))
    return out


# ------------------------------------------------------------------ CLI arms (Bloodpipe and the prototype)

def time_cmd():
    if sys.platform == "darwin":
        return ["/usr/bin/time", "-l"]
    return ["/usr/bin/time", "-v"]


def parse_time(stderr):
    """Peak RSS in bytes from /usr/bin/time, normalised across platforms."""
    m = re.search(r"(\d+)\s+maximum resident set size", stderr)   # macOS: bytes
    if m:
        out = {"peak_rss_bytes": int(m.group(1))}
        m2 = re.search(r"(\d+)\s+peak memory footprint", stderr)
        if m2:
            out["peak_footprint_bytes"] = int(m2.group(1))
        return out
    m = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", stderr)  # Linux: KiB
    if m:
        return {"peak_rss_bytes": int(m.group(1)) * 1024}
    return {"peak_rss_bytes": None}


def strip_time(stderr):
    """Remove /usr/bin/time's own report from a process's stderr."""
    if sys.platform == "darwin":
        i = stderr.rfind("real")
        j = stderr.rfind("\n", 0, i)
        return stderr[:j + 1] if i >= 0 else stderr
    i = stderr.find("\tCommand being timed:")
    return stderr[:i] if i >= 0 else stderr


class ScratchWatch:
    """Track the high-water mark of bytes under a private temporary directory."""

    def __init__(self, path):
        self.path, self.peak, self.stop = path, 0, threading.Event()

    def size(self):
        total = 0
        for dp, _, fs in os.walk(self.path):
            for f in fs:
                try:
                    total += os.lstat(os.path.join(dp, f)).st_size
                except OSError:
                    pass
        return total

    def run(self):
        while not self.stop.is_set():
            self.peak = max(self.peak, self.size())
            self.stop.wait(0.05)

    def __enter__(self):
        self.t = threading.Thread(target=self.run, daemon=True)
        self.t.start()
        return self

    def __exit__(self, *exc):
        self.stop.set()
        self.t.join()
        self.peak = max(self.peak, self.size())


def run_cli(argv, nice, timeout):
    scratch = tempfile.mkdtemp(prefix="scratch-", dir=os.path.join(OUT, "tmp"))
    os.chmod(scratch, 0o700)
    env = {"PATH": "/usr/bin:/bin", "TMPDIR": scratch, "LC_ALL": "C", "TZ": "UTC"}
    cmd = ["nice", "-n", str(nice)] + time_cmd() + argv
    rec = {"load_before": [round(x, 2) for x in os.getloadavg()]}
    with ScratchWatch(scratch) as sw:
        t0 = time.monotonic()
        try:
            p = subprocess.run(cmd, capture_output=True, env=env, timeout=timeout)
            rec["wall_ms"] = round((time.monotonic() - t0) * 1000, 1)
            rec["exit"] = p.returncode
            err = p.stderr.decode("utf-8", "replace")
            rec.update(parse_time(err))
            rec["stderr_tail"] = scrub(strip_time(err)[-600:])
            out = p.stdout
        except subprocess.TimeoutExpired:
            rec["wall_ms"] = None
            rec["exit"] = "timeout"
            out = b""
    rec["scratch_peak_bytes"] = sw.peak
    rec["scratch_left_bytes"] = sw.size()
    shutil.rmtree(scratch, ignore_errors=True)
    return rec, out


def probe(argv_prefix, mode):
    """True if the binary answers on a small committed fixture; else the reason."""
    fx = os.path.join(REPO, "fixtures", "spark", "4.1.4", "plain", "events", "local-1798569272368")
    argv = argv_prefix + (["api", fx, "/applications"] if mode == "api" else ["analyse", fx, "--json"])
    try:
        p = subprocess.run(argv, capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        return "cannot run: %s" % scrub(str(e))
    if p.returncode != 0:
        return "exit %d on the probe (%s)" % (p.returncode, scrub(p.stderr.decode("utf-8", "replace").strip()[:200]))
    try:
        json.loads(p.stdout)
    except ValueError:
        return "probe output is not JSON"
    return True


def validate_analyse(exp, out):
    try:
        d = json.loads(out)
    except ValueError:
        return ["output is not JSON"]
    errs = []
    r = d.get("result") or {}
    t = exp["totals"]
    tasks = r.get("tasks") or {}
    if d.get("status") != "complete":
        errs.append("status %s" % d.get("status"))
    if tasks.get("success") != t["complete"]:
        errs.append("tasks.success %s, intended %d" % (tasks.get("success"), t["complete"]))
    if tasks.get("killed") != t["killed"]:
        errs.append("tasks.killed %s, intended %d" % (tasks.get("killed"), t["killed"]))
    if (tasks.get("failed") or 0) + (tasks.get("other") or 0) != t["failed"]:
        errs.append("tasks.failed+other %s, intended %d" % ((tasks.get("failed") or 0) + (tasks.get("other") or 0), t["failed"]))
    if tasks.get("speculative") != t["speculative"]:
        errs.append("tasks.speculative %s, intended %d" % (tasks.get("speculative"), t["speculative"]))
    jobs = r.get("jobs") or {}
    if jobs.get("succeeded") != t["jobs"] - t["failed_jobs"] or jobs.get("failed") != t["failed_jobs"]:
        errs.append("jobs %s, intended %d succeeded and %d failed" % (jobs, t["jobs"] - t["failed_jobs"], t["failed_jobs"]))
    return errs


def run_cli_arm(a, arm):
    root, man, exp = load_case(a.case)
    os.makedirs(os.path.join(OUT, "tmp"), exist_ok=True)
    if arm == "bloodpipe":
        prefix = [os.path.abspath(a.bin)]
        mode = a.mode
    else:
        prefix = [sys.executable, "-I", os.path.join(REPO, "proto", "bloodpipe_proto.py")]
        mode = "api"
        if a.variant != "plain":
            sys.exit("the prototype reads plain single-file logs only")
    run_dir = make_run_dir(arm + ("-" + mode if arm == "bloodpipe" else ""), a.case, a.variant)
    results = {"arm": arm, "mode": mode, "case": a.case, "variant": a.variant, "command": [scrub(x) for x in prefix],
               "claim": arm == "bloodpipe", "log": log_summary(man, a.variant), "host": host_facts(),
               "nice": a.nice, "runs": []}
    if arm == "proto":
        results["note"] = "Non-claim reference only: a throwaway Python prototype, never a Bloodpipe result."
    ok = probe(prefix, mode)
    if ok is not True:
        results["skipped"] = ok
        print("%s %s: skipped: %s" % (arm, mode, ok), flush=True)
        write_results(run_dir, results)
        return results
    path = log_path(man, a.variant)
    ref = None
    if mode == "api":
        ref = load_reference(a.case, a.variant)
        if ref is None:
            sys.exit("no History Server reference answers for %s: run `run.py shs %s` first; "
                     "no timing is accepted without them" % (a.case, a.case))
        results["reference"] = {"variant": ref["variant"],
                                "digests": {q: v["canonical_sha256"] for q, v in ref["answers"].items()}}
    qs = queries(exp)
    decoded = man["counts"]["decoded_bytes"]
    for i in range(1 + a.reps):
        rec = {"rep": i, "kind": "first" if i == 0 else "warm"}
        errs = []
        if mode == "analyse":
            r, out = run_cli(prefix + ["analyse", path, "--json"], a.nice, a.timeout)
            rec.update(r)
            if r["exit"] not in (0,):
                errs.append("exit %s" % r["exit"])
            errs += validate_analyse(exp, out)
            rec["output_sha256"] = digest(out)
        else:
            order = [FIRST] + [q for q, _, _ in qs if q != FIRST]
            paths = dict((q, p) for q, _, p in qs)
            rec["queries"] = {}
            for qid in order:
                r, out = run_cli(prefix + ["api", path, paths[qid]], a.nice, a.timeout)
                if r["exit"] != 0:
                    errs.append("%s exit %s" % (qid, r["exit"]))
                else:
                    try:
                        c = canonical(out)
                        if c != ref["answers"][qid]["canonical"]:
                            errs.append("%s differs from the History Server" % qid)
                    except (ValueError, KeyError):
                        errs.append("%s is not JSON or has no reference" % qid)
                r["output_sha256"] = digest(out)
                rec["queries"][qid] = r
            first = rec["queries"][FIRST]
            rec.update(wall_ms=first["wall_ms"], exit=first["exit"], peak_rss_bytes=first.get("peak_rss_bytes"),
                       scratch_peak_bytes=first["scratch_peak_bytes"])
            rec["all_queries_wall_ms"] = round(sum(q["wall_ms"] or 0 for q in rec["queries"].values()), 1)
            rec["max_query_peak_rss_bytes"] = max((q.get("peak_rss_bytes") or 0) for q in rec["queries"].values())
        rec["validated"] = not errs
        rec["validation_errors"] = errs[:20]
        if rec.get("wall_ms"):
            rec["throughput_decoded_mib_s"] = round(decoded / 2**20 / (rec["wall_ms"] / 1000), 1)
            rec["throughput_attempts_s"] = round(man["counts"]["terminal_attempts"] / (rec["wall_ms"] / 1000))
        results["runs"].append(rec)
        print("  %s %s run %d: %s ms, peak RSS %s, scratch %s, exit %s, %s" % (
            arm, mode, i, rec.get("wall_ms"), mib(rec.get("peak_rss_bytes")), mib(rec.get("scratch_peak_bytes")),
            rec.get("exit"), "valid" if rec["validated"] else "INVALID: %s" % errs[:3]), flush=True)
        if not rec["validated"] and i == 0:
            break
    ok = [r for r in results["runs"] if r["validated"]]
    results["summary"] = {
        "valid_runs": len(ok), "invalid_runs": len(results["runs"]) - len(ok),
        "first": {k: summarise([r.get(k) for r in ok if r["kind"] == "first"])
                  for k in ("wall_ms", "peak_rss_bytes", "scratch_peak_bytes", "all_queries_wall_ms", "max_query_peak_rss_bytes")},
        "warm": {k: summarise([r.get(k) for r in ok if r["kind"] == "warm"])
                 for k in ("wall_ms", "peak_rss_bytes", "scratch_peak_bytes", "all_queries_wall_ms", "max_query_peak_rss_bytes",
                           "throughput_decoded_mib_s", "throughput_attempts_s")},
        "exit_statuses": sorted({str(r.get("exit")) for r in results["runs"]}),
    }
    write_results(run_dir, results)
    return results


# ------------------------------------------------------------------ Bloodpipe arms, format 2 (SCL-03 to SCL-10)

BINARY_RECORD = os.path.join(REPO, "eval", "agent", "binary.json")
NON_RELEASE_FLAGS = ("--dev", "--asan", "--tsan", "--ubsan", "--pgo=generate", "--opt=0", "--opt 0")


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def libraries(path):
    """Linked library names and versions (otool -L or ldd), with paths reduced to base names."""
    cmd = ["otool", "-L", path] if sys.platform == "darwin" else ["ldd", path]
    out = sh(*cmd) or ""
    libs = []
    for line in out.splitlines()[1 if sys.platform == "darwin" else 0:]:
        line = line.strip()
        m = re.match(r"(\S+)(?:\s+=>\s+\S+)?\s*\((.*)\)", line)
        if m:
            libs.append("%s (%s)" % (os.path.basename(m.group(1)), m.group(2)))
    return libs


def write_provenance(binary, build_command, out):
    """A provenance record for a binary: its SHA-256, build command, toolchain and commit (SCL-10)."""
    rec = {"path": os.path.relpath(os.path.abspath(binary), REPO) if os.path.abspath(binary).startswith(REPO + os.sep)
           else os.path.basename(binary),
           "sha256": file_sha256(binary), "build_command": build_command,
           "blood_version": sh(os.path.expanduser("~/.blood/bin/blood"), "--version") or sh("blood", "--version"),
           "commit": sh("git", "-C", REPO, "rev-parse", "HEAD"),
           "dirty": bool(sh("git", "-C", REPO, "status", "--porcelain", "--untracked-files=no")),
           "libraries": libraries(binary)}
    atomic_json(out, rec)
    return rec


def check_release(binary, record_path):
    """The provenance block for results.json, or exit: only the recorded release build is measured."""
    try:
        rec = json.load(open(record_path))
    except (OSError, ValueError):
        sys.exit("refused: no provenance record at %s; build with `blood build --release` and record it with "
                 "`run.py provenance` (SCL-10)" % os.path.relpath(record_path, REPO))
    cmd = rec.get("build_command") or ""
    if not re.search(r"(^|\s)blood(\s+--\S+)*\s+build(\s|$)", cmd) or "--release" not in cmd.split() or \
            any(f in cmd for f in NON_RELEASE_FLAGS):
        sys.exit("refused: %s is not a release build (%r); measurements use `blood build --release` only" % (
            os.path.basename(binary), cmd))
    if file_sha256(binary) != rec.get("sha256"):
        sys.exit("refused: the binary's SHA-256 differs from its provenance record")
    return {k: rec.get(k) for k in ("path", "sha256", "build_command", "blood_version", "commit", "dirty", "libraries")}


def over_case(case):
    return case.endswith("-over")


def run_one(argv, a):
    r, out = run_cli(argv, a.nice, a.timeout)
    r.pop("load_before", None)
    return r, out


def bp_repetition(a, prefix, mode, exp, path, ref, qs, cand=None):
    """One repetition of a Bloodpipe arm; (record, validated output digest or None)."""
    rec, errs = {}, []
    if mode == "analyse":
        r, out = run_one(prefix + ["analyse", path, "--json"], a)
        rec.update(r)
        rec["output_sha256"] = digest(out)
        if over_case(a.case):
            if r["exit"] != 6:
                errs.append("exit %s, expected 6 (RESOURCE_LIMIT)" % r["exit"])
            if b"RESOURCE_LIMIT" not in out and "RESOURCE_LIMIT" not in (r.get("stderr_tail") or ""):
                errs.append("no RESOURCE_LIMIT code")
            if r["scratch_left_bytes"]:
                errs.append("%d bytes of scratch left behind" % r["scratch_left_bytes"])
        else:
            if r["exit"] != 0:
                errs.append("exit %s" % r["exit"])
            errs += validate_analyse(exp, out)
    elif mode == "api":
        order = [FIRST] + [q for q, _, _ in qs if q != FIRST]
        paths = dict((q, p) for q, _, p in qs)
        rec["query_order"], rec["queries"] = order, {}
        outs = []
        for qid in order:
            r, out = run_one(prefix + ["api", path, paths[qid]], a)
            r["output_sha256"] = digest(out)
            outs.append(out)
            if r["exit"] != 0:
                errs.append("%s exit %s" % (qid, r["exit"]))
            else:
                try:
                    if canonical(out) != ref["answers"][qid]["canonical"]:
                        errs.append("%s differs from the History Server" % qid)
                except (ValueError, KeyError):
                    errs.append("%s is not JSON or has no reference" % qid)
            rec["queries"][qid] = r
        q = rec["queries"]
        rec.update(wall_ms=q[FIRST]["wall_ms"], exit=q[FIRST]["exit"],
                   peak_rss_bytes=max((x.get("peak_rss_bytes") or 0) for x in q.values()),
                   scratch_peak_bytes=max(x["scratch_peak_bytes"] for x in q.values()),
                   scratch_left_bytes=sum(x["scratch_left_bytes"] for x in q.values()),
                   all_queries_wall_ms=round(sum(x["wall_ms"] or 0 for x in q.values()), 1),
                   output_sha256=digest(b"\0".join(outs)))
    else:  # diff: one process per case pair, peak RSS only (SO-23); no timing verdict.
        r, out = run_one(prefix + ["diff", path, cand["path"], "--json"], a)
        rec.update(r)
        rec["output_sha256"] = digest(out)
        if r["exit"] != 0:
            errs.append("exit %s" % r["exit"])
        sides = {}
        for side, p in (("baseline", path), ("candidate", cand["path"])):
            sr, _ = run_one(prefix + ["analyse", p, "--json"], a)
            sides[side] = {k: sr.get(k) for k in ("peak_rss_bytes", "exit", "wall_ms")}
        rec["sides"] = sides
    rec["validation_errors"] = errs[:20]
    rec["state"] = "failed_validation" if errs else "validated"
    if rec.get("exit") == "timeout" or (isinstance(rec.get("exit"), int) and rec["exit"] < 0):
        rec["state"] = "failed"
    return rec


EXIT_HOST_MISMATCH = 3   # bench/final.py stops the session (HST-06).
EXIT_MEMORY_FAILED = 4   # --config memory: the first run failed; bench/final.py may try the disk store.


def exit_status(reps):
    if any(x.get("reason") == "host_mismatch" for x in reps):
        return EXIT_HOST_MISMATCH
    return 0 if reps and all(x["state"] == "validated" for x in reps) else 1


class BpCell:
    """One Bloodpipe cell (api, analyse or diff on a case and variant), one repetition at a time."""

    def __init__(self, a, mode, stage=None):
        self.a, self.mode = a, mode
        self.root, self.man, self.exp = load_case(a.case)
        os.makedirs(os.path.join(OUT, "tmp"), exist_ok=True)
        self.binary = os.path.abspath(a.bin)
        prov = check_release(self.binary, a.binary_record)
        arm = "bloodpipe-" + mode
        self.qs = queries(self.exp)
        self.ref, self.cand = None, None
        if mode == "api":
            self.ref = load_reference_exact(a.case, a.variant)
            if self.ref is None:
                sys.exit("no History Server reference answers for %s/%s: run `run.py shs %s --variant %s --native` "
                         "first; no timing is accepted without them" % (a.case, a.variant, a.case, a.variant))
        if mode == "diff":
            if not a.candidate:
                sys.exit("--mode diff needs --candidate CASE")
            self.croot, self.cman, _ = load_case(a.candidate)
        variant_key = a.variant + ("-vs-" + a.candidate if mode == "diff" else "")
        self.key = "%s/%s/%s" % (arm, a.case, variant_key)
        self.prog = Progress(a.resume)
        prev = self.prog.cell(self.key)
        self.reps = 1 + a.reps
        if prev:
            self.run_dir = os.path.join(OUT, prev["run_dir"])
            self.results = json.load(open(os.path.join(self.run_dir, "results.json")))
            self.done = set(prev["done"])
        else:
            self.run_dir = make_run_dir(arm, a.case, variant_key)
            hrec, name, ok, _ = host_record()
            self.results = {"format": 2, "started_utc": started_utc(), "arm": arm, "mode": mode, "case": a.case,
                            "variant": a.variant, "session": session_name(a), "host": hrec, "host_record": name,
                            "host_match": ok, "binary": prov, "nice": a.nice, "log": log_summary(self.man, a.variant),
                            "repetitions": []}
            if mode == "api":
                self.results["queries"] = self.qs
                self.results["reference"] = {"variant": self.ref["variant"],
                                             "digests": {q: v["canonical_sha256"] for q, v in self.ref["answers"].items()}}
            if mode == "diff":
                self.results["candidate"] = {"case": a.candidate, "variant": a.variant,
                                             "log": log_summary(self.cman, a.variant)}
            self.done = set()
        self.own_stage = stage is None
        self.stage, self.cstage = stage, None
        self.first_digest = next((r.get("output_sha256") for r in self.results["repetitions"]
                                  if r["state"] == "validated"), None)
        print("%s, %s/%s: up to %d run(s), %s session" % (arm, a.case, variant_key, self.reps - len(self.done),
                                                        session_name(a)), flush=True)

    def complete(self):
        return len(self.done) >= self.reps

    def paths(self):
        a = self.a
        staged = lambda d, m: os.path.join(d, case_files(m, a.variant)[0][1].split(os.sep)[0])  # noqa: E731
        if self.stage is None:
            self.stage = stage_case(self.root, self.man, a.variant)
        if self.mode == "diff" and self.cstage is None:
            self.cstage = stage_case(self.croot, self.cman, a.variant)
            self.cand = {"path": staged(self.cstage, self.cman)}
        return staged(self.stage, self.man)

    def run_rep(self, i):
        a = self.a
        path = self.paths()
        kind = "first" if i == 0 else "warm"
        idle_rec, host_ok, diffs = gate_repetition(a)
        t_start = started_utc()
        if not host_ok:
            self.results["host_match"] = False
        if not idle_rec["accepted"]:
            rec = {"state": "incomplete"}
        elif not host_ok:
            rec = {"state": "failed", "reason": "host_mismatch", "host_differs": diffs}
        else:
            rec = bp_repetition(a, [self.binary], self.mode, self.exp, path, self.ref, self.qs, self.cand)
            if rec["state"] == "validated":
                if self.first_digest is None:
                    self.first_digest = rec["output_sha256"]
                elif rec["output_sha256"] != self.first_digest:
                    rec["state"], rec["reason"] = "failed_validation", "output_differs"
                    rec["validation_errors"] = ["output differs from the cell's first validated output (SC-03)"]
            if rec.get("wall_ms") and self.mode != "diff":
                rec["throughput_decoded_mib_s"] = round(self.man["counts"]["decoded_bytes"] / 2**20 /
                                                        (rec["wall_ms"] / 1000), 1)
        rec.update(rep=i, kind=kind, idle=idle_rec, started_utc=t_start)
        self.results["repetitions"].append(rec)
        self.results["repetitions"].sort(key=lambda r: r["rep"])
        self.results["summary"] = summarise_bp(self.results["repetitions"])
        write_results(self.run_dir, self.results, quiet=True)
        self.prog.update(self.key, self.run_dir, i)
        self.done.add(i)
        print("  %s run %d (%s): %s ms, peak RSS %s, scratch %s, exit %s, %s" % (
            self.mode, i, kind, rec.get("wall_ms"), mib(rec.get("peak_rss_bytes")), mib(rec.get("scratch_peak_bytes")),
            rec.get("exit"), rec["state"] + ("" if rec["state"] == "validated" else ": %s" % (
                rec.get("reason") or rec.get("validation_errors")))), flush=True)
        return rec

    @staticmethod
    def ends_cell(rec, i):
        return rec["state"] != "validated" and (i == 0 or rec.get("reason") == "host_mismatch")

    def close(self):
        for d in ((self.stage if self.own_stage else None), self.cstage):
            if d:
                shutil.rmtree(d, ignore_errors=True)

    def finish(self):
        write_results(self.run_dir, self.results)
        return self.results


def run_bloodpipe(a):
    """The Bloodpipe arms in format 2: api, analyse or diff, with provenance, gate, host match and resume."""
    cell = BpCell(a, a.mode)
    if cell.complete():
        print("%s: complete, nothing to resume" % cell.key, flush=True)
        return cell.results
    ran = 0
    try:
        for i in range(cell.reps):
            if i in cell.done:
                continue
            if i >= 1 and stop_now(cell.results, cell.key, a.reps):
                break
            rec = cell.run_rep(i)
            ran += 1
            if cell.ends_cell(rec, i):
                break
            stop_after_hook(ran)
    finally:
        cell.close()
    stop_now(cell.results, cell.key, a.reps)
    return cell.finish()


def summarise_bp(reps):
    ok = [r for r in reps if r.get("state") == "validated"]
    s = {state: sum(1 for r in reps if r.get("state") == state) for state in TERMINAL}
    for label, rs in (("first", [r for r in ok if r["kind"] == "first"]), ("warm", [r for r in ok if r["kind"] == "warm"])):
        s[label] = {k: summarise([r.get(k) for r in rs]) for k in (
            "wall_ms", "peak_rss_bytes", "scratch_peak_bytes", "all_queries_wall_ms")}
    s["exit_statuses"] = sorted({str(r.get("exit")) for r in reps if "exit" in r})
    return s


# ------------------------------------------------------------------ lightweight parser arm (SHC-08; research R48)

REF_OUT = os.path.join(OUT, "ref-parser")


def ref_parser_bin():
    return os.path.join(HERE, ".out", "ref-parser", native.platform_key(), "venv", "bin", "spark-log-parser")


def ref_totals(parsed):
    """The totals spark_log_parser's output exposes in common with the generator's expected counts."""
    return {"jobs": len((parsed.get("jobData") or {}).get("job_id") or []),
            "stage_attempts": len((parsed.get("stageData") or {}).get("stage_id") or []),
            "terminal_attempts": len((parsed.get("taskData") or {}).get("task_id") or [])}


def ref_once(a, parser, path):
    res = tempfile.mkdtemp(prefix="ref-result-", dir=os.path.join(OUT, "tmp"))
    try:
        r, _ = run_one([parser, "-l", path, "-r", res], a)
        parsed = None
        for n in os.listdir(res):
            if n.startswith("parsed-") and n.endswith(".json"):
                with open(os.path.join(res, n)) as f:
                    parsed = json.load(f)
        return r, parsed
    finally:
        shutil.rmtree(res, ignore_errors=True)


def run_ref_parser(a):
    """--probe: record which validated totals the parser exposes; otherwise measure it on those only."""
    root, man, exp = load_case(a.case)
    os.makedirs(os.path.join(OUT, "tmp"), exist_ok=True)
    os.makedirs(REF_OUT, exist_ok=True)
    parser = a.parser or ref_parser_bin()
    if not os.path.exists(parser):
        sys.exit("spark_log_parser is not installed: run `bench/shs-native/fetch.py fetch-ref`")
    probe_path = os.path.join(REF_OUT, "probe-%s.json" % a.case)
    t = exp["totals"]
    want = {"jobs": t["jobs"], "stage_attempts": t["stage_attempts"], "terminal_attempts": t["terminal_attempts"]}
    stage = stage_case(root, man, a.variant)
    path = os.path.join(stage, case_files(man, a.variant)[0][1].split(os.sep)[0])
    try:
        if a.probe:
            r, parsed = ref_once(a, parser, path)
            got = ref_totals(parsed) if parsed else {}
            matching = [k for k in want if got.get(k) == want[k]]
            pr = {"case": a.case, "variant": a.variant, "exit": r["exit"],
                  "compared": {k: {"expected": want[k], "exposed": got.get(k)} for k in want},
                  "matching": matching, "measured": bool(matching)}
            if not matching:
                pr["reason"] = ("no output (exit %s)" % r["exit"]) if parsed is None else \
                    "its output matches none of the validated totals (jobs, stage attempts, terminal task attempts)"
            atomic_json(probe_path, pr)
            if not matching:
                # An excluded arm is published with its reason (SHC-08): a format-2 file with no repetitions.
                hrec, name, ok, _ = host_record()
                write_results(make_run_dir("ref-parser", a.case, a.variant), {
                    "format": 2, "started_utc": started_utc(), "arm": "ref-parser", "claim": False, "case": a.case, "variant": a.variant,
                    "session": session_name(a), "host": hrec, "host_record": name, "host_match": ok,
                    "probe": pr, "validated_on": [], "log": log_summary(man, a.variant), "repetitions": []}, quiet=True)
            print("ref-parser probe on %s: %s" % (a.case, "measured on %s" % ", ".join(matching) if matching
                                                  else "excluded: %s" % pr["reason"]), flush=True)
            return 0
        try:
            pr = json.load(open(probe_path))
        except OSError:
            sys.exit("no probe for %s: run `run.py ref-parser %s --probe` first" % (a.case, a.case))
        if not pr.get("measured"):
            print("ref-parser excluded on %s: %s" % (a.case, pr.get("reason")), flush=True)
            return 1
        key = "ref-parser/%s/%s" % (a.case, a.variant)
        prog = Progress(a.resume)
        prev = prog.cell(key)
        if prev:
            run_dir = os.path.join(OUT, prev["run_dir"])
            results = json.load(open(os.path.join(run_dir, "results.json")))
            done = set(prev["done"])
        else:
            hrec, name, ok, _ = host_record()
            results = {"format": 2, "started_utc": started_utc(), "arm": "ref-parser", "claim": False, "case": a.case, "variant": a.variant,
                       "session": session_name(a), "host": hrec, "host_record": name, "host_match": ok,
                       "note": "Non-claim reference arm: Sync Computing's spark_log_parser at the lock's commit.",
                       "validated_on": pr["matching"], "probe": pr, "log": log_summary(man, a.variant),
                       "repetitions": []}
            run_dir = make_run_dir("ref-parser", a.case, a.variant)
            done = set()
        for i in range(1 + a.reps):
            if i in done:
                continue
            if i >= 1 and stop_now(results, key, a.reps):
                break
            idle_rec, host_ok, diffs = gate_repetition(a)
            if not idle_rec["accepted"]:
                rec = {"state": "incomplete"}
            elif not host_ok:
                rec = {"state": "failed", "reason": "host_mismatch", "host_differs": diffs}
                results["host_match"] = False
            else:
                r, parsed = ref_once(a, parser, path)
                rec = dict(r)
                got = ref_totals(parsed) if parsed else {}
                errs = ["exit %s" % r["exit"]] if r["exit"] != 0 else []
                errs += ["%s %s, expected %s" % (k, got.get(k), want[k]) for k in pr["matching"] if got.get(k) != want[k]]
                rec.update(validation_errors=errs, state="failed_validation" if errs else "validated")
            rec.update(rep=i, kind="first" if i == 0 else "warm", idle=idle_rec)
            results["repetitions"].append(rec)
            results["repetitions"].sort(key=lambda x: x["rep"])
            results["summary"] = summarise_bp(results["repetitions"])
            write_results(run_dir, results, quiet=True)
            prog.update(key, run_dir, i)
            print("  ref-parser run %d: %s ms, peak RSS %s, %s" % (i, rec.get("wall_ms"), mib(rec.get("peak_rss_bytes")),
                                                                rec["state"]), flush=True)
            if rec["state"] != "validated" and (i == 0 or rec.get("reason") == "host_mismatch"):
                break
        stop_now(results, key, a.reps)
        write_results(run_dir, results)
        return 0 if all(x["state"] == "validated" for x in results["repetitions"]) else 1
    finally:
        shutil.rmtree(stage, ignore_errors=True)


# ------------------------------------------------------------------ real captures (section 14's small fixtures; REF-05)

GOLDEN_DIRS = [os.path.join(REPO, "goldens", "shs-4.1.4"), os.path.join(REPO, "goldens", ".local", "shs-4.1.4")]


def capture_decoded(path):
    """Decoded bytes of a capture: from its FX1 MANIFEST.json when it has one, else the file sizes."""
    d = os.path.abspath(path)
    while d != REPO and d != "/":
        m = os.path.join(d, "MANIFEST.json")
        # Exact name only: on a case-insensitive file system a generated case's manifest.json would match.
        if os.path.isdir(d) and "MANIFEST.json" in os.listdir(d):
            man = json.load(open(m))
            if "layout" in man:
                return sum(f.get("decoded_bytes", 0) for f in man.get("files", [])) or None
        d = os.path.dirname(d)
    if os.path.isdir(path):
        return None
    return os.path.getsize(path)


def capture_log(path):
    """The log a CLI is given: the capture's events entry when PATH is a capture directory."""
    if os.path.isdir(os.path.join(path, "events")):
        entries = sorted(os.listdir(os.path.join(path, "events")))
        return os.path.join(path, "events", entries[0])
    return path


def golden_requests(name):
    """The golden's Q01 to Q04-shaped requests for a capture, with their bodies (api mode)."""
    sys.path.insert(0, os.path.join(REPO, "goldens"))
    import check as golden_check  # noqa: E402
    for root in GOLDEN_DIRS:
        d = os.path.join(root, name)
        if os.path.exists(os.path.join(d, "manifest.json")):
            man, resp, blob = golden_check.load_golden(d)
            want = []
            for ent in resp:
                p = ent["path"]
                if "?" in p:
                    continue
                parts = p.strip("/").split("/")
                if parts == ["applications"] or (len(parts) == 2 and parts[0] == "applications") or \
                        (len(parts) == 3 and parts[2] in ("jobs", "stages")):
                    want.append((p, ent["status"], blob[ent["body"]["offset"]:ent["body"]["offset"] + ent["body"]["bytes"]]))
            return want, man.get("incomplete", False)
    return None, False


def api_answer_status(exit_code, golden_status):
    """The HTTP status an `api` exit code stands for, as goldens/check.py's spec001 map gives it (0 is 2xx,
    2 is 400 or 404, 3 is 500 or 503): the golden's status when the exit code stands for it, else "exit N"."""
    sys.path.insert(0, os.path.join(REPO, "goldens"))
    import check as golden_check  # noqa: E402
    ok = golden_check.status_ok(exit_code, golden_status, golden_check.PRESETS["spec001"])
    return golden_status if ok else "exit %s" % exit_code


def reducer_status(log):
    """The status oracle/reduce.py's `analyse` gives a capture: what its report must say (compacted and cut
    captures are rightly partial)."""
    p = subprocess.run([sys.executable, "-I", os.path.join(REPO, "oracle", "reduce.py"), "analyse", "--", log],
                       capture_output=True, text=True)
    try:
        return json.loads(p.stdout).get("status")
    except ValueError:
        return None


def run_capture(a):
    """analyse (or api, against the History Server golden) on one real capture, in format 2."""
    os.makedirs(os.path.join(OUT, "tmp"), exist_ok=True)
    binary = os.path.abspath(a.bin)
    prov = check_release(binary, a.binary_record)
    log = capture_log(os.path.abspath(a.path))
    arm = "bloodpipe-" + a.mode
    reqs, incomplete = (golden_requests(a.name) if a.mode == "api" else (None, False))
    if a.mode == "api" and not reqs:
        sys.exit("no History Server golden for %s: api answers cannot be validated" % a.name)
    key = "%s/%s/capture" % (arm, a.name)
    prog = Progress(a.resume)
    prev = prog.cell(key)
    if prev:
        run_dir = os.path.join(OUT, prev["run_dir"])
        results = json.load(open(os.path.join(run_dir, "results.json")))
        done = set(prev["done"])
    else:
        hrec, name, ok, _ = host_record()
        results = {"format": 2, "started_utc": started_utc(), "arm": arm, "mode": a.mode, "case": a.name, "variant": "capture", "capture": True,
                   "session": session_name(a), "host": hrec, "host_record": name, "host_match": ok, "binary": prov,
                   "nice": a.nice, "log": {"case": a.name, "decoded_bytes": capture_decoded(a.path),
                                           "zstd_max_window_bytes": zstd_window.max_window(log),
                                           "path": os.path.relpath(log, REPO)}, "repetitions": []}
        if a.mode == "analyse":
            results["log"]["expected_status"] = reducer_status(log)
        run_dir = make_run_dir(arm, a.name, "capture")
        done = set()
    sys.path.insert(0, os.path.join(REPO, "eval", "parity"))
    first = next((r.get("output_sha256") for r in results["repetitions"] if r["state"] == "validated"), None)
    for i in range(1 + a.reps):
        if i in done:
            continue
        if i >= 1 and stop_now(results, key, a.reps):
            break
        idle_rec, host_ok, diffs = gate_repetition(a)
        if not idle_rec["accepted"]:
            rec = {"state": "incomplete"}
        elif not host_ok:
            rec = {"state": "failed", "reason": "host_mismatch", "host_differs": diffs}
            results["host_match"] = False
        elif a.mode == "analyse":
            r, out = run_one([binary, "analyse", log, "--json"], a)
            rec = dict(r, output_sha256=digest(out))
            want = results["log"].get("expected_status") or "complete"
            want_exit = {"complete": 0, "partial": 4}.get(want)
            errs = ["exit %s, expected %s" % (r["exit"], want_exit)] if r["exit"] != want_exit else []
            try:
                got = json.loads(out).get("status")
                if got != want:
                    errs.append("status %s, the reference reducer's %s" % (got, want))
            except ValueError:
                errs.append("output is not JSON")
            rec.update(validation_errors=errs, state="failed_validation" if errs else "validated")
        else:
            import diff as parity  # noqa: E402  (eval/parity/diff.py: the documented normalisations)
            rec, errs, outs = {"queries": {}}, [], []
            for path, status, body in reqs:
                r, out = run_one([binary, "api", log, path], a)
                outs.append(out)
                got = out[:-1] if out.endswith(b"\n") else out
                st = api_answer_status(r["exit"], status)
                _, ok, note = parity.compare((status, body), (st, got), incomplete)
                if not ok:
                    errs.append("%s: %s" % (path, note))
                rec["queries"][path] = r
            q = rec["queries"].values()
            rec.update(wall_ms=round(sum(x["wall_ms"] or 0 for x in q), 1), exit=max(x["exit"] for x in q),
                       peak_rss_bytes=max((x.get("peak_rss_bytes") or 0) for x in q),
                       scratch_peak_bytes=max(x["scratch_peak_bytes"] for x in q),
                       scratch_left_bytes=sum(x["scratch_left_bytes"] for x in q),
                       output_sha256=digest(b"\0".join(outs)), validation_errors=errs[:20],
                       state="failed_validation" if errs else "validated")
        if rec["state"] == "validated":
            if first is None:
                first = rec["output_sha256"]
            elif rec["output_sha256"] != first:
                rec.update(state="failed_validation", reason="output_differs")
        rec.update(rep=i, kind="first" if i == 0 else "warm", idle=idle_rec)
        results["repetitions"].append(rec)
        results["repetitions"].sort(key=lambda x: x["rep"])
        results["summary"] = summarise_bp(results["repetitions"])
        write_results(run_dir, results, quiet=True)
        prog.update(key, run_dir, i)
        print("  %s %s run %d: %s ms, peak RSS %s, %s" % (arm, a.name, i, rec.get("wall_ms"),
                                                          mib(rec.get("peak_rss_bytes")), rec["state"]), flush=True)
        if rec["state"] != "validated" and (i == 0 or rec.get("reason") == "host_mismatch"):
            break
    stop_now(results, key, a.reps)
    write_results(run_dir, results)
    return results


# ------------------------------------------------------------------ interleaved comparison pairs (research R53)

def pair_specs(shs_res, api_res, k):
    """Criteria 6 and 7 on the first k warm repetitions of each arm."""
    sw, aw = warm_validated(shs_res)[:k], warm_validated(api_res)[:k]
    return [{"name": "criterion_6", "kind": "ratio_le", "numerator": [r["wall_ms"] for r in aw],
             "denominator": [r["first_answer_s"] * 1000 for r in sw], "threshold": 0.1},
            {"name": "criterion_7", "kind": "ratio_le", "numerator": [r["peak_rss_bytes"] for r in aw],
             "denominator": [r["memory"]["jvm_peak_rss_bytes"] for r in sw], "threshold": 0.25}]


def pair_stop_now(shs, api, key, max_warm):
    """The stopping rule for a History Server and Bloodpipe api pair, written into both cells' records."""
    sr, ar = shs.results, api.results
    firsts = [next((r for r in x["repetitions"] if r.get("kind") == "first"), None) for x in (sr, ar)]
    warms = [[r for r in x["repetitions"] if r.get("kind") == "warm"] for x in (sr, ar)]
    k = min(len(warms[0]), len(warms[1]))
    if any(f is None or f.get("state") != "validated" for f in firsts):
        stop, reason, ev, specs = True, "a first run did not validate, so the pair stops", [], []
    elif any(r.get("state") != "validated" for w in warms for r in w):
        stop, reason, ev, specs = k >= max_warm, ("a warm repetition did not validate, so the pair is not full "
                                                  "protocol and runs to its maximum"), [], []
    else:
        specs = pair_specs(sr, ar, k) if pinned_path() is not None else []
        stop, reason, ev = stopping.decide(key, k, specs, max_warm=max_warm)
    for x, other in ((sr, api), (ar, shs)):
        x["stopping"] = stopping.record(key, len([r for r in x["repetitions"] if r.get("kind") == "warm"]),
                                        reason, ev, specs, max_warm=max_warm)
        x["stopping"]["paired_with"] = {"arm": other.results["arm"], "run": os.path.basename(other.run_dir)}
    return stop


def run_pair(a):
    """The History Server (memory store) and Bloodpipe api for one case and variant, interleaved: the History
    Server's first run, then api's first run (validated against it), then warm pairs whose order alternates,
    the History Server first in odd pairs; the stopping rule is applied to the pair after each warm pair from
    the 5th. Each History Server repetition is still a fresh cold start, and each api repetition ten fresh
    processes. Exit 4 when the History Server's in-memory first run fails, so bench/final.sh can run the disk
    store and then api on its own."""
    key = "pair/%s/%s" % (a.case, a.variant)
    root, man, _ = load_case(a.case)
    stage = stage_case(root, man, a.variant)
    a.config = "memory"
    shs, api = None, None
    try:
        shs = NativeCell(a, "memory", stage=stage)
        if 0 not in shs.done:
            shs.run_rep(0)
        first = next((r for r in shs.results["repetitions"] if r["rep"] == 0), {})
        if first.get("state") != "validated":
            # The same test fresh and on resume: only a server failure in memory leads to the disk store (SHC-06).
            stop_now(shs.results, shs.key, a.reps)
            if first.get("reason") == "host_mismatch":
                return EXIT_HOST_MISMATCH
            return EXIT_MEMORY_FAILED if first.get("state") == "failed" and \
                first.get("reason") != "non_loopback_listener" else 1
        api = BpCell(a, "api", stage=stage)
        if 0 not in api.done:
            rec = api.run_rep(0)
            if api.ends_cell(rec, 0):
                pair_stop_now(shs, api, key, a.reps)
                return EXIT_HOST_MISMATCH if rec.get("reason") == "host_mismatch" else 1
        ran = 0
        for j in range(1, 1 + a.reps):
            if j in shs.done and j in api.done:
                continue
            if pair_stop_now(shs, api, key, a.reps):
                break
            order = (shs, api) if j % 2 else (api, shs)
            ended = False
            for cell in order:
                if j not in cell.done:
                    rec = cell.run_rep(j)
                    # A host mismatch, or a History Server listening beyond loopback, ends the pair at once.
                    if cell.ends_cell(rec, j):
                        ended = True
                        break
            ran += 1
            if ended:
                break
            stop_after_hook(ran)
        pair_stop_now(shs, api, key, a.reps)
        reps = shs.results["repetitions"] + api.results["repetitions"]
        return exit_status(reps)
    finally:
        for cell in (shs, api):
            if cell is not None:
                cell.close()
                cell.finish()
        shutil.rmtree(stage, ignore_errors=True)


# ------------------------------------------------------------------ results

def mib(b):
    return "%.1f MiB" % (b / 2**20) if b else "n/a"


def log_summary(man, variant):
    o = variant_entry(man, variant)
    return {"case": man["case"], "variant": variant, "app_id": man["app_id"],
            # The largest window the frame headers declare (T038; the brief's high-window allowance).
            "zstd_max_window_bytes": zstd_window.max_window(log_path(man, variant)),
            "terminal_attempts": man["counts"]["terminal_attempts"], "stage_attempts": man["counts"]["stage_attempts"],
            "decoded_bytes": man["counts"]["decoded_bytes"], "decoded_sha256": man["counts"]["decoded_sha256"],
            "encoded_bytes": sum(f["bytes"] for f in o["files"]), "files": len(o["files"]),
            "file_sha256": [f["sha256"] for f in o["files"]], "generator_version": man["generator_version"],
            "seed": man["seed"]}


def make_run_dir(arm, case, variant):
    """A new run directory; stamps are to the second, so a second cell of the same name waits for the next."""
    while True:
        d = os.path.join(OUT, "runs", "%s-%s-%s-%s" % (now_stamp(), arm, case, variant))
        try:
            os.makedirs(d)
            return d
        except FileExistsError:
            time.sleep(0.2)


def write_results(run_dir, results, quiet=False):
    atomic_json(os.path.join(run_dir, "results.json"), results)
    if not quiet:
        print("results: %s" % os.path.relpath(os.path.join(run_dir, "results.json"), OUT), flush=True)


# ------------------------------------------------------------------ main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("host")
    p.add_argument("--pin", metavar="PATH", help="write this host's pinned record to PATH (HST-06)")

    def common(p, variant="plain"):
        p.add_argument("case")
        p.add_argument("--variant", default=variant, choices=["plain", "zstd", "rolling", "zstd21"])
        p.add_argument("--reps", type=int, default=10,
                       help="the most warm repetitions after the first run (default 10); from the 5th, the stopping "
                            "rule (bench/stopping.py) may end the cell earlier")
        p.add_argument("--nice", type=int, default=10)
        p.add_argument("--timeout", type=int, default=3600)

    for name in ("validate", "shs"):
        p = sub.add_parser(name)
        common(p)
        p.add_argument("--heap", default="2g", help="SPARK_DAEMON_MEMORY, the JVM -Xmx (default 2g)")
        p.add_argument("--mem", default="2560m", help="container memory cap, no swap (default 2560m)")
        p.add_argument("--cpus", default="2")
        p.add_argument("--store", default="memory", choices=["memory", "disk"],
                       help="memory: the default in-memory KV store; disk: spark.history.store.path")
        p.add_argument("--warm-passes", type=int, default=10, help="query-set passes per container after the first")
        p.add_argument("--native", action="store_true",
                       help="the native History Server from bench/shs-native/lock.json (slice 004; the published arm)")
        p.add_argument("--config", choices=["memory", "disk"], default=None,
                       help="native: one configuration only (default: memory, then disk after an in-memory failure)")
        p.add_argument("--lock", default=LOCK)
        p.add_argument("--daemon-memory", default=None, help="native: SPARK_DAEMON_MEMORY (default: the lock's)")
        p.add_argument("--rehearsal", action="store_true", help="record the idle gate without refusing; never published")
        p.add_argument("--session", default=None, help="the final session's ID")
        p.add_argument("--resume", metavar="PROGRESS", default=None, help="skip repetitions the progress file records")
    p = sub.add_parser("bloodpipe")
    common(p)
    p.add_argument("--bin", default=os.path.join(REPO, "bloodpipe"))
    p.add_argument("--mode", default="api", choices=["api", "analyse", "diff"])
    p.add_argument("--binary-record", default=BINARY_RECORD,
                   help="the binary's provenance record (default eval/agent/binary.json, written by task T039)")
    p.add_argument("--candidate", default=None, help="--mode diff: the candidate case")
    p.add_argument("--rehearsal", action="store_true", help="record the idle gate without refusing; never published")
    p.add_argument("--session", default=None, help="the final session's ID")
    p.add_argument("--resume", metavar="PROGRESS", default=None, help="skip repetitions the progress file records")
    p = sub.add_parser("pair", help="the History Server (memory store) and Bloodpipe api, interleaved (R53)")
    common(p)
    p.add_argument("--lock", default=LOCK)
    p.add_argument("--daemon-memory", default=None)
    p.add_argument("--warm-passes", type=int, default=10)
    p.add_argument("--bin", default=os.path.join(REPO, "bloodpipe"))
    p.add_argument("--binary-record", default=BINARY_RECORD)
    p.add_argument("--rehearsal", action="store_true")
    p.add_argument("--session", default=None)
    p.add_argument("--resume", metavar="PROGRESS", default=None)
    p = sub.add_parser("capture", help="Bloodpipe on one real capture (section 14's small fixtures; REF-05)")
    p.add_argument("path")
    p.add_argument("--name", required=True, help="the capture's input ID, as in the golden index")
    p.add_argument("--mode", default="analyse", choices=["analyse", "api"])
    p.add_argument("--bin", default=os.path.join(REPO, "bloodpipe"))
    p.add_argument("--binary-record", default=BINARY_RECORD)
    p.add_argument("--reps", type=int, default=10)
    p.add_argument("--nice", type=int, default=0)
    p.add_argument("--timeout", type=int, default=3600)
    p.add_argument("--rehearsal", action="store_true")
    p.add_argument("--session", default=None)
    p.add_argument("--resume", metavar="PROGRESS", default=None)
    p = sub.add_parser("ref-parser", help="the lightweight parser arm, a non-claim reference (SHC-08)")
    common(p)
    p.add_argument("--probe", action="store_true", help="record which validated totals its output exposes")
    p.add_argument("--parser", default=None, help="the spark-log-parser command (default: the fetched one)")
    p.add_argument("--rehearsal", action="store_true")
    p.add_argument("--session", default=None)
    p.add_argument("--resume", metavar="PROGRESS", default=None)
    p = sub.add_parser("provenance", help="record a binary's SHA-256, build command and toolchain (SCL-10)")
    p.add_argument("--bin", required=True)
    p.add_argument("--build-command", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("proto")
    common(p)
    a = ap.parse_args()

    def stop(*_):
        if not getattr(a, "native", False) and a.cmd in ("shs", "validate"):
            docker("rm", "-f", SHS_NAME)
        sys.exit(130)
    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)

    if a.cmd == "host":
        if a.pin:
            hostrec.write_pin(a.pin, hostrec.collect(free_path=OUT if os.path.isdir(OUT) else HERE))
            print("pinned: %s; review it for private values before committing" % os.path.relpath(a.pin, REPO))
            return
        rec, name, ok, diffs = host_record()
        print(json.dumps({"host": rec, "host_record": name, "host_match": ok, "host_differs": diffs}, indent=1))
        sys.exit(0 if ok else 1)
    elif a.cmd == "validate":
        r = run_shs(a, validate_only=True)
        run = r["runs"][0] if r["runs"] else {}
        ok = bool(run.get("validated"))
        root, man, exp = load_case(a.case)
        out = os.path.join(root, "validation-%s.json" % a.variant)
        with open(out, "w") as f:
            json.dump({"case": a.case, "variant": a.variant, "loaded": run.get("listed"), "validated": ok,
                       "errors": run.get("validation_errors") or run.get("error"),
                       "stage_attempts_listed": exp["totals"]["stage_attempts"] + exp["totals"]["skipped_stages"] if ok else None,
                       "terminal_attempts": exp["totals"]["terminal_attempts"] if ok else None,
                       "image": SHS_IMAGE, "listed_ms": run.get("listed_ms"),
                       "cold_first_answer_ms": run.get("cold_first_answer_ms")}, f, indent=1)
        print("%s/%s: %s" % (a.case, a.variant, "History Server counts equal the generator's" if ok else "FAILED"))
        sys.exit(0 if ok else 1)
    elif a.cmd == "shs" and a.native:
        if a.nice == 10 and "--nice" not in sys.argv:
            a.nice = 0   # contracts/native-shs.md: niceness 0, as for the Bloodpipe arms.
        rs = run_shs_native_cells(a)
        reps = [x for r in rs for x in r["repetitions"]]
        first = next((x for x in rs[0]["repetitions"] if x["rep"] == 0), {})
        if a.config == "memory" and first.get("state") == "failed" and \
                first.get("reason") not in ("host_mismatch", "non_loopback_listener"):
            sys.exit(EXIT_MEMORY_FAILED)
        sys.exit(exit_status(rs[-1]["repetitions"] if not any(x.get("reason") == "host_mismatch" for x in reps)
                             else reps))
    elif a.cmd == "shs":
        r = run_shs(a)
        sys.exit(0 if r["summary"]["invalid_runs"] == 0 and r["summary"]["valid_runs"] else 1)
    elif a.cmd == "pair":
        if a.nice == 10 and "--nice" not in sys.argv:
            a.nice = 0
        a.mode, a.candidate = "api", None
        sys.exit(run_pair(a))
    elif a.cmd == "capture":
        r = run_capture(a)
        reps = r["repetitions"]
        sys.exit(exit_status(reps))
    elif a.cmd == "ref-parser":
        if a.nice == 10 and "--nice" not in sys.argv:
            a.nice = 0
        sys.exit(run_ref_parser(a))
    elif a.cmd == "provenance":
        rec = write_provenance(a.bin, a.build_command, a.out)
        print("recorded %s (%s)" % (rec["path"], rec["sha256"][:12]))
    elif a.cmd == "bloodpipe":
        if a.nice == 10 and "--nice" not in sys.argv:
            a.nice = 0
        r = run_bloodpipe(a)
        sys.exit(exit_status(r["repetitions"]))
    else:
        r = run_cli_arm(a, a.cmd)
        sys.exit(0 if r.get("skipped") or (r["summary"]["invalid_runs"] == 0) else 1)


if __name__ == "__main__":
    main()
