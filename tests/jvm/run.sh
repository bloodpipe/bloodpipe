#!/bin/sh
# Generate the JVM ground truth into tests/.out/gt/ (gitignored), in pinned
# containers, one at a time, with no network and under nice:
#
# * GroundTruth.java in the pinned Temurin 21 image with the Jackson 2.21.2 and
#   Scala 2.13.17 jars that tests/jvm/jars.sh copies from FX1's Spark image:
#   doubles, longs, dates, strings, lone surrogates, JSON texts, String order
#   and Scala collection orders.
# * SparkFormats.java in FX1's Spark 4.1.4 image itself, against its own
#   spark-core jar: Utils.msDurationToString, Utils.bytesToString and
#   MetricUtils.stringValue (research R20).
#
#   tests/jvm/jars.sh    # once
#   tests/jvm/run.sh
set -eu
here=$(cd "$(dirname "$0")/../.." && pwd)
temurin=eclipse-temurin@sha256:a23dfdaf46f0fed2a5332565fe504fc02cfe0149ca68f6a58722ab96020cf68d
spark=apache/spark@sha256:847f91f8bb2f28d632064dfe632d423020f8fd60b27c7704c0e5bf5b0c6432c7
gt="$here/tests/.out/gt"
mkdir -p "$gt"
cp="/jars/jackson-annotations-2.21.jar:/jars/jackson-core-2.21.2.jar:/jars/jackson-databind-2.21.2.jar:/jars/jackson-module-scala_2.13-2.21.2.jar:/jars/scala-library-2.13.17.jar"
nice -n 10 docker run --rm --network none --memory 3g --cpus 2 \
  -v "$here/tests/.out/jars:/jars:ro" -v "$here/tests/jvm:/src:ro" -v "$gt:/out" \
  "$temurin" sh -c "mkdir -p /tmp/c && javac -nowarn -cp $cp -d /tmp/c /src/GroundTruth.java && java -Xmx2g -cp /tmp/c:$cp GroundTruth /out"
nice -n 10 docker run --rm --network none --hostname localhost --memory 3g --cpus 2 --user "$(id -u):$(id -g)" \
  -v "$here/tests/jvm:/src:ro" -v "$gt:/out" --entrypoint sh \
  "$spark" -c "mkdir -p /tmp/c && javac -nowarn -cp '/opt/spark/jars/*' -d /tmp/c /src/SparkFormats.java && java -Xmx2g -cp '/tmp/c:/opt/spark/jars/*' SparkFormats /out"
cat "$gt/summary.txt" "$gt/sqlformats-summary.txt"
