#!/usr/bin/env bash
# Captures FX2, a compacted rolling event log written by Spark's own History
# Server compactor (slice 002 tasks.md T005; spec INV-04, INV-06; constitution
# VIII).
#
# Copies FX1's 4.1.4 `zstd-rolling` capture (seven segments) into a staging
# log directory and runs the pinned 4.1.4 image's History Server over it, with
# no network, 3 GiB of memory, only the staging directory and this directory
# mounted, as the unprivileged placeholder user, and with
# spark.history.fs.eventLog.rolling.maxFilesToRetain=2. When the compactor
# has written an `events_<k>_<app>.zstd.compact` file and the directory has
# stopped changing, the History Server is stopped and Spark's own
# EventLogFileReader (decode.py) records every remaining file's decoded size
# and digest. The result is written to
# fixtures/spark/4.1.4/zstd-rolling-compacted/ with a MANIFEST.json, and
# scan.py must pass on it.
#
# Usage: fixtures/capture/compact.sh
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
fixtures="$(cd "$here/.." && pwd)"
docker="${DOCKER:-/opt/homebrew/bin/docker}"
repository="apache/spark"
tag="4.1.4-scala2.13-java21-python3-ubuntu"
digest="sha256:847f91f8bb2f28d632064dfe632d423020f8fd60b27c7704c0e5bf5b0c6432c7"
source_case="$fixtures/spark/4.1.4/zstd-rolling"
out="$fixtures/spark/4.1.4/zstd-rolling-compacted"
work="$fixtures/.work/compact"
retain=2

"$docker" info > /dev/null 2>&1 || { echo "the Docker daemon is not running" >&2; exit 1; }

app_dir=$(cd "$source_case/events" && ls -d eventlog_v2_*)
rm -rf "$work"
mkdir -p "$work/logs" "$work/out"
cp -R "$source_case/events/$app_dir" "$work/logs/$app_dir"

cat > "$work/run.sh" <<'EOF'
#!/bin/bash
# Runs inside the pinned container. Root only creates the placeholder user
# and host name; the History Server and the decoder run as "fixture".
set -euo pipefail
retain="$1" app_dir="$2"
echo "127.0.0.1 spark-fixture" >> /etc/hosts
useradd --uid 1000 --home-dir /work --no-create-home --shell /bin/bash fixture
chmod -R a+rwX /logs /out
as_fixture() {
  setpriv --reuid=1000 --regid=1000 --init-groups \
    env -i HOME=/tmp USER=fixture LOGNAME=fixture SPARK_USER=fixture \
      PATH="$PATH" JAVA_HOME="$JAVA_HOME" SPARK_HOME="$SPARK_HOME" \
      LANG=C.UTF-8 LC_ALL=C.UTF-8 TZ=UTC \
      SPARK_LOCAL_IP=127.0.0.1 SPARK_LOCAL_HOSTNAME=spark-fixture \
      PYSPARK_PYTHON=python3 "$@"
}
as_fixture env SPARK_HISTORY_OPTS="-Dspark.history.fs.logDirectory=file:/logs -Dspark.history.fs.update.interval=1s -Dspark.history.fs.eventLog.rolling.maxFilesToRetain=$retain" \
  /opt/spark/bin/spark-class org.apache.spark.deploy.history.HistoryServer > /out/hs.log 2>&1 &
