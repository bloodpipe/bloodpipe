#!/usr/bin/env python3
"""Recapture FX1 cases and check that they reproduce (slice 004 REF-01, REF-08; research R46).

Usage:
    python3 -I fixtures/capture/reproduce.py VERSION CASE [CASE ...]
    python3 -I fixtures/capture/reproduce.py VERSION all
    python3 -I fixtures/capture/reproduce.py --compare-only VERSION CASE|all

For each case, capture.sh runs the committed recipe in its pinned container
(no network, one container at a time) and publishes the recapture to the
gitignored fixtures/.work/reproduce/VERSION/CASE/, never over the committed
case. The recapture is then compared with the reference capture: the
committed one under fixtures/spark/, or, for a case too large to commit, the
local one under fixtures/generated/. `--compare-only` repeats the comparison
on an existing recapture without starting a container.

A recapture never reproduces bytes (timestamps, application IDs and task
timings change), so the checks are structural:

  rows            expected/results.json equal; for abrupt cases, which have
                  no results.json, the rows the driver synced to
                  outcomes.jsonl (group, outcome and row count).
  job_status      the driver's outcome per job group (MANIFEST.json), and for
                  clean cases expected/job-status.json per group: job count
                  and statuses, the set of job IDs and the overlap flag. The
                  overlap window's timestamps are ignored, and so is which of
                  the two overlapping jobs got the lower job ID (they race).
  event_types     the multiset of event types of the decoded log, except the
                  timing-dependent types in TIMING_DEPENDENT and, in abrupt
                  cases, the events of the job the kill interrupted (its
                  start, its unfinished stage submissions and their task
                  events; INTERRUPTED).
  segments        layout kind, segment files 1..n with n at least the case
                  minimum from capture.sh, the files on disk equal to the
                  manifest's, and the in-progress marker as the reference.
  decoded_digest  Spark's decoded digest in MANIFEST.json (decode.py, inside
                  the container) equal to scan.py's independent decoders'.
  scan            fixtures/capture/scan.py passes on the recapture.

Results go to fixtures/reproduction.json (data-model.md ReproductionRecord):
digests and outcomes only, never a path or log content.
"""

import argparse
import collections
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import scan  # noqa: E402  (the independent decoders)

WORK = os.path.join(FIXTURES, ".work", "reproduce")
RECORDS = os.path.join(FIXTURES, "reproduction.json")
CHECKS = ["rows", "job_status", "event_types", "segments", "decoded_digest", "scan"]

# Event types whose count depends on timing, never on the workload.
TIMING_DEPENDENT = [
    {"type": "SparkListenerExecutorMetricsUpdate",
     "reason": "sent with each executor heartbeat, so its count follows wall-clock time"},
    {"type": "SparkListenerBlockUpdated",
     "reason": "follows block caching and eviction timing (and is logged only with "
               "spark.eventLog.logBlockUpdates.enabled)"},
    {"type": "SparkListenerStageExecutorMetrics",
     "reason": "per-stage executor peaks, written only for executors that sent a heartbeat during the stage"},
]
# Abrupt cases only: the events of the job the kill interrupted. How many of them reached the disk
# depends on the kill time and, for a compressing writer, on what was still in its unflushed buffer.
_KILLED = "because the kill time, and a compressing writer's unflushed buffer, set how many reached the disk"
INTERRUPTED = [
    {"type": "SparkListenerJobStart",
     "reason": "abrupt cases only: starts of jobs with no SparkListenerJobEnd, " + _KILLED},
    {"type": "SparkListenerStageSubmitted",
     "reason": "abrupt cases only: submissions of stage attempts with no SparkListenerStageCompleted, " + _KILLED},
    {"type": "SparkListenerTaskStart",
     "reason": "abrupt cases only: task events of stage attempts with no SparkListenerStageCompleted, " + _KILLED},
    {"type": "SparkListenerTaskEnd",
     "reason": "abrupt cases only: task events of stage attempts with no SparkListenerStageCompleted, " + _KILLED},
]

