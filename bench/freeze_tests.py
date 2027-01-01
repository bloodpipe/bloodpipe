#!/usr/bin/env python3
"""Self-test for bench/freeze.py (slice 004 task T039): freezing exactly the tagged release build.

Against a fake release (a deterministic tarball packaged as release.yml
packages it, and its SHA256SUMS), with no network:

- a good release freezes: the binary is extracted, its --version is checked,
  and eval/agent/binary.json-style record names the tag, the tag's commit,
  the tarball's digest as SHA256SUMS lists it, the binary's SHA-256, the
  release build command with --lto full and the workflow run;
- a tarball whose digest is not the one SHA256SUMS lists is refused, and
  nothing is written;
- a tarball without a listed line is refused;
- a binary whose --version is not the tag's version is refused;
- the record passes bench/run.py's release check (check_release).

Usage:
    python3 -I bench/freeze_tests.py
"""

import gzip
import hashlib
import io
import json
import os
import sys
import tarfile
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
FAILS = []


def check(cond, msg):
    if not cond:
        FAILS.append(msg)


def tarball(path, top, version):
    binary = ("#!/bin/sh\necho 'bloodpipe %s'\n" % version).encode()
    with open(path, "wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz:
            with tarfile.open(fileobj=gz, mode="w", format=tarfile.USTAR_FORMAT) as tar:
                d = tarfile.TarInfo(top + "/")
                d.type, d.mode = tarfile.DIRTYPE, 0o755
                tar.addfile(d)
                for name, data, mode in (("LICENSE", b"MIT\n", 0o644), ("README.md", b"# x\n", 0o644),
                                         ("bloodpipe", binary, 0o755)):
                    t = tarfile.TarInfo(top + "/" + name)
                    t.size, t.mode = len(data), mode
                    tar.addfile(t, io.BytesIO(data))
    return hashlib.sha256(binary).hexdigest()


def main():
    try:
        import freeze
        import run
    except ImportError as e:
        print("FAIL: bench/freeze.py cannot be imported: %s" % e)
        return 1
    target = "aarch64-apple-darwin"
    with tempfile.TemporaryDirectory() as tmp:
        def release(version="0.1.1", listed_version="0.1.1", corrupt=False, unlisted=False):
            d = tempfile.mkdtemp(dir=tmp)
            name = "bloodpipe-0.1.1-%s.tar.gz" % target
            bsha = tarball(os.path.join(d, name), "bloodpipe-0.1.1-%s" % target, version)
            digest = hashlib.sha256(open(os.path.join(d, name), "rb").read()).hexdigest()
            if corrupt:
                digest = "0" * 64
            lines = [] if unlisted else ["%s  %s" % (digest, name)]
            lines.append("%s  bloodpipe-0.1.1-x86_64-unknown-linux-gnu.tar.gz" % ("1" * 64))
            open(os.path.join(d, "SHA256SUMS"), "w").write("\n".join(lines) + "\n")
            return d, bsha

        assets, bsha = release()
        out = os.path.join(tmp, "frozen")
        rec_path = os.path.join(tmp, "binary.json")
        rec = freeze.freeze(tag="v0.1.1", commit="9803c5a" + "0" * 33, assets=assets, target=target, out_dir=out,
                            record=rec_path, run_id="53165579500")
        binary = os.path.join(out, "bloodpipe")
        check(os.path.isfile(binary) and os.access(binary, os.X_OK), "the binary is extracted and executable")
        check(rec["sha256"] == bsha, "the record's SHA-256 is the binary's")
        check(rec["tag"] == "v0.1.1" and rec["commit"].startswith("9803c5a") and rec["dirty"] is False,
              "the record names the tag and its commit: %r" % rec)
        check("--lto full" in rec["build_command"] and "--release" in rec["build_command"].split(),
              "the build command is the release workflow's: %r" % rec["build_command"])
        check(rec["release_run"] == "53165579500", "the release run is recorded")
        check(rec["tarball"]["sha256"] == hashlib.sha256(open(os.path.join(assets, "bloodpipe-0.1.1-%s.tar.gz" % target),
                                                             "rb").read()).hexdigest(),
              "the tarball's digest is recorded")
        check(json.load(open(rec_path)) == rec, "the record is written")
        try:
            run.check_release(binary, rec_path)
        except SystemExit as e:
            check(False, "run.py's release check refuses the frozen record: %s" % e)

        for label, kw in (("a digest SHA256SUMS does not list", {"corrupt": True}),
                          ("a tarball SHA256SUMS does not name", {"unlisted": True}),
                          ("a binary of another version", {"version": "0.1.0"})):
            assets, _ = release(**kw)
            out2 = os.path.join(tmp, "frozen-" + label.replace(" ", "-"))
            rec2 = os.path.join(tmp, "rec-" + label.replace(" ", "-") + ".json")
            try:
                freeze.freeze(tag="v0.1.1", commit="9803c5a" + "0" * 33, assets=assets, target=target,
                              out_dir=out2, record=rec2, run_id="1")
                check(False, "%s is frozen" % label)
            except freeze.Refused:
                pass
            check(not os.path.exists(rec2) and not os.path.exists(os.path.join(out2, "bloodpipe")),
                  "%s: nothing written" % label)
    if FAILS:
        for f in FAILS:
            print("FAIL: " + f)
        return 1
    print("ok: the tagged release build is frozen only when SHA256SUMS and its version agree")
    return 0


if __name__ == "__main__":
    sys.exit(main())
