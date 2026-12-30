"""Record decoded sizes and digests of each event log file using Spark's own reader.

Runs inside the same pinned container as job.py, after the capture. It opens
each file with org.apache.spark.deploy.history.EventLogFileReader.openEventLog,
which picks the codec from the file name exactly as the History Server does,
and records the decoded byte count, SHA-256, and line count. These values let
host-side tools check their own decoders against Spark's. A decode error (for
example a truncated stream after an abrupt kill) is recorded, not raised.
"""

import hashlib
import json
import os
import sys

from pyspark.java_gateway import launch_gateway


def main(event_dir, out_path):
    gw = launch_gateway()
    jvm = gw.jvm
    hconf = jvm.org.apache.hadoop.conf.Configuration()
    fs = jvm.org.apache.hadoop.fs.FileSystem.getLocal(hconf)
    reader = jvm.org.apache.spark.deploy.history.EventLogFileReader
    out = {}
    for root, _dirs, files in os.walk(event_dir):
        for name in sorted(files):
            full = os.path.join(root, name)
            rel = os.path.relpath(full, event_dir)
            if name.startswith(".") and name.endswith(".crc"):
                continue
            if name.startswith("appstatus_"):
                out[rel] = {"kind": "status-marker"}
                continue
            md = hashlib.sha256()
            total = 0
            newlines = 0
            err = None
            stream = None
            try:
                stream = reader.openEventLog(jvm.org.apache.hadoop.fs.Path("file://" + full), fs)
                while True:
                    chunk = bytes(stream.readNBytes(1 << 20))
                    if not chunk:
                        break
                    md.update(chunk)
                    newlines += chunk.count(b"\n")
                    total += len(chunk)
            except Exception as e:  # noqa: BLE001
                err = str(e).splitlines()[0][:300]
            finally:
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:  # noqa: BLE001
                        pass
            digest = md.hexdigest()
            entry = {"decoded_bytes": total, "decoded_newlines": newlines}
            if err is None:
                entry["decoded_sha256"] = digest
            else:
                entry["decode_error"] = err
                entry["decoded_prefix_sha256"] = digest
            out[rel] = entry
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"decoder": "org.apache.spark.deploy.history.EventLogFileReader.openEventLog",
                   "files": out}, f, indent=2, sort_keys=True)
        f.write("\n")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
