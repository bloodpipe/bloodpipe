#!/usr/bin/env python3
"""`bloodpipe api` on slice 002's input forms (task T061; spec SHS-04 to
SHS-09, LIM-05, INV-01; story 10 scenarios 2 and 3).

Oracles: the fixed messages of specs/002-rolling-and-compressed/contracts/
registry.md and 001b's, the History Server goldens under goldens/shs-4.1.4/
(through goldens/check.py's comparison), and, for `/logs`, the files on disk.
Nothing expected comes from Bloodpipe.

- Each HISTORY_SERVER_CANNOT_LOAD cause: nothing on stdout, exit 3, the cause's
  message on stderr.
- SHS-09: a compressed file without a Spark codec suffix (none, or .zst) and
  a rolling directory without the eventlog_v2_ prefix are answered as the
  History Server answers them under their written names: an empty
  application list (its goldens list nothing).
- CORRUPT_STREAM for damaged Zstandard (damaged gzip keeps the gzip cause,
  mapped before any line is read); a truncated middle
  Zstandard segment answered from its decoded bytes, the next file replayed.
- A stray file and a sub-directory in FX1's rolling directory are ignored:
  every answer equals the capture's golden.
- A symbolic link refuses with UNSAFE_DIRECTORY_ENTRY; a directory holding one
  plain log with UNSUPPORTED_LAYOUT; 10,001 one-line segments with
  RESOURCE_LIMIT, exit 6, no stdout byte and no scratch left.
- `/logs` on FX1's 4.1.4 zstd-rolling capture holds the folder entry, every
  segment and the status file with stored bytes and no `.crc`.
- No stderr line carries a value of the input.

Usage:
    python3 -I tests/api/test_sets.py
"""

import io
import json
import os
import shutil
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "limits"))
import lib  # noqa: E402
import test_inventory_limits as inv  # noqa: E402

VECTORS = os.path.join(lib.ROOT, "oracle", "vectors")
SPARK = os.path.join(lib.ROOT, "fixtures", "spark", "4.1.4")
HSCL = b"bloodpipe: HISTORY_SERVER_CANNOT_LOAD: The Spark History Server cannot list this log: "
CAUSE_INDEX = HSCL + b"its rolling segments are not numbered consecutively.\n"
CAUSE_STATUS = HSCL + b"the rolling directory does not hold exactly one status file.\n"
CAUSE_NO_START = HSCL + b"it has no application start event.\n"
CAUSE_GZIP = HSCL + b"it has no gzip codec.\n"
CAUSE_DBC = HSCL + b"it does not read Databricks rollover parts.\n"
CORRUPT = b"bloodpipe: CORRUPT_STREAM: The compressed event data is damaged; no answer was given.\n"


def vector(name):
    with open(os.path.join(VECTORS, name, "expected.json"), encoding="utf-8") as f:
        spec = json.load(f)
    return os.path.join(VECTORS, name, spec.get("events", "events.jsonl"))


def set_case(case_id):
    out = os.path.join(lib.OUT, "set-cases", case_id)
    if not os.path.isdir(out):
        subprocess.run([sys.executable, "-I", os.path.join(HERE, "make_set_cases.py"), case_id], check=True,
                       stdout=subprocess.DEVNULL)
    names = os.listdir(out)
    return os.path.join(out, names[0])


def capture(case):
    d = os.path.join(SPARK, case, "events")
    return os.path.join(d, sorted(os.listdir(d))[0])


