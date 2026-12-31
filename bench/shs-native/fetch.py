#!/usr/bin/env python3
"""Opt-in fetch of the native History Server: Spark 4.1.4 and Temurin 21 (slice 004 SHC-01; research R40).

This script uses the network; no test run calls it. It downloads the pinned
Apache Spark binary distribution and the pinned Eclipse Temurin JDK for one
platform, checks them against bench/shs-native/lock.json and the publishers'
own digest files, checks Spark's detached signature with a temporary keyring
holding only Spark's KEYS, and extracts both into a new, empty
bench/.out/shs-native/<platform>/ ({spark,jdk}/), refusing absolute paths,
`..` and links that leave the tree. Nothing is extracted unless every check
passes. BLOODPIPE_OFFLINE=1 refuses any URL.

Usage:
    python3 -I bench/shs-native/fetch.py fetch            verify against the lock, then extract
    python3 -I bench/shs-native/fetch.py verify           offline re-check of the extracted tree
    python3 -I bench/shs-native/fetch.py lock             maintainers: write the lock's digests for review
    python3 -I bench/shs-native/fetch.py record-command   maintainers: record the launcher's command
    python3 -I bench/shs-native/fetch.py paths            print SPARK_HOME and JAVA_HOME (relative)
    python3 -I bench/shs-native/fetch.py fetch-ref        the lightweight parser arm (R48): its commit by a shallow
                                                          git fetch, checked against the lock's commit and tree
Options: --lock PATH, --out DIR, --platform mac-aarch64|linux-x64.

contracts/native-shs.md fixes the configuration and launch; bench/run.py
`shs --native` reads the lock's `command` and `config`.
"""

import argparse
import hashlib
import json
import os
import platform as _platform
import posixpath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
BENCH = os.path.dirname(HERE)
REPO = os.path.dirname(BENCH)
LOCK = os.path.join(HERE, "lock.json")
OUT = os.path.join(BENCH, ".out", "shs-native")

SPARK_BASE = "https://archive.apache.org/dist/spark/spark-4.1.4/"
SPARK_ARCHIVE = "spark-4.1.4-bin-hadoop3.tgz"
KEYS_URL = "https://downloads.apache.org/spark/KEYS"
JDK_TAG = "jdk-21.0.12.1%2B1"
JDK_BASE = "https://github.com/adoptium/temurin21-binaries/releases/download/%s/" % JDK_TAG
JDK_ARCHIVES = {"mac-aarch64": "OpenJDK21U-jdk_aarch64_mac_hotspot_21.0.12.1_1.tar.gz",
                "linux-x64": "OpenJDK21U-jdk_x64_linux_hotspot_21.0.12.1_1.tar.gz"}
HISTORY_CLASS = "org.apache.spark.deploy.history.HistoryServer"

# contracts/native-shs.md "Configuration": recorded in the lock and in every run.
CONFIG = {
    "environment": {"SPARK_DAEMON_MEMORY": "2g", "SPARK_LOCAL_IP": "127.0.0.1", "TZ": "UTC"},
    "eval_environment": {"SPARK_DAEMON_MEMORY": "4g"},
    "properties": {"spark.history.fs.update.interval": "1s", "spark.history.retainedApplications": "50",
                   "spark.history.fs.cleaner.enabled": "false"},
    "per_run": ["spark.history.fs.logDirectory", "spark.local.dir", "spark.history.ui.port",
                "spark.history.store.path (configuration disk only)", "SPARK_CONF_DIR"],
    "store": {"memory": "default in-memory KV store", "disk": "spark.history.store.path in a fresh directory"},
    "replay_threads": "default", "gc": "default (G1)", "niceness": 0,
}


class Refused(Exception):
    pass


def platform_name():
    m = _platform.machine().lower()
    if sys.platform == "darwin" and m in ("arm64", "aarch64"):
        return "mac-aarch64"
    if sys.platform.startswith("linux") and m in ("x86_64", "amd64"):
        return "linux-x64"
    raise Refused("no pinned JDK for %s %s" % (sys.platform, m))


# ------------------------------------------------------------------ download and digests

def offline():
    return os.environ.get("BLOODPIPE_OFFLINE") == "1"


def download(url, dest):
    """Stream url to dest; return its (sha256, sha512)."""
    if offline():
        raise Refused("BLOODPIPE_OFFLINE=1: refusing to fetch %s" % url)
    h256, h512 = hashlib.sha256(), hashlib.sha512()
    req = urllib.request.Request(url, headers={"User-Agent": "bloodpipe-bench-fetch"})
    with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b)
            h256.update(b)
            h512.update(b)
    return h256.hexdigest(), h512.hexdigest()


