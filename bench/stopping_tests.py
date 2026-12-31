#!/usr/bin/env python3
"""Self-test for the stopping rule on synthetic timing series (slice 004 research R53;
contracts/stopping-rule.md).

Usage:
    python3 -I bench/stopping_tests.py      (also: python3 -I bench/stopping.py --self-test)
"""

import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

FAILS = []


def check(cond, msg):
    if not cond:
        FAILS.append(msg)


def statistics_median(xs):
    import statistics
    return statistics.median(xs)


def series(seed, centre, spread, n=10):
    r = random.Random(seed)
    return [centre * (1 + r.uniform(-spread, spread)) for _ in range(n)]


def run_cell(S, key, values, make_specs, max_warm=10):
    """Walk a cell repetition by repetition, as bench/run.py does; return (warm used, reason)."""
    for k in range(1, max_warm + 1):
        stop, reason, _ = S.decide(key, k, make_specs(values[:k]), max_warm=max_warm)
        if stop:
            return k, reason
    return max_warm, "fell through"


def main():
    try:
        import stopping as S
    except ImportError as e:
        print("FAIL: bench/stopping.py cannot be imported: %s" % e)
        return 1
    check((S.MIN_WARM, S.MAX_WARM) == (5, 10), "the owner's bounds are 5 and 10 warm repetitions")

    budget = lambda T: (lambda xs: [{"name": "budget_time", "kind": "median_le", "sample": xs, "threshold": T}])  # noqa: E731

    # A clear pass and a clear miss stop at the minimum.
    k, why = run_cell(S, "analyse/n100k/plain", series(1, 1000, 0.05), budget(5000))
    check(k == 5 and "budget_time pass" in why, "clear pass: %d %s" % (k, why))
    k, why = run_cell(S, "analyse/n1m/plain", series(2, 90000, 0.05), budget(60000))
    check(k == 5 and "budget_time miss" in why, "clear miss: %d %s" % (k, why))

    # Never before the minimum, whatever the series.
    stop, why, _ = S.decide("analyse/x", 4, budget(5000)(series(1, 100, 0.01, 4)))
    check(not stop and "minimum" in why, "no stop before 5: %s" % why)

    # A series straddling the budget never decides and runs all 10.
    straddle = [5000 * f for f in (0.92, 1.08, 0.95, 1.05, 0.97, 1.03, 0.99, 1.01, 0.96, 1.04)]
    k, why = run_cell(S, "analyse/n100k/zstd", straddle, budget(5000))
    check(k == 10 and "maximum" in why, "a straddling series runs 10: %d %s" % (k, why))

    # Exactly at the threshold passes (the budget is "at most").
    stop, why, ev = S.decide("analyse/edge", 5, budget(5000)([5000.0] * 5))
    check(stop and ev[0]["decided"] == "pass", "a median exactly at the budget passes: %s" % why)

    # Criteria 6 and 7: ratio of medians against the History Server cell.
    shs = series(3, 7000, 0.04)
    ratio = lambda den, thr, name: (lambda xs: [{"name": name, "kind": "ratio_le", "numerator": xs,  # noqa: E731
                                                 "denominator": den, "threshold": thr}])
    k, why = run_cell(S, "api/n100k/plain", series(4, 150, 0.1), ratio(shs, 0.1, "criterion_6"))
    check(k == 5 and "criterion_6 pass" in why, "clear criterion 6 pass: %d %s" % (k, why))
    near = [700 * f / 7000 * statistics_median(shs) for f in (0.9, 1.1, 0.93, 1.07, 0.96, 1.04, 0.98, 1.02, 0.95, 1.05)]
    k, why = run_cell(S, "api/n1m/plain", near, ratio(shs, 0.1, "criterion_6"))
    check(k == 10, "a ratio straddling one tenth runs 10: %d %s" % (k, why))
    k, why = run_cell(S, "api/hot1m/plain", series(6, 2500, 0.05), ratio(shs, 0.1, "criterion_6"))
    check(k == 5 and "criterion_6 miss" in why, "clear criterion 6 miss: %d %s" % (k, why))

    # Two verdicts: the cell stops only when both are decided.
    def both(xs):
        return [{"name": "criterion_6", "kind": "ratio_le", "numerator": xs, "denominator": shs, "threshold": 0.1},
                {"name": "criterion_7", "kind": "ratio_le", "numerator": [400.0] * len(xs),
                 "denominator": [1600.0] * 10, "threshold": 0.25}]
    k, why = run_cell(S, "api/both", series(7, 150, 0.1), both)
    check(k == 5 and "criterion_7 pass" in why, "criterion 7 exactly a quarter passes and both decide: %d %s" % (k, why))

    # Peak memory, judged on the largest peak.
    mib = 2 ** 20
    peak = lambda xs: [{"name": "budget_rss", "kind": "max_le", "sample": xs, "threshold": 192 * mib}]  # noqa: E731
    k, why = run_cell(S, "analyse/rss/low", [100 * mib] * 10, peak)
    check(k == 5 and "budget_rss pass" in why, "peak well under budget: %d %s" % (k, why))
    k, why = run_cell(S, "analyse/rss/near", [185 * mib] * 10, peak)
    check(k == 10, "peak within the margin runs 10: %d %s" % (k, why))
    k, why = run_cell(S, "analyse/rss/over", [150 * mib] * 3 + [200 * mib] * 7, peak)
    check(k == 5 and "budget_rss miss" in why, "a peak over budget decides miss: %d %s" % (k, why))

    # SO-23 for diff: every run against its own threshold.
    so23 = lambda xs: [{"name": "so23", "kind": "each_le", "pairs": xs}]  # noqa: E731
    k, why = run_cell(S, "diff/ok", [(100 * mib, 200 * mib)] * 10, so23)
    check(k == 5 and "so23 pass" in why, "SO-23 clear pass: %d %s" % (k, why))
    k, why = run_cell(S, "diff/near", [(195 * mib, 200 * mib)] * 10, so23)
    check(k == 10, "SO-23 within the margin runs 10: %d %s" % (k, why))

    # A History Server cell feeding a later Bloodpipe verdict runs 10; so does a cell with no verdict.
    k, why = run_cell(S, "shs/n1m/plain/memory", series(8, 50000, 0.02),
                      lambda xs: [{"name": "criteria_6_7", "kind": "pending"}])
    check(k == 10 and "maximum" in why, "a pending cell runs 10: %d %s" % (k, why))
    k, why = run_cell(S, "ref-parser/n100k/plain", series(9, 30000, 0.2), lambda xs: [])
    check(k == 10 and "maximum" in why, "a cell with no verdict, whose median is published, runs 10: %d %s" % (k, why))

    # A rehearsal's smaller maximum is honoured.
    k, why = run_cell(S, "analyse/short", straddle, budget(5000), max_warm=2)
    check(k == 2 and "maximum of 2" in why, "--reps 2 caps the warm repetitions: %d %s" % (k, why))

    # Deterministic: the same series gives the same decision and the same interval.
    a = S.decide("api/n1m/zstd", 6, ratio(shs, 0.1, "criterion_6")(series(5, 700, 0.12, 6)))
    b = S.decide("api/n1m/zstd", 6, ratio(shs, 0.1, "criterion_6")(series(5, 700, 0.12, 6)))
    check(json.dumps(a) == json.dumps(b), "the rule must be deterministic")
    rec = S.record("api/n1m/zstd", 6, a[1], a[2], ratio(shs, 0.1, "criterion_6")([1.0]))
    for key in ("rule", "warm_used", "reason", "verdicts", "min_warm", "max_warm", "bootstrap_resamples", "level"):
        check(key in rec, "the stopping record lacks %s" % key)
    json.dumps(rec)
    check(S.record("x", 2, "r", [], [], max_warm=2)["max_warm"] == 2 and
          S.record("x", 2, "r", [], [], max_warm=2)["min_warm"] == 2, "the record states the bounds in force")
    # The interval is the 2.5th and 97.5th nearest-rank percentiles: ranks 50 and 1950 of 2,000.
    check(S.percentile_interval(list(range(1, 2001))) == (50, 1950), "nearest-rank percentiles of 2,000 statistics")

    if FAILS:
        for x in FAILS:
            print("FAIL: " + x)
        return 1
    print("ok: stopping rule on synthetic series (%s)" % S.RULE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
