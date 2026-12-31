#!/usr/bin/env python3
"""Offline self-test for bench/shs-native/fetch.py (slice 004 SHC-01; contracts/native-shs.md "Install").

Builds a fake archive set in a temporary directory: a Spark-like tarball with
its .sha512, a detached signature from a throwaway GnuPG key and a KEYS file,
and a JDK-like tarball with its .sha256.txt; and a lock that names them by
file: URL. `fetch` must extract the good set and refuse, extracting nothing,
on a wrong SHA-512, a wrong SHA-256, a bad signature, a signing key whose
fingerprint is not the lock's, and archive members with absolute paths, `..`
or links leaving the tree; `verify` must notice a changed file;
BLOODPIPE_OFFLINE=1 must refuse any URL. Needs `gpg`; uses no network.

Usage:
    python3 -I bench/shs-native/fetch_tests.py
"""

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FETCH = os.path.join(HERE, "fetch.py")
PLATFORM = "mac-aarch64"

FAILS = []


def check(cond, msg):
    if not cond:
        FAILS.append(msg)


def gpg(home, *args, inp=None):
    return subprocess.run(["gpg", "--homedir", home, "--batch", "--yes", "--pinentry-mode", "loopback",
                           "--passphrase", ""] + list(args),
                          input=inp, capture_output=True)


def new_key(home, uid):
    os.makedirs(home, mode=0o700)
    p = gpg(home, "--quick-gen-key", uid, "ed25519", "sign", "never")
    if p.returncode:
        raise RuntimeError("gpg key generation failed: %s" % p.stderr.decode()[-400:])
    out = gpg(home, "--with-colons", "--fingerprint", uid).stdout.decode()
    fpr = [l.split(":")[9] for l in out.splitlines() if l.startswith("fpr:")][0]
    return fpr


def tarball(path, members):
    """members: list of (name, kind, data_or_target)."""
    with tarfile.open(path, "w:gz") as t:
        for name, kind, data in members:
            ti = tarfile.TarInfo(name)
            if kind == "file":
                ti.size = len(data)
                ti.mode = 0o755 if name.endswith("/java") else 0o644
                t.addfile(ti, io.BytesIO(data))
            elif kind == "dir":
                ti.type = tarfile.DIRTYPE
                ti.mode = 0o755
                t.addfile(ti)
            elif kind == "symlink":
                ti.type = tarfile.SYMTYPE
                ti.linkname = data
                t.addfile(ti)
            elif kind == "hardlink":
                ti.type = tarfile.LNKTYPE
                ti.linkname = data
                t.addfile(ti)


def sha(path, algo):
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


SPARK_OK = [("spark-4.1.4-bin-hadoop3/", "dir", None),
            ("spark-4.1.4-bin-hadoop3/jars/", "dir", None),
            ("spark-4.1.4-bin-hadoop3/jars/spark-core.jar", "file", b"jar bytes"),
            ("spark-4.1.4-bin-hadoop3/RELEASE", "file", b"Spark 4.1.4\n"),
            ("spark-4.1.4-bin-hadoop3/jars/current.jar", "symlink", "spark-core.jar")]
JDK_OK = [("jdk-21.0.12.1+1/", "dir", None),
          ("jdk-21.0.12.1+1/Contents/Home/bin/java", "file", b"#!/bin/sh\necho java\n"),
          ("jdk-21.0.12.1+1/Contents/Home/release", "file", b'JAVA_VERSION="21.0.12.1"\n')]


class World:
    """A served directory, a signing key, a KEYS file and a lock for one test case."""

    def __init__(self, root, signer, signer_fpr, keys_text, spark_members=SPARK_OK, jdk_members=JDK_OK):
        self.root = root
        self.srv = os.path.join(root, "srv")
        os.makedirs(self.srv)
        sp = os.path.join(self.srv, "spark-4.1.4-bin-hadoop3.tgz")
        tarball(sp, spark_members)
        with open(sp + ".sha512", "w") as f:
            f.write("%s  spark-4.1.4-bin-hadoop3.tgz\n" % sha(sp, "sha512"))
        p = gpg(signer, "--armor", "--detach-sign", "--output", sp + ".asc", sp)
        if p.returncode:
            raise RuntimeError("signing failed: %s" % p.stderr.decode()[-300:])
        with open(os.path.join(self.srv, "KEYS"), "w") as f:
            f.write(keys_text)
        jp = os.path.join(self.srv, "jdk.tar.gz")
        tarball(jp, jdk_members)
        with open(jp + ".sha256.txt", "w") as f:
            f.write("%s  jdk.tar.gz\n" % sha(jp, "sha256"))
        url = lambda n: "file://" + os.path.join(self.srv, n)  # noqa: E731
        self.lock = {
            "format": 1,
            "spark": {"version": "4.1.4", "archive": "spark-4.1.4-bin-hadoop3.tgz",
                      "url": url("spark-4.1.4-bin-hadoop3.tgz"), "sha512": sha(sp, "sha512"),
                      "sha512_url": url("spark-4.1.4-bin-hadoop3.tgz.sha512"),
                      "signature_url": url("spark-4.1.4-bin-hadoop3.tgz.asc"), "keys_url": url("KEYS"),
                      "key_fingerprint": signer_fpr},
            "jdk": {PLATFORM: {"vendor": "Eclipse Adoptium", "version": "21.0.12.1+1", "archive": "jdk.tar.gz",
                               "url": url("jdk.tar.gz"), "sha256": sha(jp, "sha256"),
                               "sha256_url": url("jdk.tar.gz.sha256.txt")}},
            "command": {}, "config": {}, "references": {},
        }
        self.out = os.path.join(root, "out")

    def write_lock(self):
        path = os.path.join(self.root, "lock.json")
        with open(path, "w") as f:
            json.dump(self.lock, f, indent=1)
        return path

    def run(self, *args, env=None):
        e = dict(os.environ)
        e.pop("BLOODPIPE_OFFLINE", None)
        e.update(env or {})
        return subprocess.run([sys.executable, "-I", FETCH] + list(args) +
                              ["--lock", self.write_lock(), "--out", self.out, "--platform", PLATFORM],
                              capture_output=True, text=True, env=e, timeout=300)

    def extracted(self):
        return os.path.isdir(os.path.join(self.out, PLATFORM)) and bool(os.listdir(os.path.join(self.out, PLATFORM)))


