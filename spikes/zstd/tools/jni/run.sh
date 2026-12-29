#!/bin/sh
# Builds and runs SparkLikeWriter in a pinned JDK container with the zstd-jni
# jar that Spark 4.1.0 pins (pom.xml: zstd-jni 1.5.7-6). Output goes to
# spikes/zstd/.out/jni/. The container runs with no network.
#
# Usage: tools/jni/run.sh MODE NAME [TARGET_BYTES]
# Set NOPLAIN=1 to skip writing the plaintext sidecar (for multi-GiB streams).
set -eu

here=$(cd "$(dirname "$0")" && pwd)
spike=$(cd "$here/../.." && pwd)
out="$spike/.out/jni"
image="eclipse-temurin:17-jdk@sha256:1d0ac6d98a063ae0e3971141faa815077dbf7a76aff7759fd1123d7256307ca9"
jar="zstd-jni-1.5.7-6.jar"
jar_sha256="8d6feb1da335f3ab13c584c613e23c7b3c61b392e37956872057baf8f0ca1d6f"

mkdir -p "$out"
if [ ! -f "$out/$jar" ]; then
    curl -fsSL "https://repo1.maven.org/maven2/com/github/luben/zstd-jni/1.5.7-6/$jar" -o "$out/$jar"
fi
echo "$jar_sha256  $out/$jar" | shasum -a 256 -c - >/dev/null

mode=$1
name=$2
target=${3:-0}
plain="/out/$name.json"
if [ "${NOPLAIN:-0}" = 1 ]; then plain=-; fi

nice docker run --rm --network none \
    -v "$here:/src:ro" -v "$out:/out" -w /out "$image" \
    sh -c "mkdir -p /tmp/cls && javac -d /tmp/cls -cp /out/$jar /src/SparkLikeWriter.java \
        && java -cp /tmp/cls:/out/$jar SparkLikeWriter $mode /out/$name.zstd $plain $target"
