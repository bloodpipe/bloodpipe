#!/bin/bash
# Capture Spark event log fixtures in pinned containers.
#
# Usage:
#   fixtures/capture/capture.sh VERSION CASE [CASE ...]
#   fixtures/capture/capture.sh VERSION all
#   fixtures/capture/capture.sh list
#
# VERSION is 3.5.10 or 4.1.4. Each case runs in its own container, one at a
# time, after any other Spark container has finished. Output is staged under
# fixtures/.work/, scanned with scan.py, and then published to
# fixtures/spark/VERSION/CASE/ when it is small enough to commit, or to the
# gitignored fixtures/generated/VERSION/CASE/ when it is not or the case is
# local-only. With CAPTURE_DEST=DIR (one case only), the case is published
# to DIR instead and nothing under spark/ or generated/ changes; reproduce.py
# uses this for recaptures.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
fixtures="$(cd "$here/.." && pwd)"
docker="${DOCKER:-/opt/homebrew/bin/docker}"
python="${PYTHON:-python3}"

# Commit threshold for a whole case (event files plus expected outputs).
commit_limit=$((6 * 1024 * 1024))

# Pinned images. The digest is the multi-architecture index digest, so the
# same reference resolves to arm64 on Apple Silicon and amd64 elsewhere.
image_for() {
  case "$1" in
    3.5.10)
      tag="apache/spark:3.5.10-scala2.12-java17-python3-ubuntu"
      digest="sha256:f1110dcf657da69b714af4c5aa91655f966570f0bd4c3c78e5ea31163b47bb3c"
      # Spark 3.5 refuses spark.eventLog.rolling.maxFileSize below 10 MiB.
      roll_size="10m"
      ;;
    4.1.4)
      tag="apache/spark:4.1.4-scala2.13-java21-python3-ubuntu"
      digest="sha256:847f91f8bb2f28d632064dfe632d423020f8fd60b27c7704c0e5bf5b0c6432c7"
      # Spark 4.1 refuses spark.eventLog.rolling.maxFileSize below 2 MiB.
      roll_size="2m"
      ;;
    *)
      echo "unknown Spark version: $1" >&2
      exit 2
      ;;
  esac
}

# Case table: compress codec rolling scale abrupt min_segments.
# Rolling counts uncompressed bytes, so the scale sets the segment count.
# zstd_level sets spark.io.compression.zstd.level when not empty, and
# local_only=1 always publishes to generated/ (cases outside the FX1 set).
case_for() {
  local version="$1" name="$2" big_scale mid_scale
  zstd_level="" local_only=0
  # big_scale gives several segments for the compressed rolling case;
  # mid_scale gives about three segments while keeping plain rolling small.
  if [ "$version" = "3.5.10" ]; then big_scale=50; mid_scale=50; else big_scale=24; mid_scale=7; fi
  case "$name" in
    plain)          spec="false none   false 2            0 1" ;;
    zstd)           spec="true  zstd   false 2            0 1" ;;
    lz4)            spec="true  lz4    false 2            0 1" ;;
    snappy)         spec="true  snappy false 2            0 1" ;;
    lzf)            spec="true  lzf    false 2            0 1" ;;
    zstd-rolling)   spec="true  zstd   true  $big_scale   0 3" ;;
    plain-rolling)  spec="false none   true  $mid_scale   0 3" ;;
    abrupt-plain)   spec="false none   false 2            1 1" ;;
    abrupt-zstd)    spec="true  zstd   false 2            1 1" ;;
    abrupt-zstd-rolling) spec="true zstd true $mid_scale  1 2" ;;
    # Zstandard at level 21 (a 64 MiB window), for ADR 0003's memory
    # question; slice 004 REF-05. Local only, and 4.1.4 only.
    zstd-l21)       spec="true  zstd   false $big_scale   0 1"
                    zstd_level=21; local_only=1
                    if [ "$version" != "4.1.4" ]; then echo "zstd-l21 is a 4.1.4 case" >&2; exit 2; fi ;;
    *)
      echo "unknown case: $name" >&2
      exit 2
      ;;
  esac
}

