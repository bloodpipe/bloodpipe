#!/usr/bin/env python3
"""Capture the pinned History Server's answers for every golden input.

Usage: capture.py [--image 4.1.4|3.5.10] [--family fx1|eval|fetched|synthetic|set] [--skip-done] [--list] [ID-or-glob ...]

For each input (goldens/golden_inputs.py), one fresh History Server container
serves only that input's log directory: FX1's image digest for the version,
--memory 3g, no network, nice, one container at a time, only the staging
directory mounted, read-only. Every response is stored with its status, the
headers the server sent, and its body.

--image 4.1.4 (the default) asks every input the request list of
eval/parity/endpoints.py, unchanged; these goldens are `api`'s reference.
--image 3.5.10 serves only the Spark 3.5.10 inputs (the 3.5.10 FX1 captures
and the 3.5.10 eval case) and asks only the V09 subset that
tests/golden/test_v09.py reads (slice 004 REF-02, research R45):
`/applications`, `/applications/{id}`, and per attempt `/jobs` and bare
`/stages`.

Committable inputs go to goldens/shs-VERSION/<id>/, scanned with
fixtures/capture/scan.py; the rest, and any that fail the scan, go to the
gitignored goldens/.local/shs-VERSION/<id>/. goldens/shs-VERSION/index.json
lists every input's load outcome either way.
"""

import argparse
import base64
import datetime
import fnmatch
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile

from compression import zstd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "eval"))
sys.path.insert(0, os.path.join(REPO, "eval", "parity"))
sys.path.insert(0, HERE)
import run  # noqa: E402  (pinned image reference, docker binary, wait_for_quiet)
import endpoints  # noqa: E402
import golden_inputs as GI  # noqa: E402

# The pinned images: FX1's, by multi-architecture index digest (fixtures/capture/capture.sh).
IMAGES = {
    "4.1.4": run.SHS_IMAGE,
    "3.5.10": ("apache/spark:3.5.10-scala2.12-java17-python3-ubuntu@"
               "sha256:f1110dcf657da69b714af4c5aa91655f966570f0bd4c3c78e5ea31163b47bb3c"),
}
SHS_VERSION = "4.1.4"
IMAGE = IMAGES[SHS_VERSION]
COMMITTED = os.path.join(HERE, "shs-" + SHS_VERSION)
LOCAL = os.path.join(HERE, ".local", "shs-" + SHS_VERSION)
STAGE = os.path.join(HERE, ".local", "stage")
NAME = "bloodpipe-goldens-shs"
COMPRESS_OVER = 64 * 1024
MEMORY = "3g"
DAEMON_MEMORY = "2g"
SHS_OPTS = ("-Dspark.history.fs.logDirectory=file:/logs -Dspark.history.fs.update.interval=1s "
            "-Dspark.history.ui.port=18080 -Dspark.history.retainedApplications=50")
VOLATILE_HEADERS = ["Date"]

# Runs inside the container: GET each path on stdin, print one JSON line each.
FETCHER = r"""
import sys, json, base64, urllib.request, urllib.error
for line in sys.stdin:
    p = line.rstrip("\n")
    try:
        r = urllib.request.urlopen("http://127.0.0.1:18080/api/v1" + p, timeout=900)
        st, body, hd = r.status, r.read(), r.headers.items()
    except urllib.error.HTTPError as e:
        st, body, hd = e.code, e.read(), e.headers.items()
    except Exception as e:
        st, body, hd = None, repr(e).encode(), []
    print(json.dumps({"path": p, "status": st, "headers": hd, "body": base64.b64encode(body).decode()}), flush=True)
"""
REQUEST_HEADERS = "Python urllib inside the container: Host, User-Agent Python-urllib/3.x, Accept-Encoding identity, Connection close."


def configure(version):
    """Select the History Server version: its image, golden directories and request plan."""
    global SHS_VERSION, IMAGE, COMMITTED, LOCAL
    SHS_VERSION = version
    IMAGE = IMAGES[version]
    COMMITTED = os.path.join(HERE, "shs-" + version)
    LOCAL = os.path.join(HERE, ".local", "shs-" + version)


