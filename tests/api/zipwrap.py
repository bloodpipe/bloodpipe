#!/usr/bin/env python3
"""Run the History Server goldens against `bloodpipe api` on ZIPs of their inputs.

For each staged golden input, build a ZIP whose one member carries the staged
file name, Stored and Deflate variants, with fixed member timestamps, cached
under tests/.out/zips/, and compare `bloodpipe api {zip} {endpoint}` with the
golden of the plain file through goldens/check.py's comparison. The plain
file's golden is the oracle for the ZIP (API-10; SO-07): N1 covers the
archive's modification time and N5 the `/logs` member. Slice 002 (task
T060; SHS-10): a rolling directory is wrapped as a History Server-style
`/logs` ZIP, its folder entry then every member, and compared with the same
directory's golden.

Usage:
    python3 -I tests/api/zipwrap.py [--method stored|deflate|both] [ID-or-glob ...]
"""

import argparse
import fnmatch
import hashlib
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib  # noqa: E402

ZIPS = os.path.join(lib.OUT, "zips")
FIXED_TIME = (2026, 12, 30, 12, 0, 0)
METHODS = {"stored": zipfile.ZIP_STORED, "deflate": zipfile.ZIP_DEFLATED}


def build_zip(log, method):
    """The cached single-member ZIP of `log`: one member named as the staged file."""
    name = os.path.basename(log)
    with open(log, "rb") as f:
        data = f.read()
    digest = hashlib.sha256(data).hexdigest()[:16]
    os.makedirs(ZIPS, exist_ok=True)
    out = os.path.join(ZIPS, "%s-%s-%s.zip" % (name, digest, method))
    if not os.path.exists(out):
        tmp = out + ".tmp"
        with zipfile.ZipFile(tmp, "w", METHODS[method]) as z:
            info = zipfile.ZipInfo(name, FIXED_TIME)
            info.compress_type = METHODS[method]
            info.external_attr = 0o644 << 16
            z.writestr(info, data)
        os.replace(tmp, out)
    return out


def build_set_zip(folder, method):
    """Slice 002 (task T060; SHS-10): a History Server-style `/logs` ZIP of a
    rolling directory: the folder entry, then every file except `.crc`
    sidecars, in name order, cached as build_zip caches."""
    base = os.path.basename(folder)
    names = sorted(n for n in os.listdir(folder) if not (n.startswith(".") and n.endswith(".crc")))
    h = hashlib.sha256()
    for n in names:
        with open(os.path.join(folder, n), "rb") as f:
            h.update(n.encode() + b"\0" + f.read())
    os.makedirs(ZIPS, exist_ok=True)
    out = os.path.join(ZIPS, "%s-%s-%s.zip" % (base, h.hexdigest()[:16], method))
    if not os.path.exists(out):
        tmp = out + ".tmp"
        with zipfile.ZipFile(tmp, "w", METHODS[method]) as z:
            entry = zipfile.ZipInfo(base + "/", FIXED_TIME)
            entry.external_attr = 0o40755 << 16
            z.writestr(entry, b"")
            for n in names:
                info = zipfile.ZipInfo(base + "/" + n, FIXED_TIME)
                info.compress_type = METHODS[method]
                info.external_attr = 0o644 << 16
                with open(os.path.join(folder, n), "rb") as f:
                    z.writestr(info, f.read())
        os.replace(tmp, out)
    return out


def hook(method):
    def stage_hook(man, logdir, log):
        entries = man["staged_log_directory"]
        if len(entries) != 1:
            raise SystemExit("%s: not one staged entry" % man["input_id"])
        if entries[0]["kind"] == "directory":
            return logdir, build_set_zip(log, method)
        return logdir, build_zip(log, method)
    return stage_hook


def run(ids, method):
    """Compare every golden response of `ids` on the ZIP of each input."""
    return lib.compare_goldens(lib.binary() + " api {log} {endpoint}", ids, stage_hook=hook(method))


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--method", choices=["stored", "deflate", "both"], default="both")
    ap.add_argument("--shard", help="K/N: one of N parts of about equal response counts")
    ap.add_argument("ids", nargs="*")
    a = ap.parse_args(argv)
    ids = lib.golden_ids(lib.SLICE_001 + lib.SLICE_002) if a.ids else lib.golden_ids()
    if a.ids:
        ids = [i for i in ids if any(fnmatch.fnmatch(i, g) for g in a.ids)]
    if a.shard:
        ids = lib.shard(ids, a.shard)
        print("shard %s: %d inputs" % (a.shard, len(ids)))
    methods = ["stored", "deflate"] if a.method == "both" else [a.method]
    failed = 0
    for m in methods:
        outcomes, skipped = run(ids, m)
        # Inputs the History Server does not list have no answers to compare;
        # tests/api/test_goldens.py checks them unwrapped.
        skipped = [(i, w) for i, w in skipped if w != "not listed by the History Server"]
        s = lib.summarise(outcomes)
        print("%s: %d responses, exact %d (%.2f%%), normalised %s, strict failures %d, skipped %d"
              % (m, s["responses"], s["exact"], 100.0 * s["exact_share"], s["normalised"],
                 len(s["failures"]), len(skipped)))
        for o, why in s["failures"][:20]:
            print("    %s %s\n        %s" % (o.input_id, o.path, why))
        for i, why in skipped:
            print("    skipped %s: %s" % (i, why))
        failed += len(s["failures"]) + len(skipped)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
