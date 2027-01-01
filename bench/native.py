#!/usr/bin/env python3
"""The native History Server arm's mechanics (slice 004 SHC-02 to SHC-06; contracts/native-shs.md).

bench/run.py `shs --native` uses this module: per-run configuration
directories, hard-link staging on the generated case's own volume (SHC-03),
the launch of the lock's command under /usr/bin/time in its own process
group, process-group memory samples, the loopback listener check, the stop
with SIGTERM, and scrub() for the private values a native run exposes.
"""

import getpass
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

LOG_TAIL = 4000
STOP_GRACE_S = 30


# ------------------------------------------------------------------ private values

def private_values(user=None, hosts=None, home=None, repo=None, temps=None):
    """[(value, placeholder)] for scrub(), longest first, so a path is replaced before its parts."""
    user = user if user is not None else _user()
    home = home if home is not None else os.path.expanduser("~")
    repo = repo if repo is not None else REPO
    if hosts is None:
        hosts = set()
        for h in (socket.gethostname(), _fqdn()):
            if h:
                hosts.add(h)
                hosts.add(h.split(".")[0])
    if temps is None:
        temps = {tempfile.gettempdir(), os.path.realpath(tempfile.gettempdir()), os.environ.get("TMPDIR", "")}
    pairs = []
    for t in temps:
        if t and len(t) > 1:
            pairs.append((t.rstrip("/"), "<tmp>"))
    for p, ph in ((repo, "<repo>"), (os.path.realpath(repo), "<repo>"), (home, "<home>"),
                  (os.path.realpath(home), "<home>")):
        if p and len(p) > 1:
            pairs.append((p.rstrip("/"), ph))
    for h in hosts:
        if h and h not in ("localhost",):
            pairs.append((h, "<host>"))
    pairs.sort(key=lambda kv: -len(kv[0]))
    return pairs, user


def _user():
    try:
        return getpass.getuser()
    except (KeyError, OSError):
        return os.environ.get("USER") or ""


def _fqdn():
    try:
        return socket.getfqdn()
    except OSError:
        return ""


def scrub(text, values=None):
    """Replace the user name, host names, home, repository and temporary paths with placeholders."""
    if not isinstance(text, str):
        return text
    pairs, user = values or private_values()
    for v, ph in pairs:
        if ph == "<host>":
            text = re.sub(r"(?<![A-Za-z0-9-])%s(?![A-Za-z0-9-])" % re.escape(v), ph, text)
        else:
            text = text.replace(v, ph)
    # GitHub-hosted runners: the `runner` user and fv-az* host names.
    text = re.sub(r"\bfv-az[0-9A-Za-z-]*", "<host>", text)
    if user:
        text = re.sub(r"(?<![A-Za-z0-9_.-])%s(?![A-Za-z0-9_-])" % re.escape(user), "<user>", text)
    text = re.sub(r"(?<![A-Za-z0-9_.-])runner(?![A-Za-z0-9_-])", "<user>", text)
    return text


def scrub_obj(o, values=None):
    values = values or private_values()
    if isinstance(o, str):
        return scrub(o, values)
    if isinstance(o, list):
        return [scrub_obj(x, values) for x in o]
    if isinstance(o, dict):
        return {k: scrub_obj(v, values) for k, v in o.items()}
    return o


# ------------------------------------------------------------------ staging (SHC-03)

class CrossVolume(Exception):
    pass