def git_source_checks(tmp):
    """fetch-ref's source: a shallow fetch of one full commit SHA, checked against the lock's commit and tree."""
    sys.path.insert(0, HERE)
    import fetch as F
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    up = os.path.join(tmp, "upstream")
    os.makedirs(up)

    def g(*args):
        return subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t"] + list(args),
                              cwd=up, env=env, capture_output=True, text=True, check=True).stdout.strip()
    g("init", "-q", ".")
    g("config", "uploadpack.allowAnySHA1InWant", "true")
    open(os.path.join(up, "parser.py"), "w").write("print('one')\n")
    g("add", "-A")
    g("commit", "-q", "-m", "one")
    c1, t1 = g("rev-parse", "HEAD"), g("rev-parse", "HEAD^{tree}")
    open(os.path.join(up, "parser.py"), "w").write("print('two')\n")
    g("commit", "-qam", "two")
    url = "file://" + up
    # The test's own upstream is a local file: URL; the offline switch the test run may set is for the network.
    old = os.environ.pop("BLOODPIPE_OFFLINE", None)
    try:
        got = F.git_source(url, c1, t1, os.path.join(tmp, "src-ok"))
    finally:
        if old is not None:
            os.environ["BLOODPIPE_OFFLINE"] = old
    check(got == t1 and open(os.path.join(tmp, "src-ok", "parser.py")).read() == "print('one')\n",
          "git_source must check out exactly the pinned commit, not the branch head")
    old = os.environ.pop("BLOODPIPE_OFFLINE", None)
    try:
        for label, commit, tree in (("a tree other than the lock's", c1, "0" * 40),
                                    ("an abbreviated SHA", c1[:12], t1)):
            try:
                F.git_source(url, commit, tree, os.path.join(tmp, "src-" + label.split()[1]))
                check(False, "git_source must refuse %s" % label)
            except F.Refused as e:
                check("OFFLINE" not in str(e), "%s refused for the wrong reason: %s" % (label, e))
    finally:
        if old is not None:
            os.environ["BLOODPIPE_OFFLINE"] = old
    old = os.environ.get("BLOODPIPE_OFFLINE")
    os.environ["BLOODPIPE_OFFLINE"] = "1"
    try:
        F.git_source(url, c1, t1, os.path.join(tmp, "src-offline"))
        check(False, "git_source must refuse offline")
    except F.Refused:
        pass
    finally:
        if old is None:
            os.environ.pop("BLOODPIPE_OFFLINE")
        else:
            os.environ["BLOODPIPE_OFFLINE"] = old


