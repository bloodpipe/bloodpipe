#!/bin/bash
# Self-test for bench/linux_job.sh (slice 004 T055; research R49; HST-07).
#
# Runs the job script inside a scratch git repository holding a copy of it,
# with stubbed df, systemctl, ps, blood and arms that record their calls, and
# checks: each group's cases and variants (Zstandard only at 5M and 10M); the
# refusal when free space is below the variant's estimate; the services
# stopped and recorded; a clear error when the frozen commit is absent; the
# refusal when a product source differs between HEAD and the frozen commit;
# no measurement when the census still shows a denylisted name; the build of
# the frozen commit in its own worktree under bench/.out/; and hot10m-over
# never generated.
#
# Usage: bash bench/linux_job_tests.sh
set -u
here=$(cd "$(dirname "$0")" && pwd)
py=${PYTHON:-python3}
tmp=$(mktemp -d "${TMPDIR:-/tmp}/linux-job-tests-XXXXXX")
trap 'rm -rf "$tmp"' EXIT
fails=0
fail() { echo "FAIL: $*"; fails=$((fails + 1)); }

if [ ! -f "$here/linux_job.sh" ]; then
  echo "FAIL: bench/linux_job.sh does not exist"
  exit 1
fi

# A scratch repository: the job script, the generator's estimate inputs, a
# product file, and binary.json naming the frozen commit.
r="$tmp/repo"
mkdir -p "$r/bench/gen" "$r/bench/results/manifests" "$r/bench/shs-native" "$r/eval/agent" "$r/source" \
  "$r/fixtures/spark/4.1.4/plain/events"
cp "$here/linux_job.sh" "$r/bench/"
cp "$here/gen/generate.py" "$r/bench/gen/"
cp "$here/results/manifests/n1m.json" "$r/bench/results/manifests/"
echo '{"command": {"linux-x64": ["${JAVA_HOME}/bin/java"]}}' > "$r/bench/shs-native/lock.json"
echo 'x' > "$r/source/reader.blood"
echo 'x' > "$r/fixtures/spark/4.1.4/plain/events/local-1"
echo '{"layout": {"kind": "single-file", "file": "events/local-1"}, "files": [{"decoded_bytes": 2}]}' \
  > "$r/fixtures/spark/4.1.4/plain/MANIFEST.json"
git -C "$r" init -q
git -C "$r" -c user.email=t@example.invalid -c user.name=t add -A
git -C "$r" -c user.email=t@example.invalid -c user.name=t commit -q -m frozen
frozen=$(git -C "$r" rev-parse HEAD)
echo "{\"commit\": \"$frozen\"}" > "$r/eval/agent/binary.json"
echo "# harness edit" >> "$r/bench/linux_job.sh.note"
git -C "$r" -c user.email=t@example.invalid -c user.name=t add -A
git -C "$r" -c user.email=t@example.invalid -c user.name=t commit -q -m "binary.json and a harness edit"

