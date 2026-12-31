#!/usr/bin/env python3
"""Compare any implementation's `api` output with the History Server goldens.

Usage:
  check.py --cmd TEMPLATE [--exit-map spec001|proto|MAP] [--local] [--family F]
           [--jobs N] [--show N] [--report FILE] [ID-or-glob ...]

TEMPLATE is the implementation's command, split like a shell line and run
without a shell. Placeholders: {logdir} (the staged History Server log
directory), {log} (its only entry, or {logdir} when it holds several) and
{endpoint} (the request path, for example /applications/X/jobs). Example:

  check.py --cmd 'python3 proto/bloodpipe_proto.py api {logdir} {endpoint}' --exit-map proto

stdout is the body; one trailing LF is dropped unless the body is a ZIP. The
exit status stands for the HTTP status through --exit-map:

- spec001 (default): 0 is 2xx, 2 is 400 or 404, 3 is 500 or 503, as clarified
  in specs/001-analyse-plain-log/spec.md.
- proto: 0 is 2xx, 1 is any other status (the U3 prototype).
- MAP: for example '0=200,2=400/404,3=500/503'.

Bodies are compared with eval/parity/diff.py's compare(), which allows only
the normalisations N1 to N5 in docs/shs-compatibility.md; nothing is
re-implemented here. For inputs the History Server does not list, nothing is
compared: the check records whether the implementation refuses (non-zero exit
on /applications), lists nothing as the History Server does, or answers
("loads more"), for the gate's loads-more test.

Committed goldens are checked by default; --local adds goldens/.local/.
"""

import argparse
import concurrent.futures
import fnmatch
import hashlib
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import zipfile

from compression import zstd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "eval", "parity"))
sys.path.insert(0, HERE)
import diff  # noqa: E402  (compare and the documented normalisations)
import golden_inputs as GI  # noqa: E402

COMMITTED = os.path.join(HERE, "shs-4.1.4")
LOCAL = os.path.join(HERE, ".local", "shs-4.1.4")
STAGE = os.path.join(HERE, ".local", "check-stage")

PRESETS = {
    "spec001": {0: "2xx", 2: {400, 404}, 3: {500, 503}},
    "proto": {0: "2xx", 1: "non-2xx"},
}


def parse_map(s):
    if s in PRESETS:
        return PRESETS[s]
    out = {}
    for part in s.split(","):
        code, _, sts = part.partition("=")
        out[int(code)] = sts if sts in ("2xx", "non-2xx") else {int(x) for x in sts.split("/")}
    return out


def status_ok(exit_code, status, emap):
    want = emap.get(exit_code)
    if want == "2xx":
        return status is not None and 200 <= status < 300
    if want == "non-2xx":
        return status is not None and not 200 <= status < 300
    return want is not None and status in want


def read_file(d, name):
    data = open(os.path.join(d, name), "rb").read()
    return zstd.decompress(data) if name.endswith(".zstd") else data


def load_golden(d):
    """Return (manifest, responses, bodies blob) for one golden directory."""
    man = json.load(open(os.path.join(d, "manifest.json"), encoding="utf-8"))
    resp = [json.loads(l) for l in read_file(d, man["files"]["responses"]).decode("utf-8").splitlines() if l]
    blob = read_file(d, man["files"]["bodies"])
    if hashlib.sha256(blob).hexdigest() != man["bodies_sha256_decoded"]:
        sys.exit("%s: bodies fail their SHA-256" % d)
    return man, resp, blob


