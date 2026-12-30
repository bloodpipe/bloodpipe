#!/bin/bash
# Capture the utility evaluation cases in pinned Spark containers.
#
# Usage:
#   eval/capture/capture.sh CASE [CASE ...]
#   eval/capture/capture.sh all
#   eval/capture/capture.sh list
#
# Reuses FX1's pinned images and approach (fixtures/capture/): no network, a
# placeholder host name and user, event logging configured before the session
# exists. Each case runs in its own container, one at a time, at low priority,
# and only after any other Spark container on this machine has finished.
# Output is staged under eval/.out/work/, distilled by publish.py, scanned with
# FX1's scan.py, and published to eval/cases/VERSION/CASE/.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
eval_dir="$(cd "$here/.." && pwd)"
repo="$(cd "$eval_dir/.." && pwd)"
docker="${DOCKER:-docker}"
python="${PYTHON:-python3}"

image_for() {
  case "$1" in
    3.5.10)
      tag="apache/spark:3.5.10-scala2.12-java17-python3-ubuntu"
      digest="sha256:f1110dcf657da69b714af4c5aa91655f966570f0bd4c3c78e5ea31163b47bb3c" ;;
    4.1.4)
      tag="apache/spark:4.1.4-scala2.13-java21-python3-ubuntu"
      digest="sha256:847f91f8bb2f28d632064dfe632d423020f8fd60b27c7704c0e5bf5b0c6432c7" ;;
    *) echo "unknown Spark version: $1" >&2; exit 2 ;;
  esac
}

# Case table: version driver-memory mode workload-flags.
case_for() {
  case "$1" in
    base)        spec="4.1.4 1g local" ; flags=() ;;
    base2)       spec="4.1.4 1g local" ; flags=() ;;
    skew)        spec="4.1.4 1g local" ; flags=(--skew) ;;
    spill)       spec="4.1.4 512m local" ; flags=(--memory-fraction 0.05) ;;
    shuffle)     spec="4.1.4 1g local" ; flags=(--extra-shuffle) ;;
    sleep)       spec="4.1.4 1g local" ; flags=(--sleep-ms 8000) ;;
    retry)       spec="4.1.4 1g local" ; flags=(--retry) ;;
    speculation) spec="4.1.4 512m standalone" ; flags=(--speculation) ;;
    input2x)     spec="4.1.4 1g local" ; flags=(--rows 4000000) ;;
    base-35)     spec="3.5.10 1g local" ; flags=() ;;
    *) echo "unknown case: $1" >&2; exit 2 ;;
  esac
}

all_cases="base base2 skew spill shuffle sleep retry speculation input2x base-35"

if [ "${1:-}" = "list" ]; then echo "cases: $all_cases"; exit 0; fi
[ $# -ge 1 ] || { sed -n '2,15p' "$0"; exit 2; }
cases=("$@")
[ "${cases[0]}" = "all" ] && read -r -a cases <<< "$all_cases"

"$docker" info > /dev/null 2>&1 || { echo "the Docker daemon is not running" >&2; exit 1; }

wait_for_quiet() {
  # One Spark container at a time on this shared machine.
  local n=0
  while "$docker" ps --format '{{.Image}}' | grep -q '^apache/spark'; do
    [ $((n % 12)) -eq 0 ] && echo "waiting for another Spark container to finish"
    n=$((n + 1))
    sleep 5
  done
}

for name in "${cases[@]}"; do
  case_for "$name"
  read -r version driver_mem mode <<< "$spec"
  image_for "$version"
  # A fresh path per run: Docker Desktop can serve a stale bind mount for a
  # directory that was deleted and recreated at the same path.
  stage="$eval_dir/.out/work/$version/$name-$(date +%Y%m%dT%H%M%S)"
  mkdir -p "$stage"
  echo "== $version $name ($mode, driver $driver_mem, flags: ${flags[*]:-none})"
  wait_for_quiet
  nice -n 10 "$docker" run --rm \
    --name "bloodpipe-eval-capture-$name" \
    --platform linux/arm64 \
    --network none \
    --hostname spark-fixture \
    --memory 4g --memory-swap 4g --cpus 4 \
    --user 0 \
    --entrypoint /bin/bash \
    -v "$here:/work/capture:ro" \
    -v "$stage:/work/out" \
    "$tag@$digest" \
    /work/capture/in-container.sh "$name" "$driver_mem" "$mode" ${flags[@]+"${flags[@]}"}

  dest="$eval_dir/cases/$version/$name"
  "$python" -I "$here/publish.py" --stage "$stage" --dest "$dest" \
    --version "$version" --case "$name" --image-tag "$tag" --image-digest "$digest" \
    --driver-memory "$driver_mem" --mode "$mode" --flags="${flags[*]:-}"
  "$python" -I "$repo/fixtures/capture/scan.py" "$dest"
  echo "published $dest"
done