def for_image(it):
    """Whether this History Server version serves the input: every input for 4.1.4, Spark 3.5.10 ones for 3.5.10;
    a recapture only on its own version (V09 is on matching versions)."""
    tag = SHS_VERSION + "/"
    if it["family"] == "recapture":
        return any(r.startswith("rx:" + tag) for r in it["refs"])
    if SHS_VERSION == "4.1.4":
        return True
    return any(r.startswith(("fx1:" + tag, "case:" + tag)) for r in it["refs"])


def v09_plan(fetch):
    """The V09 subset: the application list, each application, and per attempt /jobs and bare /stages."""
    import endpoints as E
    got = fetch(["/applications"])
    apps = E._json(got["/applications"]) or []
    paths = ["/applications"]
    for app in apps:
        aid = app["id"]
        paths.append("/applications/%s" % aid)
        attempts = [a.get("attemptId") for a in app.get("attempts", []) if a.get("attemptId")]
        bases = ["/applications/%s/%s" % (aid, a) for a in attempts] or ["/applications/%s" % aid]
        for base in bases:
            paths += [base + "/jobs", base + "/stages"]
    return paths


V09_ONLY = False


def request_plan():
    """(plan function, description) for the selected version."""
    if SHS_VERSION == "4.1.4" and not V09_ONLY:
        return endpoints.plan, "eval/parity/endpoints.py"
    return v09_plan, ("goldens/capture.py v09_plan: /applications, /applications/{id}, "
                      "and per attempt /jobs and /stages (the V09 subset)")


def docker(*a, **kw):
    return subprocess.run([run.DOCKER, *a], capture_output=True, text=True, **kw)


def image_digest():
    return IMAGE.split("@", 1)[1]


# ---------------------------------------------------------------------------
# Container lifecycle.

def start(logdir):
    docker("rm", "-f", NAME)
    run.wait_for_quiet()
    cmd = ["run", "-d", "--name", NAME, "--platform", "linux/arm64", "--network", "none",
           "--hostname", "spark-fixture", "--add-host", "spark-fixture:127.0.0.1",
           "-e", "SPARK_LOCAL_IP=127.0.0.1", "-e", "SPARK_LOCAL_HOSTNAME=spark-fixture",
           "--memory", MEMORY, "--memory-swap", MEMORY, "--cpus", "2",
           "-e", "SPARK_HISTORY_OPTS=" + SHS_OPTS, "-e", "SPARK_DAEMON_MEMORY=" + DAEMON_MEMORY,
           "-e", "SPARK_NO_DAEMONIZE=1", "-e", "TZ=UTC",
           "-v", "%s:/logs:ro" % logdir, "--entrypoint", "/opt/spark/bin/spark-class",
           IMAGE, "org.apache.spark.deploy.history.HistoryServer"]
    subprocess.run(["nice", "-n", "10", run.DOCKER, *cmd], check=True, capture_output=True)


def server_log():
    p = docker("logs", NAME)
    return (p.stdout + p.stderr).splitlines()


LINE = re.compile(r"^\d\d/\d\d/\d\d \d\d:\d\d:\d\d (INFO|WARN|ERROR) (\S+): (.*)$")