SEGMENT = re.compile(r"^events_(\d+)_.+$")


# ---------------------------------------------------------------------------
# capture.sh's case table, read rather than copied.

def case_table():
    """{'all': [cases in capture.sh's all list], 'min_segments': {case: n}, 'extra': [other cases]}."""
    text = open(os.path.join(HERE, "capture.sh"), encoding="utf-8").read()
    m = re.search(r'^all_cases="([^"]+)"', text, re.M)
    every = m.group(1).split() if m else []
    mins, names = {}, []
    for name, spec in re.findall(r'^\s+([a-z0-9-]+)\)\s+spec="([^"]+)"', text, re.M):
        names.append(name)
        mins[name] = int(spec.split()[5])
    return {"all": every, "min_segments": mins, "extra": [n for n in names if n not in every]}


# ---------------------------------------------------------------------------
# Reading a captured case.

def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def manifest(case_dir):
    return load(os.path.join(case_dir, "MANIFEST.json"))


def event_entries(m):
    """Manifest entries for event files (no checksums, no status markers), in segment order."""
    out = [f for f in m["files"] if f.get("kind") != "status-marker" and not os.path.basename(f["path"]).startswith(".")]

    def key(f):
        s = SEGMENT.match(os.path.basename(f["path"]))
        return (int(s.group(1)) if s else 0, f["path"])
    return sorted(out, key=key)


def decode(path):
    """Decoded bytes and completeness of one event file, with scan.py's own decoders."""
    data = open(path, "rb").read()
    suffix = scan.codec_suffix(os.path.basename(path))
    if suffix is None:
        return data, True
    return scan.DECODERS[suffix](data)


def is_abrupt(m):
    return bool(m["config"].get("abrupt_termination"))


def event_counts(case_dir, abrupt):
    """(Counter of event types after exclusions, error or None)."""
    m = manifest(case_dir)
    lines = []
    for f in event_entries(m):
        path = os.path.join(case_dir, f["path"])
        if not os.path.exists(path):
            return None, "an event file listed in MANIFEST.json is missing"
        try:
            data, _ = decode(path)
        except (scan.DecodeError, IndexError) as e:
            return None, "an event file does not decode: %s" % str(e).split(":")[0]
        lines += [x for x in data.split(b"\n") if x]
    events, bad = [], []
    for i, line in enumerate(lines):
        try:
            e = json.loads(line)
            events.append(e["Event"] if isinstance(e, dict) and isinstance(e.get("Event"), str) else None)
            if events[-1] is None:
                bad.append(i)
            else:
                events[-1] = e
        except ValueError:
            bad.append(i)
            events.append(None)
    if bad and not (abrupt and bad == [len(lines) - 1]):
        return None, "%d line(s) are not event records" % len(bad)
    excluded = {t["type"] for t in TIMING_DEPENDENT}
    completed, ended = set(), set()
    for e in events:
        if e and e["Event"] == "SparkListenerStageCompleted":
            info = e.get("Stage Info", {})
            completed.add((info.get("Stage ID"), info.get("Stage Attempt ID")))
        elif e and e["Event"] == "SparkListenerJobEnd":
            ended.add(e.get("Job ID"))

    def interrupted(e):
        t = e["Event"]
        if t == "SparkListenerJobStart":
            return e.get("Job ID") not in ended
        if t == "SparkListenerStageSubmitted":
            info = e.get("Stage Info", {})
            return (info.get("Stage ID"), info.get("Stage Attempt ID")) not in completed
        if t in ("SparkListenerTaskStart", "SparkListenerTaskEnd"):
            return (e.get("Stage ID"), e.get("Stage Attempt ID")) not in completed
        return False
    count = collections.Counter()
    for e in events:
        if not e or e["Event"] in excluded or (abrupt and interrupted(e)):
            continue
        count[e["Event"]] += 1
    return count, None


# ---------------------------------------------------------------------------
# The checks. Each returns (result, reason or None); reasons never hold a path.

