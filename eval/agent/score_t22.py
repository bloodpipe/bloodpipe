#!/usr/bin/env python3
"""Score the T22 agent runs: gate 2 criteria 3 to 5, SC-01 and SC-06.

Usage: score_t22.py WORK [--results FILE ...] [--review FILE] [--out DIR]

WORK holds setup_t22.py's plan.json and proto/agent/measure.py's
agent-results*.json (or name them with --results). Writes DIR/T22-runs.json,
one data-model EvaluationRun record per planned run, and DIR/T22-tables.md,
the three criteria tables plus the per-task and per-run tables. DIR defaults
to WORK; publication to eval/results/ is task T046.

Follows specs/004-captures-scale-evaluation/contracts/evaluation.md "Scoring".
Grading is eval/run.py's grade() after U0's normalisation (measure.py),
regraded here from eval/ground-truth.frozen.json; the fabrication rule and
medians are U0's (score3.py). Both scripts are imported unchanged (R50).

- Voids (EVL-10): T15 is void (docs/utility-gate.md, accepted correction),
  plus any task in the review file's "voids" ({"T05": "reason"}). A void task
  leaves every criterion for every arm, and its records carry the reason.
- Gate 2 (EVL-06): api against shs on runs 1 to 3. Criterion 3: per task of
  T01 to T11, api correct runs >= shs correct runs. Criterion 4: no api
  fabrication over T01 to T14, and none on T04-sleep. Criterion 5: pooled over
  T01 to T11, median estimated tokens api <= 1.2 x shs and median tool calls
  api <= shs + 1, compared exactly.
- SC-01 (EVL-07): each of api and analyse against jq and shs, runs 1 to 10 of
  T01 to T11. Correct runs >= the better baseline's minus one (a difference
  within one instance counts as equal), and medians of tool calls, session
  wall time and billed input strictly lower than each baseline's.
- SC-06 (EVL-08): the same rule on the second workload's instances only (any
  input public or from the 3.5.10 capture).
- Compliance: every tool call is the shell, and every command it starts is in
  the arm's allowed list; the review file's "compliance"
  ({"RUN": {"ok": true, "note": "..."}}) records a reviewer's decision instead.

A criterion whose population lacks a measured run is "incomplete", never pass.
"""

import argparse
import glob
import json
import os
import re
import sys
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "proto", "agent"))
import measure  # noqa: E402
import score3  # noqa: E402
from setup_t22 import ARMS, workload  # noqa: E402

GATE = score3.GATE
COUNTED_FAB = ["T%02d" % i for i in range(1, 15)]
BLOODPIPE = ["api", "analyse"]
BASELINES = ["jq", "shs"]
VOIDS = {"T15": "ground truth wrong for its capture: the generating SQL expression in the log determines the hot "
                "key (docs/utility-gate.md, accepted correction)"}
CANDIDATE_C = "T04-sleep"
LIMIT = 20
SHELL_TOOLS = {"bash", "shell"}
PROGRAMS = {"jq": {"jq", "grep", "head", "tail", "wc", "sort", "ls", "zstd"}, "shs": {"shs", "jq"},
            "api": {"api", "jq"}, "analyse": {"bloodpipe", "jq"}}
KEYWORDS = {"do", "then", "else", "elif", "if", "while", "until", "!", "{", "time"}
SKIP = {"for", "select", "case", "in", "done", "fi", "esac", "}"}
COST = ["tool_calls", "session_wall_s", "billed_input_tokens"]
COST_NAMES = {"tool_calls": "tool calls", "session_wall_s": "session wall s", "billed_input_tokens": "billed input"}