def parse_log(lines):
    """Per staged entry: listing outcome and errors, from the server's own log."""
    found, cur, entries, other = None, None, {}, []
    i = 0
    while i < len(lines):
        m = LINE.match(lines[i])
        if not m:
            i += 1
            continue
        level, who, msg = m.groups()
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        exc = "" if LINE.match(nxt) or nxt.strip().startswith("at ") else nxt.strip()
        if who == "FsHistoryProvider" and msg.startswith("New/updated attempts found: "):
            found = (found or 0) + int(msg.rsplit(" ", 1)[1])
        elif (mm := re.match(r"Parsing (\S+) for listing data", msg)):
            cur = entry_name(mm.group(1))
            entries.setdefault(cur, {"listing": "parsing", "errors": []})
        elif (mm := re.match(r"Finished parsing (\S+)", msg)):
            entries.setdefault(entry_name(mm.group(1)), {"errors": []})["listing"] = "finished"
        elif level == "ERROR" and msg.startswith("Exception while merging application listings") and cur:
            entries[cur]["listing"] = "failed"
            entries[cur]["errors"].append({"where": "listing", "message": msg, "exception": exc})
        elif level == "ERROR" and (mm := re.match(r"Exception parsing Spark event log: (\S+)", msg)):
            name = entry_name(mm.group(1))
            entries.setdefault(name, {"listing": "parsing", "errors": []})["errors"].append(
                {"where": "replay", "message": "Exception parsing Spark event log", "exception": exc})
        elif level == "ERROR" and msg.startswith("Malformed line #"):
            if cur in entries:
                entries[cur]["errors"].append({"where": "replay", "message": msg})
        elif level in ("WARN", "ERROR") and who not in ("NativeCodeLoader",):
            other.append({"level": level, "logger": who, "message": msg, "exception": exc})
        i += 1
    return found, entries, other


def entry_name(p):
    p = p.rstrip("/")
    if p.startswith("file:/logs/"):
        p = p[len("file:/logs/"):]
    return p.split("/")[0]


def wait_listed(n_entries, timeout):
    """Wait until the first scan has an outcome for every attempt it found, then the listing is stable."""
    t0 = time.monotonic()
    deadline = t0 + timeout
    bound_at = None
    while time.monotonic() < deadline:
        lines = server_log()
        if bound_at is None and any("Bound HistoryServer" in l for l in lines):
            bound_at = time.monotonic()
        found, entries, _ = parse_log(lines)
        done = sum(1 for e in entries.values() if e.get("listing") in ("finished", "failed"))
        if found is not None and done >= found:
            break
        if found is None and bound_at and time.monotonic() - bound_at > 20:
            break  # the first scan found nothing it could list
        if docker("inspect", "-f", "{{.State.Running}}", NAME).stdout.strip() != "true":
            return False, round((time.monotonic() - t0) * 1000)
        time.sleep(0.5)
    else:
        return False, round((time.monotonic() - t0) * 1000)
    prev = None
    for _ in range(40):
        st, body = fetch(["/applications"])["/applications"][:2]
        if st == 200 and body == prev:
            break
        prev = body if st == 200 else None
        time.sleep(1.0)
    return True, round((time.monotonic() - t0) * 1000)


def fetch(paths):
    if not paths:
        return {}
    p = subprocess.run([run.DOCKER, "exec", "-i", NAME, "python3", "-c", FETCHER],
                       input="\n".join(paths) + "\n", capture_output=True, text=True, timeout=36000)
    out = {}
    for line in p.stdout.splitlines():
        if line.startswith("{"):
            d = json.loads(line)
            out[d["path"]] = (d["status"], base64.b64decode(d["body"]), d["headers"])
    for q in paths:
        out.setdefault(q, (None, b"", []))
    return out


# ---------------------------------------------------------------------------
# Staging and storing.

def stage(it):
    d = os.path.join(STAGE, it["id"])
    if os.path.exists(d):
        shutil.rmtree(d)
    os.makedirs(d)
    for e in it["entries"]:
        src = os.path.join(REPO, e["source"])
        if e["kind"] == "directory":
            shutil.copytree(src, os.path.join(d, e["name"]))
        else:
            shutil.copy2(src, os.path.join(d, e["name"]))
    for e in it["entries"]:
        for f in e["files"]:
            if GI.sha_file(os.path.join(d, f["staged"])) != f["sha256"]:
                sys.exit("staging changed %s" % f["staged"])
    return d


def classify(status, body, incomplete):
    """Which documented normalisations (docs/shs-compatibility.md) apply to this response."""
    import diff  # eval/parity/diff.py; imported late so capture needs nothing from it otherwise
    if status != 200:
        if body.lstrip().startswith(b"<"):
            return ["N3"] if status == 404 else ["N4"] if status == 500 else []
        return []
    if body.startswith(b"PK\x03\x04"):
        return ["N5"]
    try:
        obj = json.loads(body)
    except ValueError:
        return []
    diff.TRIGGERED.clear()
    diff.normalise(obj, incomplete)
    return sorted(diff.TRIGGERED)


