#!/usr/bin/env python3
"""`bloodpipe api` keeps input text off stderr, and redacts as Spark does (task T058; API-08, API-13).

Plants a canary with ESC, a CSI sequence and the C1 control U+009B in the
text fields `api` echoes, in a copy of the committed FX1 4.1.4 log:
application name, user, executor IDs, host names, log URLs and attributes,
the executor loss reason, every SQL description, details and plan, Spark,
system and Hadoop properties (as keys and as values), an exception's class,
description and stack trace, a kill reason, a stage failure reason,
accumulable names and values, the file name and a ZIP member name; then:

- every request of the fx1-4.1.4-plain golden list leaves stderr free of
  the canary (stderr holds only registry lines and the Jersey note);
- refusals (the same log without `User`, and a ZIP whose member name holds
  the canary) leave stderr free of it too;
- the environment answer shows `*********(redacted)` for every property
  whose key or value matches Spark's default `spark.redaction.regex`
  (`(?i)secret|password|token|access[.]?key|credential`), and only those;
- on a terminal, an answer holding the controls is refused.

Oracle: Spark's default redaction regex and specs/001b-api/contracts/registry.md.

Usage:
    python3 -I tests/privacy/test_api_canaries.py
"""

import json
import os
import re
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tests", "api"))
import lib  # noqa: E402

FX1 = os.path.join(ROOT, "fixtures", "spark", "4.1.4", "plain", "events", "local-1798569272368")
APP = "/applications/local-1798569272368"
CANARY = "CANARY4Z"
NASTY = CANARY + "\x1b[31m\x1b]0;x\x07\u009b"
REDACTED = "*********(redacted)"
REGEX = re.compile(r"(?i)secret|password|token|access[.]?key|credential")
ALLOWED_ERR = re.compile(rb"^(bloodpipe: [A-Z_]+: [ -~]*\n|bloodpipe: note: [ -~]*\n)*$")

PLANTED = {
    "spark.canary.password": NASTY,
    "spark.canary.plain": NASTY,
    "spark.canary.note": "token=" + NASTY,
    "spark.canary.accesskey": "x",
    "spark.canary.access.key": "y",
    "spark.canary.harmless": "ok",
}


EXEC = "e" + NASTY
ACC = {"ID": 987654321, "Name": NASTY, "Update": NASTY, "Value": NASTY, "Internal": False, "Count Failed Values": True}


def planted_log(path, user=True):
    out = []
    failures = 0
    with open(FX1, encoding="utf-8") as f:
        for raw in f:
            ev = json.loads(raw)
            e = ev.get("Event")
            if "Task Info" in ev:
                ev["Task Info"].setdefault("Accumulables", []).append(dict(ACC))
            if e == "SparkListenerTaskEnd" and ev["Task End Reason"].get("Reason") == "ExceptionFailure":
                failures += 1
                if failures == 1:
                    r = ev["Task End Reason"]
                    r["Class Name"] = NASTY
                    r["Description"] = NASTY
                    r["Full Stack Trace"] = NASTY
                    r["Stack Trace"] = [{"Declaring Class": NASTY, "Method Name": NASTY, "File Name": NASTY,
                                         "Line Number": 1}]
                else:
                    ev["Task End Reason"] = {"Reason": "TaskKilled", "Kill Reason": NASTY, "Accumulator Updates": []}
            if e == "SparkListenerStageCompleted" and "Failure Reason" in ev["Stage Info"]:
                ev["Stage Info"]["Failure Reason"] = NASTY
            if e == "org.apache.spark.sql.execution.ui.SparkListenerSQLExecutionStart":
                ev["details"] = NASTY
                ev["physicalPlanDescription"] = NASTY
            if e == "SparkListenerApplicationStart":
                ev["App Name"] = NASTY
                if user:
                    ev["User"] = NASTY
                else:
                    ev.pop("User", None)
            elif e == "SparkListenerEnvironmentUpdate":
                ev["Spark Properties"].update(PLANTED)
                ev["System Properties"]["canary.secret.dir"] = NASTY
                ev.setdefault("Hadoop Properties", {})["fs.canary.credential"] = NASTY
            elif e == "org.apache.spark.sql.execution.ui.SparkListenerSQLExecutionStart":
                ev["description"] = NASTY
            text = json.dumps(ev, separators=(",", ":"), ensure_ascii=False)
            text = text.replace('"Host":"spark-fixture"', '"Host":%s' % json.dumps("h" + NASTY))
            out.append(text)
            if e == "SparkListenerApplicationStart":
                info = {"Host": "h" + NASTY, "Total Cores": 1, "Log Urls": {"stdout": NASTY},
                        "Attributes": {"a": NASTY}, "Resources": {}, "Resource Profile Id": 0}
                out.append(json.dumps({"Event": "SparkListenerExecutorAdded", "Timestamp": ev["Timestamp"] + 1,
                                       "Executor ID": EXEC, "Executor Info": info}, ensure_ascii=False))
                out.append(json.dumps({"Event": "SparkListenerExecutorRemoved", "Timestamp": ev["Timestamp"] + 2,
                                       "Executor ID": EXEC, "Removed Reason": NASTY}, ensure_ascii=False))
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")