hs=$!
listing() { ls -la "/logs/$app_dir" | awk '{print $5, $NF}'; }
found=0
for _ in $(seq 1 300); do
  if ls "/logs/$app_dir"/*.compact > /dev/null 2>&1; then
    found=1
    break
  fi
  sleep 1
done
if [ "$found" != 1 ]; then
  kill "$hs" || true
  echo "the History Server wrote no compacted file in 300 s" >&2
  tail -40 /out/hs.log >&2
  exit 1
fi
# Wait until the compactor has deleted the files it replaced: five
# consecutive identical listings, a second apart.
previous="" same=0
for _ in $(seq 1 120); do
  now="$(listing)"
  if [ "$now" = "$previous" ]; then same=$((same + 1)); else same=0; fi
  previous="$now"
  [ "$same" -ge 5 ] && break
  sleep 1
done
kill "$hs"
wait "$hs" || true
as_fixture /opt/spark/bin/spark-submit --driver-memory 512m \
  /work/capture/decode.py "/logs/$app_dir" /out/decoded.json > /out/decode.out 2>&1 || {
  echo "decode step failed" >&2
  tail -40 /out/decode.out >&2
  exit 1
}
grep -E "Compact|compact" /out/hs.log | sed -E 's/^[0-9\/: -]+//' > /out/compaction.log || true
chmod -R a+rX /logs /out
EOF
chmod +x "$work/run.sh"

nice "$docker" run --rm --network none --platform linux/arm64 \
  --hostname spark-fixture --memory 3g --memory-swap 3g --cpus 2 --user 0 \
  -v "$here:/work/capture:ro" -v "$work/run.sh:/run.sh:ro" -v "$work/logs:/logs" -v "$work/out:/out" \
  --entrypoint /bin/bash "$repository:$tag@$digest" /run.sh "$retain" "$app_dir" 2>&1 \
  || { echo "the container run failed" >&2; exit 1; }

rm -rf "$out"
mkdir -p "$out/events"
cp -R "$work/logs/$app_dir" "$out/events/$app_dir"
python3 -I - "$out" "$source_case" "$work/out/decoded.json" "$repository" "$tag" "$digest" "$retain" "$here" <<'EOF'
import datetime, hashlib, json, os, sys
out, source_case, decoded_path, repository, tag, digest, retain, here = sys.argv[1:]
with open(decoded_path, encoding="utf-8") as f:
    decoded = json.load(f)["files"]
with open(os.path.join(source_case, "MANIFEST.json"), encoding="utf-8") as f:
    source = json.load(f)
events = os.path.join(out, "events")
files, compacted = [], []
for root, _dirs, names in os.walk(events):
    for name in sorted(names):
        full = os.path.join(root, name)
        with open(full, "rb") as g:
            data = g.read()
        entry = {"path": os.path.relpath(full, out), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        entry.update(decoded.get(os.path.relpath(full, os.path.join(events, os.listdir(events)[0])), {}))
        if "decode_error" in entry:
            sys.exit("Spark could not decode %s: %s" % (name, entry["decode_error"]))
        if name.endswith(".compact"):
            compacted.append(name)
        files.append(entry)
if len(compacted) != 1:
    sys.exit("expected one compacted file, found %d" % len(compacted))
segments = sorted(n for n in os.listdir(os.path.join(events, os.listdir(events)[0])) if n.startswith("events_"))
scripts = {}
for name in ("compact.sh", "decode.py", "scan.py"):
    with open(os.path.join(here, name), "rb") as g:
        scripts["fixtures/capture/" + name] = hashlib.sha256(g.read()).hexdigest()
manifest = {
    "manifest_version": 1,
    "case": "zstd-rolling-compacted",
    "synthetic": True,
    "captured_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "image": {"repository": repository, "tag": tag, "digest": digest,
              "reference": "%s:%s@%s" % (repository, tag, digest), "platform": "linux/arm64"},
    "runtime": {"spark_version": source["runtime"]["spark_version"], "component": "History Server (FsHistoryProvider compactor)"},
    "container": {"network": "none", "memory": "3g", "cpus": 2, "user": "fixture (uid 1000)"},
    "config": {"history_server": {
        "spark.history.fs.logDirectory": "file:/logs",
        "spark.history.fs.update.interval": "1s",
        "spark.history.fs.eventLog.rolling.maxFilesToRetain": retain}},
    "source": {"case": "fixtures/spark/4.1.4/zstd-rolling", "captured_utc": source["captured_utc"],
               "segments": source["layout"]["segments"]},
    "layout": {"kind": "rolling-directory", "directory": os.path.relpath(os.path.join(events, os.listdir(events)[0]), out),
               "segments": len(segments), "compacted_file": compacted[0], "in_progress_marker": False,
               "app_id": source["layout"]["app_id"]},
    "files": files,
    "scripts_sha256": scripts,
    "notes": ["Written by Spark's own History Server compactor from FX1's 4.1.4 zstd-rolling capture; nothing was edited by hand.",
              "decoded_* values come from Spark's own EventLogFileReader inside the same container, after the History Server stopped."],
}
with open(os.path.join(out, "MANIFEST.json"), "w", encoding="utf-8") as f:
    json.dump(manifest, f, indent=2)
    f.write("\n")
print("compacted file: %s; %d segment files remain" % (compacted[0], len(segments)))
EOF
python3 -I "$here/scan.py" "$out"
rm -rf "$work"
echo "wrote $out"
