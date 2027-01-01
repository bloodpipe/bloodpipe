#!/usr/bin/env python3
"""Tests for the response-level shards of tests/api/test_cases.py.

lib.shard_units splits inputs into N shards by estimated cost, cutting an
input too heavy for one shard into parts of its responses (response i in part
i mod m). These tests check that every response of every case is in exactly
one shard for each split, that the refusal cases stay whole, and that the
heavy case is cut. No binary is run; the costs come from
goldens/shs-4.1.4/index.json.

Usage:
    python3 -I tests/api/shard_tests.py
"""

import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib  # noqa: E402
import test_cases  # noqa: E402

SPLITS = range(1, 9)


def covered(plan, responses):
    """The (input, response index) pairs a shard plan runs."""
    out = []
    for input_id, picked in plan.items():
        for i in range(responses[input_id]):
            if picked(i):
                out.append((input_id, i))
    return out


class ShardUnits(unittest.TestCase):
    COSTS = {"a": (100.0, 10), "b": (10.0, 5), "c": (10.0, 5), "d": (1.0, 1), "e": (90.0, 3)}

    def test_every_response_once(self):
        for n in SPLITS:
            seen = []
            for k in range(1, n + 1):
                plan = lib.shard_plan(lib.shard_units(self.COSTS, "%d/%d" % (k, n)))
                seen += covered(plan, {i: r for i, (_, r) in self.COSTS.items()})
            want = [(i, j) for i, (_, r) in self.COSTS.items() for j in range(r)]
            self.assertEqual(sorted(seen), sorted(want), n)

    def test_heavy_input_is_cut_and_whole_stays_whole(self):
        units = [u for k in (1, 2, 3) for u in lib.shard_units(self.COSTS, "%d/3" % k, whole={"e"})]
        self.assertGreater(len([u for u in units if u[0] == "a"]), 1)
        self.assertEqual([u for u in units if u[0] == "e"], [("e", 0, 1)])

    def test_never_more_parts_than_responses(self):
        for n in SPLITS:
            units = [u for k in range(1, n + 1) for u in lib.shard_units(self.COSTS, "%d/%d" % (k, n))]
            for input_id, _, m in units:
                self.assertLessEqual(m, self.COSTS[input_id][1])

    def test_bad_spec_refused(self):
        for bad in ("0/3", "4/3", "x", "1/0"):
            with self.assertRaises(SystemExit):
                lib.shard_units(self.COSTS, bad)


class TestCasesShards(unittest.TestCase):
    def test_every_case_response_once(self):
        cases = test_cases.EXPECTED_CASES
        costs = test_cases.case_costs(cases)
        responses = {c: r for c, (_, r) in costs.items()}
        whole = set(test_cases.UNLISTED) | set(test_cases.REFUSED)
        for n in SPLITS:
            seen = []
            for k in range(1, n + 1):
                plan = test_cases.shard_plan("%d/%d" % (k, n), cases)
                for c in plan:
                    self.assertIn(c, cases)
                    if c in whole:
                        self.assertTrue(all(plan[c](i) for i in range(responses[c])), (c, n))
                seen += covered(plan, responses)
            want = [(c, i) for c in cases for i in range(responses[c])]
            self.assertEqual(sorted(seen), sorted(want), n)

    def test_refused_bad_shard(self):
        for bad in ("0/3", "4/3", "x", "1/"):
            proc = subprocess.run([sys.executable, "-I", os.path.join(HERE, "test_cases.py"), "--shard", bad],
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            self.assertNotEqual(proc.returncode, 0, bad)


if __name__ == "__main__":
    unittest.main()
