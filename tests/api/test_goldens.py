#!/usr/bin/env python3
"""Compare `bloodpipe api` with the committed History Server goldens (task T050).

Runs every golden request of the slice-001 inputs (`eval-*`, `fx1-*-plain`,
`fx1-*-abrupt-plain`) by default, or of the inputs the globs name, through
goldens/check.py's staging, exit map
(`spec001`) and eval/parity/diff.py's compare(), and applies the strict
rules: any difference fails; a `whitespace` note fails (equal only after
re-serialising, which would hide layout, double and escape defects); a
normalisation the golden does not list for that response in
responses.jsonl fails; at least 95% of responses must match exactly.
Differences are listed by endpoint class (API-03, API-05, API-07, API-08;
SO-07). The oracle is the History Server goldens alone.

Slice 002 (task T060): every FX1 capture (rolling, compressed, gated codecs,
abrupt, FX2) and every set golden of task T006 run as `'fx1-*' 'set-*'`, in
CI's goldens-002 job, split with `--shard K/N` into parts of about equal
response counts; an input the History Server does not list must be refused
or listed as nothing, never answered.

Usage:
    python3 -I tests/api/test_goldens.py [--shard K/N] [ID-or-glob ...]
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib  # noqa: E402

CMD = "./bloodpipe api {log} {endpoint}"
MIN_EXACT = 0.95


def main(argv):
    lib.binary()
    part = None
    if argv[:1] == ["--shard"]:
        part, argv = argv[1], argv[2:]
    ids = lib.golden_ids(argv or None)
    if part:
        ids = lib.shard(ids, part)
        print("shard %s: %d inputs" % (part, len(ids)))
    if not ids:
        print("FAIL no golden input matches %s" % (argv or lib.SLICE_001))
        return 1
    outcomes, skipped = lib.compare_goldens(CMD, ids)
    # Inputs the History Server does not list: api must refuse them with a
    # named cause, or (SHS-09) list nothing as it does; never load more.
    unlisted = lib.unlisted_verdicts(CMD, ids)
    loads_more = [(i, v, c) for i, v, c in unlisted if v not in ("refuses", "lists nothing")]
    print("%d inputs the History Server does not list: %d refused, %d listing nothing" % (
        len(unlisted), sum(v == "refuses" for _, v, _ in unlisted), sum(v == "lists nothing" for _, v, _ in unlisted)))
    skipped = [(i, w) for i, w in skipped if w != "not listed by the History Server"]
    s = lib.summarise(outcomes)
    print("%d responses over %d inputs: exact %d (%.2f%%), normalised %s"
          % (s["responses"], len(ids) - len(skipped), s["exact"], 100 * s["exact_share"], s["normalised"] or "none"))
    for input_id, why in skipped:
        print("skipped %s: %s" % (input_id, why))
    bad = 0
    by_class = {}
    for o, why in s["failures"]:
        by_class.setdefault(lib.endpoint_class(o.path), []).append((o, why))
    for cls in sorted(by_class):
        print("FAIL %s: %d" % (cls, len(by_class[cls])))
        for o, why in by_class[cls][:5]:
            print("  %s %s: %s" % (o.input_id, o.path, why))
        bad += len(by_class[cls])
    if s["responses"] and s["exact_share"] < MIN_EXACT:
        print("FAIL exact share %.2f%% is below %.0f%%" % (100 * s["exact_share"], 100 * MIN_EXACT))
        bad += 1
    for input_id, verdict, code in loads_more:
        print("FAIL %s: not listed by the History Server, but api %s (exit %s)" % (input_id, verdict, code))
        bad += 1
    if skipped:
        print("FAIL %d inputs were skipped" % len(skipped))
        bad += 1
    if bad:
        return 1
    print("ok every response matches under the strict rules")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