def stage_links(files, dest, stat=os.stat):
    """Hard-link each (source, relative name) into the new directory dest, on the sources' volume."""
    parent = os.path.dirname(os.path.abspath(dest))
    dev = stat(parent).st_dev
    for src, _ in files:
        if stat(src).st_dev != dev:
            raise CrossVolume("%s is on another volume than the staging directory; a hard link cannot "
                              "stage it, and a copy would not be the same file" % os.path.basename(src))
    os.makedirs(dest)
    for src, rel in files:
        target = os.path.join(dest, rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        os.link(src, target)
    return dest


# ------------------------------------------------------------------ configuration

def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def write_conf(conf_dir, properties):
    os.makedirs(conf_dir, exist_ok=True)
    with open(os.path.join(conf_dir, "spark-defaults.conf"), "w") as f:
        for k in sorted(properties):
            f.write("%s %s\n" % (k, properties[k]))


def run_dirs(base, configuration, lock_config, history, port):
    """Fresh conf, local and (disk) store directories, and the pinned properties for one run."""
    d = {k: os.path.join(base, k) for k in ("conf", "local", "store", "home")}
    for k in ("local", "home"):
        os.makedirs(d[k])
    props = dict(lock_config.get("properties") or {})
    props.update({"spark.history.fs.logDirectory": "file:" + history, "spark.local.dir": d["local"],
                  "spark.history.ui.port": str(port)})
    if configuration == "disk":
        os.makedirs(d["store"])
        props["spark.history.store.path"] = d["store"]
    write_conf(d["conf"], props)
    return d, props


def command(lock, platform, spark_home, java_home, conf_dir, daemon_memory=None):
    argv = lock["command"].get(platform)
    if not argv:
        raise RuntimeError("the lock has no launcher command for %s: run fetch.py record-command" % platform)
    out = []
    for a in argv:
        a = a.replace("${SPARK_HOME}", spark_home).replace("${JAVA_HOME}", java_home).replace("${SPARK_CONF_DIR}", conf_dir)
        if daemon_memory and re.fullmatch(r"-Xmx\S+", a):
            a = "-Xmx" + daemon_memory
        out.append(a)
    return out


# ------------------------------------------------------------------ the running server

def time_cmd():
    return ["/usr/bin/time", "-l"] if sys.platform == "darwin" else ["/usr/bin/time", "-v"]


def group_rss(pgid):
    """Summed RSS in bytes of every process in the group, from `ps` (KiB on both platforms)."""
    args = ["ps", "-axo", "pgid=,rss="] if sys.platform == "darwin" else ["ps", "-eo", "pgid=,rss="]
    try:
        out = subprocess.run(args, capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    total = 0
    for line in out.splitlines():
        p = line.split()
        if len(p) == 2 and p[0] == str(pgid):
            total += int(p[1]) * 1024
    return total


def children(pid):
    args = ["ps", "-axo", "pid=,ppid="] if sys.platform == "darwin" else ["ps", "-eo", "pid=,ppid="]
    out = subprocess.run(args, capture_output=True, text=True).stdout
    return [int(a) for a, b in (l.split() for l in out.splitlines() if len(l.split()) == 2) if int(b) == pid]


def listeners(pgid):
    """[(address, port)] of TCP listeners in the process group; lsof's other text is never kept."""
    try:
        out = subprocess.run(["lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-a", "-g", str(pgid), "-Fn"],
                             capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    found = set()
    for line in out.splitlines():
        if line.startswith("n"):
            m = re.match(r"n(\[?[^\]]*\]?|[^:]*):(\d+)$", line.strip())
            if m:
                found.add((m.group(1).strip("[]"), int(m.group(2))))
    return sorted(found)


def loopback(addr):
    return addr in ("127.0.0.1", "::1") or addr.startswith("127.")


class Server:
    """One History Server process: launched under /usr/bin/time in its own process group."""

    def __init__(self, argv, env, log_path, nice=0):
        self.argv, self.env, self.log_path, self.nice = argv, env, log_path, nice
        self.samples, self.stop_evt = [], threading.Event()

    def start(self):
        self.log = open(self.log_path, "wb")
        pre = ["nice", "-n", str(self.nice)] if self.nice else []
        self.t0 = time.monotonic()
        self.proc = subprocess.Popen(pre + time_cmd() + self.argv, stdin=subprocess.DEVNULL, stdout=self.log,
                                     stderr=subprocess.STDOUT, env=self.env, start_new_session=True)
        self.pgid = self.proc.pid
        self.sampler = threading.Thread(target=self._sample, daemon=True)
        self.sampler.start()

    def _sample(self):
        while not self.stop_evt.is_set():
            r = group_rss(self.pgid)
            if r is not None:
                self.samples.append(r)
            self.stop_evt.wait(0.25)

    def alive(self):
        return self.proc.poll() is None

    def elapsed(self):
        return time.monotonic() - self.t0

    def stop(self):
        """SIGTERM to the server (not to /usr/bin/time, so it reports); kill the group after 30 s."""
        killed = False
        r = group_rss(self.pgid) if self.alive() else None
        if r is not None:
            self.samples.append(r)   # one last sample before the stop, so a short run has its peak
        if self.alive():
            targets = [c for p in children(self.proc.pid) for c in ([p] + children(p))] or []
            # The server is the deepest descendant (nice -> time -> java, or time -> java).
            leaf = [p for p in targets if not children(p)] or [self.proc.pid]
            for p in leaf:
                try:
                    os.kill(p, signal.SIGTERM)
                except OSError:
                    pass
            try:
                self.proc.wait(STOP_GRACE_S)
            except subprocess.TimeoutExpired:
                killed = True
                try:
                    os.killpg(self.pgid, signal.SIGKILL)
                except OSError:
                    pass
                self.proc.wait()
        self.stop_evt.set()
        self.sampler.join()
        self.log.close()
        return killed

    def log_text(self):
        try:
            with open(self.log_path, "rb") as f:
                return f.read().decode("utf-8", "replace")
        except OSError:
            return ""


def env_for(java_home, spark_home, conf_dir, home, daemon_memory):
    return {"PATH": os.path.join(java_home, "bin") + ":/usr/bin:/bin", "JAVA_HOME": java_home,
            "SPARK_HOME": spark_home, "SPARK_CONF_DIR": conf_dir, "SPARK_LOCAL_IP": "127.0.0.1",
            "SPARK_DAEMON_MEMORY": daemon_memory, "SPARK_SCALA_VERSION": "2.13", "SPARK_ENV_LOADED": "1",
            "TZ": "UTC", "LC_ALL": "C", "HOME": home}


# Loopback requests never go through a proxy, whatever the environment or the
# system configuration says (urllib reads macOS's system proxy settings).
_OPENER = None


def json_get(url, timeout=7200):
    import urllib.error
    import urllib.request
    global _OPENER
    if _OPENER is None:
        _OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    t = time.monotonic()
    try:
        r = _OPENER.open(url, timeout=timeout)
        status, body = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, body = e.code, e.read()
    except Exception as e:  # recorded, never hidden
        detail = getattr(e, "reason", None) or e
        return {"status": None, "error": "%s: %s" % (type(e).__name__, str(detail)[:200]),
                "ms": (time.monotonic() - t) * 1000, "body": b""}
    return {"status": status, "ms": (time.monotonic() - t) * 1000, "body": body, "bytes": len(body)}


def platform_key():
    return "mac-aarch64" if sys.platform == "darwin" else "linux-x64"


def lock_digest(path):
    import hashlib
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def load_lock(path):
    with open(path) as f:
        return json.load(f)


def tail(text, n=LOG_TAIL):
    return text[-n:]


def remove(path):
    shutil.rmtree(path, ignore_errors=True)
