#!/bin/sh
# Self-test for bench/final.sh, the unattended final session (slice 004 T036;
# research R51; SHC-09, HST-05, HST-06).
#
# Runs final.sh against stub arms, a stub generator, a stub idle gate and a
# stub lock check, all of which record their calls, and checks: the order
# (the timed cases n100k, n1m and hot1m only, small to large; per case plain,
# Zstandard, rolling, then zstd21 for n100k; per variant the History Server, Bloodpipe api, Bloodpipe analyse,
# the reference parser); each variant generated before and deleted after its
# cells; the disk store run only after an in-memory failure and only with
# enough free space; the session stopping on a host mismatch; resumption
# after a kill, with the interrupted cell resumed at repetition level; and
# --dry-run measuring nothing.
#
# Usage: sh bench/final_tests.sh
set -u
here=$(cd "$(dirname "$0")" && pwd)
py=${PYTHON:-python3}
tmp=$(mktemp -d "${TMPDIR:-/tmp}/final-tests-XXXXXX")
trap 'rm -rf "$tmp"' EXIT
fails=0
fail() { echo "FAIL: $*"; fails=$((fails + 1)); }

if [ ! -f "$here/final.sh" ]; then
  echo "FAIL: bench/final.sh does not exist"
  exit 1
fi

mkdir -p "$tmp/stubs"
cat > "$tmp/stubs/stub.py" <<'EOF'
import json, os, sys
kind, argv = sys.argv[1], sys.argv[2:]
with open(os.environ["STUB_CALLS"], "a") as f:
    f.write(json.dumps([kind] + argv) + "\n")
out = os.environ["BLOODPIPE_BENCH_OUT"]
if kind == "gen":
    if argv[0] == "list":
        print("n100k n1m hot1m n5m n10m hot10m hot10m-over")
        sys.exit(0)
    case, variant = argv[0], argv[argv.index("--variants") + 1]
    d = os.path.join(out, "gen", case, variant)
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "log"), "w").write("x")
    sys.exit(0)
if kind == "run":
    cmd = argv[0]
    case = argv[1] if len(argv) > 1 else ""
    variant = argv[argv.index("--variant") + 1] if "--variant" in argv else "plain"
    cell = "%s/%s" % (case, variant)
    if cell == os.environ.get("STUB_HOST_MISMATCH"):
        sys.exit(3)
    if cmd == "pair" and cell == os.environ.get("STUB_FAIL_MEMORY"):
        sys.exit(4)
    if cmd == "ref-parser" and "--probe" in argv:
        d = os.path.join(out, "ref-parser")
        os.makedirs(d, exist_ok=True)
        json.dump({"measured": case == "n100k"}, open(os.path.join(d, "probe-%s.json" % case), "w"))
    sys.exit(0)
if kind == "idle":
    print("preflight: ok" if argv[0] == "preflight" else json.dumps({"load_1m": {"median": 0.5}}))
    sys.exit(0)
sys.exit(0)
EOF

setup_env() {
  export BLOODPIPE_BENCH_OUT="$tmp/out$1"
  export STUB_CALLS="$tmp/calls$1"
  : > "$STUB_CALLS"
  mkdir -p "$BLOODPIPE_BENCH_OUT"
  export BLOODPIPE_FINAL_RUN="$py -I $tmp/stubs/stub.py run"
  export BLOODPIPE_FINAL_GEN="$py -I $tmp/stubs/stub.py gen"
  export BLOODPIPE_FINAL_IDLE="$py -I $tmp/stubs/stub.py idle"
  export BLOODPIPE_FINAL_FETCH="$py -I $tmp/stubs/stub.py fetch"
  export BLOODPIPE_FINAL_EVAL="$py -I $tmp/stubs/stub.py eval"
  export BLOODPIPE_FINAL_CAPTURES="none"
  unset STUB_HOST_MISMATCH STUB_FAIL_MEMORY BLOODPIPE_FINAL_KILL_AFTER BLOODPIPE_FINAL_FREE_BYTES || true
}