def golden_paths():
    check = lib._check_module()
    _man, resp, _blob = check.load_golden(os.path.join(lib.COMMITTED, "fx1-4.1.4-plain"))
    paths = [e["path"] for e in resp]
    quoted = "".join("%%%02X" % b for b in EXEC.encode())
    return paths + [APP + "/executors/%s/threads" % quoted, APP + "/stages/x" + quoted]


def echoed(log, failures):
    """Each planted field reaches some answer: the plant is live, not dead input."""
    bodies = b"".join(lib.api([log, APP + p]).out for p in (
        "/allexecutors", "/sql?details=true&planDescription=true", "/stages?details=true&status=failed",
        "/stages?details=true&withSummaries=false"))
    if bodies.count(CANARY.encode()) < 8:
        failures.append("the planted text reaches too few answers (%d)" % bodies.count(CANARY.encode()))


def main():
    lib.binary()
    failures = []
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
        log = os.path.join(d, "events-" + CANARY)
        planted_log(log)
        echoed(log, failures)
        for p in golden_paths():
            r = lib.api([log, p])
            if CANARY.encode() in r.err or not ALLOWED_ERR.match(r.err):
                failures.append("stderr of %s: %r" % (p, r.err[:200]))
        env = json.loads(lib.api([log, APP + "/environment"]).out)
        pairs = {}
        for group in ("sparkProperties", "systemProperties", "hadoopProperties"):
            for k, v in env[group]:
                pairs[k] = v
        for k, v in pairs.items():
            hidden = v == REDACTED
            if k in PLANTED or k in ("canary.secret.dir", "fs.canary.credential"):
                original = PLANTED.get(k, NASTY)
                want = bool(REGEX.search(k)) or bool(REGEX.search(original))
                if hidden != want:
                    failures.append("redaction of %s: %r" % (k, v))
                if not want and CANARY in (original or "") and v != original:
                    failures.append("unredacted %s changed: %r" % (k, v))
        nouser = os.path.join(d, "nouser-" + CANARY)
        planted_log(nouser, user=False)
        r = lib.api([nouser, "/applications"])
        if r.code != 3 or CANARY.encode() in r.err or r.out:
            failures.append("unlisted refusal: %r" % r)
        z = os.path.join(d, "in.zip")
        with zipfile.ZipFile(z, "w") as zf:
            zf.write(log, "member-" + CANARY + "\x1b[31m")
        r = lib.api([z, "/version"])
        if CANARY.encode() in r.err:
            failures.append("ZIP member name on stderr: %r" % r)
        t = lib.api_tty([log, APP + "/streaming/statistics"])
        if t.code != 2 or t.out or b"UNSAFE_TERMINAL_OUTPUT" not in t.err:
            failures.append("terminal: %r" % t)
    for f in failures[:30]:
        print("FAIL " + f)
    if failures:
        return 1
    print("ok no canary on stderr, redaction as Spark's default regex, terminals refused")
    return 0


if __name__ == "__main__":
    sys.exit(main())