# Stubs on PATH.
s="$tmp/stubs"
mkdir -p "$s"
cat > "$s/rec" <<'EOF'
#!/bin/sh
echo "$*" >> "$STUB_CALLS"
EOF
cat > "$s/df" <<'EOF'
#!/bin/sh
echo "Filesystem 1024-blocks Used Available Capacity Mounted on"
echo "/dev/root 100000000 1 ${STUB_FREE_KB:-90000000} 1% /"
EOF
cat > "$s/systemctl" <<'EOF'
#!/bin/sh
echo "systemctl $*" >> "$STUB_CALLS"
EOF
cat > "$s/ps" <<'EOF'
#!/bin/sh
printf 'systemd\nbash\nRunner.Worker\n'
EOF
cat > "$s/blood" <<'EOF'
#!/bin/sh
echo "blood $* in $(basename "$PWD")" >> "$STUB_CALLS"
case "$*" in *build*) printf '#!/bin/sh\necho bloodpipe 0.1.0\n' > bloodpipe; chmod +x bloodpipe ;; esac
EOF
cat > "$s/arm" <<'EOF'
#!/bin/sh
kind=$1; shift
echo "$kind $*" >> "$STUB_CALLS"
if [ "$kind" = idle ] && [ -n "${STUB_PREFLIGHT_REFUSE:-}" ]; then echo "preflight: refused; running: waagent"; exit 1; fi
exit 0
EOF
chmod +x "$s"/*

run_job() {
  export STUB_CALLS="$tmp/calls-$1"
  : > "$STUB_CALLS"
  shift
  env PATH="$s:$PATH" BLOODPIPE_BENCH_OUT="$r/bench/.out" PYTHON="$py" \
    LINUX_JOB_RUN="$s/arm run" LINUX_JOB_GEN="$s/arm gen" LINUX_JOB_FETCH="$s/arm fetch" \
    LINUX_JOB_IDLE="$s/arm idle" LINUX_JOB_SYSTEMCTL="systemctl" \
    bash "$r/bench/linux_job.sh" "$@"
}

# Groups map to their cells; Zstandard only at 5M and 10M; never hot10m-over.
want1="captures n100k:plain n100k:zstd n100k:rolling n100k:zstd21"
[ "$(bash "$r/bench/linux_job.sh" 1 --list | tr '\n' ' ')" = "$want1 " ] || fail "group 1 cells"
[ "$(bash "$r/bench/linux_job.sh" 3 --list)" = "n5m:zstd" ] || fail "group 3 is n5m Zstandard only"
[ "$(bash "$r/bench/linux_job.sh" 4 --list)" = "n10m:zstd" ] || fail "group 4 is n10m Zstandard only"
[ "$(bash "$r/bench/linux_job.sh" 5 --list)" = "hot10m:zstd" ] || fail "group 5 is hot10m Zstandard only"
for g in 1 2 3 4 5; do
  bash "$r/bench/linux_job.sh" "$g" --list | grep -q "hot10m-over" && fail "group $g lists hot10m-over"
done

# A full group: services stopped and recorded, census printed, frozen commit built in a worktree, cells run.
run_job g3 3 > "$tmp/log-g3" 2>&1 || fail "group 3 exits non-zero: $(tail -5 "$tmp/log-g3")"
c="$tmp/calls-g3"
grep -q "systemctl stop docker.socket docker containerd walinuxagent" "$c" || fail "services not stopped"
grep -q "walinuxagent" "$r/bench/.out/linux/services.txt" 2>/dev/null || fail "the stopped services are not recorded"
grep -q "Runner.Worker" "$tmp/log-g3" || fail "the census by name is not printed"
grep -q "blood --frozen build --release in linux-build" "$c" || fail "the frozen commit is not built in its worktree"
[ "$(git -C "$r/bench/.out/linux-build" rev-parse HEAD 2>/dev/null)" = "$frozen" ] || fail "the worktree is not at the frozen commit"
[ "$(git -C "$r" rev-parse HEAD)" != "$frozen" ] || fail "test setup: HEAD should be after the frozen commit"
grep -q "^gen n5m --one-variant --variants zstd" "$c" || fail "n5m zstd not generated"
grep -q "^run shs n5m --variant zstd --native --config memory" "$c" || fail "History Server arm not run"
grep -q "^run bloodpipe n5m --variant zstd --mode api" "$c" || fail "api arm not run"
grep -q "^run bloodpipe n5m --variant zstd --mode analyse" "$c" || fail "analyse arm not run"
grep -q "plain\|rolling" "$c" && fail "group 3 must not touch plain or rolling"
grep -q "hot10m-over" "$c" && fail "hot10m-over generated"
[ ! -d "$r/bench/.out/gen/n5m/zstd" ] || fail "the variant is not deleted after its cells"

# Group 1 runs the small captures through analyse.
run_job g1 1 > "$tmp/log-g1" 2>&1 || fail "group 1 exits non-zero: $(tail -5 "$tmp/log-g1")"
grep -q "^run capture .*local-1 --name fx1-4.1.4-plain --mode analyse" "$tmp/calls-g1" || fail "small captures not run"

# Free space below the variant's estimate: refused, not generated.
STUB_FREE_KB=1 run_job space 4 > "$tmp/log-space" 2>&1
grep -q "^gen" "$tmp/calls-space" && fail "a variant was generated without the free space"
grep -q "refusing n10m/zstd" "$tmp/log-space" || fail "the refusal is not reported"

# A persistent denylisted process: no measurement.
STUB_PREFLIGHT_REFUSE=1 run_job deny 3 > "$tmp/log-deny" 2>&1 && fail "a refused preflight must end the job non-zero"
grep -q "^run \|^gen " "$tmp/calls-deny" && fail "measured despite a refused preflight"
grep -q "ending without measuring" "$tmp/log-deny" || fail "the refusal is not reported"

# A product source change after the frozen commit: refused.
echo y >> "$r/source/reader.blood"
git -C "$r" -c user.email=t@example.invalid -c user.name=t commit -qam "product change"
run_job prod 3 > "$tmp/log-prod" 2>&1 && fail "a product change must be refused"
grep -q "product sources differ" "$tmp/log-prod" || fail "the product change is not reported"
grep -q "^run \|^gen " "$tmp/calls-prod" && fail "measured despite a product change"
git -C "$r" reset -q --hard HEAD~1

# The frozen commit absent from the clone: a clear error.
echo '{"commit": "0123456789abcdef0123456789abcdef01234567"}' > "$r/eval/agent/binary.json"
run_job absent 3 > "$tmp/log-absent" 2>&1 && fail "an absent frozen commit must fail"
grep -q "fetch-depth: 0" "$tmp/log-absent" || fail "the absent commit error does not say how to fix it"

git -C "$r" worktree remove --force "$r/bench/.out/linux-build" > /dev/null 2>&1 || true
if [ "$fails" -gt 0 ]; then
  echo "linux_job_tests: $fails failure(s)"
  exit 1
fi
echo "ok: bench/linux_job.sh (groups, services, census, worktree build, free space, product check, absent commit)"