check_calls() {
  "$py" -I - "$@" <<'EOF'
import json, sys
calls = [json.loads(l) for l in open(sys.argv[1])]
mode = sys.argv[2]
errs = []
run = [c for c in calls if c[0] in ("run", "gen") and c[1] != "list"]

def cells(c):
    if c[0] == "gen":
        return ("gen", c[1], c[c.index("--variants") + 1])
    variant = c[c.index("--variant") + 1] if "--variant" in c else "plain"
    arm = c[1] + ("-" + c[c.index("--mode") + 1] if "--mode" in c else "")
    if c[1] == "shs":
        arm += "-" + c[c.index("--config") + 1]
    if c[1] == "pair":
        arm = "pair"
    if "--probe" in c:
        arm += "-probe"
    return (arm, c[2] if len(c) > 2 else "", variant)

seq = [cells(c) for c in run]
if mode == "full":
    cases = []
    for arm, case, v in seq:
        if arm == "gen" and case not in cases:
            cases.append(case)
    if cases != ["n100k", "n1m", "hot1m"]:
        errs.append("case order %r: only n100k, n1m and hot1m are timed" % cases)
    order = [(c, v) for a, c, v in seq if a == "gen" and c == "n100k"]
    if [v for _, v in order[:4]] != ["plain", "zstd", "rolling", "zstd21"]:
        errs.append("n100k variant order %r" % order)
    if any(c in ("n5m", "n10m", "hot10m", "hot10m-over") for a, c, v in seq):
        errs.append("a 5M or 10M case in the final session")
    i = seq.index(("gen", "n1m", "zstd"))
    block = [a for a, c, v in seq[i + 1:i + 5]]
    if block[:2] != ["pair", "bloodpipe-analyse"]:
        errs.append("per-variant arm order %r" % block)
    n1m_plain = [a for a, c, v in seq if c == "n1m" and v == "plain"]
    if n1m_plain[:4] != ["gen", "pair", "bloodpipe-analyse", "ref-parser-probe"]:
        errs.append("plain variant: %r" % n1m_plain)
    if any(a in ("shs-memory", "bloodpipe-api") for a, c, v in seq):
        errs.append("the History Server and api run as an interleaved pair, never apart, unless memory fails")
    if ("ref-parser", "n100k", "plain") not in seq or ("ref-parser", "n1m", "plain") in seq:
        errs.append("the reference parser is measured only where its probe says so")
    if any(a == "shs-disk" for a, c, v in seq):
        errs.append("a disk store run without an in-memory failure")
    if not any(c[0] == "run" and c[1] == "bloodpipe" and "diff" in c for c in calls):
        errs.append("no diff pair measured")
    if not any(c[0] == "eval" for c in calls):
        errs.append("the scripted eval arms did not run")
    for c in calls:
        if c[0] == "run" and c[1] in ("shs", "bloodpipe", "ref-parser") and "--resume" not in c:
            errs.append("a cell without --resume: %r" % c[:4])
            break
    if not any(c[0] == "idle" and c[1] == "preflight" for c in calls):
        errs.append("no preflight")
    if not any(c[0] == "fetch" and c[1] == "verify" for c in calls):
        errs.append("the lock was not verified")
elif mode == "disk":
    i = seq.index(("pair", "n1m", "plain"))
    if seq[i + 1:i + 3] != [("shs-disk", "n1m", "plain"), ("bloodpipe-api", "n1m", "plain")]:
        errs.append("an in-memory failure must be followed by the disk store, then api alone: %r" % seq[i:i + 4])
elif mode == "nodisk":
    if any(a == "shs-disk" for a, c, v in seq):
        errs.append("the disk store ran without enough free space")
elif mode == "mismatch":
    last = seq[-1]
    if last[1:] != ("n1m", "zstd"):
        errs.append("the session must stop at the host mismatch: last %r" % (last,))
    if any(c == "hot1m" for a, c, v in seq):
        errs.append("cells ran after a host mismatch")
elif mode == "dry":
    if run:
        errs.append("--dry-run measured or generated: %r" % run[:3])
    if not any(c[0] == "idle" and c[1] == "dry-run" for c in calls):
        errs.append("--dry-run did not sample the load")
for e in errs:
    print("FAIL: " + e)
sys.exit(1 if errs else 0)
EOF
}

