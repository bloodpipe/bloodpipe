#!/usr/bin/env python3
"""Bounded memory on a ZIP bomb-shaped member (IN-08, IN-11; SO-05).

Writes into tests/.out/ a ZIP64 archive whose one Deflate member decodes to at
least 4 GiB at a ratio above 100 to 1: an application start and end around
repeated SparkListenerBlockUpdated records, which are ignored events, so no
state or store grows and the run measures the reader and decoder alone. Runs
`analyse --json` under /usr/bin/time (-l on macOS, -v on Linux) and asserts a
complete report and a peak resident set under 32 MiB.
"""

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

import harness  # noqa: E402

TARGET = 4 * 1024 ** 3 + 1024 ** 2
LIMIT = 32 * 1024 ** 2
FILLER = (b'{"Event":"SparkListenerBlockUpdated","Block Updated Info":{"Block Manager ID":'
          b'{"Executor ID":"driver","Host":"localhost","Port":7079},"Block ID":"broadcast_0",'
          b'"Storage Level":{"Use Disk":false,"Use Memory":true,"Deserialized":true,"Replication":1},'
          b'"Memory Size":256,"Disk Size":0}}\n')


def build(path):
    start = b'{"Event":"SparkListenerApplicationStart","App ID":"app-bomb","Timestamp":1000}\n'
    end = b'{"Event":"SparkListenerApplicationEnd","Timestamp":2000}\n'
    per_block = 4 * 1024 * 1024 // len(FILLER)
    block = FILLER * per_block
    written = 0
    lines = 2
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        with z.open("events.jsonl", "w", force_zip64=True) as f:
            f.write(start)
            written += len(start)
            while written < TARGET:
                f.write(block)
                written += len(block)
                lines += per_block
            f.write(end)
            written += len(end)
    return written, lines


def peak_rss(stderr):
    text = stderr.decode("utf-8", "replace")
    if platform.system() == "Darwin":
        m = re.search(r"(\d+)\s+maximum resident set size", text)
        return int(m.group(1)) if m else None
    m = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", text)
    return int(m.group(1)) * 1024 if m else None


def main():
    suite = harness.Suite("test_zip_memory")
    out = os.path.join(harness.OUT, "zip-memory")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    archive = os.path.join(out, "bomb.zip")
    decoded, lines = build(archive)
    compressed = os.path.getsize(archive)
    ratio = decoded / compressed
    print("test_zip_memory: member %d bytes decoded, archive %d bytes, ratio %.1f" % (decoded, compressed, ratio))
    suite.check("member is at least 4 GiB", decoded >= 4 * 1024 ** 3, decoded)
    suite.check("ratio above 100 to 1", ratio > 100, ratio)
    flag = "-l" if platform.system() == "Darwin" else "-v"
    proc = subprocess.run(["/usr/bin/time", flag, harness.binary(), "analyse", "--json", archive],
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          env=harness.base_env(), timeout=1800)
    try:
        doc = json.loads(proc.stdout)
        suite.equal("status", doc["status"], "complete")
        suite.equal("records", doc["result"]["coverage"]["records"], lines)
    except (ValueError, KeyError, TypeError):
        suite.check("report is JSON", False, proc.stdout[:300])
    suite.equal("exit", proc.returncode, 0)
    rss = peak_rss(proc.stderr)
    print("test_zip_memory: peak resident set %s bytes (limit %d)" % (rss, LIMIT))
    suite.check("peak resident set under 32 MiB", rss is not None and rss < LIMIT, rss)
    shutil.rmtree(out, ignore_errors=True)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