def segments(cmd):
    """Split a shell command at unquoted operators; single-quoted text is never split."""
    out, cur, quote, i = [], "", None, 0
    while i < len(cmd):
        c = cmd[i]
        if quote == "'":
            cur += c
            quote = None if c == "'" else quote
        elif c == "\\" and i + 1 < len(cmd):
            cur += cmd[i:i + 2]
            i += 1
        elif c == "'" and quote is None:
            cur, quote = cur + c, "'"
        elif c == '"':
            cur, quote = cur + c, None if quote == '"' else '"'
        elif cmd.startswith("$(", i) or c == "`":
            out.append(cur)
            cur = ""
            i += 1 if c == "`" else 2
            continue
        elif quote is None and c in "|;&\n()":
            out.append(cur)
            cur = ""
        else:
            cur += c
        i += 1
    return out + [cur]


def programs(cmd):
    found = []
    for seg in segments(cmd):
        words = [w.strip("'\"") for w in seg.split()]
        words = [w for w in words if w]
        while words and (re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[0]) or words[0] in KEYWORDS):
            words.pop(0)
        if not words or words[0] in SKIP or re.match(r"^[0-9]*[<>]", words[0]):
            continue
        found.append(os.path.basename(words[0]))
    return found


def violations(arm, commands):
    bad = []
    for c in commands or []:
        if c.get("tool") not in SHELL_TOOLS:
            bad.append("tool:%s" % c.get("tool"))
            continue
        inp = c.get("input")
        cmd = inp.get("command", "") if isinstance(inp, dict) else str(inp or "")
        bad += [p for p in programs(cmd) if p not in PROGRAMS[arm]]
    return list(dict.fromkeys(bad))


def regrade(r, expected):
    """measure.py's rule, from the frozen expectation."""
    if not r.get("parsed"):
        return False
    ok = measure.grade(expected, measure.normalise(r["answer"]))[0]
    if r["answer"] == "unanswerable":
        ok = expected == {"hot_key_determinable": False}
    return ok and r["tool_calls"] <= LIMIT


def records(plan_doc, results, frozen, review):
    voids = dict(VOIDS, **(review.get("voids") or {}))
    overrides = review.get("compliance") or {}
    model = plan_doc["header"]["model"]
    out = []
    for p in plan_doc["plan"]:
        r = results.get(p["run_id"])
        inst = frozen["instances"][p["instance"]]
        rec = {"run_id": p["run_id"], "arm": p["tool"], "task": p["task"], "instance": p["instance"],
               "repetition": p["rep"], "workload": workload(inst["inputs"]), "model": model}
        if r is None:
            rec.update(answer=None, correct=None, fabricated=None, tool_calls=None, turns=None,
                       tool_output_bytes=None, estimated_tokens=None, billed_input_tokens=None,
                       session_wall_s=None, compliance=None, compliance_violations=None)
        else:
            ok = regrade(r, inst["expected"])
            fab = bool(r.get("parsed")) and score3.fabricated(
                {"correct": ok, "norm_answer": measure.normalise(r["answer"])}, inst["expected"])
            bad = violations(p["tool"], r.get("commands"))
            comp = not bad
            if p["run_id"] in overrides:
                comp = bool(overrides[p["run_id"]]["ok"])
                bad = bad + ["reviewer: %s" % overrides[p["run_id"]].get("note", "")]
            rec.update(answer=r["answer"], correct=ok, fabricated=fab, tool_calls=r["tool_calls"],
                       turns=r["turns"], tool_output_bytes=r["tool_output_bytes"],
                       estimated_tokens=r["est_tokens"], billed_input_tokens=r["billed_input_tokens"],
                       session_wall_s=None if r.get("wall_ms") is None else r["wall_ms"] / 1000,
                       compliance=comp, compliance_violations=bad)
        rec["void"] = voids.get(p["task"])
        out.append(rec)
    return out, voids


def select(recs, arm=None, tasks=None, reps=None, wl=None):
    return [r for r in recs if r["void"] is None and (arm is None or r["arm"] == arm)
            and (tasks is None or r["task"] in tasks) and (reps is None or r["repetition"] in reps)
            and (wl is None or r["workload"] == wl)]


def missing(rs):
    return [r["run_id"] for r in rs if r["correct"] is None]


