#!/bin/sh
# Offline, read-only run (constitution I; PRV-03; 001b task T086 for `api`;
# slice 006 task T027 for `tui`). Copies the golden vectors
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

# Slice 005 (T028): check pairs on the read-only copies of their diff pairs'
# inputs: a breach (5), a pass (0) and an unasserted check (4).
with open(os.path.join(work, "diffs", "checks"), "w") as checks:
    for name in ("b-vs-c-10", "b-vs-c-25", "b-vs-c-not-asserted"):
        spec = harness.check_runs(name)[0]
        args = spec["args"]
        cut = args.index("--")
        diff_pair = harness.load_check_spec(name)["diff"]
        with open(os.path.join(work, "expected", "check-" + name), "wb") as f:
            f.write(harness.compact(spec["expect"]))
        checks.write("%s %d %s %s %s\n" % (name, spec["exit"], os.path.join(work, "inputs", "diff-%s-0" % diff_pair),
                                            os.path.join(work, "inputs", "diff-%s-1" % diff_pair), " ".join(args[1:cut])))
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
while read -r name code base cand policy; do
  TMPDIR="$work/tmp" "$bin" check --json $policy -- "$base" "$cand" > "$work/tmp/check-$name.out" 2>/dev/null
  got=$?
  if [ "$got" != "$code" ]; then echo "offline: check $name exited $got, not $code" >&2; fail=1; fi
  if ! cmp -s "$work/expected/check-$name" "$work/tmp/check-$name.out"; then echo "offline: check $name differs" >&2; fail=1; fi
  n=$((n + 1))
done < "$work/diffs/checks"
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
echo "offline: $n reports, diffs, checks and api answers compared with the network disabled and read-only inputs"
exit $fail
SH

# Slice 001c (T040): `serve` with outbound traffic blocked and only loopback
# allowed. It serves the read-only FX1 4.1.4 copy and must answer as `api`
# answered outside the sandbox; then the parity (quick), bind and signals
# suites run inside the same sandbox.
cat > "$work/check-serve.sh" <<'SH'
#!/bin/sh
# $4 is the interpreter the rest of the suite runs under, by absolute path:
# under `sudo`, PATH is sudo's secure_path, whose python3 is the system one
# (3.12 on ubuntu-24.04, without compression.zstd), not setup-python's.
bin="$1"; work="$2"; root="$3"; py="$4"; fail=0
"$py" -I - "$bin" "$work" "$root" <<'PY' || fail=1
import os, signal, subprocess, sys, time
bin, work, root = sys.argv[1:4]
sys.path.insert(0, os.path.join(root, "tests", "serve"))
import rawclient
port = 18000 + os.getpid() % 1000
env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "TZ": "UTC", "TMPDIR": os.path.join(work, "tmp")}
p = subprocess.Popen([bin, "serve", "--port", str(port), "--bind", "127.0.0.1", os.path.join(work, "inputs", "fx1-4.1.4")],
                     stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
line = p.stderr.readline()
if not line.startswith(b"bloodpipe: serving "):
    print("offline: serve did not listen: %r" % line, file=sys.stderr)
    sys.exit(1)
bad = 0
n = 0
for l in open(os.path.join(work, "api-requests")):
    name, inp, target = l.split()
    if inp != "fx1-4.1.4":
        continue
    want = open(os.path.join(work, "expected", name), "rb").read()
    body, _, code = want.rpartition(b"exit ")
    if code.strip() != b"0":
        continue
    if not target.endswith("/logs") and body.endswith(b"\n"):
        body = body[:-1]
    got = []
    raw = ("GET /api/v1%s HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n" % target).encode()
    rawclient.exchange("127.0.0.1", port, [{"raw": raw}], observe=0, sink=got.append, keep_prefix=0)
    n += 1
    if b"".join(got) != body:
        print("offline: serve %s differs from api" % target, file=sys.stderr)
        bad += 1
p.send_signal(signal.SIGTERM)
code = p.wait(30)
if code != 143:
    print("offline: serve exited %d after SIGTERM" % code, file=sys.stderr)
    bad += 1
print("offline: serve answered %d requests from read-only input as api did" % n)
sys.exit(1 if bad or n == 0 else 0)
PY
for suite in "test_parity.py --quick --no-zip fx1-4.1.4-plain" test_bind.py test_signals.py; do
  # shellcheck disable=SC2086
  if (cd "$root" && "$py" -I tests/serve/$suite) > "$work/tmp/serve-suite.out" 2>&1; then
    echo "offline: $(tail -1 "$work/tmp/serve-suite.out")"
  else
    echo "offline: tests/serve/$suite failed" >&2; tail -20 "$work/tmp/serve-suite.out" >&2; fail=1
  fi
done
exit $fail
SH

# Slice 006 (T027): `tui` under a PTY on read-only copies, with the network
# denied: it must open, take keys, quit with the report's status and leave
# the terminal as it found it.
cat > "$work/check-tui.sh" <<'SH'
#!/bin/sh
bin="$1"; work="$2"; root="$3"; py="$4"
exec "$py" -I - "$bin" "$work" "$root" <<'PY'
import os, sys
bin, work, root = sys.argv[1:4]
sys.path.insert(0, os.path.join(root, "tests", "tui"))
import ptysession
env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "TZ": "UTC", "TMPDIR": os.path.join(work, "tmp"), "TERM": "xterm-256color"}
n = bad = 0
for name in ("baseline-b", "fx1-4.1.4", "fx1-4.1.4.zstd", "fx1-4.1.4-zstd-rolling"):
    path = os.path.join(work, "inputs", name)
    if not os.path.exists(path):
        print("offline: tui input %s is missing" % name, file=sys.stderr)
        bad += 1
        continue
    s = ptysession.Session([bin, "tui", "--", path], 80, 24, env=env)
    drawn = s.wait_text("Coverage: ", 60)
    s.press("enter")
    s.settle(0.2)
    s.press("esc")
    s.settle(0.2)
    s.press("q")
    r = s.finish(60)
    n += 1
    if not drawn or r.get("exit") not in (0, 4) or not r.get("restored") or s.rejected or s.screen.on_alt:
        print("offline: tui on %s: drawn %s, %r, rejected %r" % (name, drawn, r, s.rejected), file=sys.stderr)
        bad += 1