all_cases="zstd-rolling zstd plain-rolling plain lz4 snappy lzf abrupt-plain abrupt-zstd abrupt-zstd-rolling"
# Local cases outside the FX1 set; not part of "all".
extra_cases="zstd-l21"

if [ "${1:-}" = "list" ]; then
  echo "versions: 3.5.10 4.1.4"
  echo "cases: $all_cases"
  echo "local cases (4.1.4): $extra_cases"
  exit 0
fi

# Wait until no other Spark container is running (this machine runs one at
# a time; goldens/capture.py and bench/run.py wait the same way).
wait_for_quiet() {
  local busy
  while busy="$("$docker" ps --format '{{.Image}} {{.Names}}' | grep '^apache/spark' | head -1)"; [ -n "$busy" ]; do
    echo "  waiting for another Spark container: $busy"
    sleep 5
  done
}

[ $# -ge 2 ] || { sed -n '2,16p' "$0"; exit 2; }
version="$1"; shift
image_for "$version"
cases=("$@")
[ "${cases[0]}" = "all" ] && read -r -a cases <<< "$all_cases"
if [ -n "${CAPTURE_DEST:-}" ] && [ "${#cases[@]}" -ne 1 ]; then
  echo "CAPTURE_DEST takes exactly one case" >&2
  exit 2
fi

"$docker" info > /dev/null 2>&1 || { echo "the Docker daemon is not running" >&2; exit 1; }

for name in "${cases[@]}"; do
  case_for "$version" "$name"
  read -r compress codec rolling scale abrupt min_segments <<< "$spec"
  # Spark needs a codec name even when compression is off; "none" means
  # the default codec is set but unused.
  codec_arg="$codec"
  [ "$codec" = "none" ] && codec_arg="zstd"

  stage="$fixtures/.work/$version/$name"
  rm -rf "$stage"
  mkdir -p "$stage"
  echo "== $version $name (compress=$compress codec=$codec rolling=$rolling scale=$scale abrupt=$abrupt)"

  wait_for_quiet
  # Only the read-only capture scripts and the per-case staging directory
  # are mounted. No network, a placeholder host name, capped resources.
  "$docker" run --rm \
    --platform linux/arm64 \
    --network none \
    --hostname spark-fixture \
    --memory 2g --memory-swap 2g --cpus 3 \
    --user 0 \
    --entrypoint /bin/bash \
    -v "$here:/work/capture:ro" \
    -v "$stage:/work/out" \
    "$tag@$digest" \
    /work/capture/in-container.sh "$compress" "$codec_arg" "$rolling" "$roll_size" "$scale" "$abrupt" "$zstd_level"

  "$python" -I "$here/manifest.py" \
    --stage "$stage" --version "$version" --case "$name" \
    --image-tag "$tag" --image-digest "$digest" \
    --compress "$compress" --codec "$codec_arg" --rolling "$rolling" \
    --max-file-size "$roll_size" --scale "$scale" --abrupt "$abrupt" \
    --min-segments "$min_segments" --zstd-level "$zstd_level" \
    --capture-dir "$here"

  "$python" -I "$here/scan.py" "$stage/case"

  bytes=$("$python" -I -c 'import os,sys; print(sum(os.path.getsize(os.path.join(r,f)) for r,_,fs in os.walk(sys.argv[1]) for f in fs))' "$stage/case")
  if [ -n "${CAPTURE_DEST:-}" ]; then
    dest="$CAPTURE_DEST"
    rm -rf "$dest"
  else
    if [ "$bytes" -le "$commit_limit" ] && [ "$local_only" = "0" ]; then
      dest="$fixtures/spark/$version/$name"
    else
      dest="$fixtures/generated/$version/$name"
    fi
    rm -rf "$fixtures/spark/$version/$name" "$fixtures/generated/$version/$name"
  fi
  mkdir -p "$(dirname "$dest")"
  mv "$stage/case" "$dest"
  echo "published $dest ($bytes bytes)"
done
