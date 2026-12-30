#!/usr/bin/env python3
"""Score U3's agent arm against docs/utility-gate-2.md criteria 3 to 5.

Usage: score3.py U0_RUN1_AGENT_JSON U3_API_AGENT_JSON

The jq and shs arms are U0 run 1's agent runs, unchanged. The api arm is U3's.
Grading, answer normalisation and the fabrication rule are U0's (measure.py,
score.py). T15 is void for every arm (docs/utility-gate.md, accepted
correction) and reported separately.

Criteria, applied literally:
3. For every task T01 to T11, api accuracy >= shs accuracy.
4. Zero fabricated attributions (T01 to T14, T15 being void), and none on
   candidate C (the T04-sleep instance).
5. Over all runs of T01 to T11 (pooled, 33 per arm): median estimated tokens
   api <= 1.2 x shs, and median tool calls api <= shs + 1.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from measure import normalise  # noqa: E402
from score import fabricated, med  # noqa: E402

GATE = ["T%02d" % i for i in range(1, 12)]
VOID = {"T15"}


def main(u0_path, u3_path):
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    frozen = json.load(open(os.path.join(root, "eval", "ground-truth.frozen.json")))
    u0 = json.load(open(u0_path))
    u3 = json.load(open(u3_path))
    runs = [r for r in u0.values() if r["tool"] in ("jq", "shs")] + list(u3.values())
    for r in runs:
        r["norm_answer"] = normalise(r["answer"])
        r["fab"] = fabricated(r, frozen["instances"][r["instance"]]["expected"])
    tasks = sorted({r["task"] for r in runs})
    tools = ["jq", "shs", "api"]

    def sel(t=None, tool=None, ts=None):
        return [r for r in runs if (t is None or r["task"] == t) and (tool is None or r["tool"] == tool)
                and (ts is None or r["task"] in ts)]

    out = ["### Agent runs per task", "",
           "The `jq` and `shs` rows are U0 run 1's agent runs, unchanged; `api` is the prototype API arm. "
           "Medians are over three runs. Estimated tokens are tool output bytes divided by four; billed input "
           "is the provider's count for the whole session, including the fixed system prompt.", "",
           "| Task | Tool | Correct | Fabricated | Median calls | Median turns | Median est. tokens | "
           "Median billed input | Median wall s |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for t in tasks:
        for tool in tools:
            rs = sel(t, tool)
            w = med([r["wall_ms"] for r in rs])
            out.append("| %s | %s | %d/%d | %d | %s | %s | %s | %s | %s |" % (
                t + (" (void)" if t in VOID else ""), tool, sum(r["correct"] for r in rs), len(rs),
                sum(r["fab"] for r in rs), fmt(med([r["tool_calls"] for r in rs])),
                fmt(med([r["turns"] for r in rs])), fmt(med([r["est_tokens"] for r in rs])),
                fmt(med([r["billed_input_tokens"] for r in rs])), "%.1f" % (w / 1000) if w else "-"))

    # Criterion 3
    worse = []
    for t in GATE:
        a = sum(r["correct"] for r in sel(t, "api"))
        s = sum(r["correct"] for r in sel(t, "shs"))
        if a < s:
            worse.append("%s (%d/3 against %d/3)" % (t, a, s))
    c3 = not worse
    # Criterion 4
    live = [t for t in tasks if t not in VOID]
    fabs = {tool: sum(r["fab"] for r in sel(tool=tool, ts=live)) for tool in tools}
    cand_c = sum(r["fab"] for r in sel(tool="api") if r["instance"] == "T04-sleep")
    c4 = fabs["api"] == 0 and cand_c == 0
    # Criterion 5
    tok = {tool: med([r["est_tokens"] for r in sel(tool=tool, ts=GATE)]) for tool in tools}
    calls = {tool: med([r["tool_calls"] for r in sel(tool=tool, ts=GATE)]) for tool in tools}
    c5t = tok["api"] <= 1.2 * tok["shs"]
    c5c = calls["api"] <= calls["shs"] + 1
    crit = ["", "### Criteria", "",
            "| Criterion | Measure | Result |", "| --- | --- | --- |",
            "| 3. Never less correct than SHS (T01 to T11) | Tasks where api accuracy is below shs: %s | **%s** |" % (
                ", ".join(worse) or "none", "pass" if c3 else "fail"),
            "| 4. No fabrications (T01 to T14; T15 void) | Fabricated attributions: jq %d, shs %d, api %d; api on "
            "candidate C (T04-sleep) %d | **%s** |" % (fabs["jq"], fabs["shs"], fabs["api"], cand_c,
                                                        "pass" if c4 else "fail"),
            "| 5. Cost parity (T01 to T11, 33 runs per arm) | Median est. tokens: api %s, shs %s (limit %s), jq %s. "
            "Median calls: api %s, shs %s (limit %s), jq %s | **%s** |" % (
                fmt(tok["api"]), fmt(tok["shs"]), fmt(1.2 * tok["shs"]), fmt(tok["jq"]), fmt(calls["api"]),
                fmt(calls["shs"]), fmt(calls["shs"] + 1), fmt(calls["jq"]),
                "pass" if (c5t and c5c) else "fail (%s)" % ", ".join(
                    x for x, ok in (("tokens", c5t), ("calls", c5c)) if not ok))]
    totals = {tool: (sum(r["correct"] for r in sel(tool=tool, ts=GATE)), len(sel(tool=tool, ts=GATE)))
              for tool in tools}
    crit.append("")
    crit.append("Accuracy on T01 to T11: " + ", ".join("%s %d/%d" % (k, *v) for k, v in totals.items()) + ".")
    per = ["", "### API arm per run", "",
           "| Run | Instance | Correct | Calls | Turns | Tool output bytes | Billed input | Answer |",
           "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for rid in sorted(u3):
        r = u3[rid]
        per.append("| %s | %s | %s | %d | %d | %d | %d | `%s` |" % (
            rid, r["instance"], "yes" if r["correct"] else "no", r["tool_calls"], r["turns"],
            r["tool_output_bytes"], r["billed_input_tokens"], json.dumps(r["answer"]).replace("|", "\\|")))
    print("\n".join(crit + [""] + out + per))
    return c3, c4, c5t and c5c


def fmt(x):
    if x is None:
        return "-"
    return ("%.1f" % x).rstrip("0").rstrip(".") if isinstance(x, float) else str(x)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
