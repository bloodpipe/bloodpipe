#!/usr/bin/env bash
# Captures History Server `/logs` ZIP downloads for slice 001a (tasks.md T060;
# spec IN-09, IN-13; constitution VIII).
#
# Runs the pinned Spark 3.5.10 image's History Server with no network but the
# loopback interface, over two applications built from the FX1 `plain`
# capture: the capture itself (one attempt, no attempt ID), and a two-attempt
# copy whose application start lines gain "App Attempt ID" "1" and "2". From
# inside the container it downloads, with Python's urllib:
#
#   single.zip        /api/v1/applications/<plain id>/logs
#   attempt-1.zip     /api/v1/applications/<two-attempt id>/1/logs
#   two-attempts.zip  /api/v1/applications/<two-attempt id>/logs
#
# and writes fixtures/spark/3.5.10/shs-zip/ with the ZIPs and a MANIFEST.json
# recording their SHA-256 and member layout. Usage: fixtures/capture/shs-zip.sh
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
fixtures="$(cd "$here/.." && pwd)"
docker="${DOCKER:-/opt/homebrew/bin/docker}"
tag="apache/spark:3.5.10-scala2.12-java17-python3-ubuntu"
digest="sha256:f1110dcf657da69b714af4c5aa91655f966570f0bd4c3c78e5ea31163b47bb3c"
plain_dir="$fixtures/spark/3.5.10/plain/events"
out="$fixtures/spark/3.5.10/shs-zip"
work="$fixtures/.work/shs-zip"

plain=$(ls "$plain_dir")
two="local-two-attempts"
rm -rf "$work"
mkdir -p "$work/logs" "$work/out"
cp "$plain_dir/$plain" "$work/logs/$plain"
for attempt in 1 2; do
  python3 -I - "$plain_dir/$plain" "$work/logs/${two}_$attempt" "$two" "$attempt" <<'EOF'
import json, sys
src, dst, app_id, attempt = sys.argv[1:]
with open(src, encoding="utf-8") as f, open(dst, "w", encoding="utf-8") as g:
    for line in f:
        event = json.loads(line)
        if event.get("Event") == "SparkListenerApplicationStart":
            event["App ID"] = app_id
            event["App Attempt ID"] = attempt
            line = json.dumps(event, separators=(",", ":")) + "\n"
        g.write(line)
EOF
done

cat > "$work/fetch.py" <<'EOF'
import json, sys, time, urllib.request
base = "http://127.0.0.1:18080/api/v1/applications"
plain, two = sys.argv[1], sys.argv[2]
for _ in range(180):
    try:
        apps = json.load(urllib.request.urlopen(base))
        ids = {a["id"] for a in apps}
        if plain in ids and two in ids:
            break
    except OSError:
        pass
    time.sleep(1)
else:
    sys.exit("History Server did not list both applications")
for name, path in (("single.zip", plain + "/logs"), ("attempt-1.zip", two + "/1/logs"),
                   ("two-attempts.zip", two + "/logs")):
    with urllib.request.urlopen(base + "/" + path) as r, open("/out/" + name, "wb") as f:
        f.write(r.read())
EOF

"$docker" run --rm --network none --platform linux/arm64 --hostname shs --add-host shs:127.0.0.1 \
  -v "$work/logs:/logs:ro" -v "$work/out:/out" -v "$work/fetch.py:/fetch.py:ro" \
  --entrypoint /bin/bash "$tag@$digest" -c "
    SPARK_LOCAL_HOSTNAME=localhost SPARK_HISTORY_OPTS='-Dspark.history.fs.logDirectory=file:/logs -Dspark.history.fs.update.interval=1s' \
      /opt/spark/bin/spark-class org.apache.spark.deploy.history.HistoryServer > /out/hs.log 2>&1 &
    python3 /fetch.py '$plain' '$two'"

rm -rf "$out"
mkdir -p "$out"
cp "$work/out/single.zip" "$work/out/attempt-1.zip" "$work/out/two-attempts.zip" "$out/"
python3 -I - "$out" "$tag@$digest" "$plain" "$two" <<'EOF'
import hashlib, json, os, sys, zipfile, datetime
out, image, plain, two = sys.argv[1:]
files = []
for name in ("single.zip", "attempt-1.zip", "two-attempts.zip"):
    path = os.path.join(out, name)
    with open(path, "rb") as f:
        data = f.read()
    with zipfile.ZipFile(path) as z:
        members = [{"name": i.filename, "method": i.compress_type, "bytes": i.file_size,
                    "data_descriptor": bool(i.flag_bits & 8)} for i in z.infolist()]
    files.append({"path": name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                  "members": members})
manifest = {
    "manifest_version": 1, "case": "shs-zip", "synthetic": True,
    "captured_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "image": image, "network": "none (loopback only)",
    "sources": {"single.zip": "fixtures/spark/3.5.10/plain events, unchanged",
                "attempt-1.zip": "the plain events as " + two + " attempt 1",
                "two-attempts.zip": "the plain events as " + two + " attempts 1 and 2"},
    "requests": {"single.zip": "/api/v1/applications/" + plain + "/logs",
                 "attempt-1.zip": "/api/v1/applications/" + two + "/1/logs",
                 "two-attempts.zip": "/api/v1/applications/" + two + "/logs"},
    "files": files,
}
with open(os.path.join(out, "MANIFEST.json"), "w", encoding="utf-8") as f:
    json.dump(manifest, f, indent=2)
    f.write("\n")
EOF
rm -rf "$work"
echo "wrote $out"
