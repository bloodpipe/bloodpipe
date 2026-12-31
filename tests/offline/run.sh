#!/bin/sh
# Offline, read-only run (constitution I; PRV-03; 001b task T086 for `api`). Copies the golden vectors
# and the FX1 plain captures into a temporary directory, makes it read-only
# with chmod -w, writes each expected report outside the sandbox (from the
# oracle), then runs Bloodpipe on every copy with the network denied
# (sandbox-exec on macOS; unshare --net on Linux as the calling user, falling
# back to sudo and setpriv where unprivileged user namespaces are restricted) and fails if any report
# differs or any run cannot start.
set -eu
root=$(cd "$(dirname "$0")/../.." && pwd)
bin="$root/bloodpipe"
work="$root/tests/.out/offline"
chmod -R u+w "$work" 2>/dev/null || true
rm -rf "$work"
mkdir -p "$work/inputs" "$work/expected" "$work/tmp"
[ -x "$bin" ] || { echo "offline: ./bloodpipe is missing" >&2; exit 1; }

# Inputs and expectations, prepared with the network available.
python3 -I - "$root" "$work" <<'PY'
import json, os, shutil, subprocess, sys
root, work = sys.argv[1], sys.argv[2]
sys.path.insert(0, os.path.join(root, "tests", "lib"))
sys.path.insert(0, os.path.join(root, "tests", "golden"))
import harness
from test_vectors import US1_VECTORS
for name in US1_VECTORS:
    shutil.copy(harness.vector_input(name), os.path.join(work, "inputs", name))
    with open(os.path.join(work, "expected", name), "wb") as f:
        f.write(harness.compact(harness.expectation(name)))
for version in ("3.5.10", "4.1.4"):
    folder = os.path.join(root, "fixtures", "spark", version, "plain", "events")
    src = os.path.join(folder, sorted(os.listdir(folder))[0])
    dst = os.path.join(work, "inputs", "fx1-" + version)
    shutil.copy(src, dst)
    out = subprocess.run([sys.executable, "-I", os.path.join(root, "oracle", "reduce.py"), "analyse", "--", dst],
                         stdout=subprocess.PIPE, check=True).stdout
    with open(os.path.join(work, "expected", "fx1-" + version), "wb") as f:
        f.write(harness.compact(json.loads(out)))
# Slice 002 (T070): an FX1 rolling directory, a ZIP of it and a Zstandard
# file, each with the reducer's report.
sys.path.insert(0, os.path.join(root, "tests", "inputs"))
import make_sets  # noqa: E402
spark = os.path.join(root, "fixtures", "spark", "4.1.4")
rolling_src = os.path.join(spark, "zstd-rolling", "events")
rolling_src = os.path.join(rolling_src, sorted(os.listdir(rolling_src))[0])
zstd_src = os.path.join(spark, "zstd", "events")
zstd_src = os.path.join(zstd_src, sorted(os.listdir(zstd_src))[0])
staged = [("fx1-4.1.4-zstd-rolling", None), ("fx1-4.1.4-zstd-rolling.zip", None), ("fx1-4.1.4.zstd", None)]
shutil.copytree(rolling_src, os.path.join(work, "inputs", staged[0][0]))
make_sets.zip_of(rolling_src, os.path.join(work, "inputs", staged[1][0]))
shutil.copy(zstd_src, os.path.join(work, "inputs", staged[2][0]))
for name, _ in staged:
    out = subprocess.run([sys.executable, "-I", os.path.join(root, "oracle", "reduce.py"), "analyse", "--",
                          os.path.join(work, "inputs", name)], stdout=subprocess.PIPE, check=True).stdout
    with open(os.path.join(work, "expected", name), "wb") as f:
        f.write(harness.compact(json.loads(out)))
# The api answers of the FX1 captures, taken with the network available from
# the same build (the goldens suite checks them against the History Server);
# inside the sandbox every answer must be the same bytes and exit.
endpoints = ["/version", "/applications", "/applications/{a}", "/applications/{a}/jobs",
             "/applications/{a}/stages?details=true&withSummaries=true", "/applications/{a}/stages/0/0/taskSummary",
             "/applications/{a}/allexecutors", "/applications/{a}/environment", "/applications/{a}/sql",
             "/applications/{a}/logs"]
