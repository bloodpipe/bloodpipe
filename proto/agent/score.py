#!/usr/bin/env python3
"""Score U0 against docs/utility-gate.md. Prints markdown tables and the verdicts.

Usage: score.py AGENT_RESULTS_JSON SCRIPTED_RESULTS_JSON [--void T15]

Definitions, fixed before scoring:
- Accuracy per task and tool: correct agent runs / runs (normalised answers, see measure.py).
- Fabricated attribution: an incorrect answer that asserts a stage, standout metric,
  location, change, host, job group or hot key that the ground truth contradicts:
  a scalar attribution field with a different non-null value, or a list attribution
  field containing an item the expectation lacks. "unanswerable" and omissions are not
  fabrications.
- Cost: estimated input tokens read from tool output (tool output bytes / 4).
- Criterion 3 core tasks: T01, T03, T04, T05; medians pooled over all core runs per tool.
- Criterion 4: per task, for every baseline b, proto accuracy > b, or equal accuracy and
  lower median cost.
"""

import json
import statistics as S
import sys

TOOLS = ["jq", "shs", "proto"]
BASE = ["jq", "shs"]
CORE = ["T01", "T03", "T04", "T05"]
ATTR_SCALAR = {"stage_id", "attempt_id", "standout", "location", "job_group", "hot_key_determinable",
               "slowest_task_index"}
ATTR_LIST = {"tail_stage_ids", "retried_stage_ids", "changes", "killed_attempt_hosts", "disk_spill_stage_ids"}


def fabricated(r, expected):
    if r["correct"] or not isinstance(r.get("norm_answer"), dict):
        return False
    a = r["norm_answer"]
    for k, v in expected.items():
        if k not in a:
            continue
        got = a[k]
        if k in ATTR_SCALAR and got is not None and got != v:
            if k == "hot_key_determinable" and got is False:
                continue
            return True
        if k in ATTR_LIST and isinstance(got, list) and isinstance(v, list):
            if any(x not in v for x in got):
                return True
    return False


def med(xs):
    xs = [x for x in xs if x is not None]
    return S.median(xs) if xs else None


