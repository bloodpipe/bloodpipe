#!/usr/bin/env python3
"""The stopping rule for warm repetitions, fixed before the final session (slice 004 research R53;
contracts/stopping-rule.md; brief, accepted changes of 31 December 2026 on the scope of the
published comparison).

Every cell has one first run, then at least MIN_WARM and at most MAX_WARM warm repetitions.
After each validated warm repetition from the MIN_WARM-th, the cell's verdicts are evaluated
on its validated warm repetitions so far. The cell stops when every verdict it contributes to
is decided, meaning further repetitions cannot change it under the pre-stated statistic below.
A cell that never meets the rule runs MAX_WARM.

Statistics, one per kind of verdict:

- `median_le` (a section 14 time budget): the 95% percentile bootstrap interval of the median
  of the warm values. Decided `pass` when its upper end is at most the threshold, `miss` when
  its lower end is above it.
- `ratio_le` (gate 2's criteria 6 and 7): the 95% percentile bootstrap interval of
  median(numerator) / median(denominator), each sample resampled independently. Decided as
  `median_le`. The denominator is the History Server cell, complete before the Bloodpipe cell.
- `max_le` (a section 14 peak-memory budget, judged on the largest peak): decided `miss` as
  soon as the largest value exceeds the threshold, since a maximum never falls; decided `pass`
  only when the largest value is at most (1 - RSS_MARGIN) times the threshold.
- `each_le` (slice 003's SO-23, judged on every run): decided `miss` as soon as one run exceeds
  its own threshold; decided `pass` when every run is at most (1 - RSS_MARGIN) times its own.
- `pending` (a History Server cell whose figures feed a Bloodpipe verdict measured later): never
  decided, so the cell runs MAX_WARM.

A cell with no verdict stops at MIN_WARM: no further repetition can change a verdict that does
not exist. The bootstrap is deterministic: B resamples from a generator seeded by the rule
version, the cell key and the repetition count, so the same series always gives the same
decision.

Usage:
    python3 -I bench/stopping.py --self-test
"""

import hashlib
import random
import statistics
import subprocess
import sys
import os

RULE = "R53 v1"
MIN_WARM = 5
MAX_WARM = 10
B = 2000
LEVEL = 0.95
RSS_MARGIN = 0.10


def seed(cell_key, k):
    return int(hashlib.sha256(("%s|%s|%d" % (RULE, cell_key, k)).encode()).hexdigest()[:16], 16)


def percentile_interval(values):
    """The 95% percentile interval of a list of bootstrap statistics."""
    s = sorted(values)
    n = len(s)
    lo = s[int((1 - LEVEL) / 2 * n)]
    hi = s[min(n - 1, int((1 + LEVEL) / 2 * n))]
    return lo, hi


def bootstrap(samples, stat, rng):
    out = []
    for _ in range(B):
        out.append(stat([rng.choices(x, k=len(x)) for x in samples]))
    return percentile_interval(out)


def side(lo, hi, threshold):
    if hi <= threshold:
        return "pass"
    if lo > threshold:
        return "miss"
    return None


def evaluate_one(spec, rng):
    kind, thr = spec["kind"], spec.get("threshold")
    out = {"name": spec["name"], "kind": kind, "threshold": thr}
    if kind == "pending":
        out.update(decided=None, why=spec.get("why", "the partner cell is measured later"))
        return out
    if kind == "median_le":
        xs = spec["sample"]
        lo, hi = bootstrap([xs], lambda r: statistics.median(r[0]), rng)
        out.update(statistic=statistics.median(xs), interval=[lo, hi], decided=side(lo, hi, thr))
    elif kind == "ratio_le":
        num, den = spec["numerator"], spec["denominator"]
        lo, hi = bootstrap([num, den], lambda r: statistics.median(r[0]) / statistics.median(r[1]), rng)
        out.update(statistic=statistics.median(num) / statistics.median(den), interval=[lo, hi],
                   decided=side(lo, hi, thr))
    elif kind == "max_le":
        m = max(spec["sample"])
        out.update(statistic=m, decided="miss" if m > thr else "pass" if m <= (1 - RSS_MARGIN) * thr else None)
    elif kind == "each_le":
        pairs = spec["pairs"]   # [(value, its own threshold)]
        if any(v > t for v, t in pairs):
            d = "miss"
        elif all(v <= (1 - RSS_MARGIN) * t for v, t in pairs):
            d = "pass"
        else:
            d = None
        out.update(statistic=max(v - t for v, t in pairs), decided=d)
    else:
        raise ValueError(kind)
    return out


def decide(cell_key, warm_validated, specs, max_warm=MAX_WARM, min_warm=MIN_WARM):
    """(stop, reason, evaluations) after `warm_validated` validated warm repetitions."""
    min_warm = min(min_warm, max_warm)
    k = warm_validated
    if k >= max_warm:
        return True, "maximum of %d warm repetitions reached" % max_warm, []
    if k < min_warm:
        return False, "minimum of %d warm repetitions not reached" % min_warm, []
    if not specs:
        return True, "no published verdict depends on this cell: stopped at the minimum of %d" % min_warm, []
    rng = random.Random(seed(cell_key, k))
    evals = [evaluate_one(s, rng) for s in specs]
    if all(e["decided"] for e in evals):
        return True, "every verdict decided after %d warm repetitions: %s" % (
            k, ", ".join("%s %s" % (e["name"], e["decided"]) for e in evals)), evals
    open_ = [e["name"] for e in evals if not e["decided"]]
    return False, "undecided: %s" % ", ".join(open_), evals


def record(cell_key, warm_used, reason, evals, specs):
    """The per-cell stopping record written into results.json (contracts/stopping-rule.md)."""
    return {"rule": RULE, "min_warm": MIN_WARM, "max_warm": MAX_WARM, "bootstrap_resamples": B,
            "level": LEVEL, "rss_margin": RSS_MARGIN, "cell_key": cell_key, "warm_used": warm_used,
            "reason": reason, "verdicts": [s["name"] for s in specs], "last_evaluation": evals}


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        here = os.path.dirname(os.path.abspath(__file__))
        sys.exit(subprocess.run([sys.executable, "-I", os.path.join(here, "stopping_tests.py")]).returncode)
    print(__doc__.strip(), file=sys.stderr)
    sys.exit(2)
