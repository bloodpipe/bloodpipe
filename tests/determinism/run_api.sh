#!/bin/sh
# Byte-stable `api` answers (task T059; API-05; constitution VI; scenario 8).
# Runs every committed golden request of fx1-4.1.4-plain and
# fx1-4.1.4-abrupt-plain under LC_ALL=C and the first available of
# de_DE.UTF-8 and en_US.UTF-8, TZ=UTC and TZ=Asia/Kolkata, with stdout a file
# and, for bodies without unsafe bytes, a pseudo-terminal; and fails unless
# every run of one request gives the same bytes and exit as the first.
# Correctness is tests/api/test_goldens.py's; this compares a build only with
# itself.
set -u
root=$(cd "$(dirname "$0")/../.." && pwd)
[ -x "$root/bloodpipe" ] || { echo "determinism: ./bloodpipe is missing" >&2; exit 1; }

third=""
for loc in de_DE.UTF-8 en_US.UTF-8; do
  if locale -a 2>/dev/null | grep -qi "^$(echo "$loc" | sed 's/UTF-8/utf-\\{0,1\\}8/')\$"; then third="$loc"; break; fi
done

exec python3 -I - "$root" "C ${third}" <<'PY'
import concurrent.futures, os, sys
root, locales = sys.argv[1], sys.argv[2].split()
sys.path.insert(0, os.path.join(root, "tests", "api"))
import lib
check = lib._check_module()

def unsafe(b):
    if b"\x1b" in b or b"\x7f" in b or b"\xc2\x9b" in b:
        return True
    return any(c < 0x20 and c not in (9, 10) for c in b)

jobs = []
for input_id in ("fx1-4.1.4-plain", "fx1-4.1.4-abrupt-plain"):
    man, resp, _ = check.load_golden(os.path.join(lib.COMMITTED, input_id))
    logdir, err = check.stage(man)
    if err:
        print("determinism: cannot stage %s: %s" % (input_id, err)); sys.exit(1)
    log = os.path.join(logdir, man["staged_log_directory"][0]["name"])
    for e in resp:
        jobs.append((log, e["path"]))

def one(job):
    log, path = job
    ref = None
    bad = []
    for loc in locales:
        for tz in ("UTC", "Asia/Kolkata"):
            env = lib.base_env({"LC_ALL": loc, "TZ": tz})
            r = lib.api([log, path], env=env)
            got = (r.code, r.out, r.err)
            if ref is None:
                ref = got
            elif got != ref:
                bad.append("%s %s %s: differs from the first run" % (path, loc, tz))
            if not path.endswith("/logs") and not unsafe(r.out) and r.code == 0:
                t = lib.api_tty([log, path], env=env)
                if (t.code, t.out) != (r.code, r.out):
                    bad.append("%s %s %s: the terminal run differs" % (path, loc, tz))
    return bad

fails = []
with concurrent.futures.ThreadPoolExecutor(max(1, (os.cpu_count() or 2) // 2)) as ex:
    for bad in ex.map(one, jobs):
        fails.extend(bad)
for f in fails[:30]:
    print("FAIL " + f)
print("determinism: %d requests x %d environments, %d differences" % (len(jobs), 2 * len(locales), len(fails)))
sys.exit(1 if fails else 0)
PY