def check_rows(ref, rec):
    rp, cp = (os.path.join(d, "expected", "results.json") for d in (ref, rec))
    if os.path.exists(rp):
        if not os.path.exists(cp):
            return "fail", "the recapture has no expected/results.json"
        a, b = load(rp), load(cp)
        if a == b:
            return "pass", None
        groups = sorted(g for g in set(a) | set(b) if a.get(g) != b.get(g))
        return "fail", "results.json differs for group(s) %s" % ", ".join(groups[:8])

    def synced(d):
        out = collections.Counter()
        for line in open(os.path.join(d, "expected", "outcomes.jsonl"), encoding="utf-8"):
            if not line.strip():
                continue
            o = json.loads(line)
            out[json.dumps({k: v for k, v in o.items() if k not in ("seq", "driver_ms")}, sort_keys=True)] += 1
        return out
    if not os.path.exists(os.path.join(rec, "expected", "outcomes.jsonl")):
        return "fail", "the recapture has no expected/outcomes.jsonl"
    a, b = synced(ref), synced(rec)
    if a == b:
        return "pass", None
    groups = sorted({json.loads(k)["group"] for k in (a - b) + (b - a)})
    return "fail", "synced outcomes differ for group(s) %s" % ", ".join(groups[:8])


def check_job_status(ref, rec, mref, mrec):
    def groups(m):
        keep = ("status", "row_count", "error_class", "root_cause")
        return {g["group"]: {k: g.get(k) for k in keep} for g in m["expected"]["job_groups"]}
    a, b = groups(mref), groups(mrec)
    if a != b:
        diff = sorted(g for g in set(a) | set(b) if a.get(g) != b.get(g))
        return "fail", "driver outcome differs for job group(s) %s" % ", ".join(diff[:8])
    rp, cp = (os.path.join(d, "expected", "job-status.json") for d in (ref, rec))
    if not os.path.exists(rp):
        if os.path.exists(cp):
            return "fail", "the recapture has expected/job-status.json and the reference has none"
        return "pass", None
    if not os.path.exists(cp):
        return "fail", "the recapture has no expected/job-status.json"
    ja, jb = load(rp), load(cp)

    def per_group(js):
        return {g: [e["status"] for e in sorted(es, key=lambda e: e["job_id"])] for g, es in js["groups"].items()}

    def ids(js):
        return sorted(e["job_id"] for es in js["groups"].values() for e in es)
    pa, pb = per_group(ja), per_group(jb)
    if pa != pb:
        diff = sorted(g for g in set(pa) | set(pb) if pa.get(g) != pb.get(g))
        return "fail", "job statuses differ for job group(s) %s" % ", ".join(diff[:8])
    if ids(ja) != ids(jb):
        return "fail", "the job IDs differ (%d jobs in the reference, %d in the recapture)" % (len(ids(ja)), len(ids(jb)))
    if ja.get("overlap", {}).get("overlapped") != jb.get("overlap", {}).get("overlapped"):
        return "fail", "the overlap flag differs"
    return "pass", None


def check_event_types(ref, rec, abrupt):
    a, err = event_counts(ref, abrupt)
    if err:
        return "fail", "reference: " + err
    b, err = event_counts(rec, abrupt)
    if err:
        return "fail", err
    if a == b:
        return "pass", None
    diff = ["%s %d vs %d" % (t, a.get(t, 0), b.get(t, 0)) for t in sorted(set(a) | set(b)) if a.get(t) != b.get(t)]
    return "fail", "event counts differ (reference vs recapture): " + "; ".join(diff[:6])


