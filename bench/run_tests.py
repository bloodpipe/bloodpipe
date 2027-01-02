#!/usr/bin/env python3
"""Self-test for bench/run.py's native History Server arm and format-2 results (slice 004 T011, T013, T014).

Runs `run.py shs --native` against bench/stub_shs.py, a loopback stub that
answers Q01 to Q10 from a small expected.json, through a test lock whose
command starts the stub. Checks: fresh SPARK_CONF_DIR, history, local and
store directories with the pinned properties per run; timings for listed,
first answer and all answers; warm passes; peak RSS from /usr/bin/time and
from process-group samples; a failure kept with a scrubbed log tail and
excluded; an in-memory failure followed by the disk configuration;
`non_loopback_listener` stopping the run with only addresses and ports
recorded; scrub() on every private value; format 2 (host record and match,
lock digest, session, per-repetition idle record and state); a host
mismatch failing the repetition; --resume skipping completed repetitions;
and hard-link staging refusing a cross-volume link. No network, no JVM.

Usage:
    python3 -I bench/run_tests.py
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
RUN = os.path.join(HERE, "run.py")
STUB = os.path.join(HERE, "stub_shs.py")
sys.path.insert(0, HERE)

FAILS = []


def check(cond, msg):
    if not cond:
        FAILS.append(msg)


EXP = {
    "app_id": "app-20270101000000-0000", "spark_version": "4.1.4", "executors": 3,
    "jobs": [{"job_id": 0, "status": "SUCCEEDED"}, {"job_id": 1, "status": "FAILED"}],
    "stages": [
        {"stage_id": 0, "attempt_id": 0, "status": "COMPLETE", "num_tasks": 4, "complete": 4, "failed": 1, "killed": 0,
         "terminal_attempts": 5, "executor_run_ms": 100, "shuffle_write_bytes": 10, "shuffle_read_bytes": 0,
         "memory_spill_bytes": 0, "disk_spill_bytes": 0},
        {"stage_id": 1, "attempt_id": 0, "status": "FAILED", "num_tasks": 2, "complete": 1, "failed": 1, "killed": 0,
         "terminal_attempts": 2, "executor_run_ms": 50, "shuffle_write_bytes": 0, "shuffle_read_bytes": 10,
         "memory_spill_bytes": 0, "disk_spill_bytes": 0}],
    "sql_executions": 1, "totals": {"terminal_attempts": 7, "complete": 5, "failed": 2, "killed": 0, "speculative": 0,
                                     "jobs": 2, "failed_jobs": 1, "stage_attempts": 2}, "largest_stage_attempt": {"stage_id": 0, "attempt_id": 0},
}


class Env:
    def __init__(self, tmp):
        self.tmp = tmp
        self.out = os.path.join(tmp, "out")
        for c in ("tiny-over", "tiny2"):
            self.make_case(c)
        self.make_case("tiny")
        self.host_pin = os.path.join(tmp, "host.json")
        import host
        host.write_pin(self.host_pin, host.collect())
        self.spark = os.path.join(tmp, "spark")
        self.java = os.path.join(tmp, "jdk")
        os.makedirs(self.spark)
        os.makedirs(os.path.join(self.java, "bin"))

    def make_case(self, name):
        case = os.path.join(self.out, "gen", name)
        os.makedirs(os.path.join(case, "plain"))
        log = os.path.join(case, "plain", EXP["app_id"])
        # A real, complete log (the oracle's baseline-b), so the reference reducer can judge a capture of it;
        # the stubs answer from EXP, not from the content.
        shutil.copy(os.path.join(REPO, "oracle", "vectors", "baseline-b", "events.jsonl"), log)
        data = open(log, "rb").read()
        self.exp_path = os.path.join(case, "expected.json")
        json.dump(EXP, open(self.exp_path, "w"))
        json.dump({"case": name, "app_id": EXP["app_id"], "generator_version": 1, "seed": 1,
                   "counts": {"terminal_attempts": 7, "stage_attempts": 2, "decoded_bytes": len(data),
                              "decoded_sha256": hashlib.sha256(data).hexdigest()},
                   "outputs": [{"variant": "plain", "files": [{"path": log, "bytes": len(data),
                                                               "sha256": hashlib.sha256(data).hexdigest()}]}]},
                  open(os.path.join(case, "manifest.json"), "w"))

    def lock(self, mode):
        path = os.path.join(self.tmp, "lock-%s.json" % mode)
        argv = [sys.executable, "-I", STUB, "--expected", self.exp_path, "--mode", mode, "-Xmx2g"]
        json.dump({"format": 1, "spark": {}, "jdk": {}, "command": {"mac-aarch64": argv, "linux-x64": argv},
                   "config": {"environment": {"SPARK_DAEMON_MEMORY": "2g"},
                              "properties": {"spark.history.fs.update.interval": "1s",
                                             "spark.history.retainedApplications": "50",
                                             "spark.history.fs.cleaner.enabled": "false"}},
                   "references": {}}, open(path, "w"))
        return path

    def run(self, *args, mode="ok", extra_env=None):
        env = dict(os.environ, BLOODPIPE_BENCH_OUT=self.out, BLOODPIPE_HOST_PIN=self.host_pin,
                   BLOODPIPE_SPARK_HOME=self.spark, BLOODPIPE_JAVA_HOME=self.java)
        env.update(extra_env or {})
        argv = [sys.executable, "-I", RUN, "shs", "tiny", "--native", "--lock", self.lock(mode), "--rehearsal",
                "--timeout", "30", "--warm-passes", "2"] + list(args)
        return subprocess.run(argv, capture_output=True, text=True, env=env, timeout=600)

    def stub(self, mode, build="blood build --release -o bloodpipe"):
        """A stub binary for MODE and its provenance record."""
        d = os.path.join(self.tmp, "bin-%s-%d" % (mode, abs(hash(build)) % 1000))
        os.makedirs(d, exist_ok=True)
        b = os.path.join(d, "bloodpipe")
        with open(b, "w") as f:
            f.write("#!/bin/sh\nexec %s -I %s %s \"$@\"\n" % (sys.executable, os.path.join(HERE, "stub_bloodpipe.py"), mode))
        os.chmod(b, 0o755)
        rec = os.path.join(d, "binary.json")
        p = subprocess.run([sys.executable, "-I", RUN, "provenance", "--bin", b, "--build-command", build, "--out", rec],
                           capture_output=True, text=True)
        return b, rec, p

    def bp(self, case, mode, binary, record, *args):
        env = dict(os.environ, BLOODPIPE_BENCH_OUT=self.out, BLOODPIPE_HOST_PIN=self.host_pin)
        argv = [sys.executable, "-I", RUN, "bloodpipe", case, "--mode", mode, "--bin", binary, "--binary-record", record,
                "--rehearsal", "--timeout", "60"] + list(args)
        return subprocess.run(argv, capture_output=True, text=True, env=env, timeout=600)

    def results(self):
        runs = os.path.join(self.out, "runs")
        out = []
        for d in sorted(os.listdir(runs)) if os.path.isdir(runs) else []:
            p = os.path.join(runs, d, "results.json")
            if os.path.exists(p):
                out.append((d, json.load(open(p))))
        # Run directories are stamped to the second; order by each file's own start time.
        return sorted(out, key=lambda x: x[1].get("started_utc", ""))


def bloodpipe_arms(e):
    """T031: provenance, api order and validation, analyse, the over-ceiling case, SC-03 and diff."""
    shutil.rmtree(os.path.join(e.out, "runs"), ignore_errors=True)
    os.makedirs(os.path.join(e.out, "answers"), exist_ok=True)
    import run as harness
    canon = {}
    stub_bodies = __import__("stub_shs").bodies(EXP, "ok")
    for qid, _, path in harness.queries(EXP):
        canon[qid] = harness.canonical(json.dumps(stub_bodies["/api/v1" + path.split("?")[0]]))
    for case in ("tiny", "tiny2", "tiny-over"):
        harness.OUT = e.out
        harness.save_reference(case, "plain", EXP, canon)

    b, rec, p = e.stub("ok", build="blood build --dev -o bloodpipe")
    check(p.returncode == 0, "provenance writes a record for any build: %s" % p.stderr[-300:])
    p = e.bp("tiny", "analyse", b, rec, "--reps", "0")
    check(p.returncode != 0 and "release" in (p.stderr + p.stdout).lower() and not e.results(),
          "a non-release build must be refused: %d %s" % (p.returncode, p.stderr[-300:]))
    b, rec, p = e.stub("ok", build="blood --frozen build --release -o bench/.out/bin/bloodpipe")
    p = e.bp("tiny", "analyse", b, rec, "--reps", "0")
    check(p.returncode == 0, "blood --frozen build --release is a release build: %s" % p.stderr[-300:])
    shutil.rmtree(os.path.join(e.out, "runs"), ignore_errors=True)
    b, rec, p = e.stub("ok")
    other, _, _ = e.stub("wrong")
    p = e.bp("tiny", "analyse", other, rec, "--reps", "0")
    check(p.returncode != 0 and "sha-256" in (p.stderr + p.stdout).lower() and not e.results(),
          "a binary that is not the recorded one must be refused: %s" % p.stderr[-300:])

    def last():
        r = e.results()
        return r[-1][1] if r else {}

    p = e.bp("tiny", "analyse", b, rec, "--reps", "2")
    r = last()
    check(p.returncode == 0 and r.get("format") == 2 and r.get("arm") == "bloodpipe-analyse",
          "analyse cell: %d %r %s" % (p.returncode, r.get("arm"), p.stdout[-400:]))
    reps = r.get("repetitions") or []
    check([x.get("state") for x in reps] == ["validated"] * 3, "analyse states: %r" % [(x.get("state"), x.get(
        "validation_errors")) for x in reps])
    check(all(x.get("idle", {}).get("session") == "rehearsal" for x in reps), "analyse idle records")
    check(all((x.get("peak_rss_bytes") or 0) > 4 * 2**20 and isinstance(x.get("wall_ms"), float) for x in reps),
          "analyse wall time and peak RSS")
    bi = r.get("binary") or {}
    check(len(bi.get("sha256", "")) == 64 and "--release" in bi.get("build_command", "") and "commit" in bi and
          not os.path.isabs(bi.get("path", "/")), "binary provenance: %r" % bi)
    check(len({x.get("output_sha256") for x in reps}) == 1, "identical outputs")

    p = e.bp("tiny", "analyse", other, e.stub("wrong")[1], "--reps", "0")
    check((last().get("repetitions") or [{}])[0].get("state") == "failed_validation", "a wrong analyse fails validation")

    fb, frec, _ = e.stub("flaky")
    p = e.bp("tiny", "analyse", fb, frec, "--reps", "2")
    states = [x.get("state") for x in last().get("repetitions") or []]
    check(p.returncode != 0 and states[0] == "validated" and states[1:] == ["failed_validation"] * 2 and
          all(x.get("reason") == "output_differs" for x in last()["repetitions"][1:]),
          "SC-03: an output differing across repetitions fails the cell: %r" % states)

    p = e.bp("tiny", "api", b, rec, "--reps", "1")
    r = last()
    reps = r.get("repetitions") or []
    check(p.returncode == 0 and r.get("arm") == "bloodpipe-api" and [x.get("state") for x in reps] == ["validated"] * 2,
          "api cell: %d %r" % (p.returncode, [(x.get("state"), x.get("validation_errors")) for x in reps]))
    for x in reps:
        order = x.get("query_order") or []
        check(order[:1] == ["Q04"] and sorted(order) == ["Q%02d" % i for i in range(1, 11)], "api order: %r" % order)
        qs = x.get("queries") or {}
        check(x.get("peak_rss_bytes") == max((q.get("peak_rss_bytes") or 0) for q in qs.values()),
              "api peak is the largest of its ten processes")
        check(x.get("wall_ms") == qs.get("Q04", {}).get("wall_ms"), "api wall_ms is Q04's")

    lb, lrec, _ = e.stub("limit")
    p = e.bp("tiny-over", "analyse", lb, lrec, "--reps", "0")
    x = (last().get("repetitions") or [{}])[0]
    check(x.get("state") == "validated" and x.get("exit") == 6 and x.get("scratch_left_bytes") == 0,
          "the over-ceiling case validates on exit 6 with RESOURCE_LIMIT: %r" % {k: x.get(k) for k in (
              "state", "exit", "validation_errors")})
    db, drec, _ = e.stub("limit-dirty")
    p = e.bp("tiny-over", "analyse", db, drec, "--reps", "0")
    x = (last().get("repetitions") or [{}])[0]
    check(x.get("state") == "failed_validation", "scratch left behind fails the over-ceiling case: %r" % x.get("state"))
    p = e.bp("tiny-over", "analyse", b, rec, "--reps", "0")
    check((last().get("repetitions") or [{}])[0].get("state") == "failed_validation",
          "completing the over-ceiling case is a failure")
    lb2, lrec2, _ = e.stub("limit")
    p = e.bp("tiny", "analyse", lb2, lrec2, "--reps", "0")
    check((last().get("repetitions") or [{}])[0].get("state") == "failed_validation", "exit 6 on a normal case fails")
    cb, crec, _ = e.stub("crash")
    p = e.bp("tiny", "analyse", cb, crec, "--reps", "0")
    check((last().get("repetitions") or [{}])[0].get("state") in ("failed", "failed_validation"), "a crash fails")

    env = dict(os.environ, BLOODPIPE_BENCH_OUT=e.out, BLOODPIPE_HOST_PIN=e.host_pin)
    log = os.path.join(e.out, "gen", "tiny", "plain", EXP["app_id"])
    p = subprocess.run([sys.executable, "-I", RUN, "capture", log, "--name", "tiny-capture", "--bin", b,
                        "--binary-record", rec, "--reps", "2", "--rehearsal"], capture_output=True, text=True, env=env)
    r = last()
    check(p.returncode == 0 and r.get("arm") == "bloodpipe-analyse" and r.get("case") == "tiny-capture" and
          r.get("variant") == "capture" and [x.get("state") for x in r.get("repetitions") or []] == ["validated"] * 3,
          "a real capture through analyse: %d %s" % (p.returncode, p.stderr[-300:]))
    check((r.get("log") or {}).get("decoded_bytes") == os.path.getsize(log), "the capture's decoded size is recorded")

    # A capture's analyse is checked against the status the reference reducer gives the same file
    # (oracle/reduce.py), not against complete: a compacted or cut capture is rightly partial.
    cut = os.path.join(e.out, "cut-capture", EXP["app_id"])
    os.makedirs(os.path.dirname(cut), exist_ok=True)
    data = open(log, "rb").read()
    open(cut, "wb").write(data[:len(data) - 40])
    pb, prec, _ = e.stub("partial")
    p = subprocess.run([sys.executable, "-I", RUN, "capture", cut, "--name", "cut-capture", "--bin", pb,
                        "--binary-record", prec, "--reps", "0", "--rehearsal"], capture_output=True, text=True, env=env)
    r = last()
    check([x.get("state") for x in r.get("repetitions") or []] == ["validated"] and
          (r.get("log") or {}).get("expected_status") == "partial",
          "a partial capture that the reducer also finds partial validates: %r %s" % (
              [(x.get("state"), x.get("validation_errors")) for x in r.get("repetitions") or []], p.stderr[-300:]))
    p = subprocess.run([sys.executable, "-I", RUN, "capture", cut, "--name", "cut-capture-complete", "--bin", b,
                        "--binary-record", rec, "--reps", "0", "--rehearsal"], capture_output=True, text=True, env=env)
    check([x.get("state") for x in last().get("repetitions") or []] == ["failed_validation"],
          "a complete report of a capture the reducer finds partial fails validation")

    # An api capture's exit code stands for an HTTP status as goldens/check.py's spec001 map says.
    import run as R
    check(R.api_answer_status(2, 404) == 404 and R.api_answer_status(2, 400) == 400, "exit 2 stands for 400 or 404")
    check(R.api_answer_status(0, 200) == 200 and R.api_answer_status(3, 503) == 503, "exit 0 is 2xx, exit 3 is 500 or 503")
    check(R.api_answer_status(0, 404) == "exit 0" and R.api_answer_status(2, 200) == "exit 2",
          "an exit code that stands for another status is a difference")

    # The stopping rule (R53, as revised): a cell with no verdict, whose median is published, runs all 10;
    # a small capture well inside its 500 ms budget stops at 5 with the budget decided; each records why.
    p = e.bp("tiny", "analyse", b, rec, "--reps", "10")
    r = last()
    st = r.get("stopping") or {}
    check(len([x for x in r.get("repetitions") or [] if x.get("kind") == "warm"]) == 10 and st.get("warm_used") == 10 and
          "maximum" in st.get("reason", "") and st.get("rule") == "R53 v1",
          "a cell with no verdict runs 10 and says why: %r" % st)
    p = subprocess.run([sys.executable, "-I", RUN, "capture", log, "--name", "tiny-capture-2", "--bin", b,
                        "--binary-record", rec, "--reps", "10", "--rehearsal"], capture_output=True, text=True, env=env)
    st = last().get("stopping") or {}
    check(st.get("warm_used") == 5 and "budget_time pass" in st.get("reason", ""),
          "a small capture well inside 500 ms stops at 5 with its budget decided: %r" % st.get("reason"))

    p = e.bp("tiny", "diff", b, rec, "--candidate", "tiny2", "--reps", "0")
    r = last()
    x = (r.get("repetitions") or [{}])[0]
    check(p.returncode == 0 and r.get("arm") == "bloodpipe-diff" and r.get("candidate", {}).get("case") == "tiny2",
          "diff cell: %d %s" % (p.returncode, p.stderr[-300:]))
    check((x.get("peak_rss_bytes") or 0) > 0 and (x.get("sides") or {}).get("baseline", {}).get("peak_rss_bytes") and
          (x.get("sides") or {}).get("candidate", {}).get("peak_rss_bytes") and x.get("exit") == 0,
          "diff records its peak and both sides' analyse peaks: %r" % x)


def ref_parser_arm(e):
    """T035: the probe decides whether the lightweight parser is measured, and the measured mode."""
    shutil.rmtree(os.path.join(e.out, "runs"), ignore_errors=True)
    env = dict(os.environ, BLOODPIPE_BENCH_OUT=e.out, BLOODPIPE_HOST_PIN=e.host_pin)

    def parser(mode):
        b = os.path.join(e.tmp, "ref-%s" % mode)
        with open(b, "w") as f:
            f.write("#!/bin/sh\nexec %s -I %s %s \"$@\"\n" % (sys.executable, os.path.join(HERE, "stub_ref_parser.py"), mode))
        os.chmod(b, 0o755)
        return b

    def run(mode, *args):
        return subprocess.run([sys.executable, "-I", RUN, "ref-parser", "tiny", "--parser", parser(mode), "--rehearsal"]
                              + list(args), capture_output=True, text=True, env=env, timeout=300)

    p = run("jobs-only", "--probe")
    probe = os.path.join(e.out, "ref-parser", "probe-tiny.json")
    pr = json.load(open(probe)) if os.path.exists(probe) else {}
    check(p.returncode == 0 and pr.get("measured") is True and pr.get("matching") == ["jobs"],
          "probe with the job count exposed: %d %r %s" % (p.returncode, pr, p.stderr[-300:]))
    check(set(pr.get("compared", {})) == {"jobs", "stage_attempts", "terminal_attempts"}, "probe compares three totals")
    p = run("jobs-only", "--reps", "1")
    r = e.results()[-1][1] if e.results() else {}
    reps = r.get("repetitions") or []
    check(p.returncode == 0 and r.get("arm") == "ref-parser" and r.get("claim") is False and
          [x.get("state") for x in reps] == ["validated", "validated"] and r.get("validated_on") == ["jobs"],
          "measured ref-parser cell: %d %r" % (p.returncode, [(x.get("state"), x.get("validation_errors")) for x in reps]))
    check(all((x.get("peak_rss_bytes") or 0) > 0 and x.get("wall_ms") for x in reps), "ref-parser timings")
    p = run("none", "--probe")
    pr = json.load(open(probe)) if os.path.exists(probe) else {}
    check(pr.get("measured") is False and pr.get("matching") == [] and "reason" in pr,
          "probe with no comparable total excludes the arm: %r" % pr)
    p = run("none", "--reps", "0")
    check(p.returncode != 0 and "excluded" in (p.stdout + p.stderr), "an excluded arm is never measured")


def pair_cell(e):
    """Interleaved History Server and Bloodpipe api repetitions, stopped as a pair (research R53)."""
    shutil.rmtree(os.path.join(e.out, "runs"), ignore_errors=True)
    shutil.rmtree(os.path.join(e.out, "answers"), ignore_errors=True)
    b, rec, _ = e.stub("ok")

    def pair(mode, *args):
        env = dict(os.environ, BLOODPIPE_BENCH_OUT=e.out, BLOODPIPE_HOST_PIN=e.host_pin,
                   BLOODPIPE_SPARK_HOME=e.spark, BLOODPIPE_JAVA_HOME=e.java)
        return subprocess.run([sys.executable, "-I", RUN, "pair", "tiny", "--lock", e.lock(mode), "--bin", b,
                               "--binary-record", rec, "--rehearsal", "--timeout", "30", "--warm-passes", "1"]
                              + list(args), capture_output=True, text=True, env=env, timeout=900)

    # The stub History Server lists the application after 1.5 s, so criterion 6 is a clear pass, and its
    # resident size is well over four times the stub binary's, so criterion 7 is a clear miss: both decide at 5.
    p = pair("slow", "--reps", "10")
    res = {r.get("arm"): r for _, r in e.results()}
    s_, a_ = res.get("shs-native"), res.get("bloodpipe-api")
    check(p.returncode == 0 and s_ and a_, "pair exits %d with both cells: %s %s" % (p.returncode, p.stdout[-600:],
                                                                                  p.stderr[-600:]))
    if s_ and a_:
        sr, ar = s_["repetitions"], a_["repetitions"]
        check([x["state"] for x in sr] == ["validated"] * 6 and [x["state"] for x in ar] == ["validated"] * 6,
              "both cells stop after 5 warm pairs: %r %r" % ([x["state"] for x in sr], [x["state"] for x in ar]))
        for r in (s_, a_):
            st = r.get("stopping") or {}
            check(st.get("cell_key") == "pair/tiny/plain" and st.get("warm_used") == 5 and
                  st.get("reason", "").startswith("every verdict decided") and "criterion_6 pass" in st["reason"]
                  and "criterion_7 miss" in st["reason"], "the pair's stopping record: %r" % st)
        t = lambda x: x["started_utc"]  # noqa: E731
        check(t(sr[0]) < t(ar[0]) < min(t(sr[1]), t(ar[1])), "first runs come first, the History Server's first")
        for j in range(1, len(sr)):
            first, second = (sr[j], ar[j]) if j % 2 else (ar[j], sr[j])
            check(t(first) < t(second), "warm pair %d alternates its order" % j)
            if j + 1 < len(sr):
                check(t(second) < min(t(sr[j + 1]), t(ar[j + 1])), "warm pair %d completes before pair %d" % (j, j + 1))
        check(s_.get("configuration") == "memory" and a_.get("session") == "rehearsal", "pair cells' headers")

    # An in-memory failure on the History Server's first run: exit 4, and no api cell (no reference answers).
    shutil.rmtree(os.path.join(e.out, "runs"), ignore_errors=True)
    shutil.rmtree(os.path.join(e.out, "answers"), ignore_errors=True)
    p = pair("oom-memory", "--reps", "10")
    arms = [r.get("arm") for _, r in e.results()]
    check(p.returncode == 4 and arms == ["shs-native"], "a failed in-memory first run ends the pair with exit 4: %d %r" %
          (p.returncode, arms))

    # A wrong answer on the History Server's first run is not an in-memory failure: exit 1, fresh and on resume.
    shutil.rmtree(os.path.join(e.out, "runs"), ignore_errors=True)
    shutil.rmtree(os.path.join(e.out, "answers"), ignore_errors=True)
    prog = os.path.join(e.tmp, "pair-progress.json")
    p1 = pair("wrong", "--reps", "10", "--resume", prog)
    p2 = pair("wrong", "--reps", "10", "--resume", prog)
    check(p1.returncode == 1 and p2.returncode == 1,
          "a first run that failed validation never leads to the disk store, fresh or resumed: %d %d" %
          (p1.returncode, p2.returncode))

    # A History Server listening beyond loopback in a warm pair ends the pair at once.
    shutil.rmtree(os.path.join(e.out, "runs"), ignore_errors=True)
    shutil.rmtree(os.path.join(e.out, "answers"), ignore_errors=True)
    starts = e.exp_path + ".starts"
    if os.path.exists(starts):
        os.remove(starts)
    p = pair("nonloopback-later", "--reps", "10")
    res = {r.get("arm"): r for _, r in e.results()}
    sr = (res.get("shs-native") or {}).get("repetitions") or []
    ar = (res.get("bloodpipe-api") or {}).get("repetitions") or []
    check(p.returncode == 1 and len(sr) == 2 and sr[-1].get("reason") == "non_loopback_listener" and len(ar) == 1,
          "a non-loopback listener in warm pair 1 (History Server first) ends the pair: %d %r %d" %
          (p.returncode, [(x.get("state"), x.get("reason")) for x in sr], len(ar)))
    if os.path.exists(starts):
        os.remove(starts)


def main():
    try:
        import native
    except ImportError as e:
        print("FAIL: bench/native.py cannot be imported: %s" % e)
        return 1
    tmp = tempfile.mkdtemp(prefix="run-tests-")
    try:
        # ---- The stub binds without a reverse DNS lookup of its host (HTTPServer.server_bind's getfqdn), which
        # stalled past the 30 s listing timeout on the macOS runner.
        import socket
        import stub_shs
        real = socket.getfqdn
        socket.getfqdn = lambda *a: (_ for _ in ()).throw(AssertionError("getfqdn called"))
        try:
            srv = stub_shs.LoopbackServer(("127.0.0.1", 0), None)
            srv.server_close()
            check(True, "")
        except AssertionError as e:
            check(False, "the stub History Server looks up its host name when it binds: %s" % e)
        finally:
            socket.getfqdn = real

        # ---- scrub(): every private value in a log tail and a JVM command line.
        vals = native.private_values(user="jdoe", hosts={"kittens-mbp", "kittens-mbp.example.lan"},
                                     home="/Users/jdoe", repo="/Users/jdoe/src/bloodpipe",
                                     temps={"/var/folders/xy/abc123/T"})
        text = ("java -Duser.home=/Users/jdoe -cp /Users/jdoe/src/bloodpipe/bench/.out/x:/var/folders/xy/abc123/T/conf "
                "on kittens-mbp.example.lan (kittens-mbp) user jdoe; runner at /home/runner/work on fv-az123-456")
        s = native.scrub(text, vals)
        for private in ("jdoe", "kittens-mbp", "/var/folders", "fv-az123", " runner ", "/Users"):
            check(private not in s, "scrub left %r in %r" % (private, s))
        check("<repo>/bench" in s and "<home>" in s and "<tmp>/conf" in s and "<host>" in s and "<user>" in s,
              "scrub placeholders: %r" % s)
        check(native.scrub("jdoes and xjdoe", vals) == "jdoes and xjdoe", "scrub must replace the user name as a word only")

        # ---- staging: hard links on the same volume, refusal across volumes.
        src = os.path.join(tmp, "src.log")
        open(src, "w").write("x")
        dest = native.stage_links([(src, "a/src.log")], os.path.join(tmp, "stage1"))
        check(os.stat(os.path.join(dest, "a", "src.log")).st_ino == os.stat(src).st_ino, "staging must hard-link")

        class St:
            def __init__(self, dev):
                self.st_dev = dev

        fake = lambda p: St(1 if p == src else 2)  # noqa: E731
        try:
            native.stage_links([(src, "src.log")], os.path.join(tmp, "stage2"), stat=fake)
            check(False, "a cross-volume link must refuse")
        except native.CrossVolume:
            check(not os.path.exists(os.path.join(tmp, "stage2")), "a refused staging must create nothing")

        e = Env(tmp)

        # ---- a good rehearsal: two repetitions, format 2.
        p = e.run("--reps", "1")
        tails = [x.get("log_tail") for _, r_ in e.results() for x in r_.get("repetitions") or [] if x.get("log_tail")]
        check(p.returncode == 0, "good run exits %d: %s %s; server log: %s" % (p.returncode, p.stdout[-800:],
                                                                             p.stderr[-800:], (tails or [""])[0][-1500:]))
        res = e.results()
        check(len(res) == 1, "one results.json per cell: %d" % len(res))
        if res:
            d, r = res[-1]
            check(r.get("format") == 2 and r.get("arm") == "shs-native" and r.get("configuration") == "memory",
                  "format-2 header: %r" % {k: r.get(k) for k in ("format", "arm", "configuration")})
            check(r.get("session") == "rehearsal", "session %r" % r.get("session"))
            check(r.get("host_record") == "host.json" and r.get("host_match") is True and "model" in r.get("host", {}),
                  "host record and match: %r %r" % (r.get("host_record"), r.get("host_match")))
            check(r.get("native_lock", {}).get("configuration") == "memory" and
                  len(r.get("native_lock", {}).get("sha256", "")) == 64, "native_lock: %r" % r.get("native_lock"))
            reps = r.get("repetitions") or []
            check(len(reps) == 2 and [x.get("kind") for x in reps] == ["first", "warm"], "two repetitions: %r" %
                  [x.get("kind") for x in reps])
            for x in reps:
                check(x.get("state") == "validated", "rep %s state %r: %r" % (x.get("rep"), x.get("state"),
                                                                              x.get("validation_errors") or x.get("error")))
                idle = x.get("idle") or {}
                check(idle.get("session") == "rehearsal" and idle.get("accepted") is True and "load_1m" in idle,
                      "idle record: %r" % idle)
                for k in ("listed_s", "first_answer_s", "all_answers_s"):
                    check(isinstance(x.get(k), (int, float)) and x[k] > 0, "%s: %r" % (k, x.get(k)))
                check(x.get("listed_s", 0) <= x.get("first_answer_s", 0) <= x.get("all_answers_s", 0),
                      "timings out of order")
                warm = x.get("warm_ms") or {}
                check(sorted(warm) == ["Q%02d" % i for i in range(1, 11)] and all(len(v) == 2 for v in warm.values()),
                      "warm passes: %r" % {k: len(v) for k, v in warm.items()})
                mem = x.get("memory") or {}
                check((mem.get("jvm_peak_rss_bytes") or 0) > 20 * 2**20, "jvm peak from /usr/bin/time: %r" % mem)
                check((mem.get("tree_peak_rss_bytes") or 0) > 20 * 2**20, "process-group peak: %r" % mem)
                # Criterion 7 compares footprints: macOS's /usr/bin/time -l reports the JVM's peak footprint.
                check("jvm_peak_footprint_bytes" in mem and (sys.platform != "darwin" or
                                                             (mem.get("jvm_peak_footprint_bytes") or 0) > 20 * 2**20),
                      "the JVM's peak footprint from /usr/bin/time: %r" % mem)
                cfg = x.get("run_config") or {}
                props = cfg.get("properties") or {}
                check(props.get("spark.history.fs.update.interval") == "1s" and
                      props.get("spark.history.ui.port", "").isdigit() and
                      props.get("spark.history.fs.logDirectory", "").startswith("file:") and
                      "spark.local.dir" in props and "spark.history.store.path" not in props,
                      "pinned properties per run: %r" % props)
                check(x.get("listeners") and all(native.loopback(a) for a, _ in x["listeners"]),
                      "listeners recorded as loopback addresses: %r" % x.get("listeners"))
                check(x.get("stopped") == "sigterm", "stopped with SIGTERM: %r" % x.get("stopped"))
            dirs = [x.get("run_config", {}).get("properties", {}).get("spark.local.dir") for x in reps]
            check(len(set(dirs)) == len(dirs), "each run gets a fresh local directory")
            blob = json.dumps(r)
            for private in (os.path.expanduser("~"), tmp, REPO):
                check(private not in blob, "results.json holds a host path")
            check(not os.path.exists(os.path.join(e.out, "answers", "tiny-plain.json")) or
                  json.load(open(os.path.join(e.out, "answers", "tiny-plain.json")))["case"] == "tiny",
                  "reference answers saved for the cell")
            check(os.path.exists(os.path.join(e.out, "answers", "tiny-plain.json")), "reference answers not saved")
            stage_left = [n for n in os.listdir(os.path.join(e.out, "gen", "tiny")) if n.startswith(".stage")]
            check(not stage_left, "staging directories must be removed: %r" % stage_left)

        def fresh():
            shutil.rmtree(os.path.join(e.out, "runs"), ignore_errors=True)

        # ---- slow listing still validates and records the wait.
        fresh()
        p = e.run("--reps", "0", mode="slow")
        res = e.results()
        r0 = res[-1][1]["repetitions"][0] if res else {}
        check(r0.get("state") == "validated" and r0.get("listed_s", 0) >= 1.4, "slow listing: %r" %
              {k: r0.get(k) for k in ("state", "listed_s")})

        # ---- HTTP 500: failed, log tail scrubbed, excluded from the summary.
        fresh()
        p = e.run("--reps", "1", mode="http500")
        check(p.returncode != 0, "a failing cell must exit non-zero")
        res = e.results()
        r = res[-1][1] if res else {}
        r0 = (r.get("repetitions") or [{}])[0]
        check(r0.get("state") == "failed" and "500" in json.dumps(r0.get("error")), "http 500: %r" %
              {k: r0.get(k) for k in ("state", "error")})
        check("log_tail" in r0 and os.path.expanduser("~") not in r0["log_tail"], "scrubbed log tail kept")
        check((r.get("summary") or {}).get("validated") == 0, "failed repetitions are excluded: %r" % r.get("summary"))

        # ---- wrong answer: failed_validation.
        fresh()
        e.run("--reps", "0", mode="wrong")
        res = e.results()
        r0 = res[-1][1]["repetitions"][0] if res else {}
        check(r0.get("state") == "failed_validation", "wrong answer: %r" % r0.get("state"))

        # ---- early exit in memory: failed with scrubbed tail, then the disk configuration runs.
        fresh()
        p = e.run("--reps", "1", mode="oom-memory")
        res = e.results()
        confs = [x[1].get("configuration") for x in res]
        check(confs == ["memory", "disk"], "an in-memory failure must trigger the disk configuration: %r" % confs)
        if len(res) == 2:
            m0 = res[0][1]["repetitions"][0]
            check(m0.get("state") == "failed" and "OutOfMemoryError" in m0.get("log_tail", ""), "memory failure: %r" %
                  {k: m0.get(k) for k in ("state", "error")})
            import getpass
            import socket
            for private in (getpass.getuser(), socket.gethostname(), os.path.expanduser("~")):
                check(private not in m0.get("log_tail", ""), "log tail holds a private value")
            check(len(res[0][1]["repetitions"]) == 1, "a failed first run ends the memory cell")
            d0 = res[1][1]["repetitions"]
            check([x.get("state") for x in d0] == ["validated", "validated"], "disk cell: %r" % [x.get("state") for x in d0])
            check("spark.history.store.path" in d0[0].get("run_config", {}).get("properties", {}), "disk store path set")

        # ---- a non-loopback listener stops the run.
        fresh()
        p = e.run("--reps", "1", mode="nonloopback")
        res = e.results()
        r0 = res[-1][1]["repetitions"][0] if res else {}
        check(r0.get("state") == "failed" and r0.get("reason") == "non_loopback_listener",
              "non-loopback: %r" % {k: r0.get(k) for k in ("state", "reason")})
        check(any(a in ("0.0.0.0", "*", "::") for a, _ in r0.get("listeners") or []), "listener addresses recorded: %r" %
              r0.get("listeners"))
        check(len(res[-1][1]["repetitions"]) == 1 if res else False, "the run stops at a non-loopback listener")

        # ---- a host mismatch fails the repetition with host_mismatch.
        fresh()
        bad = json.load(open(e.host_pin))
        bad["pinned"]["os_build"] = "0A0"
        bad_pin = os.path.join(tmp, "host-bad.json")
        json.dump(bad, open(bad_pin, "w"))
        p = e.run("--reps", "1", extra_env={"BLOODPIPE_HOST_PIN": bad_pin})
        res = e.results()
        reps = res[-1][1]["repetitions"] if res else []
        check(reps and all(x.get("state") == "failed" and x.get("reason") == "host_mismatch" for x in reps),
              "host mismatch: %r" % [(x.get("state"), x.get("reason")) for x in reps])
        check(res and res[-1][1].get("host_match") is False, "host_match false")
        check(p.returncode == 3, "a host mismatch exits 3 so the final session stops: %d" % p.returncode)
        check(len(reps) == 1, "a host mismatch ends the cell")

        # ---- --config memory alone: an in-memory failure exits 4 and runs no disk cell.
        fresh()
        p = e.run("--reps", "1", "--config", "memory", mode="oom-memory")
        res = e.results()
        check(p.returncode == 4 and [x[1].get("configuration") for x in res] == ["memory"],
              "--config memory failure: exit %d, %r" % (p.returncode, [x[1].get("configuration") for x in res]))
        fresh()
        p = e.run("--reps", "0", "--config", "disk", mode="ok")
        res = e.results()
        x = res[-1][1]["repetitions"][0] if res else {}
        check(p.returncode == 0 and isinstance(x.get("store_bytes"), int), "the disk store's size is recorded: %r" %
              x.get("store_bytes"))

        # ---- --resume skips completed repetitions and appends to the same results.json.
        fresh()
        prog = os.path.join(tmp, "progress.json")
        p = e.run("--reps", "1", "--resume", prog, extra_env={"BLOODPIPE_TEST_STOP_AFTER": "1"})
        res = e.results()
        check(len(res) == 1 and len(res[0][1]["repetitions"]) == 1, "a stopped session keeps its one repetition: %r" %
              [len(x[1]["repetitions"]) for x in res])
        p = e.run("--reps", "1", "--resume", prog)
        res = e.results()
        check(len(res) == 1 and [x["rep"] for x in res[0][1]["repetitions"]] == [0, 1],
              "resume appends the remaining repetition only: %r" % [[y["rep"] for y in x[1]["repetitions"]] for x in res])
        p = e.run("--reps", "1", "--resume", prog)
        res = e.results()
        check(len(res) == 1 and len(res[0][1]["repetitions"]) == 2, "a complete cell is not rerun")

        bloodpipe_arms(e)
        ref_parser_arm(e)
        pair_cell(e)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if FAILS:
        for x in FAILS:
            print("FAIL: " + x)
        return 1
    print("ok: native History Server arm, format 2, staging, resume")
    return 0


if __name__ == "__main__":
    sys.exit(main())
