#!/usr/bin/env python3
"""Lays out directory and ZIP inputs for slice 002's tests (task T001).

Layout only: this module computes no expectation (spec INV-01 to INV-12,
ARC-01). Each test that uses an input names the oracle its expectation comes
from. Everything is written under the gitignored tests/.out/sets/.

What it makes, from given files (oracle vectors, FX1 captures and, when
fetched, Sync Computing members):

* a set directory created with its entries in forward or reverse order
  (research R19), with optional extra entries: a symbolic link, a FIFO, a
  sub-directory, hidden sidecars, stray files;
* a ZIP of a set, Stored or Deflate, at the root or inside one folder with the
  History Server's folder entry, members in forward or reverse order.

Symbolic links and FIFOs are only ever created here, at test time.

Usage (also importable):
    python3 -I tests/inputs/make_sets.py [--out DIR]
"""

import os
import shutil
import stat
import sys
import zipfile

TESTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(TESTS)
OUT = os.path.join(TESTS, ".out", "sets")
FX1 = os.path.join(ROOT, "fixtures", "spark")


def read_dir(path, sidecars=True):
    """(name, bytes) for every regular file directly in `path`, by name;
    without Hadoop checksum sidecars (`.<name>.crc`) when `sidecars` is false,
    as the History Server's /logs leaves them out."""
    out = []
    for name in sorted(os.listdir(path)):
        if not sidecars and name.startswith(".") and name.endswith(".crc"):
            continue
        full = os.path.join(path, name)
        if os.path.isfile(full) and not os.path.islink(full):
            with open(full, "rb") as f:
                out.append((name, f.read()))
    return out


def fresh(path):
    if os.path.lexists(path):
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path)
        else:
            os.remove(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)


def write_dir(dest, files, reverse=False, symlink=None, fifo=None, subdir=None, extra=()):
    """A set directory: `files` [(name, bytes)] created in order (or reversed).

    symlink: a name for a link to the first file; fifo: a name for a FIFO;
    subdir: a name for a sub-directory holding one file; extra: more
    (name, bytes) files, created after the others."""
    fresh(dest)
    os.makedirs(dest)
    entries = list(files) + list(extra)
    if reverse:
        entries.reverse()
    for name, data in entries:
        with open(os.path.join(dest, name), "wb") as f:
            f.write(data)
    if symlink:
        os.symlink(entries[0][0], os.path.join(dest, symlink))
    if fifo:
        os.mkfifo(os.path.join(dest, fifo))
    if subdir:
        os.makedirs(os.path.join(dest, subdir))
        with open(os.path.join(dest, subdir, "notes.txt"), "wb") as f:
            f.write(b"not an event file\n")
    return dest


def write_zip(dest, files, folder=None, method=zipfile.ZIP_DEFLATED, reverse=False, folder_entry=True):
    """A ZIP of a set: members at the root, or in `folder` (with its entry first)."""
    fresh(dest)
    entries = list(reversed(files)) if reverse else list(files)
    with zipfile.ZipFile(dest, "w") as z:
        if folder and folder_entry:
            info = zipfile.ZipInfo(folder + "/", date_time=(1980, 1, 1, 0, 0, 0))
            info.external_attr = (0o40755 << 16) | 0x10
            z.writestr(info, b"")
        for name, data in entries:
            arc = folder + "/" + name if folder else name
            info = zipfile.ZipInfo(arc, date_time=(1980, 1, 1, 0, 0, 0))
            info.external_attr = 0o100644 << 16
            info.compress_type = method
            z.writestr(info, data)
    return dest


def fx1_sets():
    """Every FX1 capture's event directory or file, as (case id, path, is_dir)."""
    out = []
    if not os.path.isdir(FX1):
        return out
    for version in sorted(os.listdir(FX1)):
        for case in sorted(os.listdir(os.path.join(FX1, version))):
            events = os.path.join(FX1, version, case, "events")
            if not os.path.isdir(events):
                continue
            for name in sorted(os.listdir(events)):
                full = os.path.join(events, name)
                out.append(("%s-%s" % (version, case), full, os.path.isdir(full)))
    return out


def zip_of(path, dest, folder=True, method=zipfile.ZIP_DEFLATED, reverse=False):
    """A History Server-style /logs ZIP of a capture: a set in a folder named
    after its directory (with the folder entry), or a single file at the root."""
    if os.path.isdir(path):
        files = read_dir(path, sidecars=False)
        return write_zip(dest, files, folder=os.path.basename(path) if folder else None,
                         method=method, reverse=reverse)
    with open(path, "rb") as f:
        return write_zip(dest, [(os.path.basename(path), f.read())], method=method)


def main(argv):
    out = OUT
    if argv[:1] == ["--out"] and len(argv) == 2:
        out = argv[1]
    elif argv:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    count = 0
    for case, path, is_dir in fx1_sets():
        for method, tag in ((zipfile.ZIP_STORED, "stored"), (zipfile.ZIP_DEFLATED, "deflate")):
            zip_of(path, os.path.join(out, "fx1", "%s-%s.zip" % (case, tag)), method=method)
            count += 1
        if is_dir:
            write_dir(os.path.join(out, "fx1", case + "-reverse"), read_dir(path), reverse=True)
            count += 1
    print("wrote %d inputs under %s" % (count, os.path.relpath(out, ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