def published_digest(path, length):
    """The hex digest in a publisher's digest file (`HEX  name` or Apache's older spaced form)."""
    text = open(path, encoding="utf-8", errors="replace").read()
    m = re.search(r"\b([0-9a-fA-F]{%d})\b" % length, text)
    if m:
        return m.group(1).lower()
    # Older Apache form: "name: 1234 ABCD ..." spread over lines.
    after = text.split(":", 1)[-1]
    hexes = re.sub(r"[^0-9a-fA-F]", "", after)
    return hexes.lower() if len(hexes) == length else None


def gpg_verify(archive, asc, keys):
    """The signing key's primary fingerprint, verified with a keyring holding only KEYS."""
    if not shutil.which("gpg"):
        raise Refused("gpg is required to check Spark's signature")
    home = tempfile.mkdtemp(prefix="gpg-")
    try:
        os.chmod(home, 0o700)
        base = ["gpg", "--homedir", home, "--batch", "--no-auto-key-retrieve", "--no-default-keyring",
                "--keyring", os.path.join(home, "keys.kbx")]
        p = subprocess.run(base + ["--import", keys], capture_output=True)
        if p.returncode:
            raise Refused("cannot import KEYS: %s" % p.stderr.decode(errors="replace")[-300:])
        p = subprocess.run(base + ["--status-fd", "1", "--verify", asc, archive], capture_output=True)
        status = p.stdout.decode(errors="replace")
        valid = [l.split() for l in status.splitlines() if l.startswith("[GNUPG:] VALIDSIG ")]
        if p.returncode or not valid or "[GNUPG:] GOODSIG " not in status:
            raise Refused("Spark's signature does not verify against KEYS")
        return valid[0][-1].upper()
    finally:
        subprocess.run(["gpgconf", "--homedir", home, "--kill", "all"], capture_output=True)
        shutil.rmtree(home, ignore_errors=True)


# ------------------------------------------------------------------ safe extraction

def check_members(archive):
    """Refuse absolute paths, `..`, links leaving the tree and special files; return the top directory."""
    with tarfile.open(archive) as t:
        members = t.getmembers()
    tops = set()
    for m in members:
        name = m.name
        if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
            raise Refused("%s: absolute path in the archive" % os.path.basename(archive))
        parts = [p for p in name.split("/") if p not in ("", ".")]
        if ".." in parts:
            raise Refused("%s: `..` in an archive path" % os.path.basename(archive))
        if not parts:
            continue
        tops.add(parts[0])
        if m.issym():
            if m.linkname.startswith("/"):
                raise Refused("%s: absolute symbolic link" % os.path.basename(archive))
            target = posixpath.normpath(posixpath.join(posixpath.dirname("/".join(parts)), m.linkname))
            if target.startswith("..") or target.split("/")[0] != parts[0]:
                raise Refused("%s: symbolic link leaving the tree" % os.path.basename(archive))
        elif m.islnk():
            lp = [p for p in m.linkname.split("/") if p not in ("", ".")]
            if m.linkname.startswith("/") or ".." in lp or not lp or lp[0] != parts[0]:
                raise Refused("%s: hard link leaving the tree" % os.path.basename(archive))
        elif not (m.isfile() or m.isdir()):
            raise Refused("%s: special file in the archive" % os.path.basename(archive))
    if len(tops) != 1:
        raise Refused("%s: expected one top-level directory, found %d" % (os.path.basename(archive), len(tops)))
    return tops.pop()


def extract(archive, top, dest):
    """Extract archive's single top directory as dest (a new path)."""
    tmp = dest + ".x"
    os.makedirs(tmp)
    with tarfile.open(archive) as t:
        t.extractall(tmp, filter="data")
    os.rename(os.path.join(tmp, top), dest)
    shutil.rmtree(tmp)


def tree_digest(root):
    """A digest over every path, file content, executable bit and link target under root."""
    h = hashlib.sha256()
    for dp, dns, fns in os.walk(root):
        dns.sort()
        for n in sorted(fns + [d for d in dns if os.path.islink(os.path.join(dp, d))]):
            p = os.path.join(dp, n)
            rel = os.path.relpath(p, root)
            if os.path.islink(p):
                h.update(b"L %s -> %s\n" % (rel.encode(), os.readlink(p).encode()))
                continue
            fh = hashlib.sha256()
            with open(p, "rb") as f:
                for b in iter(lambda: f.read(1 << 20), b""):
                    fh.update(b)
            h.update(b"F %s %d %s\n" % (rel.encode(), os.stat(p).st_mode & 0o111 != 0, fh.hexdigest().encode()))
    return h.hexdigest()


