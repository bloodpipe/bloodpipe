"""The inputs of the golden corpus.

Each input is one History Server log directory: the files it holds, the name
each file gets there, and where it came from. Families:

- `fx1`: every FX1 capture under fixtures/spark/ (committed) and
  fixtures/generated/ (not committed), for Spark 3.5.10 and 4.1.4.
- `eval`: every U1 eval input (eval/ground-truth.frozen.json) that is not
  already an FX1 or fetched input; the eval references become aliases.
- `fetched`: every event log in fixtures/fetched/ (fixtures/fetch.py), one
  input per distinct file, plus the multi-attempt sets the History Server
  merges (Spark's own `local-1430917381535` and the two broken-attempt
  directories).

Identical inputs (same staged names and bytes) are captured once; every other
reference to them is recorded as an alias.

Committable: only inputs whose every file is tracked by git. Fetched logs stay
in goldens/.local/ even when their licence allows redistribution, because
AGENTS.md forbids committing host names, user names, application names or SQL
from a non-synthetic log whose redaction review is still "not reviewed"
(fixtures/corpus.lock.json). A fetched source becomes committable once the
lock records a review outcome other than "not reviewed" for it and its licence
is in LICENCES_OK.
"""

import hashlib
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
FETCHED = os.path.join(REPO, "fixtures", "fetched")
LICENCES_OK = {"Apache-2.0", "MIT", "BSD-2-Clause", "BSD-3-Clause", "CC-BY-4.0", "CC0-1.0"}

# Spark's codec names (EventLogFileWriter.codecName reads the last dot suffix).
CODECS = {"zstd", "lz4", "lzf", "snappy"}

# Files under fixtures/fetched/ that are not event logs, with the reason.
NOT_LOGS = [
    (re.compile(r"(^|/)__MACOSX/"), "macOS resource fork, not an event log"),
    (re.compile(r"(^|/)\.DS_Store$"), "Finder metadata, not an event log"),
    (re.compile(r"databricks_pricing\.json$"), "pricing table, not an event log"),
    (re.compile(r"\.sparklens\.json$"), "Sparklens output, not an event log"),
    (re.compile(r"similarity_parsed\.json\.gz$"), "parsed output, not an event log"),
    (re.compile(r"/HistoryServerExpectations/"), "expected REST answers, not an event log"),
    (re.compile(r"^sync-computing-logs/files/.*\.(zip|tgz)$"), "archive; its members are inputs via extracted/"),
]


def sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def slug(s):
    return re.sub(r"[^a-z0-9._]+", "-", s.lower()).strip("-")


def shs_name(name):
    """The name a log gets in the History Server's directory.

    The History Server reads a log's last dot suffix as a codec name, so a log
    named *.json or *.txt never loads as named; it is renamed, as U0 and U3 did.
    Real codec suffixes, `.inprogress` and other compression suffixes such as
    `.gz` are kept, so the History Server's own answer to them is recorded.
    """
    base, inprog = (name[:-11], ".inprogress") if name.endswith(".inprogress") else (name, "")
    if "." in base:
        stem, ext = base.rsplit(".", 1)
        if ext in ("json", "txt", "log"):
            return stem + inprog
    return name


def _tracked():
    p = subprocess.run(["git", "-C", REPO, "ls-files", "-z"], capture_output=True, check=True)
    return {os.path.join(REPO, x) for x in p.stdout.decode().split("\0") if x}


def _lock():
    return json.load(open(os.path.join(REPO, "fixtures", "corpus.lock.json"), encoding="utf-8"))["sources"]


def _walk_files(path):
    if os.path.isfile(path):
        return [path]
    out = []
    for r, dirs, files in os.walk(path):
        dirs.sort()
        out += [os.path.join(r, f) for f in sorted(files)]
    return out


def _entry(src, name):
    """A staged entry: a file or a rolling directory, with every file's digest."""
    files = []
    for f in _walk_files(src):
        rel = name if f == src else os.path.join(name, os.path.relpath(f, src))
        files.append({"staged": rel, "source": os.path.relpath(f, REPO), "bytes": os.path.getsize(f),
                      "sha256": sha_file(f)})
    return {"name": name, "source": os.path.relpath(src, REPO), "kind": "directory" if os.path.isdir(src) else "file",
            "files": files}


