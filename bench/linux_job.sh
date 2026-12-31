#!/bin/bash
# One Linux secondary benchmark job on a GitHub-hosted ubuntu-24.04 runner
# (slice 004 T055; research R49; E1; HST-07). The workflow
# .github/workflows/bench-linux.yml calls it once per group:
#
#   1  the small real captures, and n100k plain, zstd, rolling and zstd21
#   2  n1m and hot1m, plain, zstd and rolling
#
# Only the published cases are timed (brief, accepted changes of 31 December
# 2026 on the scope of the published comparison): no 5M or 10M case runs here. The job checks that the
# frozen commit in eval/agent/binary.json is in the clone and that no product
# source differs between it and HEAD, builds that commit in its own git
# worktree under bench/.out/ (so the harness at HEAD is never replaced), stops
# the runner's docker, containerd and walinuxagent services and records it,
# prints the process census by name, and ends without measuring if the idle
# gate's preflight still refuses. Each variant is generated only when free
# space covers its estimate, measured (every cell runs all 10 warm repetitions:
# Linux medians are published without a verdict), and deleted. Figures are secondary:
# a GitHub-hosted runner is not pinned hardware.
#
# Usage: bench/linux_job.sh GROUP [--list]
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/.." && pwd)
out="${BLOODPIPE_BENCH_OUT:-$here/.out}"
job="$out/linux"
py="${PYTHON:-python3}"
read -r -a RUN <<< "${LINUX_JOB_RUN:-$py -I $here/run.py}"
read -r -a GEN <<< "${LINUX_JOB_GEN:-$py -I $here/gen/generate.py}"
read -r -a FETCH <<< "${LINUX_JOB_FETCH:-$py -I $here/shs-native/fetch.py}"
read -r -a IDLE <<< "${LINUX_JOB_IDLE:-$py -I $here/idle.py}"
SYSTEMCTL="${LINUX_JOB_SYSTEMCTL:-sudo systemctl}"

group="${1:-}"
case "$group" in
  1) cells="captures n100k:plain n100k:zstd n100k:rolling n100k:zstd21" ;;
  2) cells="n1m:plain n1m:zstd n1m:rolling hot1m:plain hot1m:zstd hot1m:rolling" ;;
  *) echo "usage: bench/linux_job.sh GROUP (1 or 2) [--list]" >&2; exit 2 ;;
esac
if [ "${2:-}" = "--list" ]; then
  for c in $cells; do echo "$c"; done
  exit 0
fi

say() { echo "[linux-job $group] $*"; }
# The harness's own process tree, which the idle gate's preflight ignores.
export BLOODPIPE_HARNESS_ROOT=$$
mkdir -p "$job"

# 1. The frozen commit: present, and no product source changed since.
frozen=$("$py" -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["commit"])' "$repo/eval/agent/binary.json" 2>/dev/null || true)
if [ -z "$frozen" ]; then
  echo "error: eval/agent/binary.json names no frozen commit (task T039)" >&2
  exit 3
fi
if ! git -C "$repo" cat-file -e "$frozen^{commit}" 2>/dev/null; then
  echo "error: the frozen commit $frozen is not in this clone; check out with fetch-depth: 0" >&2
  exit 3
fi
changed=$(git -C "$repo" diff --name-only "$frozen" HEAD -- . ':!bench' ':!eval' ':!tools' ':!docs' ':!specs' \
  ':!goldens' ':!fixtures' ':!tests' ':!README.md' ':!.github')
if [ -n "$changed" ]; then
  echo "error: product sources differ between the frozen commit and HEAD; T039's rule applies:" >&2
  echo "$changed" >&2
  exit 3
fi
say "frozen commit $frozen; no product source differs from HEAD"

# 2. Quiet the runner: stop the services the preflight refuses, and record it.
$SYSTEMCTL stop docker.socket docker containerd walinuxagent || true
echo "stopped: docker.socket docker containerd walinuxagent" > "$job/services.txt"
say "stopped docker.socket, docker, containerd and walinuxagent"
say "process census by name:"
ps -eo comm= | sort | uniq -c | sort -rn | tee "$job/census.txt"
if ! "${IDLE[@]}" preflight > "$job/preflight.txt" 2>&1; then
  cat "$job/preflight.txt"
  say "a denylisted process persists after the stops; ending without measuring (record it in research R49)"
  exit 4