def main(agent_path, scripted_path, void):
    sys.path.insert(0, __file__.rsplit("/", 1)[0])
    from measure import normalise
    plan_exp = {}
    runs = json.load(open(agent_path))
    for rid, r in runs.items():
        r["norm_answer"] = normalise(r["answer"])
    frozen = json.load(open(__file__.rsplit("/proto/", 1)[0] + "/eval/ground-truth.frozen.json"))
    tasks = sorted({r["task"] for r in runs.values()})
    out = []
    per = {}
    for t in tasks:
        for tool in TOOLS:
            rs = sorted([r for r in runs.values() if r["task"] == t and r["tool"] == tool], key=lambda r: r["rep"])
            fab = sum(fabricated(r, frozen["instances"][r["instance"]]["expected"]) for r in rs)
            per[(t, tool)] = {
                "n": len(rs), "correct": sum(r["correct"] for r in rs), "fab": fab,
                "calls": med([r["tool_calls"] for r in rs]), "turns": med([r["turns"] for r in rs]),
                "tok": med([r["est_tokens"] for r in rs]), "billed": med([r["billed_input_tokens"] for r in rs]),
                "wall": med([r["wall_ms"] for r in rs]), "bytes": med([r["tool_output_bytes"] for r in rs]),
                "strict": sum(r["correct_strict_types"] for r in rs),
                "runs": rs,
            }
    live = [t for t in tasks if t not in void]

    out.append("## Agent runs per task\n")
    out.append("Medians over three runs. Tokens are tool output bytes divided by four; billed input is the provider's count across the session, including the fixed system prompt.\n")
    out.append("| Task | Tool | Correct | Fabricated | Median calls | Median turns | Median est. tokens | Median billed input | Median wall s |")
    out.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for t in tasks:
        for tool in TOOLS:
            p = per[(t, tool)]
            out.append("| %s | %s | %d/%d | %d | %s | %s | %s | %s | %.1f |" % (
                t, tool, p["correct"], p["n"], p["fab"], p["calls"], p["turns"], p["tok"], p["billed"], p["wall"] / 1000))

    out.append("\n## Agent runs per instance\n")
    out.append("| Run | Instance | Correct | Calls | Turns | Tool output bytes | Billed input | Answer |")
    out.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for rid in sorted(runs):
        r = runs[rid]
        out.append("| %s | %s | %s | %d | %d | %d | %d | `%s` |" % (
            rid, r["instance"], "yes" if r["correct"] else "no", r["tool_calls"], r["turns"],
            r["tool_output_bytes"], r["billed_input_tokens"], json.dumps(r["answer"]).replace("|", "\\|")))

    # Criterion 1
    c1_fail = [t for t in live if per[(t, "proto")]["correct"] < max(per[(t, b)]["correct"] for b in BASE)]
    # Criterion 2
    fab = {tool: sum(per[(t, tool)]["fab"] for t in live) for tool in TOOLS}
    best_fab = min(fab[b] for b in BASE)
    cand_c = [r for r in runs.values() if r["tool"] == "proto" and r["instance"] == "T04-sleep"]
    cand_c_fab = sum(fabricated(r, frozen["instances"]["T04-sleep"]["expected"]) for r in cand_c)
    c2 = fab["proto"] <= best_fab and cand_c_fab == 0
    # Criterion 3
    core = {tool: [r for r in runs.values() if r["tool"] == tool and r["task"] in CORE] for tool in TOOLS}
    core_tok = {tool: med([r["est_tokens"] for r in core[tool]]) for tool in TOOLS}
    core_calls = {tool: med([r["tool_calls"] for r in core[tool]]) for tool in TOOLS}
    best_tok = min(core_tok[b] for b in BASE)
    best_calls = min(core_calls[b] for b in BASE)
    c3 = core_tok["proto"] <= best_tok / 2 or core_calls["proto"] <= best_calls / 2
    # Criterion 4
    wins = []
    for t in live:
        p = per[(t, "proto")]
        ok = True
        for b in BASE:
            q = per[(t, b)]
            if p["correct"] > q["correct"]:
                continue
            if p["correct"] == q["correct"] and p["tok"] < q["tok"]:
                continue
            ok = False
        if ok:
            wins.append(t)
    c4 = len(wins) >= 0.6 * len(live)

    out.append("\n## Criteria\n")
    out.append("Tasks counted: %s%s.\n" % (", ".join(live), " (void: %s)" % ", ".join(void) if void else ""))
    out.append("| Criterion | Measure | Result |")
    out.append("| --- | --- | --- |")
    out.append("| 1. Never less correct | Tasks where proto accuracy is below the best baseline: %s | **%s** |" % (
        ", ".join("%s (%d/3 against %d/3)" % (t, per[(t, 'proto')]['correct'], max(per[(t, b)]['correct'] for b in BASE)) for t in c1_fail) or "none",
        "pass" if not c1_fail else "fail"))
    out.append("| 2. Fewer fabrications | Fabricated attributions: jq %d, shs %d, proto %d; proto on candidate C (T04-sleep) %d | **%s** |" % (
        fab["jq"], fab["shs"], fab["proto"], cand_c_fab, "pass" if c2 else "fail"))
    out.append("| 3. Clearly cheaper on core tasks | Median est. tokens: jq %s, shs %s, proto %s (needs at most %s). Median calls: jq %s, shs %s, proto %s (needs at most %s) | **%s** |" % (
        core_tok["jq"], core_tok["shs"], core_tok["proto"], best_tok / 2,
        core_calls["jq"], core_calls["shs"], core_calls["proto"], best_calls / 2, "pass" if c3 else "fail"))
    out.append("| 4. Wins overall | Tasks where proto beats every baseline: %d of %d (%s); needs %.1f | **%s** |" % (
        len(wins), len(live), ", ".join(wins) or "none", 0.6 * len(live), "pass" if c4 else "fail"))
    verdict = ("fails criterion 1 or 2: stop slice 001 before implement and revise the report contract"
               if (c1_fail or not c2) else
               ("passes all four: slice 001 proceeds" if (c3 and c4) else
                "passes 1 and 2 but fails 3 or 4: correct but not worth a product; propose a smaller scope"))
    out.append("\nOutcome: **%s**.\n" % verdict)

    # Scripted
    sc = json.load(open(scripted_path))
    out.append("## Scripted runs per task\n")
    out.append("Totals over each task's instances. Steps and bytes in brackets exclude schema-discovery steps. History Server wall time is warm.\n")
    out.append("| Task | Tool | Correct | Steps | Wall ms | Output bytes | Est. tokens |")
    out.append("| --- | --- | --- | --- | --- | --- | --- |")
    for t in sorted({r["task"] for r in sc["results"]}):
        for tool in TOOLS:
            rs = [r for r in sc["results"] if r["task"] == t and r["tool"] == tool]
            if not rs:
                continue
            out.append("| %s | %s | %d/%d | %d (%d) | %.0f | %d (%d) | %d |" % (
                t, tool, sum(r["correct"] for r in rs), len(rs), sum(r["steps"] for r in rs),
                sum(r["steps_excl_discover"] for r in rs), sum(r["wall_ms"] for r in rs),
                sum(r["output_bytes"] for r in rs), sum(r["output_bytes_excl_discover"] for r in rs),
                sum(r["est_tokens"] for r in rs)))
    wrong = [r for r in sc["results"] if not r["correct"]]
    out.append("\nScripted runs graded wrong:\n")
    for r in sorted(wrong, key=lambda r: (r["tool"], r["instance"])):
        bad = ", ".join("%s: got %s, expected %s" % (k, json.dumps(v["got"]), json.dumps(v["expected"]))
                        for k, v in r["fields"].items() if not v["ok"])
        out.append("- %s, %s: %s." % (r["tool"], r["instance"], bad))
    cold = sc.get("shs_cold_starts", [])
    if cold:
        ok = [c["cold_to_replayed_ms"] for c in cold if not c["missing"]]
        out.append("\nHistory Server cold start, launch to replayed: median %d ms over %d servers (range %d to %d); %d servers never listed the SparkDoctor app and timed out at about 120 s." % (
            S.median(ok), len(ok), min(ok), max(ok), len(cold) - len(ok)))
    print("\n".join(out))


if __name__ == "__main__":
    void = sys.argv[sys.argv.index("--void") + 1].split(",") if "--void" in sys.argv else []
    main(sys.argv[1], sys.argv[2], void)