def rebuild_zip(ent, logdir):
    """A /logs ZIP stored as its member list: rebuild it from the staged input (N5 compares members only)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for m in ent["zip_members"]:
            if m["name"].endswith("/"):
                z.writestr(m["name"], b"")
                continue
            data = open(os.path.join(logdir, m["name"]), "rb").read()
            if hashlib.sha256(data).hexdigest() != m["sha256"]:
                sys.exit("staged %s does not match the golden ZIP member" % m["name"])
            z.writestr(m["name"], data)
    return buf.getvalue()


def read_body(blob, ent, logdir):
    b = ent["body"]
    if b["stored"] == "zip-members":
        return rebuild_zip(ent, logdir)
    data = blob[b["offset"]:b["offset"] + b["bytes"]]
    if hashlib.sha256(data).hexdigest() != b["sha256"]:
        sys.exit("golden body for %s fails its SHA-256" % ent["path"])
    return data


def stage(man):
    d = os.path.join(STAGE, man["input_id"])
    if os.path.exists(d):
        shutil.rmtree(d)
    os.makedirs(d)
    if man["family"] == "synthetic":
        sys.path.insert(0, os.path.join(HERE, "synthetic"))
        import make_cases  # noqa: E402  (regenerates the input; its bytes are checked below)
        if any(not os.path.exists(os.path.join(REPO, e["source"])) for e in man["staged_log_directory"]):
            make_cases.generate([man["input_id"]])
    if man["family"] == "set":
        # Slice 002's set inputs (tests/api/make_set_cases.py) are rebuilt from
        # committed captures the same way; their bytes are checked below.
        sys.path.insert(0, os.path.join(REPO, "tests", "api"))
        import make_set_cases  # noqa: E402
        if any(not os.path.exists(os.path.join(REPO, e["source"])) for e in man["staged_log_directory"]):
            make_set_cases.generate({man["input_id"]})
    for e in man["staged_log_directory"]:
        src = os.path.join(REPO, e["source"])
        if not os.path.exists(src):
            return None, "input missing: %s (run python3 -I fixtures/fetch.py fetch)" % e["source"]
        if e["kind"] == "directory":
            shutil.copytree(src, os.path.join(d, e["name"]))
        else:
            shutil.copy2(src, os.path.join(d, e["name"]))
        for f in e["files"]:
            if GI.sha_file(os.path.join(d, f["staged"])) != f["sha256"]:
                return None, "input changed since capture: %s" % f["source"]
    return d, None


def run_impl(template, logdir, log, endpoint, timeout):
    argv = [tok.replace("{logdir}", logdir).replace("{log}", log).replace("{endpoint}", endpoint)
            for tok in shlex.split(template)]
    try:
        p = subprocess.run(argv, capture_output=True, cwd=REPO, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, b"", b"timeout"
    body = p.stdout
    if not body.startswith(b"PK\x03\x04") and body.endswith(b"\n"):
        body = body[:-1]
    return p.returncode, body, p.stderr


def check_input(d, a, emap):
    man, resp, blob = load_golden(d)
    rec = {"input_id": man["input_id"], "location": man["location"], "loaded_by_shs": man["load"]["loaded"],
           "listed_by_shs": man["load"]["listed"]}
    logdir, err = stage(man)
    if err:
        rec["skipped"] = err
        return rec
    entries = man["staged_log_directory"]
    log = os.path.join(logdir, entries[0]["name"]) if len(entries) == 1 else logdir
    if not man["load"]["listed"]:
        code, body, stderr = run_impl(a.cmd, logdir, log, "/applications", a.timeout)
        empty = body.strip() in (b"", b"[ ]", b"[]")
        verdict = "refuses" if code != 0 else "lists nothing, as the History Server does" if empty else "answers (loads more)"
        rec["loads_more"] = {"implementation": verdict,
                             "exit": code, "stderr": stderr.decode("utf-8", "replace")[-400:]}
        return rec
    incomplete = man["incomplete"]

    def one(ent):
        g_body = read_body(blob, ent, logdir)
        code, body, stderr = run_impl(a.cmd, logdir, log, ent["path"], a.timeout)
        st = ent["status"] if code is not None and status_ok(code, ent["status"], emap) else "exit %s" % code
        exact, ok, note = diff.compare((ent["status"], g_body), (st, body), incomplete)
        return ent["path"], exact, ok, note

    rec.update(responses=0, exact=0, normalised=0, differ=0, differences=[])
    with concurrent.futures.ThreadPoolExecutor(a.jobs) as ex:
        for path, exact, ok, note in ex.map(one, resp):
            rec["responses"] += 1
            if exact:
                rec["exact"] += 1
            elif ok:
                rec["normalised"] += 1
            else:
                rec["differ"] += 1
                rec["differences"].append({"path": path, "note": note})
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cmd", required=True)
    ap.add_argument("--exit-map", default="spec001")
    ap.add_argument("--local", action="store_true")
    ap.add_argument("--family")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--show", type=int, default=3)
    ap.add_argument("--report", default=os.path.join(HERE, ".local", "check-report.json"))
    ap.add_argument("ids", nargs="*")
    a = ap.parse_args()
    emap = parse_map(a.exit_map)
    dirs = []
    for root in [COMMITTED] + ([LOCAL] if a.local else []):
        if os.path.isdir(root):
            dirs += [os.path.join(root, x) for x in sorted(os.listdir(root))
                     if os.path.exists(os.path.join(root, x, "manifest.json"))]
    if a.ids:
        dirs = [x for x in dirs if any(fnmatch.fnmatch(os.path.basename(x), g) for g in a.ids)]
    if a.family:
        dirs = [x for x in dirs if json.load(open(os.path.join(x, "manifest.json")))["family"] == a.family]
    tot = {"responses": 0, "exact": 0, "normalised": 0, "differ": 0}
    report = {"command": a.cmd, "exit_map": a.exit_map, "inputs": []}
    for d in dirs:
        rec = check_input(d, a, emap)
        report["inputs"].append(rec)
        if "skipped" in rec:
            print("%-56s skipped: %s" % (rec["input_id"], rec["skipped"]))
        elif "loads_more" in rec:
            print("%-56s not listed by the History Server; implementation %s (exit %s)"
                  % (rec["input_id"], rec["loads_more"]["implementation"], rec["loads_more"]["exit"]))
        else:
            for k in tot:
                tot[k] += rec[k]
            print("%-56s %5d responses  exact %5d  normalised %4d  differ %4d" % (
                rec["input_id"], rec["responses"], rec["exact"], rec["normalised"], rec["differ"]), flush=True)
            for x in rec["differences"][:a.show]:
                print("    %s\n        %s" % (x["path"], x["note"]))
    report["totals"] = tot
    if tot["responses"]:
        n = tot["responses"]
        report["match_rate"] = (tot["exact"] + tot["normalised"]) / n
        report["exact_rate"] = tot["exact"] / n
        print("TOTAL %d responses: match %d (%.2f%%; exact %d, %.2f%%; normalised %d), differ %d" % (
            n, tot["exact"] + tot["normalised"], 100.0 * report["match_rate"], tot["exact"],
            100.0 * report["exact_rate"], tot["normalised"], tot["differ"]))
    os.makedirs(os.path.dirname(a.report), exist_ok=True)
    with open(a.report, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1)
    sys.exit(1 if tot["differ"] else 0)


if __name__ == "__main__":
    main()
