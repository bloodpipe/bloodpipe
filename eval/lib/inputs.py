"""Resolve evaluation input references to local paths, digests and ground truth.

References (see eval/tasks.json "input_refs"):

  case:VERSION/NAME   eval/cases/VERSION/NAME/
  derived:NAME        eval/cases/derived/NAME/
  fx1:VERSION/NAME    fixtures/spark/VERSION/NAME/ (FX1, read only)
  public:NAME         a public log listed in eval/cases/public/ground-truth.json,
                      taken from FX1's fixtures/fetched/ when present and from
                      eval/.out/fetched/ otherwise; the digest must match
                      eval/cases/public/sources.json either way.

Kinds: plain-file, inprogress-file, rolling-zstd-dir.
"""

import hashlib
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
EVAL = os.path.dirname(HERE)
REPO = os.path.dirname(EVAL)


def _sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _digest(path):
    if os.path.isfile(path):
        return _sha_file(path), os.path.getsize(path)
    h, total = hashlib.sha256(), 0
    for name in sorted(os.listdir(path)):
        full = os.path.join(path, name)
        if os.path.isfile(full):
            h.update(("%s %s\n" % (name, _sha_file(full))).encode())
            total += os.path.getsize(full)
    return h.hexdigest(), total


def _kind(path):
    if os.path.isdir(path):
        return "rolling-zstd-dir"
    if path.endswith(".inprogress"):
        return "inprogress-file"
    return "plain-file"


def _public_sources():
    spec = json.load(open(os.path.join(EVAL, "cases", "public", "sources.json"), encoding="utf-8"))
    return {(r["key"], f["path"]): f for r in spec["repositories"] for f in r["files"]}


def resolve(ref, with_truth=False):
    family, _, name = ref.partition(":")
    out = {"ref": ref, "family": family}
    if family in ("case", "derived"):
        base = os.path.join(EVAL, "cases", name if family == "case" else "derived/" + name)
        truth = json.load(open(os.path.join(base, "ground-truth.json"), encoding="utf-8"))
        path = os.path.join(base, truth["event_path"])
        out.update(app_id=truth["app_id"])
        if family == "case":
            out.update(complete=truth["session_stopped_cleanly"],
                       complete_basis="driver: session stopped cleanly and the file was closed")
        else:
            out.update(complete=False, complete_basis="construction: strict byte prefix of a complete log")
        if with_truth:
            out["truth"] = truth
    elif family == "fx1":
        base = os.path.join(REPO, "fixtures", "spark", name)
        m = json.load(open(os.path.join(base, "MANIFEST.json"), encoding="utf-8"))
        lay = m["layout"]
        path = os.path.join(base, lay.get("file") or lay["directory"])
        out.update(app_id=lay["app_id"], complete=bool(m["expected"]["session_stopped_cleanly"]) and not lay["in_progress_marker"],
                   complete_basis="FX1 MANIFEST: driver session_stopped_cleanly and in-progress marker")
        js_path = os.path.join(base, "expected", "job-status.json")
        if with_truth and not os.path.exists(js_path):
            # Abrupt captures die before the driver writes job-status.json.
            out["truth"] = {"facts": {}}
        elif with_truth:
            js = json.load(open(js_path, encoding="utf-8"))
            jobs = [j for v in js["groups"].values() for j in v]
            out["truth"] = {"facts": {"jobs_succeeded": sum(j["status"] == "SUCCEEDED" for j in jobs),
                                      "jobs_failed": sum(j["status"] == "FAILED" for j in jobs)}}
    elif family == "public":
        gt = json.load(open(os.path.join(EVAL, "cases", "public", "ground-truth.json"), encoding="utf-8"))
        c = gt["cases"][name]
        want = _public_sources()[(c["repo"], c["event_path"])]["sha256"]
        candidates = [os.path.join(REPO, "fixtures", "fetched", c["fx1_source"], "files", c["event_path"]),
                      os.path.join(EVAL, ".out", "fetched", c["repo"], c["event_path"])]
        path = next((p for p in candidates if os.path.isfile(p) and _sha_file(p) == want), None)
        if path is None:
            raise SystemExit("public input %s is missing; run python3 -I fixtures/fetch.py fetch "
                             "or python3 -I eval/capture/fetch_public.py" % name)
        out.update(app_id=c["app_id"], complete=None, complete_basis=None)
        if with_truth:
            out["truth"] = c
    else:
        raise SystemExit("unknown input reference: " + ref)
    sha, size = _digest(path)
    rel = "%s:%s" % (c["repo"], c["event_path"]) if family == "public" else os.path.relpath(path, REPO)
    out.update(path=path, rel_path=rel, kind=_kind(path), sha256=sha, bytes=size)
    return out
