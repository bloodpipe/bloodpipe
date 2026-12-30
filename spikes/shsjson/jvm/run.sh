#!/bin/sh
# Generate the JVM ground truth in the pinned Temurin 21 container: no network,
# one container, nice, and only the spike's own directories mounted.
#
#   jvm/run.sh                    # full ground truth into .out/gt/
#   jvm/run.sh SLUG...            # serialise .out/models/SLUG/*.model.json into .out/gt/models/SLUG/
#
# The Jackson and Scala jars are copied once from the pinned Spark 4.1.4 image
# (FX1's digest) into .out/jars/ by jvm/jars.sh.
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
image=eclipse-temurin@sha256:a23dfdaf46f0fed2a5332565fe504fc02cfe0149ca68f6a58722ab96020cf68d
mkdir -p "$here/.out/gt" "$here/.out/models"
cp="/jars/jackson-annotations-2.21.jar:/jars/jackson-core-2.21.2.jar:/jars/jackson-databind-2.21.2.jar:/jars/jackson-module-scala_2.13-2.21.2.jar:/jars/scala-library-2.13.17.jar"
target=/out
if [ $# -gt 0 ]; then
  target=/out/models
  mkdir -p "$here/.out/gt/models"
  for m in "$@"; do target="$target /models/$m"; done
fi
exec nice -n 10 docker run --rm --network none --memory 3g --cpus 2 \
  -v "$here/.out/jars:/jars:ro" -v "$here/jvm:/src:ro" -v "$here/.out/models:/models:ro" -v "$here/.out/gt:/out" \
  "$image" sh -c "mkdir -p /tmp/c && javac -nowarn -cp $cp -d /tmp/c /src/GroundTruth.java && java -Xmx2g -cp /tmp/c:$cp GroundTruth $target"
