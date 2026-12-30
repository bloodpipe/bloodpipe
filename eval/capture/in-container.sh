#!/bin/bash
# Runs inside the pinned Spark container, started by eval/capture/capture.sh.
# Do not run on the host.
#
# Arguments: case driver-memory mode(local|standalone) [workload flags ...]
#
# Mirrors fixtures/capture/in-container.sh: the container starts as root only
# to create the placeholder user and map placeholder host names; Spark runs as
# the unprivileged user "fixture" with HOME=/work. In standalone mode a master
# and two workers with distinct placeholder host names run in the same
# container, so that speculative copies can launch on a second host.
set -euo pipefail

case_name="$1" driver_mem="$2" mode="$3"
shift 3

out=/work/out
events="$out/events"

if [ "$(hostname)" != "spark-fixture" ]; then
  echo "unexpected container host name" >&2
  exit 1
fi
echo "127.0.0.1 spark-fixture worker-a worker-b" >> /etc/hosts
useradd --uid 1000 --home-dir /work --no-create-home --shell /bin/bash fixture
chown fixture:fixture /work
mkdir -p "$events"
chown -R fixture:fixture "$out" 2>/dev/null || chmod -R a+rwX "$out" 2>/dev/null || true

as_fixture() {
  setpriv --reuid=1000 --regid=1000 --init-groups \
    env -i HOME=/work USER=fixture LOGNAME=fixture SPARK_USER=fixture \
      PATH="$PATH" JAVA_HOME="$JAVA_HOME" SPARK_HOME="$SPARK_HOME" \
      LANG=C.UTF-8 LC_ALL=C.UTF-8 TZ=UTC \
      SPARK_LOCAL_IP=127.0.0.1 SPARK_LOCAL_HOSTNAME=spark-fixture \
      SPARK_DAEMON_MEMORY=256m PYSPARK_PYTHON=python3 \
      "$@"
}

master="local[4,2]"
if [ "$mode" = "standalone" ]; then
  master="spark://spark-fixture:7077"
  as_fixture /opt/spark/bin/spark-class org.apache.spark.deploy.master.Master \
    --host spark-fixture --port 7077 --webui-port 8080 > "$out/master.out" 2>&1 &
  sleep 6
  for w in worker-a worker-b; do
    port=8081; [ "$w" = "worker-b" ] && port=8082
    as_fixture env SPARK_LOCAL_HOSTNAME="$w" SPARK_WORKER_DIR="/tmp/$w" \
      /opt/spark/bin/spark-class org.apache.spark.deploy.worker.Worker \
      --host "$w" --cores 2 --memory 1g --webui-port "$port" \
      spark://spark-fixture:7077 > "$out/$w.out" 2>&1 &
  done
  sleep 8
fi

cd /work
as_fixture /opt/spark/bin/spark-submit \
  --master "$master" \
  --driver-memory "$driver_mem" \
  --conf spark.driver.extraJavaOptions=-Duser.timezone=UTC \
  /work/capture/workload.py \
  --case "$case_name" --event-dir "$events" --out-dir "$out" --master "$master" "$@" \
  > "$out/driver.out" 2>&1 || {
    echo "spark-submit failed" >&2
    tail -60 "$out/driver.out" >&2
    exit 1
  }

java -version 2>&1 | head -1 > "$out/java-version.txt"
chmod -R a+rX "$out"