with open(os.path.join(work, "api-requests"), "w") as req:
    for version in ("3.5.10", "4.1.4"):
        dst = os.path.join(work, "inputs", "fx1-" + version)
        with open(dst, "rb") as f:
            app = next(json.loads(l)["App ID"] for l in f if l.startswith(b'{"Event":"SparkListenerApplicationStart"'))
        for i, e in enumerate(endpoints):
            target = e.format(a=app)
            r = subprocess.run([os.path.join(root, "bloodpipe"), "api", dst, target], stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C", "TZ": "UTC",
                                                               "TMPDIR": os.path.join(work, "tmp")})
            name = "api-%s-%d" % (version, i)
            with open(os.path.join(work, "expected", name), "wb") as f:
                f.write(r.stdout + b"exit %d\n" % r.returncode)
            req.write("%s %s %s\n" % (name, "fx1-" + version, target))

# Slice 003 (T064): every oracle diff pair, on read-only copies of its inputs.
os.makedirs(os.path.join(work, "diffs"))
with open(os.path.join(work, "diffs", "pairs"), "w") as pairs:
    for name in harness.diff_names():
        spec = harness.diff_runs(name)[0]
        args = spec["args"]
        paths = args[args.index("--") + 1:]
        copied = []
        for i, path in enumerate(paths):
            dst = os.path.join(work, "inputs", "diff-%s-%d" % (name, i))
            if os.path.isfile(path):
                shutil.copy(path, dst)
            elif os.path.isdir(path):
                # Slice 002: a rolling or Databricks set, recognised by the
                # names inside it, not by its own name.
                shutil.copytree(path, dst)
            copied.append(dst)
        with open(os.path.join(work, "expected", "diff-" + name), "wb") as f:
            f.write(harness.compact(spec["expect"]))
        pairs.write("%s %d %s %s\n" % (name, spec["exit"], copied[0], copied[1]))
PY
chmod -R a-w "$work/inputs"

cat > "$work/check.sh" <<'SH'
#!/bin/sh
# Runs inside the network sandbox.
bin="$1"; work="$2"; fail=0; n=0
if touch "$work/inputs/.probe" 2>/dev/null; then
  echo "offline: the input directory is writable; the read-only check would prove nothing" >&2
  exit 1
fi
while read -r name code base cand; do
  TMPDIR="$work/tmp" "$bin" diff --json "$base" "$cand" > "$work/tmp/diff-$name.out" 2>/dev/null
  got=$?
  if [ "$got" != "$code" ]; then echo "offline: diff $name exited $got, not $code" >&2; fail=1; fi
  if ! cmp -s "$work/expected/diff-$name" "$work/tmp/diff-$name.out"; then echo "offline: diff $name differs" >&2; fail=1; fi
  n=$((n + 1))
done < "$work/diffs/pairs"
for input in "$work"/inputs/*; do
  name=$(basename "$input")
  case "$name" in diff-*) continue;; esac
  TMPDIR="$work/tmp" "$bin" analyse --json "$input" > "$work/tmp/$name.out" 2>/dev/null
  code=$?
  if [ "$code" != 0 ] && [ "$code" != 4 ]; then echo "offline: $name exited $code" >&2; fail=1; fi
  if ! cmp -s "$work/expected/$name" "$work/tmp/$name.out"; then echo "offline: $name differs" >&2; fail=1; fi
  n=$((n + 1))
done
while read -r name input target; do
  TMPDIR="$work/tmp" "$bin" api "$work/inputs/$input" "$target" > "$work/tmp/$name.out" 2>/dev/null
  echo "exit $?" >> "$work/tmp/$name.out"
  if ! cmp -s "$work/expected/$name" "$work/tmp/$name.out"; then echo "offline: api $name differs" >&2; fail=1; fi
  n=$((n + 1))
done < "$work/api-requests"
echo "offline: $n reports, diffs and api answers compared with the network disabled and read-only inputs"
exit $fail
SH

status=0
case "$(uname -s)" in
  Darwin)
    sandbox-exec -p '(version 1) (allow default) (deny network*)' sh "$work/check.sh" "$bin" "$work" || status=$?
    ;;
  Linux)
    # Run as the calling user, never as root, which could write to the
    # read-only inputs: map the current user where unprivileged namespaces
    # are allowed, otherwise use sudo for the namespace and drop back.
    if unshare --net --map-current-user true 2>/dev/null; then
      unshare --net --map-current-user sh "$work/check.sh" "$bin" "$work" || status=$?
    else
      sudo -n unshare --net setpriv --reuid="$(id -u)" --regid="$(id -g)" --init-groups \
        sh "$work/check.sh" "$bin" "$work" || status=$?
    fi
    ;;
  *)
    echo "offline: no network sandbox for $(uname -s)" >&2
    status=1
    ;;
esac
chmod -R u+w "$work"
rm -rf "$work"
exit $status