def zip_members(body):
    try:
        z = zipfile.ZipFile(io.BytesIO(body))
    except zipfile.BadZipFile:
        return None
    return [{"name": i.filename, "bytes": i.file_size, "sha256": hashlib.sha256(z.read(i.filename)).hexdigest()}
            for i in z.infolist()]


def write_maybe_compressed(dest, name, data):
    """Write data as NAME, or as NAME.zstd when it is over 64 KiB. Returns the file name used."""
    if len(data) > COMPRESS_OVER:
        name += ".zstd"
        data = zstd.compress(data, level=19)
    with open(os.path.join(dest, name), "wb") as f:
        f.write(data)
    return name


def staged_files(rec):
    return {f["staged"]: f["sha256"] for e in rec["staged_log_directory"] for f in e["files"]}


def write_golden(dest, rec, responses, paths):
    """Store every response: responses.jsonl (path, status, headers, normalisations, body reference)
    and one bodies.bin holding each distinct body once, in first-request order.

    A /logs ZIP whose every member is a staged input file (same name and SHA-256) is stored as its
    member list only: N5 compares a ZIP by member names and member bytes, and those bytes are the
    input itself. check.py rebuilds such a ZIP from the staged input after checking every SHA-256.
    """
    if os.path.exists(dest):
        shutil.rmtree(dest)
    os.makedirs(dest)
    incomplete = rec["incomplete"]
    inputs = staged_files(rec)
    lines, offsets, blob, norm_count = [], {}, bytearray(), {}
    for n, p in enumerate(paths):
        st, body, headers = responses[p]
        sha = hashlib.sha256(body).hexdigest()
        norms = classify(st, body, incomplete)
        for k in norms:
            norm_count[k] = norm_count.get(k, 0) + 1
        members = zip_members(body) if norms == ["N5"] else None
        ref = {"bytes": len(body), "sha256": sha}
        dirs = {s.split("/")[0] + "/" for s in inputs if "/" in s}
        if members and all(inputs.get(m["name"]) == m["sha256"] or (m["name"] in dirs and m["bytes"] == 0)
                           for m in members):
            ref["stored"] = "zip-members"
        else:
            if sha not in offsets:
                offsets[sha] = len(blob)
                blob += body
            ref.update(stored="bodies", offset=offsets[sha])
        ent = {"n": n, "path": p, "status": st, "headers": headers, "normalisations": norms, "body": ref}
        if members is not None:
            ent["zip_members"] = members
        lines.append(json.dumps(ent, ensure_ascii=False))
    rec["files"] = {
        "responses": write_maybe_compressed(dest, "responses.jsonl", ("\n".join(lines) + "\n").encode("utf-8")),
        "bodies": write_maybe_compressed(dest, "bodies.bin", bytes(blob)),
    }
    rec["responses"] = len(paths)
    rec["distinct_bodies_stored"] = len(offsets)
    rec["bodies_bytes_decoded"] = len(blob)
    rec["bodies_sha256_decoded"] = hashlib.sha256(blob).hexdigest()
    rec["normalisations"] = {"applies": norm_count, "documented_in": "docs/shs-compatibility.md#normalisations"}
    rec["endpoints"] = {"count": len(paths), "plan": request_plan()[1],
                        "list": "every request, in order, with its status and normalisations, is in "
                                + rec["files"]["responses"]}
    write_manifest(dest, rec)