def check_segments(rec, mref, mrec, case):
    lay, ref_lay = mrec["layout"], mref["layout"]
    if lay["kind"] != ref_lay["kind"]:
        return "fail", "layout %s, reference %s" % (lay["kind"], ref_lay["kind"])
    listed = {f["path"] for f in mrec["files"]}
    on_disk = set()
    for r, _dirs, names in os.walk(os.path.join(rec, "events")):
        for n in names:
            on_disk.add(os.path.relpath(os.path.join(r, n), rec).replace(os.sep, "/"))
    if listed - on_disk:
        return "fail", "%d file(s) listed in MANIFEST.json are missing" % len(listed - on_disk)
    if on_disk - listed:
        return "fail", "%d file(s) on disk are not in MANIFEST.json" % len(on_disk - listed)
    marker = any(p.endswith(".inprogress") for p in on_disk)
    if marker != lay["in_progress_marker"] or marker != ref_lay["in_progress_marker"]:
        return "fail", "in-progress marker %s, manifest %s, reference %s" % (
            marker, lay["in_progress_marker"], ref_lay["in_progress_marker"])
    entries = event_entries(mrec)
    if lay["kind"] == "single-file":
        if len(entries) != 1:
            return "fail", "%d event files in a single-file capture" % len(entries)
        return "pass", None
    idx = sorted(int(SEGMENT.match(os.path.basename(f["path"])).group(1))
                 for f in entries if SEGMENT.match(os.path.basename(f["path"])))
    need = case_table()["min_segments"].get(case, 1)
    if idx != list(range(1, len(idx) + 1)):
        return "fail", "segment indices are not 1..n (%d segment files)" % len(idx)
    if len(idx) != lay["segments"]:
        return "fail", "%d segment files, MANIFEST.json says %d" % (len(idx), lay["segments"])
    if len(idx) < need:
        return "fail", "%d segments, the case requires at least %d" % (len(idx), need)
    return "pass", None


def check_decoded(rec, mrec):
    entries = event_entries(mrec)
    if not entries:
        return "fail", "no event files"
    for n, f in enumerate(entries, 1):
        path = os.path.join(rec, f["path"])
        if not os.path.exists(path):
            return "fail", "event file %d of %d is missing" % (n, len(entries))
        try:
            data, _ = decode(path)
        except (scan.DecodeError, IndexError) as e:
            return "fail", "event file %d of %d does not decode: %s" % (n, len(entries), str(e).split(":")[0])
        if "decoded_sha256" in f:
            if hashlib.sha256(data).hexdigest() != f["decoded_sha256"]:
                return "fail", "event file %d of %d: decoded SHA-256 differs from Spark's (%d bytes here, %d from Spark)" % (
                    n, len(entries), len(data), f.get("decoded_bytes", -1))
        elif "decoded_prefix_sha256" in f:
            k = f["decoded_bytes"]
            if len(data) < k or hashlib.sha256(data[:k]).hexdigest() != f["decoded_prefix_sha256"]:
                return "fail", "event file %d of %d: the prefix Spark decoded before its error differs" % (n, len(entries))
        else:
            return "fail", "event file %d of %d has no decoded digest from Spark" % (n, len(entries))
    return "pass", None


def check_scan(rec):
    p = subprocess.run([sys.executable, "-I", os.path.join(HERE, "scan.py"), rec], capture_output=True, text=True)
    if p.returncode == 0:
        return "pass", None
    summary = [line for line in p.stdout.splitlines() if line.startswith("scan: ")]
    return "fail", summary[-1] if summary else "scan.py exited %d" % p.returncode


def outcome(checks):
    return "reproduced" if all(c["result"] in ("pass", "not_applicable") for c in checks.values()) else "not_reproduced"


def compare(reference, recapture, version, case):
    """Compare a recapture with its reference capture; returns a ReproductionRecord."""
    mref, mrec = manifest(reference), manifest(recapture)
    abrupt = is_abrupt(mref)
    results = {
        "rows": check_rows(reference, recapture),
        "job_status": check_job_status(reference, recapture, mref, mrec),
        "event_types": check_event_types(reference, recapture, abrupt),
        "segments": check_segments(recapture, mref, mrec, case),
        "decoded_digest": check_decoded(recapture, mrec),
        "scan": check_scan(recapture),
    }
    checks = {}
    for name in CHECKS:
        result, reason = results[name]
        checks[name] = {"result": result}
        if reason:
            checks[name]["reason"] = reason
    excluded = TIMING_DEPENDENT + (INTERRUPTED if abrupt else [])
    return {
        "version": version,
        "case": case,
        "image_digest": mrec["image"]["digest"],
        "captured_utc": mrec["captured_utc"],
        "checks": checks,
        "timing_dependent_types": [dict(t) for t in excluded],
        "outcome": outcome(checks),
    }


