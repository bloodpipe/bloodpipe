#!/bin/sh
# Record the pinned Spark History Server 4.1.4's response heads for SP1.
#
# One container, --memory 3g, --network none (no network at all: requests are
# made from inside the container with rawget.py), no bind mounts: the logs are
# copied in with `docker cp`. Inputs are committed synthetic fixtures only:
#   plain/local-1798569272368      served as is.
#   abrupt-plain/local-1798569500442.inprogress, renamed without .inprogress,
#     so its torn last line is no longer forgiven and the application cannot
#     be built: the History Server answers 500.
# Output: spikes/serve/shs/heads.shs.txt (heads, framing, body length and hash).
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../../.." && pwd)
IMAGE="apache/spark:4.1.4-scala2.13-java21-python3-ubuntu@sha256:847f91f8bb2f28d632064dfe632d423020f8fd60b27c7704c0e5bf5b0c6432c7"
NAME=bloodpipe-serve-spike-shs
APP=local-1798569272368
BAD=local-1798569500442
OUT="$HERE/heads.shs.txt"

if docker ps --format '{{.Image}}' | grep -q '^apache/spark'; then
    echo "another Spark container is running; wait for it" >&2
    exit 1
fi

STAGE=$(mktemp -d "${TMPDIR:-/tmp}/bp-serve-shs.XXXXXX")
trap 'docker rm -f "$NAME" >/dev/null 2>&1 || true; rm -rf "$STAGE"' EXIT
mkdir "$STAGE/logs"
cp "$REPO/fixtures/spark/4.1.4/plain/events/$APP" "$STAGE/logs/$APP"
cp "$REPO/fixtures/spark/4.1.4/abrupt-plain/events/$BAD.inprogress" "$STAGE/logs/$BAD"
chmod 0644 "$STAGE/logs/"*

docker rm -f "$NAME" >/dev/null 2>&1 || true
nice -n 10 docker create --name "$NAME" --platform linux/arm64 --network none \
    --memory 3g --memory-swap 3g --cpus 2 \
    --hostname spark-fixture --add-host spark-fixture:127.0.0.1 \
    -e SPARK_LOCAL_IP=127.0.0.1 -e SPARK_LOCAL_HOSTNAME=spark-fixture -e TZ=UTC \
    -e SPARK_NO_DAEMONIZE=1 -e SPARK_DAEMON_MEMORY=1g \
    -e "SPARK_HISTORY_OPTS=-Dspark.history.fs.logDirectory=file:/logs -Dspark.history.fs.update.interval=1s -Dspark.history.ui.port=18080" \
    --entrypoint /opt/spark/bin/spark-class \
    "$IMAGE" org.apache.spark.deploy.history.HistoryServer >/dev/null
docker cp "$STAGE/logs" "$NAME:/logs" >/dev/null
nice -n 10 docker start "$NAME" >/dev/null

i=0
until docker exec "$NAME" python3 -c "
import urllib.request,sys
b=urllib.request.urlopen('http://127.0.0.1:18080/api/v1/applications',timeout=5).read()
sys.exit(0 if b'$APP' in b and b'$BAD' in b else 1)" 2>/dev/null; do
    i=$((i + 1))
    if [ "$i" -gt 180 ]; then echo "History Server did not list both logs" >&2; exit 1; fi
    sleep 1
done
sleep 2

{
    echo "# History Server 4.1.4 response heads, captured $(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "# image $IMAGE"
    echo "# app $APP (fixtures/spark/4.1.4/plain), broken $BAD (abrupt-plain, renamed)"
    echo
    docker exec -i "$NAME" python3 - 127.0.0.1 18080 "APP=$APP" "BAD=$BAD" "$(cat "$HERE/requests.txt")" < "$HERE/rawget.py"
} > "$OUT"
echo "wrote $OUT"

# The /logs ZIP itself, for parity by member names and bytes (N5). Synthetic
# fixture content only, but kept out of git like every capture.
mkdir -p "$HERE/../.out"
docker exec "$NAME" python3 -c "
import sys, urllib.request
sys.stdout.buffer.write(urllib.request.urlopen('http://127.0.0.1:18080/api/v1/applications/$APP/logs').read())" \
    > "$HERE/../.out/shs-logs.zip"
echo "wrote $HERE/../.out/shs-logs.zip"