def _input(iid, family, refs, entries, origin, tracked):
    files = [f for e in entries for f in e["files"]]
    h = hashlib.sha256()
    for f in sorted(files, key=lambda f: f["staged"]):
        h.update(("%s %s\n" % (f["staged"], f["sha256"])).encode())
    committed = all(os.path.join(REPO, f["source"]) in tracked for f in files)
    return {"id": iid, "family": family, "refs": list(refs), "entries": entries, "origin": origin,
            "input_sha256": files[0]["sha256"] if len(files) == 1 else h.hexdigest(),
            "input_sha256_scheme": "file SHA-256" if len(files) == 1 else
            "SHA-256 of sorted lines '<staged path> <file SHA-256>\\n'",
            "bytes": sum(f["bytes"] for f in files), "committed_input": committed}


def _fx1(tracked):
    out = []
    for root, committed in (("spark", True), ("generated", False)):
        base = os.path.join(REPO, "fixtures", root)
        if not os.path.isdir(base):
            continue
        for ver in sorted(os.listdir(base)):
            for case in sorted(os.listdir(os.path.join(base, ver))):
                d = os.path.join(base, ver, case)
                mf = os.path.join(d, "MANIFEST.json")
                if not os.path.exists(mf):
                    continue
                m = json.load(open(mf, encoding="utf-8"))
                lay = m["layout"]
                src = os.path.join(d, lay.get("file") or lay["directory"])
                name = os.path.basename(src)
                origin = {"source": "FX1 synthetic capture", "path": os.path.relpath(d, REPO),
                          "image": m["image"]["reference"], "synthetic": True, "licence": "MIT (this repository)"}
                out.append(_input("fx1-%s-%s" % (ver, case), "fx1", ["fx1:%s/%s" % (ver, case)],
                                  [_entry(src, shs_name(name))], origin, tracked))
    return out


def _eval(tracked):
    sys.path.insert(0, os.path.join(REPO, "eval", "lib"))
    import inputs as I  # noqa: E402
    frozen = json.load(open(os.path.join(REPO, "eval", "ground-truth.frozen.json"), encoding="utf-8"))
    out = []
    for ref in sorted(frozen["inputs"]):
        r = I.resolve(ref)
        if r["sha256"] != frozen["inputs"][ref]["sha256"]:
            sys.exit("eval input %s changed after the ground truth was frozen" % ref)
        fam, _, name = ref.partition(":")
        iid = "eval-" + slug(name.replace("/", "-")) if fam in ("case", "derived") else "eval-" + slug(ref)
        if fam == "derived":
            iid = "eval-derived-" + slug(name)
        origin = {"source": "U1 eval input", "ref": ref, "synthetic": fam in ("case", "derived", "fx1")}
        out.append(_input(iid, "eval", [ref], [_entry(r["path"], shs_name(os.path.basename(r["path"])))],
                          origin, tracked))
    return out


def _skip_reason(rel):
    for rx, why in NOT_LOGS:
        if rx.search(rel):
            return why
    return None


