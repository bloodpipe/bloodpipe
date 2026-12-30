#!/usr/bin/env python3
"""Diff the prototype's `api` answers against the captured History Server answers.

Usage: diff.py [--corpus eval|apache] [--show N] [SLUG...]

Reads eval/parity/.out/shs/<slug>.json (from shs_capture.py), asks the
prototype the same paths for the same staged log, and compares:

- exact: same status and byte-identical body (ZIP bodies: same member names
  and member bytes, since a ZIP's own timestamps are not log content);
- normalised: equal after only the normalisations in NORMALISATIONS, each of
  which is listed with its cause in docs/shs-compatibility.md.

Writes eval/parity/.out/diff-<corpus>.json and prints a summary.
"""

import argparse
import base64
import io
import json
import os
import re
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "proto"))
sys.path.insert(0, HERE)
import shs_api  # noqa: E402
import corpus  # noqa: E402

OUT = os.path.join(HERE, ".out")

# Field paths whose values depend on wall-clock time or the host, never on the log.
# Each entry: name -> (predicate on the JSON key path, applies when).
WALL_CLOCK_INCOMPLETE = {"lastUpdated", "lastUpdatedEpoch"}
# N6 (ADR 0006): getter-only members whose order the History Server takes from reflection.
# Listed in the fixed order Bloodpipe writes them.
N6_MEMBERS = ("endTimeEpoch", "lastUpdatedEpoch", "startTimeEpoch")


def unzip(body):
    try:
        z = zipfile.ZipFile(io.BytesIO(body))
    except zipfile.BadZipFile:
        return None
    return sorted((i.filename, z.read(i.filename)) for i in z.infolist())


TRIGGERED = set()