def main():
    lib.binary()
    failures = []
    stderr_seen = []

    def expect(cond, what):
        if not cond:
            failures.append(what)

    def api(path, endpoint="/applications", env=None):
        r = lib.api([path, endpoint], env=env)
        stderr_seen.append((path, r.err))
        return r

    # SHS-05: each cause, from the oracle vectors and the set cases.
    refusals = [
        ("middle gap", vector("rolling-gap"), CAUSE_INDEX),
        ("middle gap (set case)", set_case("set-zstd-middle-gap"), CAUSE_INDEX),
        ("repeated index in the read files", vector("rolling-duplicate"), CAUSE_INDEX),
        ("repeated index (set case)", set_case("set-plain-repeated-index"), CAUSE_INDEX),
        ("no status file", vector("rolling-no-status"), CAUSE_STATUS),
        ("two status files", vector("rolling-two-status"), CAUSE_STATUS),
        ("no event file", vector("rolling-status-only"), CAUSE_NO_START),
        ("gzip", vector("gzip-b"), CAUSE_GZIP),
        ("gzip (set case)", set_case("set-plain-gzip"), CAUSE_GZIP),
        ("Databricks rollover", vector("dbc-rollover"), CAUSE_DBC),
        ("Databricks rollover (set case)", set_case("set-dbc-rollover"), CAUSE_DBC),
        # Spark reads a leading gap; segment 1 held the application start.
        ("leading gap", set_case("set-plain-leading-gap"), CAUSE_NO_START),
    ]
    for label, path, want in refusals:
        r = api(path)
        expect((r.code, r.out, r.err) == (3, b"", want), "%s: %r" % (label, r))

    # SHS-09: answered as the History Server answers the written names.
    for label, path in (("zstd without a suffix", vector("zstd-unsuffixed")), ("zstd named .zst", vector("zstd-zst")),
                        ("zstd without a suffix (set case)", set_case("set-zstd-no-suffix")),
                        ("zstd named .zst (set case)", set_case("set-zstd-zst")),
                        ("renamed rolling directory", set_case("set-plain-renamed-dir")),
                        ("renamed Zstandard rolling directory", set_case("set-zstd-renamed-dir"))):
        # The oracle vectors' 1970 timestamps fall before /applications'
        # default minDate, so only the set cases' listing is informative.
        if "set case" in label or "renamed" in label:
            r = api(path)
            expect((r.code, r.out.strip(), r.err) == (0, b"[ ]", b""), "%s lists nothing: %r" % (label, r))
        r = api(path, "/applications/app-synthetic-0001/jobs")
        expect(r.code == 2 and b"no such app" in r.out, "%s: an application endpoint is 404: %r" % (label, r))

    # SHS-06: codec damage refuses; a truncated middle segment is read on.
    for label, name in (("damaged Zstandard", "zstd-corrupt-early"), ("damaged Zstandard late", "zstd-corrupt-late")):
        r = api(vector(name))
        expect((r.code, r.out, r.err) == (3, b"", CORRUPT), "%s: %r" % (label, r))
    # gzip content is mapped before any line is read, so a damaged gzip stream
    # is refused with the gzip cause, which the History Server would meet first.
    r = api(vector("gzip-crc"))
    expect((r.code, r.out, r.err) == (3, b"", CAUSE_GZIP), "damaged gzip: %r" % (r,))
    cut = vector("zstd-rolling-cut-middle")
    whole = vector("zstd-rolling")
    r_cut, r_whole = api(cut), api(whole)
    expect(r_cut.code == 0 and r_whole.code == 0, "a truncated middle segment is answered: %r %r" % (r_cut, r_whole))
    apps = json.loads(r_cut.out) if r_cut.code == 0 else []
    if apps:
        app = apps[0]["id"]
        jobs_cut = json.loads(api(cut, "/applications/%s/jobs" % app).out or b"[]")
        jobs_whole = json.loads(api(whole, "/applications/%s/jobs" % app).out or b"[]")
        expect(len(jobs_cut) > 0 and {j["jobId"] for j in jobs_cut} <= {j["jobId"] for j in jobs_whole},
               "after a truncated middle segment, later files are replayed: %d of %d jobs" % (len(jobs_cut), len(jobs_whole)))
        expect(jobs_whole and max(j["jobId"] for j in jobs_whole) in {j["jobId"] for j in jobs_cut},
               "the last file's jobs are present after the cut")

    # SHS-07: a stray file and a sub-directory are ignored; answers equal the golden.
    def with_extras(man, logdir, log):
        work = os.path.join(lib.OUT, "api-sets", "stray", man["input_id"])
        shutil.rmtree(work, ignore_errors=True)
        shutil.copytree(logdir, work)
        target = os.path.join(work, os.path.basename(log))
        with open(os.path.join(target, "notes.txt"), "wb") as f:
            f.write(b"not an event file\n")
        os.makedirs(os.path.join(target, "extra"))
        return work, target

    outcomes, skipped = lib.compare_goldens(lib.binary() + " api {log} {endpoint}", ["fx1-4.1.4-plain-rolling"],
                                            stage_hook=with_extras)
    expect(not skipped and outcomes, "the plain-rolling golden is present: %r" % (skipped,))
    # /logs is the exception: Spark's rolling reader zips every file its
    # listing returns (Hadoop's local file system hides only .crc files), so
    # the stray file belongs there and the clean golden is not its oracle.
    bad = [(o.path, f) for o, f in lib.summarise(outcomes)["failures"] if not o.path.endswith("/logs")]
    expect(not bad, "a stray file and a sub-directory change an answer: %r" % bad[:3])
    stray = os.path.join(lib.OUT, "api-sets", "stray", "fx1-4.1.4-plain-rolling")
    stray_set = os.path.join(stray, os.listdir(stray)[0])
    r = api(stray_set, "/applications/%s/logs" % os.path.basename(stray_set)[len("eventlog_v2_"):])
    with zipfile.ZipFile(io.BytesIO(r.out)) as z:
        members = [i.filename for i in z.infolist()]
    folder = os.path.basename(stray_set) + "/"
    expect(folder + "notes.txt" in members and not any(m.startswith(folder + "extra") for m in members),
           "/logs holds the stray file and no sub-directory: %r" % members)

    # SHS-08 and INV-01: the layer's refusals.
    work = os.path.join(lib.OUT, "api-sets")
    os.makedirs(work, exist_ok=True)
    linked = os.path.join(work, "eventlog_v2_app-link")
    shutil.rmtree(linked, ignore_errors=True)
    shutil.copytree(vector("rolling-b3"), linked)
    os.symlink(os.path.join(linked, sorted(n for n in os.listdir(linked) if n.startswith("events_"))[0]),
               os.path.join(linked, "events_9_link"))
    r = api(linked)
    expect((r.code, r.out) == (3, b"") and r.err.startswith(b"bloodpipe: UNSAFE_DIRECTORY_ENTRY: "), "symlink: %r" % (r,))
    plain_dir = os.path.join(work, "plain-dir")
    shutil.rmtree(plain_dir, ignore_errors=True)
    os.makedirs(plain_dir)
    shutil.copy(vector("baseline-b"), os.path.join(plain_dir, "events.jsonl"))
    r = api(plain_dir)
    expect((r.code, r.out) == (3, b"") and r.err.startswith(b"bloodpipe: UNSUPPORTED_LAYOUT: "), "one plain log in a directory: %r" % (r,))

    # LIM-05: 10,001 one-line segments, per input.
    big = os.path.join(work, "eventlog_v2_app-limits")
    shutil.rmtree(big, ignore_errors=True)
    inv.make_set(big, 10001)
    tmp = os.path.join(work, "tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    r = api(big, env=lib.base_env({"TMPDIR": tmp}))
    expect((r.code, r.out) == (6, b"") and r.err.startswith(b"bloodpipe: RESOURCE_LIMIT: "), "10,001 segments: %r" % (r,))
    expect([n for n in os.listdir(tmp) if n.startswith("bloodpipe-")] == [], "no scratch left after RESOURCE_LIMIT")
    shutil.rmtree(big, ignore_errors=True)

    # SHS-04: /logs on a rolling set.
    rolling = capture("zstd-rolling")
    app = os.path.basename(rolling)[len("eventlog_v2_"):]
    r = api(rolling, "/applications/%s/logs" % app)
    expect(r.code == 0 and r.out.startswith(b"PK\x03\x04"), "/logs answers a ZIP: %r" % (r.code,))
    if r.code == 0:
        with zipfile.ZipFile(io.BytesIO(r.out)) as z:
            infos = z.infolist()
            folder = os.path.basename(rolling) + "/"
            names = [i.filename for i in infos]
            files = sorted(n for n in os.listdir(rolling) if not (n.startswith(".") and n.endswith(".crc")))
            expect(names[0] == folder and infos[0].is_dir(), "/logs starts with the folder entry: %r" % names[:2])
            expect(sorted(names[1:]) == [folder + n for n in files], "/logs members: %r" % names)
            expect(all(i.compress_type == zipfile.ZIP_STORED for i in infos), "/logs members are stored")
            for n in files:
                with open(os.path.join(rolling, n), "rb") as f:
                    expect(z.read(folder + n) == f.read(), "/logs member %s holds the stored bytes" % n)

    # SHS-04 and SHS-10: a set at a ZIP's root takes the archive's name,
    # without .zip, as its folder.
    src = vector("rolling-b3")
    root_zip = os.path.join(work, "eventlog_v2_app-synthetic-0001.zip")
    with zipfile.ZipFile(root_zip, "w", zipfile.ZIP_DEFLATED) as z:
        for n in sorted(os.listdir(src)):
            z.write(os.path.join(src, n), n)
    r = api(root_zip, "/applications/app-synthetic-0001/logs")
    expect(r.code == 0, "/logs of a set at a ZIP's root: %r" % (r.code,))
    if r.code == 0:
        with zipfile.ZipFile(io.BytesIO(r.out)) as z:
            names = [i.filename for i in z.infolist()]
            folder = "eventlog_v2_app-synthetic-0001/"
            expect(names[0] == folder and sorted(names[1:]) == [folder + n for n in sorted(os.listdir(src))],
                   "root ZIP /logs members: %r" % names)
            for n in os.listdir(src):
                with open(os.path.join(src, n), "rb") as f:
                    expect(z.read(folder + n) == f.read(), "root ZIP /logs member %s holds the file's bytes" % n)

    # PRV-04: no stderr line carries a value of the input.
    for path, err in stderr_seen:
        for token in (os.path.basename(path).encode(), b"app-synthetic-0001", b"local-17985"):
            expect(token not in err, "stderr for %s names %r" % (os.path.basename(path), token))

    for f in failures:
        print("FAIL " + f)
    print("test_sets: %d failures" % len(failures))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