# ------------------------------------------------------------------ commands

def load_lock(path):
    try:
        with open(path) as f:
            return json.load(f)
    except OSError:
        raise Refused("no lock at %s: a maintainer runs `fetch.py lock` first" % os.path.relpath(path, REPO))


def get_all(lock, plat, dl):
    """Download every item of the lock for plat into dl; return local paths."""
    s, j = lock["spark"], lock["jdk"].get(plat)
    if not j:
        raise Refused("the lock has no JDK for %s" % plat)
    for url in (s["url"], s["sha512_url"], s["signature_url"], s["keys_url"], j["url"], j["sha256_url"]):
        if offline():
            raise Refused("BLOODPIPE_OFFLINE=1: refusing to fetch %s" % url)
    paths = {"spark": os.path.join(dl, s["archive"]), "jdk": os.path.join(dl, j["archive"])}
    _, spark512 = download(s["url"], paths["spark"])
    for key, url in (("sha512", s["sha512_url"]), ("asc", s["signature_url"]), ("keys", s["keys_url"]),
                     ("sha256", j["sha256_url"])):
        paths[key] = os.path.join(dl, key)
        download(url, paths[key])
    jdk256, _ = download(j["url"], paths["jdk"])
    return paths, spark512, jdk256


def fetch(lock_path, out, plat):
    lock = load_lock(lock_path)
    if offline():
        raise Refused("BLOODPIPE_OFFLINE=1: fetch needs the network")
    os.makedirs(out, exist_ok=True)
    dl = tempfile.mkdtemp(prefix="download-", dir=out)
    try:
        paths, spark512, jdk256 = get_all(lock, plat, dl)
        s, j = lock["spark"], lock["jdk"][plat]
        if spark512 != s["sha512"].lower():
            raise Refused("Spark archive SHA-512 differs from the lock")
        if published_digest(paths["sha512"], 128) != spark512:
            raise Refused("Spark archive SHA-512 differs from Apache's .sha512")
        fpr = gpg_verify(paths["spark"], paths["asc"], paths["keys"])
        if fpr != s["key_fingerprint"].replace(" ", "").upper():
            raise Refused("Spark was signed by key %s, not the lock's" % fpr)
        if jdk256 != j["sha256"].lower():
            raise Refused("JDK archive SHA-256 differs from the lock")
        if published_digest(paths["sha256"], 64) != jdk256:
            raise Refused("JDK archive SHA-256 differs from Adoptium's .sha256.txt")
        tops = {k: check_members(paths[k]) for k in ("spark", "jdk")}
        dest = os.path.join(out, plat)
        new = tempfile.mkdtemp(prefix=".%s-" % plat, dir=out)
        for k in ("spark", "jdk"):
            extract(paths[k], tops[k], os.path.join(new, k))
        record = {"platform": plat, "spark_sha512": spark512, "jdk_sha256": jdk256, "key_fingerprint": fpr,
                  "lock_sha256": hashlib.sha256(open(lock_path, "rb").read()).hexdigest(),
                  "trees": {k: tree_digest(os.path.join(new, k)) for k in ("spark", "jdk")}}
        with open(os.path.join(new, "extracted.json"), "w") as f:
            json.dump(record, f, indent=1)
            f.write("\n")
        if os.path.exists(dest):
            old = dest + ".old"
            shutil.rmtree(old, ignore_errors=True)
            os.rename(dest, old)
            shutil.rmtree(old)
        os.rename(new, dest)
        print("extracted: %s (Spark SHA-512, signature by %s, JDK SHA-256 all match the lock)" % (
            os.path.relpath(dest, REPO) if dest.startswith(REPO) else plat, fpr[-16:]))
    finally:
        shutil.rmtree(dl, ignore_errors=True)


def java_home(root):
    jdk = os.path.join(root, "jdk")
    mac = os.path.join(jdk, "Contents", "Home")
    return mac if os.path.isdir(mac) else jdk


