#!/usr/bin/env python3
"""Score the second U0 run under docs/utility-gate.md's accepted correction.

Usage: score2.py RUN1_AGENT_JSON RUN2_PROTO_JSON SCRIPTED_RUN1_JSON SCRIPTED_RUN2_JSON

Baselines (jq, shs) are the first run's agent runs, unchanged. The proto arm is
the second run. Criterion 1 covers every task except T12 to T14; T15 is void for
every tool and reported separately. Criteria 2 to 4 use the same definitions as
score.py (fabrication, cost = median estimated tokens, core tasks T01/T03/T04/T05).
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from measure import normalise  # noqa: E402
from score import fabricated, med, BASE, CORE  # noqa: E402

TOOLS = ["jq", "shs", "proto"]
VOID = {"T15"}
C1_EXCLUDED = {"T12", "T13", "T14"}


def stats(rs, frozen):
    return {
        "n": len(rs), "correct": sum(r["correct"] for r in rs),
        "fab": sum(fabricated(r, frozen["instances"][r["instance"]]["expected"]) for r in rs),
        "calls": med([r["tool_calls"] for r in rs]), "turns": med([r["turns"] for r in rs]),
        "tok": med([r["est_tokens"] for r in rs]), "billed": med([r["billed_input_tokens"] for r in rs]),
        "wall": med([r["wall_ms"] for r in rs]),
    }


def main(run1_path, run2_path, sc1_path, sc2_path):
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    frozen = json.load(open(os.path.join(root, "eval", "ground-truth.frozen.json")))
    run1 = json.load(open(run1_path))
    run2 = json.load(open(run2_path))
    for r in list(run1.values()) + list(run2.values()):
        r["norm_answer"] = normalise(r["answer"])
    base = {k: v for k, v in run1.items() if v["tool"] in BASE}
    p1 = {k: v for k, v in run1.items() if v["tool"] == "proto"}
    p2 = {k: v for k, v in run2.items() if v["tool"] == "proto"}
    tasks = sorted({r["task"] for r in run1.values()})
    per = {}
    for t in tasks:
        for tool, pool in (("jq", base), ("shs", base), ("proto1", p1), ("proto", p2)):
            want = "proto" if tool.startswith("proto") else tool
            rs = [r for r in pool.values() if r["task"] == t and r["tool"] == want]
            per[(t, tool)] = stats(rs, frozen)
    live = [t for t in tasks if t not in VOID]
    out = []

    out.append("## Agent runs per task\n")
    out.append("The `jq` and `shs` rows are the first run's agent runs, unchanged. `proto (run 1)` is the first prototype; `proto (run 2)` is the revised one. Medians are over three runs; estimated tokens are tool output bytes divided by four; billed input is the provider's count for the whole session, including about 60,000 tokens of fixed system prompt.\n")
    out.append("| Task | Tool | Correct | Fabricated | Median calls | Median turns | Median est. tokens | Median billed input | Median wall s |")
    out.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    names = {"jq": "jq", "shs": "shs", "proto1": "proto (run 1)", "proto": "proto (run 2)"}
    for t in tasks:
        for tool in ("jq", "shs", "proto1", "proto"):
            p = per[(t, tool)]
            out.append("| %s%s | %s | %d/%d | %d | %s | %s | %s | %s | %.1f |" % (
                t, " (void)" if t in VOID else "", names[tool], p["correct"], p["n"], p["fab"], p["calls"],
                p["turns"], p["tok"], p["billed"], p["wall"] / 1000))

    out.append("\n## Prototype agent runs, run 2, per run\n")
    out.append("| Run | Instance | Correct | Calls | Turns | Tool output bytes | Billed input | Answer |")
    out.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for rid in sorted(p2):
        r = p2[rid]
        out.append("| %s | %s | %s | %d | %d | %d | %d | `%s` |" % (
            rid, r["instance"], "yes" if r["correct"] else "no", r["tool_calls"], r["turns"],
            r["tool_output_bytes"], r["billed_input_tokens"], json.dumps(r["answer"]).replace("|", "\\|")))

    # Criterion 1
    c1_tasks = [t for t in live if t not in C1_EXCLUDED]
    c1_fail = [t for t in c1_tasks if per[(t, "proto")]["correct"] < max(per[(t, b)]["correct"] for b in BASE)]
    # Criterion 2
    fab = {tool: sum(per[(t, tool)]["fab"] for t in live) for tool in ("jq", "shs", "proto")}
    cc = [r for r in p2.values() if r["instance"] == "T04-sleep"]
    cc_fab = sum(fabricated(r, frozen["instances"]["T04-sleep"]["expected"]) for r in cc)
    c2 = fab["proto"] <= min(fab[b] for b in BASE) and cc_fab == 0
    # Criterion 3
    def core(pool, tool):
        return [r for r in pool.values() if r["tool"] == tool and r["task"] in CORE]
    core_tok = {"jq": med([r["est_tokens"] for r in core(base, "jq")]),
                "shs": med([r["est_tokens"] for r in core(base, "shs")]),
                "proto": med([r["est_tokens"] for r in core(p2, "proto")]),
                "proto1": med([r["est_tokens"] for r in core(p1, "proto")])}
    core_calls = {"jq": med([r["tool_calls"] for r in core(base, "jq")]),
                  "shs": med([r["tool_calls"] for r in core(base, "shs")]),
                  "proto": med([r["tool_calls"] for r in core(p2, "proto")]),
                  "proto1": med([r["tool_calls"] for r in core(p1, "proto")])}
    best_tok = min(core_tok[b] for b in BASE)
    best_calls = min(core_calls[b] for b in BASE)
    c3 = core_tok["proto"] <= best_tok / 2 or core_calls["proto"] <= best_calls / 2
    # Criterion 4
    wins, ties, losses = [], [], []
    for t in live:
        p = per[(t, "proto")]
        ok = True
        for b in BASE:
            q = per[(t, b)]
            if p["correct"] > q["correct"] or (p["correct"] == q["correct"] and p["tok"] < q["tok"]):
                continue
            ok = False
        (wins if ok else losses).append(t)
    c4 = len(wins) >= 0.6 * len(live)

    out.append("\n## Criteria (corrected gate)\n")
    out.append("Criterion 1 covers %s. Criteria 2 and 4 cover %s. T15 is void.\n" % (
        ", ".join(c1_tasks), ", ".join(live)))
    out.append("| Criterion | Measure | Result |")
    out.append("| --- | --- | --- |")
    out.append("| 1. Never less correct | Tasks where proto accuracy is below the best baseline: %s | **%s** |" % (
        ", ".join("%s (%d/3 against %d/3)" % (t, per[(t, 'proto')]['correct'], max(per[(t, b)]['correct'] for b in BASE))
                  for t in c1_fail) or "none", "pass" if not c1_fail else "fail"))
    out.append("| 2. Fewer fabrications | Fabricated attributions: jq %d, shs %d, proto %d; proto on candidate C (T04-sleep) %d | **%s** |" % (
        fab["jq"], fab["shs"], fab["proto"], cc_fab, "pass" if c2 else "fail"))
    out.append("| 3. Clearly cheaper on core tasks | Median est. tokens: jq %s, shs %s, proto %s (run 1: %s; needs at most %s). Median calls: jq %s, shs %s, proto %s (run 1: %s; needs at most %s) | **%s** |" % (
        core_tok["jq"], core_tok["shs"], core_tok["proto"], core_tok["proto1"], best_tok / 2,
        core_calls["jq"], core_calls["shs"], core_calls["proto"], core_calls["proto1"], best_calls / 2,
        "pass" if c3 else "fail"))
    out.append("| 4. Wins overall | Tasks where proto beats every baseline: %d of %d (%s); needs %.1f | **%s** |" % (
        len(wins), len(live), ", ".join(wins) or "none", 0.6 * len(live), "pass" if c4 else "fail"))
    if c1_fail or not c2:
        verdict = "fails criterion 1 or 2: stop slice 001 before implement and revise the report contract"
    elif c3 and c4:
        verdict = "passes all four: slice 001 proceeds to implement"
    else:
        verdict = "passes 1 and 2 but fails 3 or 4: the idea is correct but not worth a product; propose a smaller scope for the owner"
    out.append("\nOutcome: **%s**.\n" % verdict)

    out.append("### Per-task comparison for criterion 4\n")
    out.append("| Task | proto correct | best baseline correct | proto median est. tokens | jq | shs | proto beats every baseline |")
    out.append("| --- | --- | --- | --- | --- | --- | --- |")
    for t in live:
        out.append("| %s | %d/3 | %d/3 | %s | %s | %s | %s |" % (
            t, per[(t, "proto")]["correct"], max(per[(t, b)]["correct"] for b in BASE), per[(t, "proto")]["tok"],
            per[(t, "jq")]["tok"], per[(t, "shs")]["tok"], "yes" if t in wins else "no"))

    out.append("\n### T15 (void, reported separately)\n")
    out.append("| Tool | Correct against the void expectation | Median calls | Median est. tokens |")
    out.append("| --- | --- | --- | --- |")
    for tool in ("jq", "shs", "proto1", "proto"):
        p = per[("T15", tool)]
        out.append("| %s | %d/3 | %s | %s |" % (names[tool], p["correct"], p["calls"], p["tok"]))

    # Scripted side by side
    sc1 = json.load(open(sc1_path))["results"]
    sc2 = json.load(open(sc2_path))["results"]
    out.append("\n## Scripted runs\n")
    out.append("Totals over each task's instances. The `jq` and `shs` rows and `proto (run 1)` come from the first scripted run; `proto (run 2)` is the revised prototype with the recipes in `eval/baselines/proto/`.\n")
    out.append("| Task | Tool | Correct | Steps | Wall ms | Output bytes | Est. tokens |")
    out.append("| --- | --- | --- | --- | --- | --- | --- |")
    for t in sorted({r["task"] for r in sc1}):
        for label, src, tool in (("jq", sc1, "jq"), ("shs", sc1, "shs"), ("proto (run 1)", sc1, "proto"), ("proto (run 2)", sc2, "proto")):
            rs = [r for r in src if r["task"] == t and r["tool"] == tool]
            if rs:
                out.append("| %s | %s | %d/%d | %d | %.0f | %d | %d |" % (
                    t, label, sum(r["correct"] for r in rs), len(rs), sum(r["steps"] for r in rs),
                    sum(r["wall_ms"] for r in rs), sum(r["output_bytes"] for r in rs), sum(r["est_tokens"] for r in rs)))
    tot = lambda src, tool: (sum(r["correct"] for r in src if r["tool"] == tool), sum(1 for r in src if r["tool"] == tool))
    out.append("\nScripted totals: jq %d/%d, shs %d/%d, proto run 1 %d/%d, proto run 2 %d/%d.\n" % (
        *tot(sc1, "jq"), *tot(sc1, "shs"), *tot(sc1, "proto"), *tot(sc2, "proto")))
    out.append("Scripted run 2 prototype runs graded wrong:\n")
    for r in sorted([r for r in sc2 if not r["correct"]], key=lambda r: r["instance"]):
        bad = ", ".join("%s: got %s, expected %s" % (k, json.dumps(v["got"]), json.dumps(v["expected"]))
                        for k, v in r["fields"].items() if not v["ok"])
        out.append("- %s: %s." % (r["instance"], bad))
    print("\n".join(out))


if __name__ == "__main__":
    main(*sys.argv[1:5])
