#!/usr/bin/env python3
"""Self-tests for eval/agent/score_t22.py (task T043; EVL-06 to EVL-08, EVL-10).

Usage: python3 -I eval/agent/score_t22_tests.py

Offline and quick: synthetic run records over the real plan (eval/tasks.json,
eval/ground-truth.frozen.json); no model, no network, no binary.
"""

import copy
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import setup_t22 as S  # noqa: E402
import score_t22 as Z  # noqa: E402


def load(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


TASK = {t["id"]: t for t in json.loads(load(os.path.join(REPO, "eval", "tasks.json")))["tasks"]}
FROZEN = json.loads(load(os.path.join(REPO, "eval", "ground-truth.frozen.json")))
PLAN = {"header": {"model": "provider/model-x"}, "plan": S.build_plan(TASK, FROZEN)}
GATE = ["T%02d" % i for i in range(1, 12)]
CMD = {"jq": "zstd -dc in/events.log | jq -c 'select(.Event == \"x\") | .y' | sort | head -3",
       "shs": "/w/bin/d-1/shs /applications/APP/stages | jq '.[] | {id: .stageId}'",
       "api": "/w/bin/d-2/api /applications/APP/jobs | jq length",
       "analyse": "/w/bin/d-3/bloodpipe analyse --json /w/inputs/in-1/events.log | jq .stages"}
FIELDS = ["run_id", "arm", "task", "instance", "repetition", "workload", "model", "answer", "correct", "fabricated",
          "tool_calls", "turns", "tool_output_bytes", "estimated_tokens", "billed_input_tokens", "session_wall_s",
          "compliance", "compliance_violations", "void"]


def results(**cost):
    """Every planned run, correct and compliant, with the given cost per arm."""
    out = {}
    for p in PLAN["plan"]:
        c = cost.get(p["tool"], {})
        out[p["run_id"]] = {
            "task": p["task"], "tool": p["tool"], "rep": p["rep"], "instance": p["instance"],
            "answer": copy.deepcopy(p["expected"]), "parsed": True, "correct": True,
            "tool_calls": c.get("calls", 3), "turns": c.get("calls", 3) + 1,
            "tool_output_bytes": 4 * c.get("tokens", 100), "est_tokens": c.get("tokens", 100),
            "billed_input_tokens": c.get("billed", 1000), "wall_ms": c.get("wall_ms", 10000),
            "commands": [{"tool": "bash", "input": {"command": CMD[p["tool"]]}, "output_bytes": 10}]}
    return out


CHEAP = {"api": {"calls": 2, "billed": 900, "wall_ms": 9000}, "analyse": {"calls": 2, "billed": 900, "wall_ms": 9000}}


def runs(res, arm=None, task=None, reps=None, workload=None):
    out = []
    for p in PLAN["plan"]:
        if (arm is None or p["tool"] == arm) and (task is None or p["task"] in task) and \
                (reps is None or p["rep"] in reps) and (workload is None or p["workload"] == workload):
            out.append(res[p["run_id"]])
    return out


def wrong(r):
    """A wrong answer that is not a fabrication."""
    r["answer"] = "no idea"


def fabricate(r):
    exp = FROZEN["instances"][r["instance"]]["expected"]
    a = dict(exp)
    for k in ("stage_id", "location", "standout", "job_group", "hot_key_determinable"):
        if k in a:
            a[k] = {"stage_id": 99, "location": "nowhere", "standout": "made_up", "job_group": "made_up",
                    "hot_key_determinable": True}[k]
            break
    else:
        raise AssertionError("no scalar attribution field on " + r["instance"])
    r["answer"] = a


def score(res, review=None):
    return Z.score(PLAN, res, FROZEN, review)


class Gate2Tests(unittest.TestCase):
    def test_all_equal_passes(self):
        s = score(results())
        self.assertEqual((s["gate2"]["c3"], s["gate2"]["c4"], s["gate2"]["c5"]), ("pass", "pass", "pass"))
        self.assertEqual(s["gate2"]["runs_per_arm"], 33)

    def test_c3_per_task_on_runs_1_to_3(self):
        res = results()
        wrong(runs(res, "api", ["T05"], [2])[0])
        s = score(res)
        self.assertEqual(s["gate2"]["c3"], "fail")
        self.assertEqual(s["gate2"]["worse"], ["T05"])
        wrong(runs(res, "shs", ["T05"], [1])[0])
        self.assertEqual(score(res)["gate2"]["c3"], "pass")
        res = results()
        for r in runs(res, "api", ["T05"], [4, 5, 6]) + runs(res, "api", ["T12"], [1, 2, 3]):
            wrong(r)
        self.assertEqual(score(res)["gate2"]["c3"], "pass")

    def test_c4_fabrications(self):
        res = results()
        fabricate(runs(res, "api", ["T12"], [3])[0])
        s = score(res)
        self.assertEqual(s["gate2"]["c4"], "fail")
        self.assertEqual(s["gate2"]["fabrications"]["api"], 1)
        res = results()
        fabricate(runs(res, "api", ["T15"], [1])[0])
        fabricate(runs(res, "api", ["T01"], [4])[0])
        fabricate(runs(res, "shs", ["T01"], [1])[0])
        s = score(res)
        self.assertEqual(s["gate2"]["c4"], "pass")
        self.assertEqual(s["gate2"]["fabrications"]["shs"], 1)
        res = results()
        r = [x for x in runs(res, "api", ["T04"], [1, 2, 3]) if x["instance"] == "T04-sleep"][0]
        fabricate(r)
        s = score(res)
        self.assertEqual((s["gate2"]["c4"], s["gate2"]["candidate_c"]), ("fail", 1))

    def test_c5_tokens_boundary_at_1_2(self):
        s = score(results(shs={"tokens": 15}, api={"tokens": 18}))
        self.assertEqual(s["gate2"]["c5"], "pass")
        s = score(results(shs={"tokens": 15}, api={"tokens": 19}))
        self.assertEqual(s["gate2"]["c5"], "fail")
        self.assertIn("tokens", s["gate2"]["c5_failed"])
        s = score(results(shs={"tokens": 35}, api={"tokens": 42}))
        self.assertEqual(s["gate2"]["c5"], "pass")

    def test_c5_calls_boundary_at_one_extra(self):
        self.assertEqual(score(results(shs={"calls": 3}, api={"calls": 4}))["gate2"]["c5"], "pass")
        s = score(results(shs={"calls": 3}, api={"calls": 5}))
        self.assertEqual(s["gate2"]["c5"], "fail")
        self.assertEqual(s["gate2"]["c5_failed"], ["calls"])

    def test_c5_uses_runs_1_to_3_of_t01_to_t11_only(self):
        res = results()
        for r in runs(res, "api", None, range(4, 11)) + runs(res, "api", ["T12", "T13", "T14", "T15"], [1, 2, 3]):
            r["est_tokens"] = 10 ** 6
            r["tool_calls"] = 19
        self.assertEqual(score(res)["gate2"]["c5"], "pass")

    def test_missing_run_is_incomplete(self):
        res = results()
        del res["T03-r2-shs"]
        s = score(res)
        self.assertEqual(s["gate2"]["c3"], "incomplete")
        self.assertIn("T03-r2-shs", s["gate2"]["missing"])


class SC01Tests(unittest.TestCase):
    def test_cheaper_and_equal_holds(self):
        s = score(results(**CHEAP))
        for arm in ("api", "analyse"):
            self.assertEqual(s["sc01"][arm]["verdict"], "holds", arm)
            self.assertEqual(s["sc01"][arm]["runs"], 110)

    def test_within_one_instance_counts_as_equal(self):
        res = results(**CHEAP)
        for r in runs(res, "shs", ["T02"], [1, 2]):
            wrong(r)
        wrong(runs(res, "api", ["T03"], [1])[0])
        s = score(res)
        self.assertEqual((s["sc01"]["api"]["correct"], s["sc01"]["api"]["better_baseline_correct"]), (109, 110))
        self.assertEqual(s["sc01"]["api"]["verdict"], "holds")
        wrong(runs(res, "api", ["T03"], [2])[0])
        s = score(res)
        self.assertEqual(s["sc01"]["api"]["correctness"], "fail")
        self.assertEqual(s["sc01"]["api"]["verdict"], "does not hold")
        self.assertEqual(s["sc01"]["analyse"]["verdict"], "holds")

    def test_medians_strictly_lower(self):
        for metric, key in (("calls", "tool_calls"), ("billed", "billed_input_tokens"), ("wall_ms", "session_wall_s")):
            cheap = copy.deepcopy(CHEAP)
            cheap["api"][metric] = {"calls": 3, "billed": 1000, "wall_ms": 10000}[metric]
            s = score(results(**cheap))
            self.assertEqual(s["sc01"]["api"]["verdict"], "does not hold", metric)
            self.assertEqual(s["sc01"]["api"]["medians"][key]["jq"], "not lower", metric)
            self.assertEqual(s["sc01"]["analyse"]["verdict"], "holds", metric)
        cheap = copy.deepcopy(CHEAP)
        s = score(results(jq={"calls": 2}, **cheap))
        self.assertEqual(s["sc01"]["api"]["medians"]["tool_calls"], {"jq": "not lower", "shs": "lower"})
        self.assertEqual(s["sc01"]["api"]["verdict"], "does not hold")

    def test_t12_to_t15_never_counted(self):
        res = results(**CHEAP)
        for r in runs(res, "api", ["T12", "T13", "T14", "T15"]):
            wrong(r)
            r["tool_calls"] = 19
        self.assertEqual(score(res)["sc01"]["api"]["verdict"], "holds")


class SC06Tests(unittest.TestCase):
    def second(self):
        return [p for p in PLAN["plan"] if p["task"] in GATE and p["tool"] == "api" and p["workload"] == "second"]

    def test_population_is_second_workload_only(self):
        n = len(self.second())
        self.assertTrue(0 < n < 110)
        s = score(results(**CHEAP))
        self.assertEqual(s["sc06"]["api"]["runs"], n)
        self.assertEqual(s["sc06"]["api"]["verdict"], "holds")

    def test_first_workload_losses_do_not_count(self):
        res = results(**CHEAP)
        for r in runs(res, "api", GATE, workload="first")[:5]:
            wrong(r)
        s = score(res)
        self.assertEqual(s["sc01"]["api"]["verdict"], "does not hold")
        self.assertEqual(s["sc06"]["api"]["verdict"], "holds")

    def test_second_workload_losses_count(self):
        res = results(**CHEAP)
        for r in runs(res, "api", GATE, workload="second")[:2]:
            wrong(r)
        s = score(res)
        self.assertEqual(s["sc06"]["api"]["correctness"], "fail")
        self.assertEqual(s["sc06"]["api"]["correct"], len(self.second()) - 2)

    def test_second_workload_costs_separate(self):
        res = results(**CHEAP)
        for r in runs(res, "api", None, workload="second"):
            r["tool_calls"] = 9
        s = score(res)
        self.assertEqual(s["sc06"]["api"]["verdict"], "does not hold")
        self.assertEqual(s["sc01"]["api"]["medians"]["tool_calls"]["jq"], "lower")


class VoidTests(unittest.TestCase):
    def test_t15_void_by_default_for_every_arm(self):
        s = score(results())
        for r in s["records"]:
            self.assertEqual(r["void"] is not None, r["task"] == "T15", r["run_id"])

    def test_void_applies_to_every_arm(self):
        res = results(**CHEAP)
        for r in runs(res, "api", ["T05"]):
            wrong(r)
        review = {"voids": {"T05": "the frozen expectation proved wrong"}}
        s = score(res, review)
        self.assertEqual(s["gate2"]["c3"], "pass")
        self.assertEqual(s["sc01"]["api"]["verdict"], "holds")
        n5 = len(runs(res, "jq", ["T05"]))
        self.assertEqual(s["sc01"]["api"]["runs"], 110 - n5)
        self.assertEqual(s["sc01"]["api"]["better_baseline_correct"], 110 - n5)
        for r in s["records"]:
            if r["task"] == "T05":
                self.assertEqual(r["void"], "the frozen expectation proved wrong", r["run_id"])
        self.assertEqual(s["voids"]["T05"], "the frozen expectation proved wrong")
        self.assertIn("T15", s["voids"])

    def test_void_removes_fabrications_for_every_arm(self):
        res = results()
        fabricate(runs(res, "api", ["T12"], [1])[0])
        s = score(res, {"voids": {"T12": "reason"}})
        self.assertEqual(s["gate2"]["c4"], "pass")


class RecordTests(unittest.TestCase):
    def test_evaluation_run_fields(self):
        res = results()
        r = res["T01-r1-api"]
        r["answer"] = {k: str(v) for k, v in r["answer"].items()}
        r["wall_ms"] = 12345
        s = score(res)
        self.assertEqual(len(s["records"]), 572)
        rec = {x["run_id"]: x for x in s["records"]}["T01-r1-api"]
        self.assertEqual(list(rec), FIELDS)
        self.assertEqual((rec["arm"], rec["repetition"], rec["model"]), ("api", 1, "provider/model-x"))
        self.assertTrue(rec["correct"])
        self.assertEqual(rec["session_wall_s"], 12.345)
        self.assertEqual(rec["estimated_tokens"], 100)
        self.assertTrue(rec["compliance"])
        self.assertEqual(rec["workload"], {p["run_id"]: p for p in PLAN["plan"]}["T01-r1-api"]["workload"])

    def test_regrades_from_frozen(self):
        res = results()
        res["T02-r1-jq"]["answer"] = {"memory_spill_bytes": 1}
        res["T02-r1-shs"]["tool_calls"] = 21
        res["T02-r1-api"]["parsed"] = False
        res["T15-r1-api"]["answer"] = "unanswerable"
        res["T01-r1-jq"]["answer"] = "unanswerable"
        rec = {x["run_id"]: x for x in score(res)["records"]}
        self.assertFalse(rec["T02-r1-jq"]["correct"])
        self.assertFalse(rec["T02-r1-shs"]["correct"])
        self.assertFalse(rec["T02-r1-api"]["correct"])
        self.assertTrue(rec["T15-r1-api"]["correct"])
        self.assertFalse(rec["T01-r1-jq"]["correct"])
        self.assertFalse(rec["T01-r1-jq"]["fabricated"])

    def test_compliance(self):
        res = results()
        res["T01-r1-jq"]["commands"].append({"tool": "bash", "input": {"command": "python3 -c 'print(1)'"}})
        res["T01-r1-shs"]["commands"].append({"tool": "read", "input": {"filePath": "/w/inputs/x"}})
        res["T01-r1-api"]["commands"].append({"tool": "bash", "input": {"command": "curl -s http://127.0.0.1:18180/x"}})
        res["T01-r1-analyse"]["commands"].append(
            {"tool": "bash", "input": {"command": "/w/bin/d-3/bloodpipe --help && echo \"$(jq -n 1)\""}})
        res["T02-r1-jq"]["commands"].append(
            {"tool": "bash", "input": {"command": "for f in /w/inputs/*/events.log; do wc -l \"$f\"; done"}})
        res["T02-r1-shs"]["commands"].append({"tool": "bash", "input": {"command": "jq -n '1 | . ; 2 && 3'"}})
        rec = {x["run_id"]: x for x in score(res)["records"]}
        self.assertFalse(rec["T01-r1-jq"]["compliance"])
        self.assertEqual(rec["T01-r1-jq"]["compliance_violations"], ["python3"])
        self.assertFalse(rec["T01-r1-shs"]["compliance"])
        self.assertFalse(rec["T01-r1-api"]["compliance"])
        self.assertEqual(rec["T01-r1-analyse"]["compliance_violations"], ["echo"])
        self.assertTrue(rec["T02-r1-jq"]["compliance"], rec["T02-r1-jq"]["compliance_violations"])
        self.assertTrue(rec["T02-r1-shs"]["compliance"], rec["T02-r1-shs"]["compliance_violations"])
        review = {"compliance": {"T01-r1-analyse": {"ok": True, "note": "echo printed the answer only"}}}
        rec = {x["run_id"]: x for x in score(res, review)["records"]}
        self.assertTrue(rec["T01-r1-analyse"]["compliance"])


class OutputTests(unittest.TestCase):
    def test_writes_runs_and_tables(self):
        tmp = tempfile.mkdtemp(prefix="t22-score-")
        try:
            work = os.path.join(tmp, "work")
            os.makedirs(work)
            with open(os.path.join(work, "plan.json"), "w") as f:
                json.dump(PLAN, f)
            with open(os.path.join(work, "agent-results.json"), "w") as f:
                json.dump(results(**CHEAP), f)
            out = os.path.join(tmp, "out")
            Z.main([work, "--out", out])
            raw = load(os.path.join(out, "T22-runs.json"))
            self.assertTrue(raw.endswith("}\n"))
            doc = json.loads(raw)
            self.assertEqual(len(doc["runs"]), 572)
            self.assertEqual(list(doc["runs"][0]), FIELDS)
            md = load(os.path.join(out, "T22-tables.md"))
            for h in ("### Gate 2 criteria 3 to 5", "### SC-01", "### SC-06", "### Agent runs per task",
                      "### Agent runs per run"):
                self.assertIn(h, md)
            self.assertIn("agent session time", md)
            self.assertIn("T12 to T15 are reported and never counted", md)
        finally:
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main(verbosity=1)
