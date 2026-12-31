#!/bin/bash
# Runs inside the pinned Spark container, started by capture.sh. Do not run
# on the host.
#
# Arguments: compress codec rolling max-file-size scale abrupt(0|1) [zstd-level]
#
# The container starts as root only to create the placeholder user and map
# the placeholder host name; Spark itself runs as the unprivileged user
# "fixture" with HOME=/work.
set -euo pipefail

compress="$1" codec="$2" rolling="$3" max_file_size="$4" scale="$5" abrupt="$6" zstd_level="${7:-}"

out=/work/out
events="$out/events"
expected="$out/expected"

if [ "$(hostname)" != "spark-fixture" ]; then
  echo "unexpected container host name" >&2
  exit 1
fi
echo "127.0.0.1 spark-fixture" >> /etc/hosts
useradd --uid 1000 --home-dir /work --no-create-home --shell /bin/bash fixture
chown fixture:fixture /work

# Pre-create the file URI event log directory, as brief section 15 requires.
mkdir -p "$events" "$expected"
# Some bind mounts (Docker Desktop on macOS) refuse chown but already let any
# container user write; fall back to that and check it.
chown -R fixture:fixture "$out" 2>/dev/null || chmod -R a+rwX "$out" 2>/dev/null || true

as_fixture() {
  setpriv --reuid=1000 --regid=1000 --init-groups \
    env -i HOME=/work USER=fixture LOGNAME=fixture SPARK_USER=fixture \
      PATH="$PATH" JAVA_HOME="$JAVA_HOME" SPARK_HOME="$SPARK_HOME" \
      LANG=C.UTF-8 LC_ALL=C.UTF-8 TZ=UTC \
      SPARK_LOCAL_IP=127.0.0.1 SPARK_LOCAL_HOSTNAME=spark-fixture \
      PYSPARK_PYTHON=python3 \
      "$@"
}

if ! as_fixture sh -c "touch '$events/.probe' && rm '$events/.probe'"; then
  echo "the fixture user cannot write the output directory" >&2
  exit 1
fi

cd /work
submit=(/opt/spark/bin/spark-submit
  --driver-memory 1g
  --conf spark.driver.extraJavaOptions=-Duser.timezone=UTC
  /work/capture/job.py
  --event-dir "$events" --expected-dir "$expected"
  --compress "$compress" --codec "$codec" --rolling "$rolling"
  --max-file-size "$max_file_size" --scale "$scale")
if [ -n "$zstd_level" ]; then
  submit+=(--zstd-level "$zstd_level")
fi

if [ "$abrupt" = "1" ]; then
  as_fixture "${submit[@]}" --abrupt > "$out/driver.out" 2>&1 &
  for _ in $(seq 1 600); do
    [ -f "$expected/kill-point" ] && break
    sleep 0.5
  done
  if [ ! -f "$expected/kill-point" ]; then
    echo "abrupt capture never reached its kill point" >&2
    tail -50 "$out/driver.out" >&2 || true
    exit 1
  fi
  # Let the in-flight job stream task events for a while, then kill the driver JVM with
  # SIGKILL so nothing can flush or close the log.
  sleep 12
  pkill -KILL -f 'org.apache.spark.deploy.SparkSubmit' || true
  sleep 1
  pkill -KILL -f 'job.py' || true
  wait || true
  rm -f "$expected/kill-point"
else
  as_fixture "${submit[@]}" > "$out/driver.out" 2>&1 || {
    echo "spark-submit failed" >&2
    tail -50 "$out/driver.out" >&2
    exit 1
  }
fi

as_fixture /opt/spark/bin/spark-submit --driver-memory 512m \
  /work/capture/decode.py "$events" "$out/decoded.json" > "$out/decode.out" 2>&1 || {
  echo "decode step failed" >&2
  tail -50 "$out/decode.out" >&2
  exit 1
}

java -version 2>&1 | head -1 > "$out/java-version.txt"
chmod -R a+rX "$out"
