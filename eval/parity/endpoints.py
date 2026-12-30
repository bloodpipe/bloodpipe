"""The fixed list of History Server REST requests the parity harness makes for one log.

The list is built in two phases. Phase one asks for the application list and
the collections (jobs, stages, RDDs, SQL executions); phase two expands every
per-item endpoint and every documented query parameter from those answers.
The same function drives both the History Server and the prototype, so both
are asked exactly the same paths.

`fetch(paths)` must return {path: (status, body_bytes, ...)}.
"""

import json

# Query parameter variants, from docs/monitoring.md at v4.1.4 and the
# resource classes under core/src/main/scala/org/apache/spark/status/api/v1.
APP_LIST = [
    "", "?status=completed", "?status=running", "?limit=1",
    "?minDate=2010-01-01", "?maxDate=2010-01-01",
    "?minDate=2015-02-03T16:42:40.000GMT", "?maxDate=3000-01-01T00:00:00.000GMT",
    "?minEndDate=2010-01-01", "?maxEndDate=2010-01-01",
]
JOBS = ["", "?status=running", "?status=succeeded", "?status=failed", "?status=unknown",
        "?status=succeeded&status=failed"]
STAGES = ["", "?status=active", "?status=complete", "?status=pending", "?status=failed",
          "?status=skipped", "?details=true", "?withSummaries=true",
          "?withSummaries=true&quantiles=0.01,0.5,0.99",
          "?details=true&taskStatus=SUCCESS", "?details=true&taskStatus=FAILED&taskStatus=KILLED",
          "?details=true&taskStatus=RUNNING"]
ONE_STAGE = ["", "?details=false", "?withSummaries=true", "?details=true&taskStatus=FAILED"]
ATTEMPT = ["", "?details=false", "?withSummaries=true",
           "?details=false&withSummaries=true&quantiles=0.01,0.5,0.99",
           "?details=true&taskStatus=SUCCESS&taskStatus=KILLED"]
SUMMARY = ["", "?quantiles=0.01,0.5,0.99", "?quantiles=0.0,0.25,0.5,0.75,1.0"]
TASKLIST = ["", "?offset=1&length=3", "?length=100000", "?sortBy=runtime", "?sortBy=-runtime",
            "?sortBy=-runtime&length=5", "?status=success", "?status=failed", "?status=killed",
            "?status=running", "?offset=2&length=2&sortBy=runtime&status=success"]
SQL = ["", "?details=false", "?planDescription=false", "?offset=1&length=2", "?length=1000"]
ONE_SQL = ["", "?details=false&planDescription=false"]


def _json(resp):
    status, body = resp[0], resp[1]
    if status != 200:
        return None
    try:
        return json.loads(body)
    except ValueError:
        return None


def plan(fetch):
    """Return (list of paths, {path: response}) for the one application served."""
    first = ["/version"] + ["/applications" + q for q in APP_LIST]
    got = dict(fetch(first))
    apps = _json(got["/applications"]) or []
    paths = list(first)
    for app in apps:
        aid = app["id"]
        bases = ["/applications/%s" % aid]
        attempts = [a.get("attemptId") for a in app.get("attempts", [])]
        if any(attempts):
            bases += ["/applications/%s/%s" % (aid, a) for a in attempts if a]
        paths.append("/applications/%s" % aid)
        paths.append("/applications/%s/no-such-attempt" % aid)
        paths.append("/applications/%s/logs" % aid)
        for base in bases:
            coll = [base + "/jobs", base + "/stages", base + "/storage/rdd", base + "/sql?length=100000"]
            got.update(fetch([c for c in coll if c not in got]))
            jobs = _json(got[base + "/jobs"]) or []
            stages = _json(got[base + "/stages"]) or []
            rdds = _json(got[base + "/storage/rdd"]) or []
            sqls = _json(got[base + "/sql?length=100000"]) or []
            if base != "/applications/%s" % aid:
                paths += [base, base + "/logs"]
            paths += [base + "/jobs" + q for q in JOBS]
            paths += [base + "/jobs/%d" % j["jobId"] for j in jobs]
            paths += [base + "/jobs/987654"]
            paths += [base + "/stages" + q for q in STAGES]
            sids = sorted({s["stageId"] for s in stages})
            for sid in sids:
                paths += [base + "/stages/%d" % sid + q for q in ONE_STAGE]
            for s in sorted(stages, key=lambda s: (s["stageId"], s["attemptId"])):
                p = base + "/stages/%d/%d" % (s["stageId"], s["attemptId"])
                paths += [p + q for q in ATTEMPT]
                paths += [p + "/taskSummary" + q for q in SUMMARY]
                paths += [p + "/taskList" + q for q in TASKLIST]
            paths += [base + "/stages/987654", base + "/stages/987654/0/taskList",
                      base + "/stages/987654/0/taskSummary"]
            if sids:
                paths += [base + "/stages/%d/99" % sids[0]]
            paths += [base + "/executors", base + "/allexecutors", base + "/allmiscellaneousprocess",
                      base + "/environment", base + "/storage/rdd", base + "/storage/rdd/987654",
                      base + "/executors/driver/threads", base + "/threads?taskId=0&executorId=driver"]
            paths += [base + "/storage/rdd/%d" % r["id"] for r in rdds]
            paths += [base + "/sql" + q for q in SQL]
            for e in sqls:
                paths += [base + "/sql/%d" % e["id"] + q for q in ONE_SQL]
            paths += [base + "/sql/987654"]
            # Paths no resource serves, and parameters that do not convert.
            paths += [base + "/streaming/statistics", base + "/jobs?status=done", base + "/stages/abc",
                      base + "/stages?status=bogus"]
            if stages:
                paths += [base + "/stages/%d/%d/taskList?sortBy=bogus" % (stages[0]["stageId"], stages[0]["attemptId"])]
    paths.append("/applications/no-such-app/jobs")
    seen, out = set(), []
    for p in paths:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out