# 1. A full session in order, every variant deleted after its cells.
setup_env 1
sh "$here/final.sh" --rehearsal > "$tmp/log1" 2>&1 || fail "full session exits non-zero: $(tail -5 "$tmp/log1")"
check_calls "$STUB_CALLS" full || fail "full session order"
left=$(find "$BLOODPIPE_BENCH_OUT/gen" -mindepth 2 -maxdepth 2 -type d 2>/dev/null | wc -l | tr -d ' ')
[ "$left" = "0" ] || fail "variants left after their cells: $left"

# 2. An in-memory failure is followed by the disk store when space allows.
setup_env 2
export STUB_FAIL_MEMORY="n1m/plain"
sh "$here/final.sh" --rehearsal > "$tmp/log2" 2>&1 || fail "disk session exits non-zero"
check_calls "$STUB_CALLS" disk || fail "disk store after an in-memory failure"

# 3. Not enough free space: the disk store is skipped and recorded.
setup_env 3
export STUB_FAIL_MEMORY="n1m/plain" BLOODPIPE_FINAL_FREE_BYTES=1
sh "$here/final.sh" --rehearsal > "$tmp/log3" 2>&1
check_calls "$STUB_CALLS" nodisk || fail "disk store without space"
grep -q "disk store skipped" "$tmp/log3" || fail "the skipped disk store is not reported"

# 4. A host mismatch stops the session.
setup_env 4
export STUB_HOST_MISMATCH="n1m/zstd"
sh "$here/final.sh" --rehearsal > "$tmp/log4" 2>&1 && fail "a host mismatch must end the session non-zero"
check_calls "$STUB_CALLS" mismatch || fail "stop on host mismatch"
grep -qi "host" "$tmp/log4" || fail "the host mismatch is not reported"

# 5. Killed after some steps, then resumed: nothing completed runs twice.
setup_env 5
BLOODPIPE_FINAL_KILL_AFTER=7 sh "$here/final.sh" --rehearsal > "$tmp/log5a" 2>&1
first=$(wc -l < "$STUB_CALLS" | tr -d ' ')
cp "$STUB_CALLS" "$tmp/calls5a"
sh "$here/final.sh" --rehearsal --resume > "$tmp/log5b" 2>&1 || fail "resumed session exits non-zero: $(tail -3 "$tmp/log5b")"
"$py" -I - "$tmp/calls5a" "$STUB_CALLS" <<'EOF' || fail "resumption"
import json, sys
a = [json.loads(l) for l in open(sys.argv[1])]
b = [json.loads(l) for l in open(sys.argv[2])]
steps = lambda cs: [tuple(c) for c in cs if c[0] in ("run", "gen") and c[1] != "list"]
sa, sb = steps(a), steps(b)[len(steps(a)):]
errs = []
if not sa or not sb:
    errs.append("nothing ran before or after the kill")
# The last step started before the kill may be repeated (with --resume); none before it.
done = sa[:-1]
again = [s for s in sb if s in done and s[0] == "run"]
if again:
    errs.append("completed steps ran again: %r" % again[:2])
if sb and sb[0] != sa[-1]:
    errs.append("the interrupted step did not resume first: %r vs %r" % (sb[0][:4], sa[-1][:4]))
full = steps(b)
if not any(s[0] == "run" and s[1] == "bloodpipe" and "diff" in s and "hot1m" in s for s in full):
    errs.append("the resumed session did not finish")
for e in errs:
    print("FAIL: " + e)
sys.exit(1 if errs else 0)
EOF

# 6. --dry-run measures nothing and samples the load.
setup_env 6
sh "$here/final.sh" --dry-run --dry-run-seconds 1 > "$tmp/log6" 2>&1 || fail "dry run exits non-zero: $(tail -3 "$tmp/log6")"
check_calls "$STUB_CALLS" dry || fail "dry run"

if [ "$fails" -gt 0 ]; then
  echo "final_tests: $fails failure(s)"
  exit 1
fi
echo "ok: bench/final.sh (order, deletion, disk store, host mismatch, resume, dry run)"