fi

# 3. Build the frozen commit in its own worktree, with the pinned toolchain.
build="$out/linux-build"
if [ ! -d "$build" ]; then
  git -C "$repo" worktree add --detach "$build" "$frozen" > /dev/null
fi
( cd "$build" && BLOOD_TOOLCHAIN_AUTO=0 blood pkg fetch && BLOOD_TOOLCHAIN_AUTO=0 blood --frozen build --release )
bin="$build/bloodpipe"
"${RUN[@]}" provenance --bin "$bin" --build-command "blood --frozen build --release" --out "$job/binary.json"
say "built $(basename "$bin") from $frozen"

# 4. The native History Server from the lock; on a first dispatch, record the launcher's command.
"${FETCH[@]}" fetch
if ! "$py" -I -c 'import json,sys; sys.exit(0 if json.load(open(sys.argv[1]))["command"].get("linux-x64") else 1)' \
     "$here/shs-native/lock.json" 2>/dev/null; then
  "${FETCH[@]}" record-command
  say "recorded the linux-x64 launcher command; commit this into bench/shs-native/lock.json:"
  "$py" -I -c 'import json,sys; print(json.dumps(json.load(open(sys.argv[1]))["command"]["linux-x64"]))' \
    "$here/shs-native/lock.json" | tee "$job/linux-x64-command.json"
fi

# 5. The cells. Each variant: free-space check, generate, the History Server and api pair, analyse, delete.
session="linux-$(date -u +%Y%m%dT%H%M%SZ)"
common=(--session "$session" --resume "$job/cells.json")
free_bytes() { df -Pk "$out" | awk 'NR==2 { print $4 * 1024 }'; }
need_bytes() {
  "$py" -I -c 'import sys; sys.path.insert(0, sys.argv[1]); import generate; print(generate.space_needed(sys.argv[2], [sys.argv[3]]))' \
    "$here/gen" "$1" "$2"
}
for cell in $cells; do
  if [ "$cell" = "captures" ]; then
    for m in "$repo"/fixtures/spark/*/*/MANIFEST.json; do
      d=$(dirname "$m")
      target=$("$py" -I -c 'import json,sys; m=json.load(open(sys.argv[1])); l=m["layout"]; d=sum(f.get("decoded_bytes",0) for f in m["files"]); print("" if l.get("in_progress_marker") or d >= 5*2**20 else (l.get("file") or l.get("directory")))' "$m")
      [ -n "$target" ] || continue
      name="fx1-$(basename "$(dirname "$d")")-$(basename "$d")"
      "${RUN[@]}" capture "$d/$target" --name "$name" --mode analyse --bin "$bin" --binary-record "$job/binary.json" "${common[@]}" || true
    done
    continue
  fi
  c=${cell%%:*}
  v=${cell##*:}
  need=$(need_bytes "$c" "$v")
  free=$(free_bytes)
  if [ "$free" -lt "$need" ]; then
    say "refusing $c/$v: it needs $need bytes free, $free free"
    echo "$c/$v refused: $free bytes free, $need needed" >> "$job/refused.txt"
    continue
  fi
  "${GEN[@]}" "$c" --one-variant --variants "$v"
  # The History Server and api interleaved (research R53); after an in-memory failure (exit 4), the disk
  # store, whose answers become api's reference, then api on its own.
  rc=0
  "${RUN[@]}" pair "$c" --variant "$v" --bin "$bin" --binary-record "$job/binary.json" "${common[@]}" || rc=$?
  if [ "$rc" = 4 ]; then
    "${RUN[@]}" shs "$c" --variant "$v" --native --config disk "${common[@]}" || true
    "${RUN[@]}" bloodpipe "$c" --variant "$v" --mode api --bin "$bin" --binary-record "$job/binary.json" "${common[@]}" || true
  fi
  "${RUN[@]}" bloodpipe "$c" --variant "$v" --mode analyse --bin "$bin" --binary-record "$job/binary.json" "${common[@]}" || true
  rm -rf "$out/gen/$c/$v"
done
say "done; results under bench/.out/runs/"
