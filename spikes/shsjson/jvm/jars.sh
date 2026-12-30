#!/bin/sh
# Copy the exact Jackson, Scala and Spark jars from the pinned Spark 4.1.4 image
# (FX1's digest, see fixtures/README.md) into .out/jars/. No container runs.
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
image=apache/spark@sha256:847f91f8bb2f28d632064dfe632d423020f8fd60b27c7704c0e5bf5b0c6432c7
mkdir -p "$here/.out/jars"
docker rm -f shsjson-jars >/dev/null 2>&1 || true
docker create --name shsjson-jars --network none "$image" >/dev/null
for j in jackson-annotations-2.21.jar jackson-core-2.21.2.jar jackson-databind-2.21.2.jar \
         jackson-module-scala_2.13-2.21.2.jar scala-library-2.13.17.jar \
         spark-core_2.13-4.1.4.jar spark-sql_2.13-4.1.4.jar; do
  docker cp "shsjson-jars:/opt/spark/jars/$j" "$here/.out/jars/"
done
docker rm shsjson-jars >/dev/null
(cd "$here/.out/jars" && shasum -a 256 ./*.jar)
