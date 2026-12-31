#!/usr/bin/env python3
"""Run the synthetic corner cases against their History Server goldens (task T053).

Every `synthetic-*` input with a committed golden is compared under task
T050's strict rules, except two groups whose expected outcome is a refusal:

- cases the History Server does not list (`App ID` or `User` missing): `api`
  must refuse with `HISTORY_SERVER_CANNOT_LOAD`, exit 3, naming the field;
- the documented differences of docs/shs-compatibility.md ("Differences in
  arithmetic" and the nesting-depth ceiling): `api` must refuse with
  `ARITHMETIC_OVERFLOW` or `RESOURCE_LIMIT`, exit 6, for every request.

A case without a captured golden is reported as skipped with the reason
"golden not captured (owner item O4)", and any skip fails this suite, because
task T089 does not accept the slice while one is skipped (API-06, API-09,
API-11; SO-07). The oracle is the History Server goldens.

Usage:
    python3 -I tests/api/test_cases.py [ID-or-glob ...]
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


def staged_log(input_id):
    check = lib._check_module()
    man, resp, _blob = check.load_golden(os.path.join(lib.COMMITTED, input_id))
    logdir, err = check.stage(man)
    if err:
        return None, None, err
    return os.path.join(logdir, man["staged_log_directory"][0]["name"]), resp, None


def main(argv):
    lib.binary()
    present = set(lib.golden_ids(["synthetic-*"]))
    wanted = [c for c in EXPECTED_CASES if not argv or any(__import__("fnmatch").fnmatch(c, g) for g in argv)]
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
            paths = [e["path"] for e in resp] if case in REFUSED else ["/applications"]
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
            continue
        strict.append(case)
    if strict:
        outcomes, skipped = lib.compare_goldens(CMD, strict)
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