def _fetched(tracked, skipped):
    if not os.path.isdir(FETCHED):
        return []
    lock = _lock()
    out = []
    for src_key in sorted(os.listdir(FETCHED)):
        if src_key.startswith(".") or src_key not in lock:
            continue
        L = lock[src_key]
        origin_base = {"source": src_key, "repo": L.get("repo"), "commit": L.get("commit"), "ref": L.get("ref"),
                       "licence": L.get("licence"), "redaction_review": L.get("redaction_review"),
                       "synthetic": False}
        root = os.path.join(FETCHED, src_key)
        groups = {}  # multi-attempt sets: directory -> files
        for f in _walk_files(root):
            rel = os.path.relpath(f, FETCHED)
            why = _skip_reason(rel)
            if why:
                skipped.append({"path": "fixtures/fetched/" + rel, "reason": why})
                continue
            parent = os.path.dirname(f)
            pname = os.path.basename(parent)
            if pname.startswith("eventlog_v2_"):
                groups.setdefault(("rolling", parent), [])
                continue
            if src_key == "apache-spark-events-broken":
                groups.setdefault(("attempts", parent), []).append(f)
                continue
            name = os.path.basename(f)
            if src_key == "apache-spark-events" and re.match(r"local-1430917381535_\d$", name):
                groups.setdefault(("attempts", "apache:local-1430917381535"), []).append(f)
            iid = "%s-%s" % ({"apache-spark-events": "apache", "sparkdoctor-fixtures": "sparkdoctor",
                              "sparklens-event-history": "sparklens", "delight-example": "delight",
                              "sync-computing-logs": "sync"}.get(src_key, src_key),
                             slug(_short(src_key, rel)))
            origin = dict(origin_base, path="fixtures/fetched/" + rel)
            out.append(_input(iid, "fetched", ["fetched:" + rel], [_entry(f, shs_name(name))], origin, tracked))
        for (kind, key), files in sorted(groups.items()):
            if kind == "rolling":
                rel = os.path.relpath(key, FETCHED)
                iid = "sparkdoctor-" + slug(_short(src_key, rel))
                origin = dict(origin_base, path="fixtures/fetched/" + rel)
                out.append(_input(iid, "fetched", ["fetched:" + rel], [_entry(key, os.path.basename(key))],
                                  origin, tracked))
            else:
                files = sorted(files)
                if key.startswith("apache:"):
                    iid, refs = "apache-local-1430917381535-attempts", ["fetched:apache-spark-events/local-1430917381535_{1,2}"]
                    path = os.path.relpath(os.path.dirname(files[0]), REPO)
                else:
                    rel = os.path.relpath(key, FETCHED)
                    iid, refs, path = "apache-broken-" + slug(os.path.basename(key)), ["fetched:" + rel], "fixtures/fetched/" + rel
                origin = dict(origin_base, path=path, files=[os.path.basename(f) for f in files])
                out.append(_input(iid, "fetched", refs, [_entry(f, shs_name(os.path.basename(f))) for f in files],
                                  origin, tracked))
    return out


def _short(src_key, rel):
    rel = rel[len(src_key) + 1:]
    if src_key == "sync-computing-logs":
        parts = rel.split("/")
        zips = [p[:-4] for p in parts if p.endswith(".zip")]
        return "-".join(zips + [parts[-1]])
    for pre in ("files/core/src/test/resources/spark-events/", "files/src/test/resources/fixtures/",
                "files/src/test/event-history-test-files/", "files/documentation/resources/",
                "extracted/tests/logs/", "files/tests/logs/"):
        if rel.startswith(pre):
            rel = rel[len(pre):]
    rel = rel.replace(".zip/", "/")
    rel = re.sub(r"\.(json|txt)$", "", rel)
    rel = rel.replace("/eventlog_v2_local-test", "")
    return rel


def all_inputs():
    """Return (inputs, aliases, skipped). Inputs are deduplicated by staged content."""
    tracked = _tracked()
    skipped = []
    raw = _fx1(tracked) + _fetched(tracked, skipped) + _eval(tracked)
    by_sha, out = {}, []
    for it in raw:
        key = (it["input_sha256"], tuple(sorted(f["staged"] for e in it["entries"] for f in e["files"])))
        prev = by_sha.get(key)
        if prev is not None:
            prev["refs"] += [r for r in it["refs"] if r not in prev["refs"]]
            prev.setdefault("aliases", []).append(it["id"])
            prev["committed_input"] = prev["committed_input"] or it["committed_input"]
            continue
        by_sha[key] = it
        out.append(it)
    lock = _lock()
    for it in out:
        it["committable"] = committable(it, lock)
    return out, skipped


def committable(it, lock=None):
    """Whether goldens for this input may be committed (before the host scan)."""
    if it["committed_input"]:
        return True
    o = it["origin"]
    if o.get("synthetic") or it["family"] != "fetched":
        return False  # synthetic but not committed (fixtures/generated): no input to test against.
    lock = lock or _lock()
    L = lock.get(o["source"], {})
    return L.get("licence") in LICENCES_OK and L.get("redaction_review", "not reviewed") != "not reviewed"


if __name__ == "__main__":
    items, skipped = all_inputs()
    for it in items:
        print("%-62s %-8s %9d  committable=%s  refs=%d" % (it["id"], it["family"], it["bytes"], it["committable"],
                                                         len(it["refs"])))
    print("%d inputs; %d fetched files skipped as not event logs" % (len(items), len(skipped)))
