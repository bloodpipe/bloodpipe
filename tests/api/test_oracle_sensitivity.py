#!/usr/bin/env python3
"""A regression guard on the oracle (task T088; SO-07; ADR 0006 decision 8).

Takes a golden body `bloodpipe api` matches byte for byte, then:
- swaps two members of a copy, and requires eval/parity/diff.py's
  compare() to report a difference;
- swaps the three epoch members of an attempt, and requires equality noted
  `N6`;
- re-indents the body, and requires the note `whitespace`, which task
  T050's strict rules count as a difference.

Usage:
    python3 -I tests/api/test_oracle_sensitivity.py
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib  # noqa: E402


def golden(input_id, path):
    check = lib._check_module()
    man, resp, blob = check.load_golden(os.path.join(lib.COMMITTED, input_id))
    logdir, _err = check.stage(man)
    for e in resp:
        if e["path"] == path:
            log = os.path.join(logdir, man["staged_log_directory"][0]["name"])
            return log, check.read_body(blob, e, logdir), man["incomplete"]
    raise SystemExit("no golden for %s" % path)


def swap_first_two(obj):
    keys = list(obj)
    keys[0], keys[1] = keys[1], keys[0]
    return {k: obj[k] for k in keys}


def main():
    lib.binary()
    lib._check_module()
    import diff  # noqa: E402  (eval/parity/diff.py, put on sys.path by check.py)

    failures = []
    app = "local-1798569272368"
    log, body, incomplete = golden("fx1-4.1.4-plain", "/applications/%s/jobs" % app)
    r = lib.api([log, "/applications/%s/jobs" % app])
    if r.out != body + b"\n" and r.out != body:
        failures.append("api no longer matches the chosen golden byte for byte")
    jobs = json.loads(body)
    swapped = [swap_first_two(jobs[0])] + jobs[1:]
    text = json.dumps(swapped, indent=2, separators=(",", " : ")).encode()
    exact, ok, note = diff.compare((200, body), (200, text), incomplete)
    if ok:
        failures.append("two swapped members compare equal (%s)" % note)

    alog, abody, ainc = golden("fx1-4.1.4-plain", "/applications/%s" % app)
    info = json.loads(abody)
    att = info["attempts"][0]
    order = [k for k in att if not k.endswith("Epoch")] + ["startTimeEpoch", "lastUpdatedEpoch", "endTimeEpoch"]
    info["attempts"][0] = {k: att[k] for k in order}
    epoch = json.dumps(info, indent=2, separators=(",", " : ")).encode()
    exact, ok, note = diff.compare((200, abody), (200, epoch), ainc)
    if not (ok and not exact and "N6" in note.split("+")):
        failures.append("swapped epoch members: %s %s %r" % (exact, ok, note))

    reindented = json.dumps(jobs, indent=4, separators=(",", ": ")).encode()
    exact, ok, note = diff.compare((200, body), (200, reindented), incomplete)
    if not (ok and note == "whitespace"):
        failures.append("re-indented body: %s %s %r" % (exact, ok, note))
    strict = lib.Outcome("fx1-4.1.4-plain", "/jobs", exact, ok, note, []).strict_failure()
    if strict is None:
        failures.append("the strict rules accept a whitespace-only match")

    for f in failures:
        print("FAIL " + f)
    if failures:
        return 1
    print("ok the oracle reports member order, N6 and layout")
    return 0


if __name__ == "__main__":
    sys.exit(main())
