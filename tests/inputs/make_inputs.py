#!/usr/bin/env python3
"""Lays out the refused inputs of tasks.md T064 in tests/.out/inputs/ (IN-02, IN-03, CLI-05).

It writes files and special files only and computes no expectation; the
expected codes live in test_damaged.py, written from contracts/registry.md and
research R4. `layout()` returns {name: path}.
"""

import gzip
import os
import shutil
import socket
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

import harness  # noqa: E402

FX1_CODECS = {
    "fx1-zstd": "fixtures/spark/4.1.4/zstd/events",
    "fx1-lz4": "fixtures/spark/4.1.4/lz4/events",
    "fx1-snappy": "fixtures/spark/4.1.4/snappy/events",
    "fx1-lzf": "fixtures/spark/4.1.4/lzf/events",
}


def only_file(folder):
    path = os.path.join(harness.ROOT, folder)
    names = sorted(os.listdir(path))
    if len(names) != 1:
        raise SystemExit("expected one file in %s" % folder)
    return os.path.join(path, names[0])


def layout():
    out = os.path.join(harness.OUT, "inputs")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    with open(harness.vector_input("baseline-b"), "rb") as f:
        plain = f.read()
    paths = {}

    def put(name, data):
        path = os.path.join(out, name)
        with open(path, "wb") as f:
            f.write(data)
        paths[name] = path

    put("array.json", b'[{"Event":"SparkListenerLogStart","Spark Version":"4.1.4"}]\n')
    put("pretty.json", b'{\n  "Event": "SparkListenerLogStart",\n  "Spark Version": "4.1.4"\n}\n')
    put("plain.gz", gzip.compress(plain, mtime=0))
    put("x.zstd", plain)
    put("x.lz4", plain)
    put("x.inprogress", plain)
    put("a*b.jsonl", plain)
    directory = os.path.join(out, "directory")
    os.mkdir(directory)
    paths["directory"] = directory
    fifo = os.path.join(out, "fifo")
    os.mkfifo(fifo)
    paths["fifo"] = fifo
    sock_path = os.path.join(out, "socket")
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.bind(sock_path)
    sock.close()
    paths["socket"] = sock_path
    paths["dev-null"] = "/dev/null"
    paths["missing"] = os.path.join(out, "missing.jsonl")
    put("unreadable.jsonl", plain)
    os.chmod(paths["unreadable.jsonl"], 0)
    for name, folder in FX1_CODECS.items():
        paths[name] = only_file(folder)
    return paths


if __name__ == "__main__":
    for name, path in sorted(layout().items()):
        print(name, os.path.relpath(path, harness.ROOT))
