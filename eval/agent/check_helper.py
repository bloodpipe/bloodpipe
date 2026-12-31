#!/usr/bin/env python3
"""Check that the `api` arm's helper answers exactly as `bloodpipe api` (slice 004 T041; EVL-02; research R50).

For one helper log directory, starts `bloodpipe serve` on a free loopback port
over every log in it, then sends every request of eval/parity/endpoints.py
for each log through the helper (eval/baselines/api-blood/api) and through
`bloodpipe api LOG PATH`, and requires the same status and the same body,
byte for byte (one trailing LF dropped on both sides, as goldens/check.py
does). `api`'s exit status stands for the HTTP status as in slice 001's
contract: 0 is 2xx, 2 is 400 or 404, 3 is 500 or 503.

With several logs in one directory, `serve` lists them all, while `api LOG`
lists one, so the application list requests (/applications, /version) are
compared only for directories holding one log; every request under
/applications/APP_ID is compared against the log holding APP_ID.

Usage:
    python3 -I eval/agent/check_helper.py --logdir DIR [--bin ./bloodpipe] [--report FILE]
    python3 -I eval/agent/check_helper.py --plan WORKDIR [--bin ./bloodpipe]   every helper directory of a T22 plan
Exit 0 when every request matches, 1 on any difference, 2 on a setup error.
"""

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
HELPER = os.path.join(REPO, "eval", "baselines", "api-blood", "api")
sys.path.insert(0, os.path.join(REPO, "eval", "parity"))
import endpoints  # noqa: E402

EXIT_STATUS = {0: "2xx", 2: {400, 404}, 3: {500, 503}}


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def start_serve(binary, logs, port, timeout=600):
    """Start `bloodpipe serve` on loopback and wait until it answers /applications."""
    err = tempfile.TemporaryFile()
    proc = subprocess.Popen([binary, "serve", "--port", str(port), "--bind", "127.0.0.1", "--"] + logs,
                            stdout=subprocess.DEVNULL, stderr=err, start_new_session=True)
    url = "http://127.0.0.1:%d" % port
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            err.seek(0)
            raise RuntimeError("serve exited %d: %s" % (proc.returncode, err.read().decode("utf-8", "replace")[-400:]))
        st, _ = helper_get(url, "/applications")
        if st == 200:
            return proc, url
        time.sleep(0.1)
    proc.terminate()
    raise RuntimeError("serve did not answer within %d s" % timeout)


def stop_serve(proc):
    proc.terminate()
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def helper_get(url, path):
    with tempfile.NamedTemporaryFile(prefix="api-timing-") as t:
        p = subprocess.run([HELPER, path], env={"PATH": "/usr/bin:/bin", "API_URL": url, "API_TIMING": t.name},
                           capture_output=True)
        meta = open(t.name).read().split()
    status = int(meta[1]) if len(meta) == 2 and meta[1].isdigit() and meta[1] != "000" else None
    body = p.stdout[:-1] if p.stdout.endswith(b"\n") else p.stdout
    return status, body


def api_get(binary, log, path):
    p = subprocess.run([binary, "api", log, path], capture_output=True)
    body = p.stdout
    if not body.startswith(b"PK\x03\x04") and body.endswith(b"\n"):
        body = body[:-1]
    return p.returncode, body


def status_matches(code, status):
    want = EXIT_STATUS.get(code)
    if status is None or want is None:
        return False
    return 200 <= status < 300 if want == "2xx" else status in want


def app_ids(binary, log):
    code, body = api_get(binary, log, "/applications")
    try:
        return [a["id"] for a in json.loads(body)] if code == 0 else []
    except (ValueError, TypeError, KeyError):
        return []


def check_dir(binary, logdir):
    logs = [os.path.join(logdir, n) for n in sorted(os.listdir(logdir)) if not n.startswith(".")]
    proc, url = start_serve(binary, logs, free_port())
    diffs, n = [], 0
    try:
        owner = {}
        for log in logs:
            for a in app_ids(binary, log):
                owner[a] = log
        for log in logs:
            def fetch(paths, log=log):
                return [(p, helper_get(url, p)) for p in paths]
            for path in endpoints.plan(fetch):
                parts = path.split("?")[0].strip("/").split("/")
                if len(parts) >= 2 and parts[0] == "applications":
                    target = owner.get(parts[1], log)
                    if target != log:
                        continue
                elif len(logs) > 1:
                    continue
                n += 1
                st, hbody = helper_get(url, path)
                code, abody = api_get(binary, log, path)
                if not status_matches(code, st):
                    diffs.append({"path": path, "log": os.path.basename(log),
                                  "difference": "status %s against api exit %s" % (st, code)})
                elif hbody != abody:
                    diffs.append({"path": path, "log": os.path.basename(log),
                                  "difference": "body differs (%d against %d bytes)" % (len(hbody), len(abody))})
    finally:
        stop_serve(proc)
    return n, diffs


def plan_dirs(work):
    with open(os.path.join(work, "plan.json")) as f:
        plan = json.load(f)
    # eval/agent/setup_t22.py: servers.api.<group>.logdir.
    return sorted({v["logdir"] for v in (plan.get("servers") or {}).get("api", {}).values()})


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bin", default=os.path.join(REPO, "bloodpipe"))
    ap.add_argument("--logdir", action="append", default=[])
    ap.add_argument("--plan", default=None)
    ap.add_argument("--report", default=None)
    a = ap.parse_args(argv)
    dirs = list(a.logdir) + (plan_dirs(a.plan) if a.plan else [])
    if not dirs:
        print("no helper log directory given", file=sys.stderr)
        return 2
    report, bad = [], 0
    for d in dirs:
        try:
            n, diffs = check_dir(os.path.abspath(a.bin), d)
        except RuntimeError as e:
            print("%s: %s" % (os.path.basename(d), e), file=sys.stderr)
            return 2
        bad += len(diffs)
        report.append({"logdir": os.path.basename(d), "requests": n, "differ": len(diffs), "differences": diffs})
        print("%s: %d requests, %d differ" % (os.path.basename(d), n, len(diffs)))
        for x in diffs[:20]:
            print("  %s (%s): %s" % (x["path"], x["log"], x["difference"]))
    if a.report:
        with open(a.report, "w") as f:
            json.dump(report, f, indent=1)
            f.write("\n")
    if bad:
        print("the api helper differs from `bloodpipe api`; the evaluation must not start")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