def verify(lock_path, out, plat):
    lock = load_lock(lock_path)
    dest = os.path.join(out, plat)
    try:
        rec = json.load(open(os.path.join(dest, "extracted.json")))
    except OSError:
        raise Refused("nothing extracted for %s: run `fetch.py fetch`" % plat)
    if rec["spark_sha512"] != lock["spark"]["sha512"].lower() or \
            rec["jdk_sha256"] != lock["jdk"][plat]["sha256"].lower() or \
            rec["key_fingerprint"] != lock["spark"]["key_fingerprint"].replace(" ", "").upper():
        raise Refused("the extracted tree came from archives other than the lock's")
    for k in ("spark", "jdk"):
        if tree_digest(os.path.join(dest, k)) != rec["trees"][k]:
            raise Refused("the extracted %s tree has changed since extraction" % k)
    print("verified: %s matches the lock" % plat)


def write_lock(lock_path, plats):
    """Maintainers: download, check against the publishers' digests and signature, and write the lock."""
    if offline():
        raise Refused("BLOODPIPE_OFFLINE=1: lock needs the network")
    try:
        lock = json.load(open(lock_path))
    except OSError:
        lock = {}
    tmp = tempfile.mkdtemp(prefix="lock-")
    try:
        s = {"version": "4.1.4", "archive": SPARK_ARCHIVE, "url": SPARK_BASE + SPARK_ARCHIVE,
             "sha512_url": SPARK_BASE + SPARK_ARCHIVE + ".sha512", "signature_url": SPARK_BASE + SPARK_ARCHIVE + ".asc",
             "keys_url": KEYS_URL}
        a = os.path.join(tmp, SPARK_ARCHIVE)
        _, s512 = download(s["url"], a)
        download(s["sha512_url"], a + ".sha512")
        download(s["signature_url"], a + ".asc")
        download(s["keys_url"], os.path.join(tmp, "KEYS"))
        if published_digest(a + ".sha512", 128) != s512:
            raise Refused("Spark archive does not match Apache's .sha512")
        s["sha512"] = s512
        s["key_fingerprint"] = gpg_verify(a, a + ".asc", os.path.join(tmp, "KEYS"))
        os.remove(a)
        jdk = dict(lock.get("jdk") or {})
        for plat in plats:
            name = JDK_ARCHIVES[plat]
            j = {"vendor": "Eclipse Adoptium", "version": "21.0.12.1+1", "archive": name, "url": JDK_BASE + name,
                 "sha256_url": JDK_BASE + name + ".sha256.txt"}
            p = os.path.join(tmp, name)
            j256, _ = download(j["url"], p)
            download(j["sha256_url"], p + ".sha256.txt")
            if published_digest(p + ".sha256.txt", 64) != j256:
                raise Refused("%s does not match Adoptium's .sha256.txt" % name)
            j["sha256"] = j256
            os.remove(p)
            jdk[plat] = j
        new = {"format": 1, "spark": s, "jdk": jdk, "command": lock.get("command") or {}, "config": CONFIG,
               "references": lock.get("references") or {}}
        with open(lock_path, "w") as f:
            json.dump(new, f, indent=1)
            f.write("\n")
        print("wrote %s: check each digest against the publishers' files by hand, and the key "
              "fingerprint %s against KEYS, before committing" % (os.path.relpath(lock_path, REPO), s["key_fingerprint"]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def launcher_command(out, plat, daemon_memory="2g"):
    """The JVM argument vector Spark's launcher prints for the History Server, with placeholders."""
    root = os.path.join(out, plat)
    spark, jhome = os.path.join(root, "spark"), java_home(root)
    conf = tempfile.mkdtemp(prefix="conf-")
    try:
        env = {"PATH": "/usr/bin:/bin", "SPARK_HOME": spark, "JAVA_HOME": jhome, "SPARK_CONF_DIR": conf,
               "SPARK_DAEMON_MEMORY": daemon_memory, "TZ": "UTC", "LC_ALL": "C",
               # As bin/spark-class and bin/load-spark-env.sh set them for a release tree.
               "SPARK_SCALA_VERSION": "2.13", "SPARK_ENV_LOADED": "1"}
        p = subprocess.run([os.path.join(jhome, "bin", "java"), "-Xmx128m", "-cp", os.path.join(spark, "jars", "*"),
                            "org.apache.spark.launcher.Main", HISTORY_CLASS],
                           capture_output=True, env=env, timeout=120)
        if p.returncode:
            raise Refused("Spark's launcher failed: %s" % p.stderr.decode(errors="replace")[-400:])
        argv = [a.strip("\n") for a in p.stdout.decode().split("\0") if a.strip("\n")]
    finally:
        shutil.rmtree(conf, ignore_errors=True)
    # spark-class appends the launcher's exit code after the command; drop a trailing integer.
    if argv and re.fullmatch(r"\d+", argv[-1]) and argv[-2] == HISTORY_CLASS:
        argv = argv[:-1]
    real = lambda x: (x, os.path.realpath(x))  # noqa: E731
    subs = [(v, "${SPARK_CONF_DIR}") for v in real(conf)] + [(v, "${JAVA_HOME}") for v in real(jhome)] + \
           [(v, "${SPARK_HOME}") for v in real(spark)]
    subs.sort(key=lambda kv: -len(kv[0]))
    out_argv = []
    for a in argv:
        for k, v in subs:
            a = a.replace(k, v)
        out_argv.append(a)
    return out_argv


def record_command(lock_path, out, plat):
    lock = load_lock(lock_path)
    verify(lock_path, out, plat)
    argv = launcher_command(out, plat)
    for a in argv:
        if re.search(r"/(Users|home|private|var/folders|tmp)/", a):
            raise Refused("the launcher's command still holds a host path: %s" % a)
    lock.setdefault("command", {})[plat] = argv
    with open(lock_path, "w") as f:
        json.dump(lock, f, indent=1)
        f.write("\n")
    print("recorded the %s command (%d arguments) in %s" % (plat, len(argv), os.path.relpath(lock_path, REPO)))


REF_REPO = "https://github.com/synccomputingcode/spark_log_parser"
REF_COMMIT = "798e2c2e09e80c5390226d5eb173772d55239cfa"
REF_REQUIREMENTS = os.path.join(HERE, "ref-parser-requirements.txt")
REF_PYTHON = "3.11.15"


def ref_references(tree):
    return {"spark_log_parser": {
        "repository": REF_REPO, "commit": REF_COMMIT, "tree": tree, "licence": "Apache-2.0",
        "fetch": "git fetch --depth 1 of the full commit SHA; the checked-out commit and its tree "
                 "(git rev-parse HEAD^{tree}) must equal the lock's",
        "requirements": os.path.basename(REF_REQUIREMENTS),
        "requirements_sha256": hashlib.sha256(open(REF_REQUIREMENTS, "rb").read()).hexdigest(),
        "python": REF_PYTHON, "installer": "uv (managed CPython, pip install --require-hashes)",
        "use": "Run as a non-claim reference arm only; never read for implementation."}}


def git(args, cwd=None):
    """git with no user or system configuration, so no URL rewrite or hook applies."""
    env = {"PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0", "HOME": cwd or tempfile.gettempdir(),
           "LC_ALL": "C"}
    p = subprocess.run(["git", "-c", "core.hooksPath=" + os.devnull, "-c", "protocol.file.allow=always"] + args,
                       cwd=cwd, env=env, capture_output=True, text=True)
    if p.returncode:
        raise Refused("git %s failed: %s" % (args[0], p.stderr.strip()[-300:]))
    return p.stdout.strip()


def git_source(url, commit, tree, dest):
    """Fetch exactly `commit` (a full SHA) by a shallow fetch into the new directory dest, check out
    its tree, and refuse unless HEAD is that commit and HEAD^{tree} is `tree` (when given).
    Returns the tree. Links leaving the checkout are refused."""
    if offline():
        raise Refused("BLOODPIPE_OFFLINE=1: refusing to fetch %s" % url)
    if not re.fullmatch(r"[0-9a-f]{40}", commit or ""):
        raise Refused("the lock's commit must be a full 40-character SHA")
    os.makedirs(dest)
    git(["init", "-q", "."], cwd=dest)
    git(["fetch", "-q", "--depth", "1", "--no-tags", url, commit], cwd=dest)
    git(["-c", "advice.detachedHead=false", "checkout", "-q", "--detach", "FETCH_HEAD"], cwd=dest)
    head = git(["rev-parse", "HEAD"], cwd=dest)
    got = git(["rev-parse", "HEAD^{tree}"], cwd=dest)
    if head != commit:
        raise Refused("fetched commit %s, not the lock's %s" % (head[:12], commit[:12]))
    if tree is not None and got != tree:
        raise Refused("the checked-out tree %s differs from the lock's %s" % (got[:12], tree[:12]))
    real = os.path.realpath(dest)
    for dp, dns, fns in os.walk(dest):
        if dp == dest and ".git" in dns:
            dns.remove(".git")
        for n in dns + fns:
            pth = os.path.join(dp, n)
            if os.path.islink(pth):
                t = os.path.realpath(pth)
                if not (t == real or t.startswith(real + os.sep)):
                    raise Refused("a symbolic link in the checkout leaves the tree")
    return got


def fetch_ref(lock_path, out, plat):
    """Install spark_log_parser at the lock's commit into bench/.out/ref-parser/<platform>/ (R48)."""
    if offline():
        raise Refused("BLOODPIPE_OFFLINE=1: fetch-ref needs the network")
    lock = load_lock(lock_path)
    ref = (lock.get("references") or {}).get("spark_log_parser")
    if not ref or not ref.get("tree"):
        raise Refused("the lock has no spark_log_parser commit and tree: a maintainer runs `fetch.py lock-ref`")
    if hashlib.sha256(open(REF_REQUIREMENTS, "rb").read()).hexdigest() != ref["requirements_sha256"]:
        raise Refused("ref-parser-requirements.txt differs from the lock")
    uv = shutil.which("uv")
    if not uv:
        raise Refused("uv is required to install the pinned CPython and the hashed requirements")
    root = os.path.join(os.path.dirname(out), "ref-parser", plat)
    shutil.rmtree(root, ignore_errors=True)
    os.makedirs(root)
    src = os.path.join(root, "source")
    try:
        git_source(ref["repository"], ref["commit"], ref["tree"], src)
    except Refused:
        shutil.rmtree(root, ignore_errors=True)
        raise
    env = {"PATH": "/usr/bin:/bin:" + os.path.dirname(uv), "UV_CACHE_DIR": os.path.join(root, "uv-cache"),
           "UV_PYTHON_INSTALL_DIR": os.path.join(root, "python"), "HOME": root, "UV_NO_CONFIG": "1"}
    venv = os.path.join(root, "venv")
    for argv in ([uv, "venv", "-q", "--managed-python", "--python", ref["python"], venv],
                 [uv, "pip", "install", "-q", "--python", os.path.join(venv, "bin", "python"), "--require-hashes",
                  "-r", REF_REQUIREMENTS],
                 [uv, "pip", "install", "-q", "--python", os.path.join(venv, "bin", "python"), "--no-deps", src]):
        p = subprocess.run(argv, env=env, capture_output=True, text=True)
        if p.returncode:
            raise Refused("%s failed: %s" % (" ".join(argv[1:3]), p.stderr[-400:]))
    shutil.rmtree(os.path.join(root, "uv-cache"), ignore_errors=True)
    print("installed spark_log_parser %s (tree %s) into %s" % (ref["commit"][:7], ref["tree"][:7],
                                                              os.path.relpath(venv, REPO)))


def lock_ref(lock_path):
    """Maintainers: record the parser's commit, its tree and the requirements digest in the lock."""
    lock = load_lock(lock_path)
    tmp = tempfile.mkdtemp(prefix="ref-")
    try:
        tree = git_source(REF_REPO, REF_COMMIT, None, os.path.join(tmp, "src"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    refs = lock.setdefault("references", {})
    refs.update(ref_references(tree))
    with open(lock_path, "w") as f:
        json.dump(lock, f, indent=1)
        f.write("\n")
    print("recorded spark_log_parser %s (tree %s) in the lock" % (REF_COMMIT[:7], tree[:12]))


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["fetch", "verify", "lock", "record-command", "paths", "fetch-ref",
                                       "lock-ref"])
    ap.add_argument("--lock", default=LOCK)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--platform", default=None, help="mac-aarch64 or linux-x64 (default: this host)")
    a = ap.parse_args(argv)
    try:
        plat = a.platform or platform_name()
        if a.cmd == "fetch":
            fetch(a.lock, a.out, plat)
        elif a.cmd == "verify":
            verify(a.lock, a.out, plat)
        elif a.cmd == "lock":
            write_lock(a.lock, sorted(JDK_ARCHIVES))
        elif a.cmd == "record-command":
            record_command(a.lock, a.out, plat)
        elif a.cmd == "fetch-ref":
            fetch_ref(a.lock, a.out, plat)
        elif a.cmd == "lock-ref":
            lock_ref(a.lock)
        elif a.cmd == "paths":
            root = os.path.join(a.out, plat)
            print(json.dumps({"SPARK_HOME": os.path.relpath(os.path.join(root, "spark"), REPO),
                              "JAVA_HOME": os.path.relpath(java_home(root), REPO)}))
    except Refused as e:
        print("refused: %s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