print("offline: tui opened %d read-only inputs with the network disabled" % n)
sys.exit(1 if bad or n == 0 else 0)
PY
SH

# The interpreter this script was started with, by absolute path, for the
# sandboxes (PR #4's second Linux run: sudo's secure_path found the system
# python3 instead).
py=$(command -v python3)
case "$py" in /*) ;; *) echo "offline: python3 is not on PATH" >&2; exit 1 ;; esac
# The serve suites run here need the test-only hook program (001c research
# R11), which tests/run.py builds only for the shards holding serve suites.
hooks="$root/tests/.out/bloodpipe-hooks"
if [ ! -x "$hooks" ]; then
  (cd "$root" && blood --frozen build bloodpipe.testhooks.main -o "$hooks") > "$work/tmp/hooks-build.out" 2>&1 \
    || { echo "offline: cannot build the hook program" >&2; tail -20 "$work/tmp/hooks-build.out" >&2; exit 1; }
fi

status=0
case "$(uname -s)" in
  Darwin)
    sandbox-exec -p '(version 1) (allow default) (deny network*)' sh "$work/check.sh" "$bin" "$work" || status=$?
    sandbox-exec -p '(version 1) (allow default) (deny network*)' sh "$work/check-tui.sh" "$bin" "$work" "$root" "$py" || status=$?
    sandbox-exec -p '(version 1) (allow default) (deny network*) (allow network* (local ip "localhost:*")) (allow network* (remote ip "localhost:*"))' \
      sh "$work/check-serve.sh" "$bin" "$work" "$root" "$py" || status=$?
    ;;
  Linux)
    # Run as the calling user, never as root, which could write to the
    # read-only inputs: map the current user where unprivileged namespaces
    # are allowed, otherwise use sudo for the namespace and drop back.
    if unshare --net --map-current-user true 2>/dev/null; then
      unshare --net --map-current-user sh "$work/check.sh" "$bin" "$work" || status=$?
      unshare --net --map-current-user sh "$work/check-tui.sh" "$bin" "$work" "$root" "$py" || status=$?
    else
      sudo -n unshare --net setpriv --reuid="$(id -u)" --regid="$(id -g)" --init-groups \
        sh "$work/check.sh" "$bin" "$work" || status=$?
      sudo -n unshare --net setpriv --reuid="$(id -u)" --regid="$(id -g)" --init-groups \
        sh "$work/check-tui.sh" "$bin" "$work" "$root" "$py" || status=$?
    fi
    # `serve` needs the namespace's loopback up, which needs root in it; the
    # server and the suites then run as the calling user again.
    if sudo -n true 2>/dev/null; then
      sudo -n unshare --net sh -c 'ip link set lo up && exec setpriv --reuid="$0" --regid="$1" --init-groups sh "$2" "$3" "$4" "$5" "$6"' \
        "$(id -u)" "$(id -g)" "$work/check-serve.sh" "$bin" "$work" "$root" "$py" || status=$?
    else
      unshare --net --map-root-user sh -c 'ip link set lo up && sh "$0" "$1" "$2" "$3" "$4"' \
        "$work/check-serve.sh" "$bin" "$work" "$root" "$py" || status=$?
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