def normalise(obj, incomplete, path=()):
    """Apply the documented normalisations. Returns the normalised copy."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            p = path + (k,)
            # N1: lastUpdated is the log file's modification time (complete logs) or the
            # server's clock when it first listed the log (incomplete logs).
            if k in ("lastUpdated", "lastUpdatedEpoch") and "attempts" in path or k in ("lastUpdated", "lastUpdatedEpoch") and len(path) == 0:
                TRIGGERED.add("N1")
                out[k] = "<N1>"
                continue
            if incomplete:
                # N2: for an incomplete log, time "now" enters running-task durations, the
                # driver's totalDuration, running SQL durations and getting-result times.
                if k == "totalDuration" and obj.get("id") == "driver":
                    TRIGGERED.add("N2")
                    out[k] = "<N2>"
                    continue
                if k == "duration" and obj.get("status") in ("RUNNING", "GET RESULT") and "taskId" in obj:
                    TRIGGERED.add("N2")
                    out[k] = "<N2>"
                    continue
                if k == "duration" and obj.get("status") == "RUNNING" and "planDescription" in obj:
                    TRIGGERED.add("N2")
                    out[k] = "<N2>"
                    continue
                if k == "duration" and isinstance(v, list) and "quantiles" in obj:
                    TRIGGERED.add("N2")
                    out[k] = "<N2>"
                    continue
                if k in ("gettingResultTime", "schedulerDelay") and obj.get("status") in ("RUNNING", "GET RESULT"):
                    TRIGGERED.add("N2")
                    out[k] = "<N2>"
                    continue
            out[k] = normalise(v, incomplete, p)
        # N6: an attempt object's three epoch members compare as a set; they take the
        # positions they occupy, in one fixed order. Every other member keeps its place.
        slots = [k for k in out if k in N6_MEMBERS]
        if ("attempts" in path or len(path) == 0) and len(slots) > 1:
            fixed = [k for k in N6_MEMBERS if k in out]
            if slots != fixed:
                TRIGGERED.add("N6")
            it = iter(fixed)
            out = dict((nk, out[nk]) if k in N6_MEMBERS and (nk := next(it)) else (k, v) for k, v in out.items())
        return out
    if isinstance(obj, list):
        return [normalise(v, incomplete, path) for v in obj]
    return obj


def compare(shs, mine, incomplete):
    """Return (exact, normalised_equal, note)."""
    s_st, s_body = shs
    m_st, m_body = mine
    if s_st != m_st:
        return False, False, "status %s vs %s" % (s_st, m_st)
    if s_body == m_body:
        return True, True, ""
    zs, zm = unzip(s_body), unzip(m_body)
    if zs is not None and zm is not None:
        if [n for n, _ in zs] == [n for n, _ in zm] or sorted(zs) == sorted(zm):
            ok = sorted(zs) == sorted(zm)
            return ok, ok, "" if ok else "zip members differ"
    if s_st != 200:
        # Jersey's HTML 404 page (N3) or Jetty's HTML 500 page (N4): only the
        # status must match (docs/shs-compatibility.md), so the body is ignored.
        if s_body.lstrip().startswith(b"<"):
            return False, True, "N3" if s_st == 404 else "N4"
        return False, False, "error body differs: %r vs %r" % (s_body[:120], m_body[:120])
    try:
        a, b = json.loads(s_body), json.loads(m_body)
    except ValueError:
        return False, False, "not JSON"
    TRIGGERED.clear()
    na = normalise(a, incomplete)
    nb = normalise(b, incomplete)
    # Member order counts (docs/shs-compatibility.md): compare as text, not as dictionaries.
    if json.dumps(na) == json.dumps(nb):
        return False, True, "+".join(sorted(TRIGGERED)) or "whitespace"
    return False, False, first_difference(normalise(a, incomplete), normalise(b, incomplete))


def first_difference(a, b, path=""):
    if type(a) is not type(b):
        return "%s: %s vs %s" % (path or "/", short(a), short(b))
    if isinstance(a, dict):
        if list(a) != list(b) and set(a) != set(b):
            return "%s: keys %s vs %s" % (path or "/", sorted(set(a) - set(b)), sorted(set(b) - set(a)))
        for k in a:
            if json.dumps(a[k]) != json.dumps(b.get(k)):
                return first_difference(a[k], b.get(k), path + "/" + str(k))
        return "%s: key order" % (path or "/")
    if isinstance(a, list):
        if len(a) != len(b):
            return "%s: length %d vs %d" % (path or "/", len(a), len(b))
        for i, (x, y) in enumerate(zip(a, b)):
            if json.dumps(x) != json.dumps(y):
                return first_difference(x, y, "%s[%d]" % (path, i))
    return "%s: %s vs %s" % (path or "/", short(a), short(b))


def short(v):
    s = json.dumps(v)
    return s if len(s) < 100 else s[:97] + "..."


def classify_path(p):
    q = p.split("?")[0]
    q = re.sub(r"/applications/[^/]+", "/applications/{app}", q, count=1)
    q = re.sub(r"/\d+", "/{n}", q)
    return q + ("?" + p.split("?", 1)[1] if "?" in p else "")


def run(slugs, corpus_name, show):
    report = {"inputs": []}
    tot = {"responses": 0, "exact": 0, "normalised": 0, "differ": 0}
    for it in corpus.items(corpus_name):
        if slugs and it["slug"] not in slugs and it["ref"] not in slugs:
            continue
        f = os.path.join(OUT, "shs", it["slug"] + ".json")
        if not os.path.exists(f):
            continue
        cap = json.load(open(f))
        staged = os.path.join(REPO, cap["staged"])
        srv = shs_api.Server(os.path.dirname(staged))
        rec = {"ref": it["ref"], "loaded": cap["loaded"], "notes": srv.notes}
        if not cap["loaded"]:
            # SHS cannot load it: the prototype must answer correctly or refuse clearly.
            st, ct, body = srv.get("/applications")
            rec["proto_applications"] = body.decode("utf-8", "replace")[:2000]
            app_paths = {}
            if st == 200:
                for app in json.loads(body):
                    for p in ["/applications/%s/jobs" % app["id"], "/applications/%s/stages" % app["id"]]:
                        s2, _, b2 = srv.get(p)
                        app_paths[p] = {"status": s2, "body": b2.decode("utf-8", "replace")[:400]}
            rec["proto_probe"] = app_paths
            report["inputs"].append(rec)
            print("%-48s SHS cannot load; prototype /applications status %d, notes: %s"
                  % (it["ref"], st, "; ".join(srv.notes)))
            continue
        apps = json.loads(base64.b64decode(cap["responses"]["/applications"]["body"]))
        incomplete = any(not a["completed"] for app in apps for a in app["attempts"])
        rec.update(responses=0, exact=0, normalised=0, differ=0, differences=[])
        for p in cap["paths"]:
            r = cap["responses"][p]
            shs = (r["status"], base64.b64decode(r["body"]))
            st, ct, body = srv.get(p)
            ex, ok, note = compare(shs, (st, body), incomplete)
            rec["responses"] += 1
            if ex:
                rec["exact"] += 1
            elif ok:
                rec["normalised"] += 1
                rec.setdefault("normalised_paths", []).append([p, note])
            else:
                rec["differ"] += 1
                rec["differences"].append({"path": p, "class": classify_path(p), "note": note})
        for k in ("responses", "exact", "normalised", "differ"):
            tot[k] += rec[k]
        report["inputs"].append(rec)
        print("%-48s %5d responses  exact %5d  normalised %4d  differ %4d" % (
            it["ref"], rec["responses"], rec["exact"], rec["normalised"], rec["differ"]))
        for d in rec["differences"][:show]:
            print("    %s\n        %s" % (d["path"], d["note"]))
    report["totals"] = tot
    if tot["responses"]:
        print("TOTAL %d responses: exact %d (%.2f%%), normalised %d, differ %d" % (
            tot["responses"], tot["exact"], 100.0 * tot["exact"] / tot["responses"], tot["normalised"], tot["differ"]))
    with open(os.path.join(OUT, "diff-%s.json" % corpus_name), "w") as fh:
        json.dump(report, fh, indent=1)
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="eval")
    ap.add_argument("--show", type=int, default=3)
    ap.add_argument("slugs", nargs="*")
    a = ap.parse_args()
    run(a.slugs, a.corpus, a.show)