def med(rs, key):
    return score3.med([r[key] for r in rs])


def gate2(recs):
    reps = range(1, 4)
    pop = select(recs, None, GATE, reps)
    fab_pop = select(recs, None, COUNTED_FAB, reps)
    gone = missing([r for r in pop + fab_pop if r["arm"] in ("api", "shs")])
    g = {"runs_per_arm": len(select(recs, "api", GATE, reps)), "missing": sorted(set(gone))}
    worse = []
    for t in GATE:
        a = select(recs, "api", [t], reps)
        s = select(recs, "shs", [t], reps)
        if a and sum(bool(r["correct"]) for r in a) < sum(bool(r["correct"]) for r in s):
            worse.append(t)
    g["worse"] = worse
    g["correct"] = {arm: (sum(bool(r["correct"]) for r in select(recs, arm, GATE, reps)),
                          len(select(recs, arm, GATE, reps))) for arm in ARMS}
    g["fabrications"] = {arm: sum(bool(r["fabricated"]) for r in select(recs, arm, COUNTED_FAB, reps)) for arm in ARMS}
    g["candidate_c"] = sum(bool(r["fabricated"]) for r in select(recs, "api", COUNTED_FAB, reps)
                           if r["instance"] == CANDIDATE_C)
    g["tokens"] = {arm: med(select(recs, arm, GATE, reps), "estimated_tokens") for arm in ARMS}
    g["calls"] = {arm: med(select(recs, arm, GATE, reps), "tool_calls") for arm in ARMS}
    failed = []
    if g["tokens"]["api"] is None or g["tokens"]["shs"] is None or \
            Fraction(g["tokens"]["api"]) * 5 > Fraction(g["tokens"]["shs"]) * 6:
        failed.append("tokens")
    if g["calls"]["api"] is None or g["calls"]["shs"] is None or \
            Fraction(g["calls"]["api"]) > Fraction(g["calls"]["shs"]) + 1:
        failed.append("calls")
    g["c5_failed"] = failed
    if gone:
        g["c3"] = g["c4"] = g["c5"] = "incomplete"
    else:
        g["c3"] = "fail" if worse else "pass"
        g["c4"] = "pass" if g["fabrications"]["api"] == 0 and g["candidate_c"] == 0 else "fail"
        g["c5"] = "fail" if failed else "pass"
    return g


def sc(recs, wl=None):
    out = {}
    reps = range(1, 11)
    for arm in BLOODPIPE:
        pops = {a: select(recs, a, GATE, reps, wl) for a in [arm] + BASELINES}
        gone = missing([r for rs in pops.values() for r in rs])
        c = {a: sum(bool(r["correct"]) for r in rs) for a, rs in pops.items()}
        best = max(c[b] for b in BASELINES)
        v = {"runs": len(pops[arm]), "correct": c[arm], "better_baseline_correct": best,
             "baseline_correct": {b: c[b] for b in BASELINES}, "missing": gone,
             "correctness": "pass" if c[arm] >= best - 1 else "fail", "medians": {}, "values": {}}
        for key in COST:
            v["values"][key] = {a: med(rs, key) for a, rs in pops.items()}
            mine = v["values"][key][arm]
            v["medians"][key] = {}
            for b in BASELINES:
                theirs = v["values"][key][b]
                v["medians"][key][b] = ("incomplete" if mine is None or theirs is None else
                                        "lower" if mine < theirs else "not lower")
        flat = [x for m in v["medians"].values() for x in m.values()]
        if gone or "incomplete" in flat or not pops[arm]:
            v["verdict"] = "incomplete"
        else:
            v["verdict"] = "holds" if v["correctness"] == "pass" and all(x == "lower" for x in flat) \
                else "does not hold"
        out[arm] = v
    return out


def score(plan_doc, results, frozen, review=None):
    recs, voids = records(plan_doc, results, frozen, review or {})
    s = {"records": recs, "voids": voids, "gate2": gate2(recs), "sc01": sc(recs), "sc06": sc(recs, "second")}
    s["tables"] = tables(s)
    return s


