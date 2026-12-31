#!/usr/bin/env python3
"""Write the synthetic set inputs of slice 002, deterministically (task T006).

Usage: python3 -I tests/api/make_set_cases.py [--check] [--list] [ID-or-glob ...]

Each case is one History Server log directory: the entries it holds and the
name each gets. Every case is derived from committed FX1 4.1.4 captures (and
FX2, the compacted capture of task T005) with the changes its purpose
states, so nothing comes from a real log. This is the one canonical list
(spec SHS-02, SHS-05, SHS-09): tests/api/set_cases.json (committed) records
every case's ID, purpose, files and SHA-256, and each run also writes it as
tests/.out/set-cases/cases.json beside the cases (gitignored). --check
regenerates every case and fails if a byte differs from set_cases.json.

A ZIP of a set gets no case of its own: its directory's golden is the oracle
(research R15). The History Server goldens come from goldens/capture.py
(family `set`, goldens/golden_inputs.py); expected answers never come from
here.

Gzip members are written with stored blocks (level 0) and no name or time,
so the bytes do not depend on the zlib build.
"""

import argparse
import fnmatch
import gzip
import hashlib
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
OUT = os.path.join(REPO, "tests", ".out", "set-cases")
CASES_JSON = os.path.join(HERE, "set_cases.json")

SPARK = os.path.join("fixtures", "spark", "4.1.4")
SOURCES = {
    "plain": os.path.join(SPARK, "plain", "events", "local-1798569272368"),
    "zstd": os.path.join(SPARK, "zstd", "events", "local-1798569118098.zstd"),
    "plain-rolling": os.path.join(SPARK, "plain-rolling", "events", "eventlog_v2_local-1798569197405"),
    "zstd-rolling": os.path.join(SPARK, "zstd-rolling", "events", "eventlog_v2_local-1798569004930"),
    "fx2": os.path.join(SPARK, "zstd-rolling-compacted", "events", "eventlog_v2_local-1798569004930"),
}

DBC_CONTEXT = 4242424242
DBC_NAMES = ["eventlog-2026-12-31--10-00.gz", "eventlog-2026-12-31--11-00", "eventlog"]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(rel):
    with open(os.path.join(REPO, rel), "rb") as f:
        return f.read()


def gz(data):
    return gzip.compress(data, compresslevel=0, mtime=0)


def rolling_files(key):
    """{name: bytes} of a committed rolling directory, hidden checksum files included."""
    src = os.path.join(REPO, SOURCES[key])
    return {n: read(os.path.join(SOURCES[key], n)) for n in sorted(os.listdir(src))}


def segment_name(files, index):
    for n in files:
        if n.startswith("events_%d_" % index):
            return n
    raise SystemExit("no events_%d_ file" % index)


def compacted_index(files):
    names = [n for n in files if n.endswith(".compact")]
    if len(names) != 1:
        raise SystemExit("FX2 must hold one compacted file (task T005)")
    return int(names[0].split("_")[1])


def drop_status(files):
    return {n: b for n, b in files.items() if "appstatus_" not in n}


