#!/usr/bin/env python3
"""Writes every generated form of every report-yielding vector (task T024;
slice 002 spec EQ-01, SO-09; research R15).

For each vector whose input is one plain JSON Lines file and whose
hand-written expectation is a report (complete or partial), this writes,
under the gitignored oracle/.out/forms/<vector>/:

* zstd-all.zstd (one Zstandard frame of raw blocks) and zstd-lines.zstd (one
  frame per line); gzip.gz; lz4.lz4; snappy.snappy; lzf.lzf;
* split-2/ and split-lines/ (a Spark v2 rolling set split into two segments,
  and into one segment per line), plain; split-2-zstd/ (two Zstandard
  segments);
* a ZIP of each of the above (forms ending .zip).

The expectation of every form is the plain vector's hand-written one minus
`result.source` (EQ-01): this script writes no expectation and computes no
value. Layout only.

Usage:
    python3 -I oracle/vectors/forms.py
"""

import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import generate  # noqa: E402
import slice002 as enc  # noqa: E402

OUT = os.path.join(os.path.dirname(HERE), ".out", "forms")
MAX_LINES_PER_LINE_SPLIT = 200


def report_vectors():
    import check  # noqa: E402
    out = []
    for name in sorted(os.listdir(HERE)):
        spec_path = os.path.join(HERE, name, "expected.json")
        if not os.path.isfile(spec_path):
            continue
        with open(spec_path, encoding="utf-8") as f:
            spec = json.load(f)
        if spec.get("input_literal") is not None or spec.get("events", "events.jsonl") != "events.jsonl":
            continue
        if check.resolve(name)["status"] == "error":
            continue
        out.append(name)
    return out


def split_lines(data):
    """Physical lines with their terminators; the last may lack LF."""
    parts = data.split(b"\n")
    lines = [p + b"\n" for p in parts[:-1]]
    if parts[-1]:
        lines.append(parts[-1])
    return lines


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def rolling(folder, segments, suffix=""):
    """A set: segments (bytes) as events_<n>_app[suffix], and a status file."""
    files = [("events_%d_app-form%s" % (k, suffix), seg) for k, seg in enumerate(segments, start=1)]
    files.append(("appstatus_app-form", b""))
    for name, data in files:
        write(os.path.join(folder, name), data)
    return files


def zipped(path, files, folder=None):
    z = generate.Zip()
    if folder:
        z.add_dir(folder + "/")
    for name, data in files:
        z.add((folder + "/" + name) if folder else name, data)
    write(path, z.bytes())


def forms_of(name, data, out):
    lines = split_lines(data)
    singles = {
        "zstd-all.zstd": enc.zstd_frame(data),
        "zstd-lines.zstd": b"".join(enc.zstd_frame(l) for l in lines) if lines else enc.zstd_frame(b""),
        "gzip.gz": enc.gz(data),
        "lz4.lz4": enc.lz4(data, level=6),
        "snappy.snappy": enc.snappy(data),
        "lzf.lzf": enc.lzf(data),
    }
    for fname, blob in singles.items():
        write(os.path.join(out, fname), blob)
        zipped(os.path.join(out, fname + ".zip"), [(fname, blob)])
    half = len(lines) // 2
    sets = {"split-2": ([b"".join(lines[:half]), b"".join(lines[half:])], "")}
    if len(lines) <= MAX_LINES_PER_LINE_SPLIT:
        sets["split-lines"] = (lines or [b""], "")
    sets["split-2-zstd"] = ([enc.zstd_frame(b"".join(lines[:half])), enc.zstd_frame(b"".join(lines[half:]))], ".zstd")
    for form, (segments, suffix) in sets.items():
        files = rolling(os.path.join(out, form), segments, suffix)
        zipped(os.path.join(out, form + ".zip"), files, folder="eventlog_v2_app-form")


def main(argv):
    if argv:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    generate.main(["--missing"])
    shutil.rmtree(OUT, ignore_errors=True)
    names = report_vectors()
    for name in names:
        with open(os.path.join(HERE, name, "events.jsonl"), "rb") as f:
            forms_of(name, f.read(), os.path.join(OUT, name))
    print("wrote forms of %d vectors under %s" % (len(names), os.path.relpath(OUT, os.path.dirname(os.path.dirname(HERE)))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