def failed_capture(version, case, digest, why):
    checks = {name: {"result": "fail", "reason": why} for name in CHECKS}
    return {"version": version, "case": case, "image_digest": digest,
            "captured_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "checks": checks, "timing_dependent_types": [], "outcome": "not_reproduced"}


# ---------------------------------------------------------------------------
# fixtures/reproduction.json.

def write_records(path, records):
    """Replace each record's (version, case) entry and keep the rest; outcome follows the checks."""
    doc = load(path) if os.path.exists(path) else {}
    keep = {(r["version"], r["case"]): r for r in doc.get("records", [])}
    for r in records:
        r = dict(r, outcome=outcome(r["checks"]))
        keep[(r["version"], r["case"])] = r
    out = {
        "format": 1,
        "description": "Recaptures of the FX1 cases with the committed recipe, compared structurally with the "
                       "reference capture (fixtures/spark/, or fixtures/generated/ for a case too large to "
                       "commit). Written by fixtures/capture/reproduce.py; digests and outcomes only.",
        "records": [keep[k] for k in sorted(keep, key=lambda k: ([int(x) for x in k[0].split(".")], k[1]))],
    }
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, sort_keys=False)
        f.write("\n")
    os.replace(tmp, path)


def reference_dir(version, case):
    for root in ("spark", "generated"):
        d = os.path.join(FIXTURES, root, version, case)
        if os.path.exists(os.path.join(d, "MANIFEST.json")):
            return d
    return None


def recapture(version, case):
    """Run capture.sh for one case into fixtures/.work/reproduce/VERSION/CASE/. Returns its exit status."""
    dest = os.path.join(WORK, version, case)
    env = dict(os.environ, CAPTURE_DEST=dest, PYTHON=sys.executable)
    p = subprocess.run(["nice", "-n", "10", "/bin/bash", os.path.join(HERE, "capture.sh"), version, case], env=env)
    return p.returncode, dest


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--compare-only", action="store_true", help="compare existing recaptures; start no container")
    ap.add_argument("version", choices=["3.5.10", "4.1.4"])
    ap.add_argument("cases", nargs="+")
    a = ap.parse_args()
    table = case_table()
    cases = table["all"] if a.cases == ["all"] else a.cases
    unknown = [c for c in cases if c not in table["min_segments"]]
    if unknown:
        sys.exit("reproduce: unknown case(s): %s" % ", ".join(unknown))
    for case in cases:
        ref = reference_dir(a.version, case)
        if ref is None:
            sys.exit("reproduce: no reference capture for %s %s; capture it first with capture.sh" % (a.version, case))
        digest = manifest(ref)["image"]["digest"]
        dest = os.path.join(WORK, a.version, case)
        if not a.compare_only:
            code, dest = recapture(a.version, case)
            if code != 0:
                rec = failed_capture(a.version, case, digest, "capture.sh rejected the recapture (exit %d)" % code)
                write_records(RECORDS, [rec])
                print("%s %s: not_reproduced (capture.sh exited %d)" % (a.version, case, code), flush=True)
                continue
        if not os.path.exists(os.path.join(dest, "MANIFEST.json")):
            sys.exit("reproduce: no recapture of %s %s under fixtures/.work/reproduce/" % (a.version, case))
        if manifest(dest)["image"]["digest"] != digest:
            sys.exit("reproduce: %s %s was recaptured on another image than its reference" % (a.version, case))
        rec = compare(ref, dest, a.version, case)
        write_records(RECORDS, [rec])
        failed = ["%s (%s)" % (k, v.get("reason", "")) for k, v in rec["checks"].items() if v["result"] == "fail"]
        print("%s %s: %s%s" % (a.version, case, rec["outcome"], ": " + "; ".join(failed) if failed else ""), flush=True)


if __name__ == "__main__":
    main()