def dbc_set():
    """The 4.1.4 plain capture as a Databricks-style rollover set: three parts
    of about equal line counts, each led by a metadata record numbered 0 to
    2, part 0 gzip."""
    lines = read(SOURCES["plain"]).splitlines(keepends=True)
    cut = [0, len(lines) // 3, 2 * len(lines) // 3, len(lines)]
    out = {}
    for n in range(3):
        meta = {"Event": "DBCEventLoggingListenerMetadata", "Rollover Number": n, "SparkContext Id": DBC_CONTEXT,
                "Spark Version": "4.1.4", "Timestamp": 1798569272368 + n}
        body = json.dumps(meta, separators=(",", ":")).encode("utf-8") + b"\n" + b"".join(lines[cut[n]:cut[n + 1]])
        out[DBC_NAMES[n]] = gz(body) if n == 0 else body
    return out


def cases():
    """[(id, purpose, refs, {staged path: bytes})] in canonical order."""
    out = []
    for key, tag in (("plain-rolling", "plain"), ("zstd-rolling", "zstd")):
        files = rolling_files(key)
        d = os.path.basename(SOURCES[key])
        s1, s2 = segment_name(files, 1), segment_name(files, 2)

        def under(fs, folder=d):
            return {"%s/%s" % (folder, n): b for n, b in fs.items()}

        out.append(("set-%s-middle-gap" % tag, "FX1 4.1.4 %s with events_2 removed (a middle gap)." % key,
                    "INV-05; SHS-02", under({n: b for n, b in files.items() if n != s2})))
        out.append(("set-%s-repeated-index" % tag,
                    "FX1 4.1.4 %s with a copy of events_2 named events_02_ (one index twice among the read files)." % key,
                    "INV-06; SHS-02", under(dict(files, **{s2.replace("events_2_", "events_02_"): files[s2]}))))
        out.append(("set-%s-leading-gap" % tag, "FX1 4.1.4 %s with events_1 removed (a leading gap, which Spark reads)." % key,
                    "INV-05; SHS-02", under({n: b for n, b in files.items() if n != s1})))
        out.append(("set-%s-no-status" % tag, "FX1 4.1.4 %s without its appstatus file." % key,
                    "INV-03; SHS-02", under(drop_status(files))))
        out.append(("set-%s-renamed-dir" % tag, "FX1 4.1.4 %s in a directory renamed before/." % key,
                    "INV-02; SHS-09", under(files, "before")))
    fx2 = rolling_files("fx2")
    d = os.path.basename(SOURCES["fx2"])
    z = rolling_files("zstd-rolling")
    k = compacted_index(fx2)
    if k < 2:
        raise SystemExit("FX2's compacted index must be at least 2")
    s1 = segment_name(z, 1)
    out.append(("set-fx2", "FX2 itself: FX1 4.1.4 zstd-rolling after the History Server compactor (task T005).",
                "INV-04; SHS-02", {"%s/%s" % (d, n): b for n, b in fx2.items()}))
    out.append(("set-fx2-repeat-before-compacted",
                "FX2 with FX1's events_1 restored twice, as events_1_ and events_01_: one index repeated before the compacted file (index %d)." % k,
                "INV-06; SHS-02", {"%s/%s" % (d, n): b for n, b in dict(fx2, **{s1: z[s1], s1.replace("events_1_", "events_01_"): z[s1]}).items()}))
    zstd = read(SOURCES["zstd"])
    base = os.path.basename(SOURCES["zstd"])[:-len(".zstd")]
    out.append(("set-zstd-no-suffix", "The FX1 4.1.4 zstd file without its .zstd suffix.", "COD-02; SHS-02", {base: zstd}))
    out.append(("set-zstd-zst", "The FX1 4.1.4 zstd file renamed with .zst.", "COD-02; SHS-02", {base + ".zst": zstd}))
    plain = os.path.basename(SOURCES["plain"])
    out.append(("set-plain-gzip", "A gzip copy of the FX1 4.1.4 plain capture (stored blocks).", "COD-01; SHS-02",
                {plain + ".gz": gz(read(SOURCES["plain"]))}))
    out.append(("set-dbc-rollover",
                "The FX1 4.1.4 plain capture as a Databricks-style rollover set in dbc-rollover/: metadata records numbered 0 to 2, part 0 gzip.",
                "VEN-04; SHS-05", {"dbc-rollover/%s" % n: b for n, b in dbc_set().items()}))
    return out


def record(cid, purpose, refs, files):
    return {"id": cid, "purpose": purpose, "refs": refs,
            "files": [{"name": n, "bytes": len(b), "sha256": sha(b)} for n, b in sorted(files.items())]}


def write(cid, files):
    d = os.path.join(OUT, cid)
    shutil.rmtree(d, ignore_errors=True)
    for name, data in files.items():
        p = os.path.join(d, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)


def load_cases():
    with open(CASES_JSON, encoding="utf-8") as f:
        return json.load(f)


def generate(ids=None):
    """Write the selected cases (all when ids is None); answer their records."""
    out = []
    for cid, purpose, refs, files in cases():
        if ids is None or cid in ids:
            write(cid, files)
            out.append(record(cid, purpose, refs, files))
    return out


def document(records):
    return {"note": "Synthetic set inputs of slice 002 (task T006), written by tests/api/make_set_cases.py under "
                    "tests/.out/set-cases/<id>/. Their History Server goldens come from goldens/capture.py.",
            "generator": "tests/api/make_set_cases.py",
            "sources": {k: v for k, v in SOURCES.items()},
            "cases": records}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("ids", nargs="*")
    a = ap.parse_args(argv)
    all_ids = [c[0] for c in cases()]
    if a.list:
        for cid in all_ids:
            print(cid)
        return 0
    chosen = [i for i in all_ids if not a.ids or any(fnmatch.fnmatch(i, g) for g in a.ids)]
    records = generate(set(chosen))
    os.makedirs(OUT, exist_ok=True)
    if a.check:
        want = {c["id"]: c for c in load_cases()["cases"]}
        bad = [r["id"] for r in records if want.get(r["id"]) != r]
        if bad or (not a.ids and sorted(want) != sorted(all_ids)):
            print("set cases differ from set_cases.json: %s" % ", ".join(bad or ["the case list"]))
            return 1
        print("set cases: identical (%d)" % len(records))
        return 0
    if not a.ids:
        doc = document(records)
        text = json.dumps(doc, indent=1, ensure_ascii=False) + "\n"
        for path in (CASES_JSON, os.path.join(OUT, "cases.json")):
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
    print("wrote %d set cases under %s" % (len(records), os.path.relpath(OUT, REPO)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
