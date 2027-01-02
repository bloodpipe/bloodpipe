"""One large generated log written in every input form, for slice 004's V07 gap tests (task T027).

`build(log, out)` writes `log` (a plain event log from tests/api/gen_large.py)
as Zstandard, Snappy, LZF, gzip, a two-segment rolling set, a Databricks
log, an EMR log and a ZIP holding one stored member, under `out`, and
answers (application ID, {form: PATH}) with the plain log itself as
"plain". Each PATH's name decides its codec and layout, as Spark's does.

LZ4 is left out: lz4-java's block checksum (xxHash32) has only a pure-Python
encoder here (tests/codec/make_vectors.py), too slow for logs of this size.
tests/privacy/test_v07_forms.py covers LZ4 on a small log.
"""

import gzip
import json
import os
import shutil
import sys
import zipfile
from compression import zstd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "codec"))
import make_vectors as MV  # noqa: E402

# The forms api and serve do not read: the History Server has no gzip codec,
# so both refuse a gzip log by its name, before reading it.
NOT_READ_BY_SHS = {"gzip"}


def app_of(data):
    for line in data.split(b"\n", 50):
        if line.startswith(b'{"Event":"SparkListenerApplicationStart"'):
            return json.loads(line)["App ID"]
    return None


def build(log, out, copy_plain=False):
    """With `copy_plain`, the plain form is a copy under `out` rather than `log` itself."""
    out = os.path.abspath(out)
    data = open(log, "rb").read()
    app = app_of(data)
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    paths = {"plain": log}

    def put(rel, blob):
        p = os.path.join(out, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(blob)
        return p

    if copy_plain:
        paths["plain"] = put(os.path.join("plain", app), data)
    lines = data.split(b"\n")
    rest = b"\n".join(l for l in lines if not l.startswith(b'{"Event":"SparkListenerLogStart"'))
    paths["Zstandard"] = put(os.path.join("zstd", app + ".zstd"), zstd.compress(data, level=1))
    paths["Snappy"] = put(os.path.join("snappy", app + ".snappy"), MV.snappy_stream(data, chunk=65536)[0])
    paths["LZF"] = put(os.path.join("lzf", app + ".lzf"), MV.lzf_stream(data, chunk=65535)[0])
    paths["gzip"] = put(os.path.join("gzip", app + ".gz"), gzip.compress(data, compresslevel=1, mtime=0))
    roll = os.path.join(out, "rolling", "eventlog_v2_" + app)
    os.makedirs(roll)
    half = len(lines) // 2
    put(os.path.join(roll, "events_1_" + app), b"\n".join(lines[:half]) + b"\n")
    put(os.path.join(roll, "events_2_" + app), b"\n".join(lines[half:]))
    put(os.path.join(roll, "appstatus_" + app), b"")
    paths["rolling"] = roll
    meta = (b'{"Event":"DBCEventLoggingListenerMetadata","Rollover Number":0,"SparkContext Id":4242424242,'
            b'"Spark Version":"3.1.2","Timestamp":1700000000000}\n')
    paths["Databricks"] = put(os.path.join("databricks", "eventlog"), meta + rest)
    paths["EMR"] = put(os.path.join("emr", app),
                       b'{"Event":"SparkListenerLogStart","Spark Version":"3.0.1-amzn-0"}\n' + rest)
    z = os.path.join(out, "zip", app + ".zip")
    os.makedirs(os.path.dirname(z))
    with zipfile.ZipFile(z, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.write(log, app)
    paths["ZIP"] = z
    return app, paths