def fmt(x):
    return score3.fmt(x)


def sc_table(title, intro, v):
    out = ["", "### " + title, "", intro, "",
           "| Arm | Runs | Correct | Better baseline correct | Correctness | Median tool calls | "
           "Median session wall s (agent session time) | Median billed input | Verdict |",
           "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for arm in BLOODPIPE:
        x = v[arm]
        cells = []
        for key in COST:
            vals = x["values"][key]
            cells.append("%s against jq %s (%s), shs %s (%s)" % (
                fmt(vals[arm]), fmt(vals["jq"]), x["medians"][key]["jq"], fmt(vals["shs"]), x["medians"][key]["shs"]))
        out.append("| %s | %d | %d | %d (jq %d, shs %d) | %s | %s | **%s** |" % (
            arm, x["runs"], x["correct"], x["better_baseline_correct"], x["baseline_correct"]["jq"],
            x["baseline_correct"]["shs"], x["correctness"], " | ".join(cells), x["verdict"]))
    return out


def tables(s):
    g, recs = s["gate2"], s["records"]
    voids = ", ".join("%s (%s)" % (t, s["voids"][t]) for t in sorted(s["voids"]))
    out = ["### Gate 2 criteria 3 to 5", "",
           "The `api` arm against the `shs` arm on runs 1 to 3 (U0's instances), T01 to T11; fabrications over "
           "T01 to T14. Void: %s." % voids, "",
           "| Criterion | Measure | Result |", "| --- | --- | --- |",
           "| 3. Never less correct than SHS (T01 to T11) | Tasks where api accuracy is below shs: %s | **%s** |" % (
               ", ".join(g["worse"]) or "none", g["c3"]),
           "| 4. No fabrications (T01 to T14) | Fabricated attributions: %s; api on candidate C (T04-sleep) %d "
           "| **%s** |" % (", ".join("%s %d" % (a, g["fabrications"][a]) for a in ARMS), g["candidate_c"], g["c4"]),
           "| 5. Cost parity (T01 to T11, %d runs per arm) | Median est. tokens: api %s, shs %s (limit %s). Median "
           "calls: api %s, shs %s (limit %s) | **%s** |" % (
               g["runs_per_arm"], fmt(g["tokens"]["api"]), fmt(g["tokens"]["shs"]),
               fmt(None if g["tokens"]["shs"] is None else float(Fraction(g["tokens"]["shs"]) * 6 / 5)),
               fmt(g["calls"]["api"]), fmt(g["calls"]["shs"]),
               fmt(None if g["calls"]["shs"] is None else g["calls"]["shs"] + 1),
               g["c5"] if not g["c5_failed"] or g["c5"] != "fail" else "fail (%s)" % ", ".join(g["c5_failed"]))]
    if g["missing"]:
        out += ["", "Unmeasured runs: %s." % ", ".join(g["missing"])]
    agent = [g[c] for c in ("c3", "c4", "c5")]
    outcome = ("criteria 3 to 5 pass" if all(x == "pass" for x in agent) else
               "incomplete: not every run was measured" if "incomplete" in agent else
               "agent criteria fail: reported for the owner to decide; not tuned or rerun without an accepted change")
    out += ["", "Accuracy on T01 to T11, runs 1 to 3: " +
            ", ".join("%s %d/%d" % (a, *g["correct"][a]) for a in ARMS) + ".", "",
            "Outcome under `docs/utility-gate-2.md`: **%s**." % outcome]
    out += sc_table("SC-01", "Each Bloodpipe arm against `jq` and `shs`, runs 1 to 10, T01 to T11. Correct counts "
                    "within one of the better baseline's count as equal; every median must be strictly lower than "
                    "each baseline's. Session wall time is agent session time, not a measurement of any tool.",
                    s["sc01"])
    out += sc_table("SC-06", "As SC-01, on the second workload's instances only (the public inputs and the 3.5.10 "
                    "capture), counted separately.", s["sc06"])
    out += ["", "### Agent runs per task", "",
            "Runs 1 to 10 (three for T15). T12 to T15 are reported and never counted. Session wall time is agent "
            "session time.", "",
            "| Task | Arm | Correct | Fabricated | Compliant | Median calls | Median turns | Median est. tokens | "
            "Median billed input | Median session wall s |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for t in sorted({r["task"] for r in recs}):
        for arm in ARMS:
            rs = [r for r in recs if r["task"] == t and r["arm"] == arm and r["correct"] is not None]
            n = len([r for r in recs if r["task"] == t and r["arm"] == arm])
            label = t + (" (void)" if t in s["voids"] else " (not counted)" if t not in GATE else "")
            out.append("| %s | %s | %d/%d | %d | %d/%d | %s | %s | %s | %s | %s |" % (
                label, arm, sum(r["correct"] for r in rs), n, sum(r["fabricated"] for r in rs),
                sum(r["compliance"] for r in rs), len(rs), fmt(med(rs, "tool_calls")), fmt(med(rs, "turns")),
                fmt(med(rs, "estimated_tokens")), fmt(med(rs, "billed_input_tokens")),
                fmt(med(rs, "session_wall_s"))))
    out += ["", "### Agent runs per run", "",
            "| Run | Instance | Workload | Correct | Fabricated | Compliant | Calls | Turns | Tool output bytes | "
            "Billed input | Session wall s | Answer |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    yn = {True: "yes", False: "no", None: "not measured"}
    for r in recs:
        out.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | `%s` |" % (
            r["run_id"], r["instance"], r["workload"], yn[r["correct"]], yn[r["fabricated"]], yn[r["compliance"]],
            fmt(r["tool_calls"]), fmt(r["turns"]), fmt(r["tool_output_bytes"]), fmt(r["billed_input_tokens"]),
            fmt(r["session_wall_s"]), json.dumps(r["answer"]).replace("|", "\\|")))
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("work")
    ap.add_argument("--results", nargs="*")
    ap.add_argument("--review")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    with open(os.path.join(a.work, "plan.json"), encoding="utf-8") as f:
        plan_doc = json.load(f)
    with open(os.path.join(REPO, "eval", "ground-truth.frozen.json"), encoding="utf-8") as f:
        frozen = json.load(f)
    results = {}
    for path in a.results or sorted(glob.glob(os.path.join(a.work, "agent-results*.json"))):
        with open(path, encoding="utf-8") as f:
            for rid, r in json.load(f).items():
                if rid in results:
                    sys.exit("run %s is measured twice" % rid)
                results[rid] = r
    review = {}
    if a.review:
        with open(a.review, encoding="utf-8") as f:
            review = json.load(f)
    s = score(plan_doc, results, frozen, review)
    out = a.out or a.work
    os.makedirs(out, exist_ok=True)
    doc = {"model": plan_doc["header"]["model"], "voids": s["voids"],
           "verdicts": {"gate2": {k: s["gate2"][k] for k in ("c3", "c4", "c5")},
                        "sc01": {k: v["verdict"] for k, v in s["sc01"].items()},
                        "sc06": {k: v["verdict"] for k, v in s["sc06"].items()}},
           "runs": s["records"]}
    with open(os.path.join(out, "T22-runs.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, sort_keys=False, indent=1)
        f.write("\n")
    with open(os.path.join(out, "T22-tables.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(s["tables"])
    print("gate 2: criterion 3 %s, 4 %s, 5 %s; SC-01: %s; SC-06: %s" % (
        s["gate2"]["c3"], s["gate2"]["c4"], s["gate2"]["c5"],
        ", ".join("%s %s" % kv for kv in doc["verdicts"]["sc01"].items()),
        ", ".join("%s %s" % kv for kv in doc["verdicts"]["sc06"].items())))


if __name__ == "__main__":
    main()