def write_manifest(dest, rec):
    with open(os.path.join(dest, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(rec, f, indent=1, ensure_ascii=False)
        f.write("\n")


def reclassify(dest):
    """Recompute the normalisations of every stored response; bodies and headers are untouched."""
    rec = json.load(open(os.path.join(dest, "manifest.json"), encoding="utf-8"))
    rf = rec["files"]["responses"]
    raw = open(os.path.join(dest, rf), "rb").read()
    resp = [json.loads(l) for l in (zstd.decompress(raw) if rf.endswith(".zstd") else raw).decode().splitlines() if l]
    bf = rec["files"]["bodies"]
    blob = open(os.path.join(dest, bf), "rb").read()
    blob = zstd.decompress(blob) if bf.endswith(".zstd") else blob
    counts = {}
    for e in resp:
        b = e["body"]
        if b["stored"] == "bodies":
            e["normalisations"] = classify(e["status"], blob[b["offset"]:b["offset"] + b["bytes"]], rec["incomplete"])
        for k in e["normalisations"]:
            counts[k] = counts.get(k, 0) + 1
    data = ("\n".join(json.dumps(e, ensure_ascii=False) for e in resp) + "\n").encode("utf-8")
    os.remove(os.path.join(dest, rf))
    rec["files"]["responses"] = write_maybe_compressed(dest, "responses.jsonl", data)
    rec["normalisations"]["applies"] = counts
    write_manifest(dest, rec)


def load_old(d):
    """Read a golden directory written by the first layout (bodies/<sha>.body[.zstd])."""
    rec = json.load(open(os.path.join(d, "manifest.json"), encoding="utf-8"))
    got, paths = {}, []
    for l in open(os.path.join(d, "responses.jsonl"), encoding="utf-8"):
        e = json.loads(l)
        data = open(os.path.join(d, e["body"]["file"]), "rb").read()
        if e["body"]["encoding"] == "zstd":
            data = zstd.decompress(data)
        assert hashlib.sha256(data).hexdigest() == e["body"]["sha256"]
        got[e["path"]] = (e["status"], data, e["headers"])
        paths.append(e["path"])
    for k in ("endpoints", "distinct_bodies", "normalisations", "responses"):
        rec.pop(k, None)
    return rec, got, paths


def scan(paths):
    p = subprocess.run([sys.executable, "-I", os.path.join(REPO, "fixtures", "capture", "scan.py"), *paths],
                       capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr).strip().splitlines()[-20:]


# ---------------------------------------------------------------------------

def capture(it):
    logdir = stage(it)
    t0 = time.monotonic()
    start(logdir)
    try:
        ok, listed_ms = wait_listed(len(it["entries"]), timeout=1800)
        paths = request_plan()[0](fetch)
        got = fetch(paths)
        lines = server_log()
    finally:
        docker("rm", "-f", NAME)
    os.makedirs(os.path.join(HERE, ".local", "server-logs"), exist_ok=True)
    with open(os.path.join(HERE, ".local", "server-logs", it["id"] + ".log"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    found, entries, other = parse_log(lines)
    apps = []
    st, body = got["/applications"][:2]
    if st == 200:
        apps = json.loads(body)
    incomplete = any(not a["completed"] for app in apps for a in app["attempts"])
    ui = {}
    for app in apps:
        for a in app["attempts"] or [{}]:
            base = "/applications/%s" % app["id"] + ("/%s" % a["attemptId"] if a.get("attemptId") else "")
            r = got.get(base + "/jobs")
            ui[base] = {"status": r[0] if r else None}
    listed_ids = [a["id"] for a in apps]
    loaded = bool(apps) and all(v["status"] == 200 for v in ui.values())
    rec = {
        "golden_version": 1,
        "input_id": it["id"], "family": it["family"], "refs": it["refs"], "aliases": it.get("aliases", []),
        "origin": it["origin"],
        "input_sha256": it["input_sha256"], "input_sha256_scheme": it["input_sha256_scheme"],
        "input_bytes": it["bytes"], "committed_input": it["committed_input"],
        "staged_log_directory": [{"name": e["name"], "kind": e["kind"], "source": e["source"],
                                  "renamed": e["name"] != os.path.basename(e["source"]),
                                  "files": e["files"]} for e in it["entries"]],
        "server": {"spark_version": SHS_VERSION, "image": IMAGE, "image_digest": image_digest(),
                   "settings": SHS_OPTS + " (all other settings default)", "container": {
                       "memory": MEMORY, "daemon_memory": DAEMON_MEMORY, "network": "none", "cpus": 2, "tz": "UTC",
                       "mount": "the staged log directory only, read-only"},
                   "request_headers": REQUEST_HEADERS, "volatile_headers": VOLATILE_HEADERS},
        "captured_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "load": {
            "loaded": loaded, "listed": bool(apps), "listed_app_ids": listed_ids,
            "listing_scan_finished": ok, "attempts_found_by_scan": found, "ms_to_listing": listed_ms,
            "entries": entries, "ui": ui,
            "server_warnings": other[:50],
        },
        "incomplete": incomplete,
        "wall_s": round(time.monotonic() - t0, 1),
    }
    store(it["committable"], it["id"], rec, got, paths)
    print("%-58s loaded=%-5s listed=%s responses=%5d %s %6.1fs" % (
        it["id"], loaded, ",".join(listed_ids) or "-", len(paths), rec["location"], rec["wall_s"]), flush=True)
    return rec


def store(committable, iid, rec, got, paths):
    dest = os.path.join(COMMITTED if committable else LOCAL, iid)
    other_dest = os.path.join(LOCAL if committable else COMMITTED, iid)
    if os.path.exists(other_dest):
        shutil.rmtree(other_dest)
    rec["location"] = "committed" if committable else "local"
    rec.pop("scan", None)
    write_golden(dest, rec, got, paths)
    if committable:
        code, out = scan([dest])
        if code != 0:
            rec["location"] = "local"
            rec["scan"] = {"passed": False, "report": out}
            local = os.path.join(LOCAL, iid)
            if os.path.exists(local):
                shutil.rmtree(local)
            shutil.move(dest, local)
            dest = local
        else:
            rec["scan"] = {"passed": True, "tool": "fixtures/capture/scan.py"}
        write_manifest(dest, rec)


SAFE_ERROR = re.compile(r"((?:[a-z][\w$]*\.)+[A-Z][\w$]*(?:Exception|Error))(?::\s*(\[[A-Z0-9_.]+\]))?")


def error_kind(rec):
    """A content-free summary of why the server did not load an input."""
    kinds = []
    for name, e in sorted(rec["load"]["entries"].items()):
        for err in e.get("errors", []):
            m = SAFE_ERROR.search(err.get("exception", ""))
            if m:
                kinds.append("%s: %s%s" % (err["where"], m.group(1), " " + m.group(2) if m.group(2) else ""))
            elif err["message"].startswith("Malformed line #"):
                kinds.append("%s: malformed line %s" % (err["where"], err["message"].split()[2].rstrip(":")))
    for base, u in sorted(rec["load"]["ui"].items()):
        if u["status"] != 200:
            kinds.append("ui: HTTP %s on /jobs" % u["status"])
    for w in rec["load"].get("server_warnings", []):
        m = SAFE_ERROR.search(w["message"] + " " + w.get("exception", ""))
        if w["logger"] == "HttpChannel" and m:
            kinds.append("ui: %s" % m.group(1))
    if not rec["load"]["listed"] and not kinds:
        kinds.append("listing: finished with no error, but no application was listed")
    return sorted(set(kinds))


def write_index():
    """Rebuild index.json from the golden directories present here. An input listed in the existing index
    whose golden directory is absent on this machine (for example a local golden captured elsewhere) keeps its
    entry, so a partial checkout never drops inputs from the committed index."""
    out = []
    for root in (COMMITTED, LOCAL):
        if not os.path.isdir(root):
            continue
        for d in sorted(os.listdir(root)):
            mf = os.path.join(root, d, "manifest.json")
            if not os.path.exists(mf) or d.startswith("rx-"):
                continue  # recaptures (REF-01) are kept out of the committed index
            rec = json.load(open(mf, encoding="utf-8"))
            L = rec["load"]
            local = rec["location"] == "local"
            out.append({
                "input_id": rec["input_id"], "family": rec["family"], "refs": rec["refs"],
                "input_sha256": rec["input_sha256"], "input_bytes": rec["input_bytes"],
                "location": rec["location"], "loaded": L["loaded"], "listed": L["listed"],
                "listed_apps": len(L["listed_app_ids"]) if local else L["listed_app_ids"],
                "incomplete": rec["incomplete"], "responses": rec["responses"],
                "normalisations": rec["normalisations"]["applies"],
                "not_loaded_because": error_kind(rec) if not L["loaded"] else [],
            })
    # Keep the records of inputs captured on another machine, whose goldens
    # are not here (goldens/.local/ is never committed), so a partial capture
    # never drops them; a record found here replaces its earlier version.
    path = os.path.join(COMMITTED, "index.json")
    if os.path.exists(path):
        seen = {r["input_id"] for r in out}
        with open(path, encoding="utf-8") as f:
            out += [r for r in json.load(f)["inputs"] if r["input_id"] not in seen]
    out.sort(key=lambda r: r["input_id"])
    idx = {"server": {"spark_version": SHS_VERSION, "image": IMAGE},
           "note": "Every input's load outcome. Local inputs' goldens are under goldens/.local/ and are never committed; "
                   "their errors are reduced to exception classes so no log content appears here.",
           "inputs": out}
    os.makedirs(COMMITTED, exist_ok=True)
    with open(os.path.join(COMMITTED, "index.json"), "w", encoding="utf-8") as f:
        json.dump(idx, f, indent=1)
        f.write("\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", choices=sorted(IMAGES), default="4.1.4",
                    help="History Server version; 3.5.10 serves the 3.5.10 inputs with the V09 request subset")
    ap.add_argument("--family", help="fx1, eval, fetched, synthetic, set, or recapture (the REF-01 recaptures in "
                                     "fixtures/.work/reproduce/, local only, with the V09 request subset)")
    ap.add_argument("--skip-done", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--index-only", action="store_true")
    ap.add_argument("--repack", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--reclassify", action="store_true",
                    help="recompute each response's normalisations after docs/shs-compatibility.md changes")
    ap.add_argument("ids", nargs="*")
    a = ap.parse_args()
    configure(a.image)
    if a.index_only:
        write_index()
        return
    if a.family == "recapture":
        global V09_ONLY
        V09_ONLY = True
        items, skipped = GI.all_inputs(recaptures=True)
    elif SHS_VERSION == "4.1.4":
        items, skipped = GI.all_inputs()
    else:
        tag = SHS_VERSION + "/"
        items, skipped = GI.all_inputs(want=lambda r: r.startswith(("fx1:" + tag, "case:" + tag)))
    items = [i for i in items if for_image(i)]
    if a.reclassify:
        for root in (COMMITTED, LOCAL):
            for iid in sorted(os.listdir(root)) if os.path.isdir(root) else []:
                if os.path.exists(os.path.join(root, iid, "manifest.json")):
                    reclassify(os.path.join(root, iid))
        write_index()
        return
    if a.repack:
        byid = {i["id"]: i for i in items}
        for root in (COMMITTED, LOCAL):
            for iid in sorted(os.listdir(root)) if os.path.isdir(root) else []:
                d = os.path.join(root, iid)
                if os.path.exists(os.path.join(d, "bodies")) and os.path.exists(os.path.join(d, "manifest.json")) and iid in byid:
                    rec, got, paths = load_old(d)
                    store(byid[iid]["committable"], iid, rec, got, paths)
                    print("repacked", iid, flush=True)
        write_index()
        return
    if a.family:
        items = [i for i in items if i["family"] == a.family]
    if a.ids:
        items = [i for i in items if any(fnmatch.fnmatch(i["id"], g) for g in a.ids)]
    if a.list:
        for i in items:
            print(i["id"], i["committable"])
        return
    os.makedirs(LOCAL, exist_ok=True)
    with open(os.path.join(HERE, ".local", "skipped.json"), "w") as f:
        json.dump(skipped, f, indent=1)
    try:
        for it in items:
            done = [os.path.join(r, it["id"], "manifest.json") for r in (COMMITTED, LOCAL)]
            if a.skip_done and any(os.path.exists(p) and json.load(open(p)).get("input_sha256") == it["input_sha256"]
                                   for p in done):
                continue
            capture(it)
            write_index()
    finally:
        docker("rm", "-f", NAME)
        write_index()


if __name__ == "__main__":
    main()
