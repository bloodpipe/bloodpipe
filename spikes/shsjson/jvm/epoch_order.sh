#!/bin/sh
# Launch a fresh JVM N times (default 30) in the pinned Spark 4.1.4 image and
# record the member order of ApplicationAttemptInfo each time. One container.
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
image=apache/spark@sha256:847f91f8bb2f28d632064dfe632d423020f8fd60b27c7704c0e5bf5b0c6432c7
n=${1:-30}
exec nice -n 10 docker run --rm --network none --memory 2g --cpus 2 --entrypoint sh \
  -v "$here/jvm:/src:ro" "$image" -c "
    cp=\$(ls /opt/spark/jars/*.jar | tr '\n' ':')
    mkdir -p /tmp/c && javac -nowarn -cp \$cp -d /tmp/c /src/EpochOrder.java
    i=0; while [ \$i -lt $n ]; do java -cp /tmp/c:\$cp EpochOrder; i=\$((i+1)); done | sort | uniq -c"
