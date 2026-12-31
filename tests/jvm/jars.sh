#!/bin/sh
# Copy the exact Jackson and Scala jars from the pinned Spark 4.1.4 image
# (FX1's digest, see fixtures/README.md) into tests/.out/jars/. No container
# runs: the image's files are copied from a created, never started, container.
set -eu
here=$(cd "$(dirname "$0")/../.." && pwd)
image=apache/spark@sha256:847f91f8bb2f28d632064dfe632d423020f8fd60b27c7704c0e5bf5b0c6432c7
out="$here/tests/.out/jars"
mkdir -p "$out"
docker rm -f bloodpipe-gt-jars >/dev/null 2>&1 || true
docker create --name bloodpipe-gt-jars --network none "$image" >/dev/null
for j in jackson-annotations-2.21.jar jackson-core-2.21.2.jar jackson-databind-2.21.2.jar \
         jackson-module-scala_2.13-2.21.2.jar scala-library-2.13.17.jar; do
  docker cp "bloodpipe-gt-jars:/opt/spark/jars/$j" "$out/"
done
docker rm bloodpipe-gt-jars >/dev/null
(cd "$out" && shasum -a 256 ./*.jar)