def main():
    if not shutil.which("gpg"):
        print("FAIL: gpg is required for the signature checks")
        return 1
    if not os.path.exists(FETCH):
        print("FAIL: bench/shs-native/fetch.py does not exist")
        return 1
    tmp = tempfile.mkdtemp(prefix="fetch-tests-")
    signer = os.path.join(tmp, "g1")
    other = os.path.join(tmp, "g2")
    try:
        fpr = new_key(signer, "Test Release Manager <rm@example.invalid>")
        fpr2 = new_key(other, "Someone Else <else@example.invalid>")
        keys = gpg(signer, "--armor", "--export").stdout.decode()
        keys_both = keys + gpg(other, "--armor", "--export").stdout.decode()
        n = [0]

        def world(**kw):
            n[0] += 1
            root = os.path.join(tmp, "w%d" % n[0])
            os.makedirs(root)
            return World(root, kw.pop("signer", signer), kw.pop("fpr", fpr), kw.pop("keys", keys), **kw)

        # The good set extracts, and verify passes offline.
        w = world()
        p = w.run("fetch")
        check(p.returncode == 0, "good set: fetch exits %d: %s" % (p.returncode, p.stderr[-600:]))
        check(w.extracted(), "good set: nothing extracted")
        check(os.path.exists(os.path.join(w.out, PLATFORM, "spark", "RELEASE")) and
              os.path.exists(os.path.join(w.out, PLATFORM, "jdk", "Contents", "Home", "bin", "java")),
              "good set: trees not at <out>/<platform>/spark and /jdk: %r" %
              (os.listdir(os.path.join(w.out, PLATFORM)) if w.extracted() else None))
        p = w.run("verify", env={"BLOODPIPE_OFFLINE": "1"})
        check(p.returncode == 0, "verify on an untouched tree exits %d: %s" % (p.returncode, p.stderr[-400:]))
        if w.extracted():
            with open(os.path.join(w.out, PLATFORM, "spark", "RELEASE"), "a") as f:
                f.write("changed\n")
            p = w.run("verify", env={"BLOODPIPE_OFFLINE": "1"})
            check(p.returncode != 0, "verify must notice a changed file")

        # Each refusal leaves nothing extracted.
        cases = []
        w = world()
        w.lock["spark"]["sha512"] = "0" * 128
        cases.append(("a wrong SHA-512 in the lock", w))
        w = world()
        with open(os.path.join(w.srv, "spark-4.1.4-bin-hadoop3.tgz.sha512"), "w") as f:
            f.write("%s  spark-4.1.4-bin-hadoop3.tgz\n" % ("1" * 128))
        cases.append(("Apache's .sha512 disagreeing", w))
        w = world()
        w.lock["jdk"][PLATFORM]["sha256"] = "0" * 64
        cases.append(("a wrong SHA-256", w))
        w = world()
        with open(os.path.join(w.srv, "jdk.tar.gz.sha256.txt"), "w") as f:
            f.write("%s  jdk.tar.gz\n" % ("2" * 64))
        cases.append(("Adoptium's .sha256.txt disagreeing", w))
        w = world(signer=other, fpr=fpr)
        cases.append(("a signature by a key not in KEYS", w))
        w = world(signer=other, fpr=fpr, keys=keys_both)
        cases.append(("a valid signature by a key other than the lock's", w))
        w = world()
        with open(os.path.join(w.srv, "spark-4.1.4-bin-hadoop3.tgz.asc"), "w") as f:
            f.write("-----BEGIN PGP SIGNATURE-----\n\nnot a signature\n-----END PGP SIGNATURE-----\n")
        cases.append(("a corrupt signature", w))
        for label, members in (
                ("an absolute path", SPARK_OK + [("/etc/evil", "file", b"x")]),
                ("a .. path", SPARK_OK + [("spark-4.1.4-bin-hadoop3/../../evil", "file", b"x")]),
                ("a symlink leaving the tree", SPARK_OK + [("spark-4.1.4-bin-hadoop3/jars/out", "symlink", "../../../x")]),
                ("an absolute symlink", SPARK_OK + [("spark-4.1.4-bin-hadoop3/jars/abs", "symlink", "/etc/passwd")]),
                ("a hard link leaving the tree", SPARK_OK + [("spark-4.1.4-bin-hadoop3/h", "hardlink", "/etc/passwd")])):
            w = world(spark_members=members)
            cases.append(("a Spark archive member with " + label, w))
        w = world(jdk_members=JDK_OK + [("jdk-21.0.12.1+1/../evil", "file", b"x")])
        cases.append(("a JDK archive member with a .. path", w))

        for label, w in cases:
            p = w.run("fetch")
            check(p.returncode != 0, "%s: fetch must refuse (exit %d)" % (label, p.returncode))
            check(not w.extracted(), "%s: something was extracted" % label)
            check(not os.path.exists(os.path.join(w.root, "evil")) and not os.path.exists(os.path.join(tmp, "evil")),
                  "%s: a file escaped the tree" % label)

        # Offline mode refuses any URL before touching it.
        w = world()
        p = w.run("fetch", env={"BLOODPIPE_OFFLINE": "1"})
        check(p.returncode != 0 and "offline" in (p.stderr + p.stdout).lower(),
              "BLOODPIPE_OFFLINE=1 must refuse: exit %d %s" % (p.returncode, p.stderr[-200:]))
        check(not w.extracted(), "offline: something was extracted")
        p = w.run("lock", env={"BLOODPIPE_OFFLINE": "1"})
        check(p.returncode != 0, "BLOODPIPE_OFFLINE=1 must refuse lock too")
        p = w.run("fetch-ref", env={"BLOODPIPE_OFFLINE": "1"})
        check(p.returncode != 0 and "offline" in (p.stderr + p.stdout).lower(), "BLOODPIPE_OFFLINE=1 must refuse fetch-ref")
        git_source_checks(tmp)
    finally:
        for h in (signer, other):
            subprocess.run(["gpgconf", "--homedir", h, "--kill", "all"], capture_output=True)
        shutil.rmtree(tmp, ignore_errors=True)

    if FAILS:
        for x in FAILS:
            print("FAIL: " + x)
        return 1
    print("ok: native History Server fetch (digests, signature, fingerprint, safe extraction, offline)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
