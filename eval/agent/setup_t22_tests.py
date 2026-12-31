#!/usr/bin/env python3
"""Self-tests for eval/agent/setup_t22.py (task T042; EVL-01, EVL-03, EVL-04).

Usage: python3 -I eval/agent/setup_t22_tests.py

Offline and quick: no model, no network, no binary, no server. Inputs are
synthetic files in a temporary directory; the tasks, the frozen expectations,
U0's prompt template and U0's published instances are the real ones.
"""

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "proto", "agent"))
sys.path.insert(0, os.path.join(REPO, "eval", "lib"))
import inputs as I  # noqa: E402
import setup as U0  # noqa: E402
import setup_u3 as U3  # noqa: E402
import setup_t22 as S  # noqa: E402

TASKS = json.load(open(os.path.join(REPO, "eval", "tasks.json"), encoding="utf-8"))
TASK = {t["id"]: t for t in TASKS["tasks"]}
FROZEN = json.load(open(os.path.join(REPO, "eval", "ground-truth.frozen.json"), encoding="utf-8"))
ARMS = ["jq", "shs", "api", "analyse"]
HEADER = {"status": "decided", "model": "provider/model-x",
          "decisions": {"E2": "api helper on bloodpipe serve", "E3": "572 sessions"},
          "gate": {"001c_merged": True, "binary_has_serve": True}}


def u0_instances():
    """(task, rep) -> instance, from U0's published per-run table."""
    out = {}
    for line in open(os.path.join(REPO, "eval", "results", "U0.md"), encoding="utf-8"):
        m = re.match(r"\| (T\d\d)-r(\d)-\w+ \| (\S+) \|", line)
        if m:
            key = (m.group(1), int(m.group(2)))
            assert out.get(key, m.group(3)) == m.group(3), key
            out[key] = m.group(3)
    return out


def put(path, text, mode="w"):
    with open(path, mode) as f:
        f.write(text)


def unlock(path):
    for root, dirs, files in os.walk(path):
        os.chmod(root, 0o755)
        for d in dirs:
            os.chmod(os.path.join(root, d), 0o755)


class Synthetic:
    """Synthetic stand-ins for every frozen input, with the real app IDs and kinds."""

    def __init__(self, base, refs=None):
        self.base = base
        self.refs = sorted(refs or FROZEN["inputs"])
        self.res = {}
        for i, ref in enumerate(self.refs):
            f = FROZEN["inputs"][ref]
            src = os.path.join(base, "src-%02d" % i)
            app = f["app_id"]
            if f["kind"] == "rolling-zstd-dir":
                path = os.path.join(src, "eventlog_v2_" + app)
                os.makedirs(path)
                for n in ("appstatus_" + app, "events_1_" + app + ".zstd"):
                    put(os.path.join(path, n), "%s %s\n" % (ref, n))
            else:
                os.makedirs(src)
                path = os.path.join(src, app + (".inprogress" if f["kind"] == "inprogress-file" else ""))
                put(path, '{"Event":"synthetic","ref":"%s"}\n' % ref)
            sha, size = I._digest(path)
            self.res[ref] = {"ref": ref, "family": f["family"], "app_id": app, "path": path, "kind": f["kind"],
                             "sha256": sha, "bytes": size}
        self.frozen = json.loads(json.dumps(FROZEN))
        for ref in self.refs:
            self.frozen["inputs"][ref]["sha256"] = self.res[ref]["sha256"]

    def resolve(self, ref):
        return dict(self.res[ref])


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.plan = S.build_plan(TASK, FROZEN)

    def test_572_runs(self):
        self.assertEqual(len(self.plan), 572)
        self.assertEqual(len({p["run_id"] for p in self.plan}), 572)
        for arm in ARMS:
            self.assertEqual(sum(p["tool"] == arm for p in self.plan), 143, arm)
        for tid in TASK:
            reps = sorted({p["rep"] for p in self.plan if p["task"] == tid})
            self.assertEqual(reps, list(range(1, 4 if tid == "T15" else 11)), tid)
            self.assertEqual(sum(p["task"] == tid for p in self.plan), 4 * len(reps))

    def test_instance_rule(self):
        for p in self.plan:
            insts = TASK[p["task"]]["instances"]
            inst = insts[(p["rep"] - 1) % len(insts)]
            self.assertEqual(p["instance"], inst["id"], p["run_id"])
            self.assertEqual(p["inputs"], inst["inputs"])
            self.assertEqual(p["expected"], FROZEN["instances"][inst["id"]]["expected"])

    def test_runs_1_to_3_use_u0_instances(self):
        u0 = u0_instances()
        self.assertEqual(len(u0), 45)
        for p in self.plan:
            if p["rep"] <= 3:
                self.assertEqual(p["instance"], u0[(p["task"], p["rep"])], p["run_id"])

    def test_arm_order_rotates_and_is_sequential(self):
        seqs = [p["seq"] for p in self.plan]
        self.assertEqual(seqs, list(range(1, 573)))
        groups = {}
        for p in self.plan:
            groups.setdefault((p["task"], p["rep"]), []).append(p)
        for (tid, rep), ps in groups.items():
            self.assertEqual([p["seq"] for p in ps], list(range(ps[0]["seq"], ps[0]["seq"] + 4)), (tid, rep))
            k = (rep - 1) % 4
            self.assertEqual([p["tool"] for p in ps], ARMS[k:] + ARMS[:k], (tid, rep))
        for tid in TASK:
            if tid == "T15":
                continue
            for pos in range(4):
                firsts = [groups[(tid, r)][pos]["tool"] for r in range(1, 5)]
                self.assertEqual(sorted(firsts), sorted(ARMS), (tid, pos))

    def test_workload(self):
        for p in self.plan:
            second = any(v.startswith("public:") or v.startswith("case:3.5.10/") for v in p["inputs"].values())
            self.assertEqual(p["workload"], "second" if second else "first", p["run_id"])
        self.assertIn("second", {p["workload"] for p in self.plan if p["task"] == "T01"})


class PromptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="t22-setup-")
        cls.syn = Synthetic(os.path.join(cls.tmp, "src"))
        cls.work = os.path.join(cls.tmp, "work")
        cls.plan = S.build_plan(TASK, cls.syn.frozen)
        cls.staged = S.stage(cls.work, S.used_refs(cls.plan), cls.syn.frozen, cls.syn.resolve)
        cls.bin = os.path.join(cls.tmp, "fake-bloodpipe")
        S.render_prompts(cls.plan, TASK, cls.staged)

    @classmethod
    def tearDownClass(cls):
        unlock(cls.tmp)
        shutil.rmtree(cls.tmp)

    def mask(self, text):
        lines = text.split("\n")
        self.assertEqual(sum(x.startswith("Inputs: ") for x in lines), 1)
        self.assertEqual(sum(x.startswith("Allowed tools: ") for x in lines), 1)
        return "\n".join("Inputs: <>" if x.startswith("Inputs: ") else
                         "Allowed tools: <>" if x.startswith("Allowed tools: ") else x for x in lines)

    def test_identical_outside_tool_section(self):
        groups = {}
        for p in self.plan:
            groups.setdefault((p["task"], p["rep"]), {})[p["tool"]] = p["prompt"]
        for (tid, rep), by in groups.items():
            self.assertEqual(sorted(by), sorted(ARMS))
            masked = {self.mask(t) for t in by.values()}
            self.assertEqual(len(masked), 1, (tid, rep))
            t = TASK[tid]
            want = U0.PROMPT.format(question=t["question"], inputs="X", allowed="Y", schema=json.dumps(t["answer"]))
            self.assertEqual(masked.pop(), self.mask(want), (tid, rep))
            self.assertEqual(len(set(by.values())), 4, (tid, rep))

    def test_tool_sections_from_u0_and_u3(self):
        st = self.staged
        for p in self.plan:
            t = TASK[p["task"]]
            schema = json.dumps(t["answer"])
            paths = "; ".join("%s=%s" % (k, st["paths"][v]) for k, v in sorted(p["inputs"].items()))
            apps = "; ".join("%s=%s" % (k.replace("LOG", "APP"), st["apps"][v]) for k, v in sorted(p["inputs"].items()))
            group = st["groups"][sorted(p["inputs"].values())[0]]
            if p["tool"] == "jq":
                want = U0.PROMPT.format(question=t["question"], inputs=paths, allowed=U0.ALLOWED["jq"], schema=schema)
            elif p["tool"] == "shs":
                port = st["shs_ports"][group]
                allowed = U0.ALLOWED["shs"].format(bin=st["bins"]["shs"][group])
                suffix = " (the server is at http://127.0.0.1:18080/api/v1)"
                if group == "main":
                    self.assertEqual(port, 18080)
                else:
                    allowed = allowed.replace(":18080/", ":%d/" % port)
                    suffix = suffix.replace(":18080/", ":%d/" % port)
                want = U0.PROMPT.format(question=t["question"], inputs=apps + suffix, allowed=allowed, schema=schema)
            elif p["tool"] == "api":
                want = U0.PROMPT.format(question=t["question"], inputs=apps + " (the api command answers the /api/v1 paths)",
                                        allowed=U3.ALLOWED.format(bin=st["bins"]["api"][group]), schema=schema)
            else:
                want = U0.PROMPT.format(question=t["question"], inputs=paths,
                                        allowed=S.ALLOWED_ANALYSE.format(bin=st["bins"]["analyse"]), schema=schema)
            self.assertEqual(p["prompt"], want, p["run_id"])
        self.assertIn("`{bin}/bloodpipe`", S.ALLOWED_ANALYSE)
        self.assertIn("jq", S.ALLOWED_ANALYSE)
        self.assertIn("Do not read the log files directly", S.ALLOWED_ANALYSE)

    def test_prompt_digest_recorded(self):
        for p in self.plan:
            self.assertEqual(p["prompt_sha256"], hashlib.sha256(p["prompt"].encode()).hexdigest())


class StagingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="t22-stage-")
        self.refs = ["case:4.1.4/skew", "case:4.1.4/base", "derived:cut-at-line", "derived:cut-mid-line",
                     "fx1:4.1.4/zstd-rolling", "fx1:4.1.4/abrupt-plain"]
        self.syn = Synthetic(os.path.join(self.tmp, "src"), self.refs)
        self.work = os.path.join(self.tmp, "work")

    def tearDown(self):
        unlock(self.tmp)
        shutil.rmtree(self.tmp)

    def test_read_only_opaque_copies(self):
        st = S.stage(self.work, self.refs, self.syn.frozen, self.syn.resolve)
        names = {"skew", "base", "cut-at-line", "cut-mid-line", "zstd-rolling", "abrupt-plain", "4.1.4", "derived",
                 "case", "fx1"}
        staged = []
        for top in ("inputs", "logs"):
            for root, dirs, files in os.walk(os.path.join(self.work, top)):
                for n in dirs + files:
                    full = os.path.join(root, n)
                    staged.append(full)
                    self.assertFalse(os.stat(full).st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH), full)
                    rel = os.path.relpath(full, self.work)
                    for part in rel.split(os.sep):
                        self.assertNotIn(part, names, rel)
                        for nm in ("skew", "spill", "sleep", "cut-", "rolling", "abrupt", "retry"):
                            self.assertNotIn(nm, part, rel)
        self.assertTrue(staged)
        for ref in self.refs:
            p = st["paths"][ref]
            self.assertTrue(p.startswith(os.path.join(self.work, "inputs") + os.sep))
            self.assertRegex(os.path.relpath(p, os.path.join(self.work, "inputs")).split(os.sep)[0], r"^in-[0-9a-f]{8}$")
            self.assertEqual(I._digest(p)[0], self.syn.frozen["inputs"][ref]["sha256"], ref)
            self.assertEqual(st["apps"][ref], FROZEN["inputs"][ref]["app_id"])
        self.assertEqual(st["groups"]["derived:cut-at-line"], "cut-at-line")
        self.assertEqual(st["groups"]["case:4.1.4/skew"], "main")
        for g, d in st["logdirs"].items():
            self.assertRegex(os.path.basename(d), r"^d-[0-9a-f]{8}$")
        self.assertEqual(len({S.opaque(r) for r in self.refs}), len(self.refs))

    def test_changed_digest_refuses_before_staging(self):
        frozen = json.loads(json.dumps(self.syn.frozen))
        frozen["inputs"]["derived:cut-at-line"]["sha256"] = "0" * 64
        with self.assertRaises(SystemExit) as cm:
            S.stage(self.work, self.refs, frozen, self.syn.resolve)
        self.assertIn("derived:cut-at-line", str(cm.exception))
        self.assertFalse(os.path.exists(os.path.join(self.work, "inputs")))

    def test_changed_tasks_digest_refuses(self):
        p = os.path.join(self.tmp, "tasks.json")
        put(p, "{}\n")
        with self.assertRaises(SystemExit):
            S.check_tasks_digest(p, FROZEN)
        S.check_tasks_digest(os.path.join(REPO, "eval", "tasks.json"), FROZEN)


class GateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="t22-gate-")

    def tearDown(self):
        unlock(self.tmp)
        shutil.rmtree(self.tmp)

    def write(self, name, doc):
        p = os.path.join(self.tmp, name)
        put(p, json.dumps(doc))
        return p

    def test_tracked_placeholder_refuses(self):
        with self.assertRaises(SystemExit):
            S.load_header(os.path.join(HERE, "plan.json"))

    def test_incomplete_headers_refuse(self):
        for bad in ({}, {"header": dict(HEADER, model="")}, {"header": dict(HEADER, status="placeholder")},
                    {"header": dict(HEADER, decisions={"E2": "x"})},
                    {"header": dict(HEADER, gate={"001c_merged": True, "binary_has_serve": False})}):
            with self.assertRaises(SystemExit, msg=bad):
                S.load_header(self.write("h.json", bad))
        self.assertEqual(S.load_header(self.write("ok.json", {"header": HEADER}))["model"], "provider/model-x")

    def test_binary_digest(self):
        b = os.path.join(self.tmp, "bloodpipe")
        put(b, b"not a real binary", "wb")
        good = self.write("binary.json", {"sha256": hashlib.sha256(b"not a real binary").hexdigest()})
        self.assertEqual(S.check_binary(b, good)["sha256"], hashlib.sha256(b"not a real binary").hexdigest())
        bad = self.write("bad.json", {"sha256": "0" * 64})
        with self.assertRaises(SystemExit):
            S.check_binary(b, bad)
        with self.assertRaises(SystemExit):
            S.check_binary(b, os.path.join(self.tmp, "missing.json"))


class EndToEndTests(unittest.TestCase):
    def test_prepare_writes_plan_without_starting_anything(self):
        tmp = tempfile.mkdtemp(prefix="t22-e2e-")
        saved = (subprocess.Popen, os.system, os.execv, os.execve, os.spawnv)

        def refuse(*a, **k):
            raise AssertionError("setup_t22 must not start a process")
        try:
            subprocess.Popen = os.system = os.execv = os.execve = os.spawnv = refuse
            syn = Synthetic(os.path.join(tmp, "src"))
            b = os.path.join(tmp, "bloodpipe")
            put(b, b"binary", "wb")
            rec = os.path.join(tmp, "binary.json")
            put(rec, json.dumps({"sha256": hashlib.sha256(b"binary").hexdigest(), "commit": "c0ffee"}))
            hdr = os.path.join(tmp, "header.json")
            put(hdr, json.dumps({"header": HEADER}))
            work = os.path.join(tmp, "work")
            S.prepare(work, header_path=hdr, binary=b, binary_record=rec, frozen=syn.frozen, resolve=syn.resolve)
        finally:
            subprocess.Popen, os.system, os.execv, os.execve, os.spawnv = saved
        try:
            doc = json.load(open(os.path.join(work, "plan.json")))
            self.assertEqual(len(doc["plan"]), 572)
            self.assertEqual(doc["header"]["model"], "provider/model-x")
            self.assertEqual(doc["binary"]["commit"], "c0ffee")
            self.assertEqual(sorted(os.listdir(os.path.join(work, "prompts"))),
                             sorted(p["run_id"] + ".txt" for p in doc["plan"]))
            for p in doc["plan"][:8]:
                self.assertEqual(open(os.path.join(work, "prompts", p["run_id"] + ".txt")).read(), p["prompt"])
            for arm, by in doc["bins"].items():
                for d in (by.values() if isinstance(by, dict) else [by]):
                    exe = os.path.join(d, {"shs": "shs", "api": "api", "analyse": "bloodpipe"}[arm])
                    self.assertTrue(os.access(exe, os.X_OK), exe)
                    self.assertNotIn(arm, os.path.basename(d))
            api = open(os.path.join(doc["bins"]["api"]["main"], "api")).read()
            self.assertIn("eval/baselines/api-blood/api", api)
            shs = open(os.path.join(doc["bins"]["shs"]["main"], "shs")).read()
            self.assertIn("eval/baselines/shs/shs", shs)
            self.assertIn(b, open(os.path.join(doc["bins"]["analyse"], "bloodpipe")).read())
            portable = open(os.path.join(work, "plan.portable.json")).read()
            self.assertNotIn(work, portable)
            self.assertNotIn(tmp, portable)
            self.assertEqual(json.loads(portable)["plan"][0]["prompt"],
                             doc["plan"][0]["prompt"].replace(work, "$WORK"))
            with self.assertRaises(SystemExit):
                S.prepare(work, header_path=hdr, binary=b, binary_record=rec, frozen=syn.frozen, resolve=syn.resolve)
        finally:
            unlock(tmp)
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main(verbosity=1)
