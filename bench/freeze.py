#!/usr/bin/env python3
"""Freeze exactly the tagged release build as the measured binary (slice 004 task T039; SCL-10).

The owner's decision (brief, accepted change of 1 January 2027 on the
replay pipeline; docs/plan.md) is that slice 004 measures release 0.1.1's
own build, made by .github/workflows/release.yml with
`blood --frozen build --release --lto full`. So the frozen binary is the
one in the published release tarball for this host's target, not a local
rebuild: the runner's SDK and compiler differ from this host's, so a local
build need not be byte-identical.

Steps:
1. Download the target's tarball and SHA256SUMS from the GitHub release of
   TAG (`gh release download`), unless `--assets DIR` already holds them.
2. Check the tarball's SHA-256 against its SHA256SUMS line; refuse on any
   difference or a missing line.
3. Extract `bloodpipe` and check that `--version` says the tag's version.
4. Write the binary to OUT_DIR/bloodpipe and the record to
   eval/agent/binary.json: tag, the tag's commit, the tarball's name and
   digest, the binary's SHA-256, the release build command, the release
   workflow run, `blood --version` of the pinned toolchain (BLOOD_VERSION
   at the tag) and the linked libraries.

Nothing is written unless every check passes.

Usage:
    python3 -I bench/freeze.py --tag v0.1.1 --run-id RUN [--assets DIR] [--out-dir bench/.out/frozen]
                               [--record eval/agent/binary.json] [--target aarch64-apple-darwin]
"""

import argparse
import hashlib
import io
import json
import os
import platform
import subprocess
import sys
import tarfile
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
BUILD_COMMAND = "blood --frozen build --release --lto full"


class Refused(Exception):
    pass


def host_target():
    if sys.platform == "darwin" and platform.machine() in ("arm64", "aarch64"):
        return "aarch64-apple-darwin"
    if sys.platform.startswith("linux") and platform.machine() in ("x86_64", "amd64"):
        return "x86_64-unknown-linux-gnu"
    raise Refused("no release target for this host (%s %s)" % (sys.platform, platform.machine()))


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def git(*args):
    p = subprocess.run(["git", "-C", REPO] + list(args), capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else None


def download(tag, target, dest):
    version = tag.lstrip("v")
    name = "bloodpipe-%s-%s.tar.gz" % (version, target)
    p = subprocess.run(["gh", "release", "download", tag, "-p", name, "-p", "SHA256SUMS", "-D", dest, "--clobber"],
                       cwd=REPO, capture_output=True, text=True)
    if p.returncode != 0:
        raise Refused("the release assets of %s could not be downloaded: %s" % (tag, p.stderr.strip()[-300:]))


def freeze(tag, commit, assets, target, out_dir, record, run_id, blood_version=None, libraries=None):
    version = tag.lstrip("v")
    name = "bloodpipe-%s-%s.tar.gz" % (version, target)
    tar_path, sums_path = os.path.join(assets, name), os.path.join(assets, "SHA256SUMS")
    if not os.path.isfile(tar_path) or not os.path.isfile(sums_path):
        raise Refused("%s or SHA256SUMS is missing from %s" % (name, assets))
    data = open(tar_path, "rb").read()
    digest = sha256(data)
    listed = [l.split() for l in open(sums_path).read().splitlines() if l.strip()]
    want = [l[0] for l in listed if len(l) == 2 and l[1].lstrip("*") == name]
    if len(want) != 1:
        raise Refused("SHA256SUMS does not list %s exactly once" % name)
    if want[0] != digest:
        raise Refused("%s has SHA-256 %s; SHA256SUMS lists %s" % (name, digest, want[0]))
    top = "bloodpipe-%s-%s/" % (version, target)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        member = tar.getmember(top + "bloodpipe")
        if not member.isfile():
            raise Refused("the tarball's bloodpipe is not a regular file")
        binary = tar.extractfile(member).read()
    with tempfile.TemporaryDirectory() as tmp:
        probe = os.path.join(tmp, "bloodpipe")
        with open(probe, "wb") as f:
            f.write(binary)
        os.chmod(probe, 0o755)
        p = subprocess.run([probe, "--version"], capture_output=True, text=True)
        if p.returncode != 0 or p.stdout.strip() != "bloodpipe %s" % version:
            raise Refused("the binary's --version says %r, expected 'bloodpipe %s'" % (p.stdout.strip(), version))
    os.makedirs(out_dir, exist_ok=True)
    dst = os.path.join(out_dir, "bloodpipe")
    with open(dst + ".tmp", "wb") as f:
        f.write(binary)
    os.chmod(dst + ".tmp", 0o755)
    os.replace(dst + ".tmp", dst)
    rec = {
        "path": os.path.relpath(dst, REPO) if os.path.abspath(dst).startswith(REPO + os.sep) else os.path.basename(dst),
        "sha256": sha256(binary),
        "build_command": "%s (release workflow run %s, tag %s, target %s)" % (BUILD_COMMAND, run_id, tag, target),
        "blood_version": blood_version,
        "commit": commit,
        "dirty": False,
        "libraries": libraries if libraries is not None else [],
        "tag": tag,
        "target": target,
        "tarball": {"name": name, "sha256": digest},
        "release_run": str(run_id),
    }
    os.makedirs(os.path.dirname(os.path.abspath(record)), exist_ok=True)
    with open(record + ".tmp", "w") as f:
        json.dump(rec, f, indent=1)
        f.write("\n")
    os.replace(record + ".tmp", record)
    return rec


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--run-id", required=True, help="the release workflow run that built and published the tag")
    ap.add_argument("--assets", help="a directory already holding the tarball and SHA256SUMS")
    ap.add_argument("--out-dir", default=os.path.join(REPO, "bench", ".out", "frozen"))
    ap.add_argument("--record", default=os.path.join(REPO, "eval", "agent", "binary.json"))
    ap.add_argument("--target")
    a = ap.parse_args(argv)
    try:
        target = a.target or host_target()
        commit = git("rev-list", "-n", "1", a.tag)
        if not commit:
            raise Refused("the tag %s is not in this clone; run `git fetch --tags`" % a.tag)
        pinned = git("show", "%s:BLOOD_VERSION" % a.tag)
        assets = a.assets or tempfile.mkdtemp(prefix="release-", dir=os.path.join(REPO, "bench", ".out"))
        if not a.assets:
            download(a.tag, target, assets)
        sys.path.insert(0, HERE)
        import run
        rec = freeze(a.tag, commit, assets, target, a.out_dir, a.record, a.run_id,
                     blood_version="blood %s (the pinned toolchain, BLOOD_VERSION at %s)" % (pinned, a.tag))
        rec["libraries"] = run.libraries(os.path.join(a.out_dir, "bloodpipe"))
        with open(a.record, "w") as f:
            json.dump(rec, f, indent=1)
            f.write("\n")
    except Refused as e:
        print("refused: %s" % e, file=sys.stderr)
        return 1
    print("frozen %s (%s) from %s, tarball %s" % (rec["path"], rec["sha256"][:12], a.tag, rec["tarball"]["sha256"][:12]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
