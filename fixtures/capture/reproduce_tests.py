#!/usr/bin/env python3
"""Self-test for the capture reproduction check (slice 004 REF-01; research R46).

Runs offline on copies of committed FX1 captures; no container is started.
A committed case compared with an untouched copy of itself must pass every
check. Copies with a changed result row, a changed job outcome, a missing
segment, an altered decoded byte or a planted host name must each fail the
matching check. Timing-dependent event types must be excluded from the
event-type comparison, each with its reason, while any other extra event
still fails it. The abrupt cases compare only what they guarantee.

Usage:
    python3 -I fixtures/capture/reproduce_tests.py
"""

import json
import os
import shutil
import socket
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.dirname(HERE)
SPARK = os.path.join(FIXTURES, "spark")
sys.path.insert(0, HERE)

FAILS = []


def check(label, ok, detail=""):
    print("%s %s%s" % ("ok  " if ok else "FAIL", label, (": %s" % detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(label)


def copy_case(tmp, version, case, name):
    dest = os.path.join(tmp, name)
    shutil.copytree(os.path.join(SPARK, version, case), dest)
    return dest


def ref(version, case):
    return os.path.join(SPARK, version, case)


def results(rec):
    return {k: v["result"] for k, v in rec["checks"].items()}


def only_failed(rec, name):
    """The named check fails and the outcome is not_reproduced."""
    got = results(rec)
    return got.get(name) == "fail" and rec["outcome"] == "not_reproduced"


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def dump(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, sort_keys=True)
        f.write("\n")


def event_file(case_dir):
    m = load(os.path.join(case_dir, "MANIFEST.json"))
    return [f for f in m["files"] if f.get("kind") != "status-marker" and not f["path"].endswith(".crc")]


def rewrite_plain_events(case_dir, edit):
    """Apply edit(bytes) -> bytes to a single-file plain capture and update Spark's decoded digest to match,
    so only the event-type comparison sees the change."""
    import hashlib
    mpath = os.path.join(case_dir, "MANIFEST.json")
    m = load(mpath)
    entry = [f for f in m["files"] if "decoded_sha256" in f][0]
    path = os.path.join(case_dir, entry["path"])
    data = edit(open(path, "rb").read())
    with open(path, "wb") as f:
        f.write(data)
    entry["bytes"] = entry["decoded_bytes"] = len(data)
    entry["sha256"] = entry["decoded_sha256"] = hashlib.sha256(data).hexdigest()
    with open(mpath, "w", encoding="utf-8") as f:
        json.dump(m, f, indent=2)
        f.write("\n")


def main():
    try:
        import reproduce as R
    except ImportError as e:
        print("FAIL fixtures/capture/reproduce.py is importable: %s" % e)
        return 1

    # scan.py's needles come from this host. On a host whose user name or an
    # environment value also occurs in the committed captures (a CI runner's
    # user `runner` matches Spark's `TaskRunner`), the scan of an untouched copy
    # would fail for that reason alone. Such needles are found by scanning the
    # committed captures, named by kind (never by value), and left out of the
    # in-test scan; every other needle, the host name included, still applies.
    import contextlib
    import io
    import scan as S
    every = S.needles()
    colliding = set()
    for f in S.iter_files([SPARK]):
        data = open(f, "rb").read()
        blobs = [data]
        suffix = S.codec_suffix(os.path.basename(f))
        if suffix is not None:
            try:
                blobs.append(S.DECODERS[suffix](data)[0])
            except (S.DecodeError, IndexError):
                pass
        for b in blobs:
            colliding |= {n for n in every if n not in colliding and S.scan_bytes("committed", b, [n])}
    if colliding:
        print("note: scan needles that occur in the committed captures here, left out: %s" %
              ", ".join(sorted({k for k, _, _ in colliding})))
        real_needles = S.needles

        def check_scan(rec):
            S.needles = lambda: [n for n in real_needles() if n not in colliding]
            try:
                with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
                    rc = S.main([rec])
            finally:
                S.needles = real_needles
            if rc == 0:
                return "pass", None
            lines = [l for l in out.getvalue().splitlines() if l.startswith("scan: ")]
            return "fail", lines[-1] if lines else "scan exited %d" % rc
        R.check_scan = check_scan

    tmp = tempfile.mkdtemp(prefix="reproduce-tests-")
    try:
        # 1. An untouched copy of a committed case passes every check.
        for version, case in (("4.1.4", "plain"), ("4.1.4", "zstd-rolling"), ("3.5.10", "zstd"),
                              ("4.1.4", "abrupt-plain"), ("3.5.10", "abrupt-zstd-rolling")):
            same = copy_case(tmp, version, case, "same-%s-%s" % (version, case))
            rec = R.compare(ref(version, case), same, version, case)
            check("%s %s: an untouched copy reproduces" % (version, case),
                  rec["outcome"] == "reproduced" and all(v in ("pass", "not_applicable") for v in results(rec).values()),
                  rec["checks"])
            check("%s %s: rows, job_status, event_types, segments, decoded_digest and scan pass" % (version, case),
                  all(results(rec).get(k) == "pass" for k in
                      ("rows", "job_status", "event_types", "segments", "decoded_digest", "scan")), results(rec))

        # The record has data-model.md's fields, in order, and no host path.
        same = os.path.join(tmp, "same-4.1.4-plain")
        rec = R.compare(ref("4.1.4", "plain"), same, "4.1.4", "plain")
        check("record fields follow ReproductionRecord",
              list(rec) == ["version", "case", "image_digest", "captured_utc", "checks", "timing_dependent_types",
                            "outcome"], list(rec))
        check("checks are the six of REF-01",
              list(rec["checks"]) == ["rows", "job_status", "event_types", "segments", "decoded_digest", "scan"],
              list(rec["checks"]))
        m = load(os.path.join(same, "MANIFEST.json"))
        check("image_digest is the capture's own", rec["image_digest"] == m["image"]["digest"], rec["image_digest"])
        check("captured_utc is the capture's own", rec["captured_utc"] == m["captured_utc"], rec["captured_utc"])
        text = json.dumps(rec)
        check("the record holds no temporary or host path", tmp not in text and "/Users/" not in text
              and "/var/folders/" not in text, text[:200])

        # 2. A changed result row fails rows.
        d = copy_case(tmp, "4.1.4", "plain", "row")
        res = load(os.path.join(d, "expected", "results.json"))
        res["range-agg"][0][1] += 1
        dump(os.path.join(d, "expected", "results.json"), res)
        rec = R.compare(ref("4.1.4", "plain"), d, "4.1.4", "plain")
        check("a changed result row fails rows", only_failed(rec, "rows"), results(rec))
        check("a changed result row leaves event_types passing", results(rec)["event_types"] == "pass", results(rec))
        check("a failed check carries a reason", bool(rec["checks"]["rows"].get("reason")), rec["checks"]["rows"])

        # 3. A changed job outcome fails job_status.
        d = copy_case(tmp, "4.1.4", "plain", "job")
        js = load(os.path.join(d, "expected", "job-status.json"))
        js["groups"]["range-agg"][0]["status"] = "FAILED"
        dump(os.path.join(d, "expected", "job-status.json"), js)
        rec = R.compare(ref("4.1.4", "plain"), d, "4.1.4", "plain")
        check("a changed job outcome fails job_status", only_failed(rec, "job_status"), results(rec))

        # The driver's own outcome per job group, from MANIFEST.json, counts too.
        d = copy_case(tmp, "4.1.4", "plain", "group")
        mp = os.path.join(d, "MANIFEST.json")
        m = load(mp)
        for g in m["expected"]["job_groups"]:
            if g["group"] == "controlled-failure":
                g["status"] = "succeeded"
        with open(mp, "w", encoding="utf-8") as f:
            json.dump(m, f, indent=2)
        rec = R.compare(ref("4.1.4", "plain"), d, "4.1.4", "plain")
        check("a changed job-group outcome in the manifest fails job_status", only_failed(rec, "job_status"),
              results(rec))

        # The two overlapping jobs race for job IDs; swapping them is not a difference.
        d = copy_case(tmp, "4.1.4", "plain", "swap")
        js = load(os.path.join(d, "expected", "job-status.json"))
        g = js["groups"]
        g["overlap-a"], g["overlap-b"] = g["overlap-b"], g["overlap-a"]
        js["overlap"]["overlap-a"] = [1, 2]
        dump(os.path.join(d, "expected", "job-status.json"), js)
        rec = R.compare(ref("4.1.4", "plain"), d, "4.1.4", "plain")
        check("swapped overlap job IDs and moved overlap timestamps still pass job_status",
              results(rec)["job_status"] == "pass", rec["checks"]["job_status"])

        # 4. A missing segment fails segments.
        d = copy_case(tmp, "4.1.4", "zstd-rolling", "segment")
        segs = sorted(f["path"] for f in event_file(d))
        os.remove(os.path.join(d, segs[-1]))
        rec = R.compare(ref("4.1.4", "zstd-rolling"), d, "4.1.4", "zstd-rolling")
        check("a missing last segment fails segments", only_failed(rec, "segments"), results(rec))
        d = copy_case(tmp, "4.1.4", "zstd-rolling", "segment-mid")
        os.remove(os.path.join(d, segs[1]))
        rec = R.compare(ref("4.1.4", "zstd-rolling"), d, "4.1.4", "zstd-rolling")
        check("a missing middle segment fails segments", only_failed(rec, "segments"), results(rec))

        # 5. An altered decoded byte fails decoded_digest.
        from compression import zstd
        d = copy_case(tmp, "4.1.4", "zstd", "decoded")
        f = os.path.join(d, event_file(d)[0]["path"])
        raw = bytearray(zstd.decompress(open(f, "rb").read()))
        pos = raw.index(b'"Job ID":') + len(b'"Job ID":')
        raw[pos] = ord("7") if raw[pos] != ord("7") else ord("8")
        with open(f, "wb") as out:
            out.write(zstd.compress(bytes(raw)))
        rec = R.compare(ref("4.1.4", "zstd"), d, "4.1.4", "zstd")
        check("an altered decoded byte fails decoded_digest", only_failed(rec, "decoded_digest"), results(rec))
        d = copy_case(tmp, "3.5.10", "plain", "decoded-plain")
        f = os.path.join(d, event_file(d)[0]["path"])
        raw = bytearray(open(f, "rb").read())
        pos = raw.index(b'"Job ID":') + len(b'"Job ID":')
        raw[pos] = ord("7") if raw[pos] != ord("7") else ord("8")
        with open(f, "wb") as out:
            out.write(bytes(raw))
        rec = R.compare(ref("3.5.10", "plain"), d, "3.5.10", "plain")
        check("an altered byte in a plain log fails decoded_digest", only_failed(rec, "decoded_digest"), results(rec))

        # 6. A planted host name fails scan, and only scan.
        d = copy_case(tmp, "4.1.4", "plain", "host")
        rt = load(os.path.join(d, "expected", "runtime.json"))
        rt["planted"] = socket.gethostname()
        dump(os.path.join(d, "expected", "runtime.json"), rt)
        rec = R.compare(ref("4.1.4", "plain"), d, "4.1.4", "plain")
        check("a planted host name fails scan", only_failed(rec, "scan"), results(rec))
        check("a planted host name fails nothing else",
              all(v == "pass" for k, v in results(rec).items() if k != "scan"), results(rec))
        check("the scan reason names no host value", socket.gethostname().lower() not in
              json.dumps(rec).lower(), rec["checks"]["scan"])

        # 7. Timing-dependent event types are excluded, each with its reason.
        types = rec["timing_dependent_types"]
        check("timing-dependent types are listed with reasons",
              len(types) >= 3 and all(t.get("type") and t.get("reason") for t in types), types)
        names = {t["type"] for t in types}
        for t in ("SparkListenerExecutorMetricsUpdate", "SparkListenerBlockUpdated"):
            check("%s is excluded" % t, t in names, sorted(names))
        d = copy_case(tmp, "4.1.4", "plain", "timing")
        extra = b"".join(b'{"Event":"%s"}\n' % t.encode() for t in sorted(names) if t.startswith("SparkListener"))
        rewrite_plain_events(d, lambda b: b + extra)
        rec = R.compare(ref("4.1.4", "plain"), d, "4.1.4", "plain")
        check("extra timing-dependent events leave event_types passing",
              results(rec)["event_types"] == "pass" and rec["outcome"] == "reproduced", rec["checks"])
        d = copy_case(tmp, "4.1.4", "plain", "extra-job")
        rewrite_plain_events(d, lambda b: b + b'{"Event":"SparkListenerJobStart","Job ID":999}\n')
        rec = R.compare(ref("4.1.4", "plain"), d, "4.1.4", "plain")
        check("an extra job start fails event_types", only_failed(rec, "event_types"), results(rec))

        # 8. Abrupt cases: task events of the stage the kill interrupted vary; synced rows do not.
        d = copy_case(tmp, "4.1.4", "abrupt-plain", "abrupt-tasks")
        m = load(os.path.join(d, "MANIFEST.json"))
        done = set()
        lines = open(os.path.join(d, event_file(d)[0]["path"]), "rb").read().split(b"\n")
        started = []
        for line in lines:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e["Event"] == "SparkListenerStageCompleted":
                done.add(e["Stage Info"]["Stage ID"])
            if e["Event"] == "SparkListenerTaskStart":
                started.append(e["Stage ID"])
        live = [s for s in started if s not in done][-1]
        ins = b'{"Event":"SparkListenerTaskStart","Stage ID":%d,"Stage Attempt ID":0}\n' % live
        rewrite_plain_events(d, lambda b: ins + b)
        rec = R.compare(ref("4.1.4", "abrupt-plain"), d, "4.1.4", "abrupt-plain")
        check("abrupt: more task events of the interrupted stage still pass event_types",
              results(rec)["event_types"] == "pass", rec["checks"]["event_types"])
        check("abrupt: the interrupted stage's task events are listed as excluded",
              any("interrupt" in t["reason"] or "kill" in t["reason"] for t in rec["timing_dependent_types"]),
              rec["timing_dependent_types"])
        # A compressing writer may lose the interrupted job's start and stage submission in its unflushed
        # buffer; whether they reached the disk depends on the kill time, not on the workload.
        d = copy_case(tmp, "4.1.4", "abrupt-plain", "abrupt-job")
        ins = (b'{"Event":"SparkListenerJobStart","Job ID":9999,"Stage IDs":[9999]}\n'
               b'{"Event":"SparkListenerStageSubmitted","Stage Info":{"Stage ID":9999,"Stage Attempt ID":0}}\n')
        rewrite_plain_events(d, lambda b: ins + b)
        rec = R.compare(ref("4.1.4", "abrupt-plain"), d, "4.1.4", "abrupt-plain")
        check("abrupt: an extra start of a job that never ended still passes event_types",
              results(rec)["event_types"] == "pass", rec["checks"]["event_types"])
        check("abrupt: job starts and stage submissions of the interrupted job are listed as excluded",
              {"SparkListenerJobStart", "SparkListenerStageSubmitted"} <= {t["type"] for t in rec["timing_dependent_types"]},
              rec["timing_dependent_types"])
        d = copy_case(tmp, "4.1.4", "abrupt-plain", "abrupt-done")
        ins = (b'{"Event":"SparkListenerJobStart","Job ID":9999,"Stage IDs":[9999]}\n'
               b'{"Event":"SparkListenerJobEnd","Job ID":9999}\n')
        rewrite_plain_events(d, lambda b: ins + b)
        rec = R.compare(ref("4.1.4", "abrupt-plain"), d, "4.1.4", "abrupt-plain")
        check("abrupt: an extra job that ended still fails event_types", only_failed(rec, "event_types"),
              rec["checks"]["event_types"])
        d = copy_case(tmp, "4.1.4", "abrupt-plain", "abrupt-rows")
        p = os.path.join(d, "expected", "outcomes.jsonl")
        out = [json.loads(x) for x in open(p, encoding="utf-8")]
        for o in out:
            if o.get("event") == "finished" and o["group"] == "range-agg":
                o["row_count"] += 1
        with open(p, "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(o, sort_keys=True) + "\n" for o in out))
        rec = R.compare(ref("4.1.4", "abrupt-plain"), d, "4.1.4", "abrupt-plain")
        check("abrupt: a changed synced row count fails rows", only_failed(rec, "rows"), results(rec))
        d = copy_case(tmp, "4.1.4", "abrupt-plain", "abrupt-marker")
        mp = os.path.join(d, "MANIFEST.json")
        m = load(mp)
        m["layout"]["in_progress_marker"] = False
        with open(mp, "w", encoding="utf-8") as f:
            json.dump(m, f, indent=2)
        rec = R.compare(ref("4.1.4", "abrupt-plain"), d, "4.1.4", "abrupt-plain")
        check("abrupt: a missing in-progress marker fails segments", only_failed(rec, "segments"), results(rec))

        # 9. The case table comes from capture.sh, not a copy of it.
        cases = R.case_table()
        check("capture.sh's case list is read", "zstd-rolling" in cases["all"] and "abrupt-plain" in cases["all"],
              cases)
        check("rolling minimum segments are read from capture.sh",
              cases["min_segments"].get("zstd-rolling") == 3 and cases["min_segments"].get("abrupt-zstd-rolling") == 2,
              cases["min_segments"])

        # 10. The file writer replaces a case's record and keeps the others.
        out = os.path.join(tmp, "reproduction.json")
        good = R.compare(ref("4.1.4", "plain"), same, "4.1.4", "plain")
        bad = dict(rec, version="3.5.10", case="plain")
        R.write_records(out, [good, bad])
        R.write_records(out, [dict(rec, version="4.1.4", case="plain", outcome="reproduced")])
        doc = load(out)
        keys = [(r["version"], r["case"], r["outcome"]) for r in doc["records"]]
        check("write_records replaces by version and case, sorted, and never marks a failed check reproduced",
              keys == [("3.5.10", "plain", "not_reproduced"), ("4.1.4", "plain", "not_reproduced")], keys)
        R.write_records(out, [good])
        keys = [(r["version"], r["case"], r["outcome"]) for r in load(out)["records"]]
        check("a passing record replaces a failing one",
              keys == [("3.5.10", "plain", "not_reproduced"), ("4.1.4", "plain", "reproduced")], keys)
        check("the file names its format", load(out).get("format") == 1, list(load(out)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("reproduce_tests: %d failure(s)" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
