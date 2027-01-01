#!/usr/bin/env python3
"""Run the synthetic corner cases against their History Server goldens (task T053).

Every `synthetic-*` input with a committed golden is compared under task
T050's strict rules, except two groups whose expected outcome is a refusal:

- cases the History Server does not list (`App ID` or `User` missing): `api`
  must refuse with `HISTORY_SERVER_CANNOT_LOAD`, exit 3, naming the field;
- the documented differences of docs/shs-compatibility.md ("Differences in
  arithmetic" and the nesting-depth ceiling): `api` must refuse with
  `ARITHMETIC_OVERFLOW` or `RESOURCE_LIMIT`, exit 6, for every request the
  History Server answers from more than its listing. Since 1 January 2027
  (API-16, "Session 2027-01-01"; slice 014 T020) the listing routes load in
  listing scope, which never reads the damaged lines, so those responses are
  compared with their goldens under the strict rules like any other.

A case without a captured golden is reported as skipped with the reason
"golden not captured (owner item O4)", and any skip fails this suite, because
task T089 does not accept the slice while one is skipped (API-06, API-09,
API-11; SO-07). The oracle is the History Server goldens.

With `--shard K/N`, runs only part K of N of the wanted cases' requests,
split by lib.shard_units: parts of about equal estimated cost, the heaviest
case cut into parts of its responses, every response in exactly one part.
CI runs the parts in separate jobs (tests/run.py SHARDS); without `--shard`
everything runs.

Usage:
    python3 -I tests/api/test_cases.py [--shard K/N] [ID-or-glob ...]
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib  # noqa: E402

CMD = "./bloodpipe api {log} {endpoint}"

# The cases make_cases.py generates (tests/api/make_cases.py, T005), by golden ID.
EXPECTED_CASES = [
    "synthetic-cpu-time-2p53", "synthetic-inprogress-truncated", "synthetic-no-app-id", "synthetic-no-user",
    "synthetic-number-1-0", "synthetic-number-1e3", "synthetic-number-fraction", "synthetic-number-neg-0",
    "synthetic-retain-dead-executors", "synthetic-retain-jobs-stages", "synthetic-retain-sql",
    "synthetic-retain-tasks", "synthetic-sql-plan-deep", "synthetic-task-end-no-metrics",
    "synthetic-text-controls", "synthetic-text-surrogates", "synthetic-total-above-2p63",
    "synthetic-truncated-no-suffix", "synthetic-value-above-2p63",
]

UNLISTED = {
    "synthetic-no-app-id": b"App ID is missing from the application start.",
    "synthetic-no-user": b"User is missing from the application start.",
}

REFUSED = {
    "synthetic-number-fraction": b"ARITHMETIC_OVERFLOW",
    "synthetic-total-above-2p63": b"ARITHMETIC_OVERFLOW",
    "synthetic-value-above-2p63": b"ARITHMETIC_OVERFLOW",
    "synthetic-sql-plan-deep": b"RESOURCE_LIMIT",
}


# The application-scoped resources of shs/route.blood (SUBRESOURCES), which
# load_scope routes as the engine does.
SUBRESOURCES = {"jobs", "executors", "threads", "allexecutors", "allmiscellaneousprocess", "stages",
                "storage", "environment", "logs", "sql", "streaming"}


def listing_route(path):
    """Whether `api` loads `path` in listing scope (contracts/engine.md
    `load_scope`): /version, /applications, an application, an attempt, or a
    /logs route."""
    p = path.split("?", 1)[0]
    if p.startswith("/api/v1"):
        p = p[len("/api/v1"):]
    segs = p.strip("/").split("/")
    if segs == ["version"]:
        return True
    if not segs or segs[0] != "applications":
        return False
    if len(segs) <= 2:
        return True
    if len(segs) == 3:
        return segs[2] == "logs" or segs[2] not in SUBRESOURCES
    return len(segs) == 4 and segs[2] not in SUBRESOURCES and segs[3] == "logs"


def staged_log(input_id):
    check = lib._check_module()
    man, resp, _blob = check.load_golden(os.path.join(lib.COMMITTED, input_id))
    logdir, err = check.stage(man)
    if err:
        return None, None, err
    return os.path.join(logdir, man["staged_log_directory"][0]["name"]), resp, None


def case_costs(cases):
    """{case: (estimated cost, response count)} from the golden index: the
    requests run, each weighted by one plus the log's size in MiB, since every
    request reads the whole log. A refusal case runs at most 50 requests, an
    unlisted one only /applications."""
    index = lib.golden_index()
    out = {}
    for c in cases:
        rec = index.get(c, {})
        responses = max(1, rec.get("responses", 1))
        runs = 1 if c in UNLISTED else min(50, responses) if c in REFUSED else responses
        out[c] = (runs * (1 + rec.get("input_bytes", 0) / 2 ** 20), responses)
    return out


def shard_plan(spec, cases):
    """{case: predicate on a response index} for shard `spec` of `cases`; the
    refusal cases are never cut."""
    return lib.shard_plan(lib.shard_units(case_costs(cases), spec, whole=set(UNLISTED) | set(REFUSED)))


def main(argv):
    spec = plan = None
    if argv[:1] == ["--shard"]:
        spec, argv = (argv[1:2] or [""])[0], argv[2:]
        lib.parse_shard(spec)
    lib.binary()
    present = set(lib.golden_ids(["synthetic-*"]))
    wanted = [c for c in EXPECTED_CASES if not argv or any(__import__("fnmatch").fnmatch(c, g) for g in argv)]
    if spec:
        plan = shard_plan(spec, wanted)
        wanted = [c for c in wanted if c in plan]
        print("shard %s: %d cases" % (spec, len(wanted)))
    failed = 0
    strict = []
    for case in wanted:
        if case not in present:
            print("skipped %s: golden not captured (owner item O4)" % case)
            failed += 1
            continue
        if case in UNLISTED or case in REFUSED:
            log, resp, err = staged_log(case)
            if err:
                print("FAIL %s: cannot stage (%s)" % (case, err))
                failed += 1
                continue
            paths = [e["path"] for e in resp if not listing_route(e["path"])] if case in REFUSED else ["/applications"]
            bad = 0
            for p in paths[:50]:
                r = lib.api([log, p])
                if case in UNLISTED:
                    ok = r.code == 3 and r.out == b"" and b"HISTORY_SERVER_CANNOT_LOAD" in r.err and UNLISTED[case] in r.err
                else:
                    ok = r.code == 6 and r.out == b"" and REFUSED[case] in r.err
                if not ok:
                    bad += 1
                    print("FAIL %s %s: %r" % (case, p, r))
            print("%s %s: implementation refuses as documented" % ("ok  " if not bad else "FAIL", case))
            failed += bad
            if case in REFUSED:
                listing = {i for i, e in enumerate(resp) if listing_route(e["path"])}
                outcomes, skipped = lib.compare_goldens(CMD, [case], picked={case: listing.__contains__})
                s = lib.summarise(outcomes)
                print("%s %s: %d listing-route responses, exact %d, normalised %s" % (
                    "ok  " if not s["failures"] and not skipped and listing else "FAIL", case, s["responses"], s["exact"], s["normalised"] or "none"))
                for o, why in s["failures"][:20]:
                    print("FAIL %s %s: %s" % (o.input_id, o.path, why))
                failed += len(s["failures"]) + len(skipped) + (0 if listing else 1)
            continue
        strict.append(case)
    if strict:
        outcomes, skipped = lib.compare_goldens(CMD, strict, picked=plan)
        s = lib.summarise(outcomes)
        print("%d responses over %d cases: exact %d (%.2f%%), normalised %s"
              % (s["responses"], len(strict), s["exact"], 100 * s["exact_share"], s["normalised"] or "none"))
        for o, why in s["failures"][:40]:
            print("FAIL %s %s: %s" % (o.input_id, o.path, why))
        for i, why in skipped:
            print("FAIL skipped %s: %s" % (i, why))
        failed += len(s["failures"]) + len(skipped)
    if failed:
        return 1
    print("ok every synthetic case")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
