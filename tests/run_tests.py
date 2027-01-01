#!/usr/bin/env python3
"""Tests for tests/run.py's `--shard K/N` and its shard lists.

Every suite must be in exactly one shard of every split CI uses, and a
suite added to SUITES without a shard (or a shard naming a suite that is not
in SUITES) must fail. No suite is run: the shard runs are checked with
`--list`, which prints a shard's suites without running them.

Usage:
    python3 -I tests/run_tests.py
"""

import importlib.util
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
RUN = os.path.join(HERE, "run.py")

spec = importlib.util.spec_from_file_location("run", RUN)
run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run)


def cli(*args):
    proc = subprocess.run([sys.executable, "-I", RUN, *args], stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True)
    return proc.returncode, proc.stdout, proc.stderr


class ShardLists(unittest.TestCase):
    def test_ci_splits_exist(self):
        # ci.yml runs five shards on macOS and two on Linux.
        self.assertIn(2, run.SHARDS)
        self.assertIn(5, run.SHARDS)

    def test_every_suite_in_exactly_one_shard(self):
        paths = [p for p, _ in run.SUITES]
        for n, shards in run.SHARDS.items():
            self.assertEqual(len(shards), n, "split %d" % n)
            listed = [e for shard in shards for e in shard]
            self.assertEqual(len(listed), len(set(listed)), "split %d" % n)
            self.assertEqual(sorted(set(e.split()[0] for e in listed)), sorted(paths), "split %d" % n)
            for e in listed:
                if " " in e:
                    path, part = e.split()
                    self.assertIn(path, run.SPLITTABLE)
                    m = int(part.split("/")[1])
                    self.assertEqual(sorted(x for x in listed if x.split()[0] == path),
                                     sorted("%s %d/%d" % (path, j, m) for j in range(1, m + 1)))
            for shard in shards:
                self.assertTrue(shard, "split %d has an empty shard" % n)

    def test_macos_split_cuts_test_cases(self):
        # api/test_cases.py alone took 73 minutes on macOS, so the macOS split
        # runs it in parts.
        listed = [e for shard in run.SHARDS[max(run.SHARDS)] for e in shard]
        self.assertNotIn("api/test_cases.py", listed)
        self.assertTrue(any(e.startswith("api/test_cases.py ") for e in listed))

    def test_committed_lists_have_no_drift(self):
        self.assertEqual(run.shard_errors(run.SUITES, run.SHARDS), [])

    def test_drift_is_reported(self):
        suites = [("a.py", "python"), ("b.py", "python"), ("c.py", "python")]
        self.assertEqual(run.shard_errors(suites, {2: [["a.py"], ["b.py", "c.py"]]}), [])
        missing = run.shard_errors(suites, {2: [["a.py"], ["b.py"]]})
        self.assertTrue(any("c.py" in e and "no shard" in e for e in missing), missing)
        extra = run.shard_errors(suites, {2: [["a.py", "d.py"], ["b.py", "c.py"]]})
        self.assertTrue(any("d.py" in e and "not in SUITES" in e for e in extra), extra)
        twice = run.shard_errors(suites, {2: [["a.py", "b.py"], ["b.py", "c.py"]]})
        self.assertTrue(any("b.py" in e and "more than one" in e for e in twice), twice)
        count = run.shard_errors(suites, {3: [["a.py"], ["b.py", "c.py"]]})
        self.assertTrue(any("2 shards" in e for e in count), count)
        empty = run.shard_errors(suites, {2: [[], ["a.py", "b.py", "c.py"]]})
        self.assertTrue(any("empty" in e for e in empty), empty)

    def test_part_drift_is_reported(self):
        suites = [("a.py", "python"), ("b.py", "python")]
        cut = {"a.py"}
        ok = {2: [["a.py 1/2", "b.py"], ["a.py 2/2"]]}
        self.assertEqual(run.shard_errors(suites, ok, cut), [])
        missing = run.shard_errors(suites, {2: [["a.py 1/3", "b.py"], ["a.py 2/3"]]}, cut)
        self.assertTrue(any("a.py" in e and "parts" in e for e in missing), missing)
        mixed = run.shard_errors(suites, {2: [["a.py", "b.py"], ["a.py 2/2"]]}, cut)
        self.assertTrue(any("a.py" in e for e in mixed), mixed)
        uncut = run.shard_errors(suites, {2: [["a.py", "b.py 1/2"], ["b.py 2/2"]]}, cut)
        self.assertTrue(any("b.py" in e and "cannot" in e for e in uncut), uncut)
        bad = run.shard_errors(suites, {2: [["a.py 0/2", "b.py"], ["a.py 2/2"]]}, cut)
        self.assertTrue(bad, bad)


class ShardSelection(unittest.TestCase):
    def test_shard_keeps_suites_order(self):
        order = [p for p, _ in run.SUITES]
        for n in run.SHARDS:
            for k in range(1, n + 1):
                got = [p for p, _, _ in run.select(k, n)]
                self.assertEqual(list(dict.fromkeys(got)), [p for p in order if p in got])

    def test_shards_together_are_suites(self):
        for n in run.SHARDS:
            got = []
            for k in range(1, n + 1):
                got += [p for p, _, _ in run.select(k, n)]
            self.assertEqual(sorted(set(got)), sorted(p for p, _ in run.SUITES))


class CommandLine(unittest.TestCase):
    def test_list_shard(self):
        for n in run.SHARDS:
            seen = []
            for k in range(1, n + 1):
                code, out, err = cli("--shard", "%d/%d" % (k, n), "--list")
                self.assertEqual(code, 0, err)
                want = [p + (" " + part if part else "") for p, _, part in run.select(k, n)]
                self.assertEqual(out.splitlines(), want)
                seen += out.splitlines()
            self.assertEqual(sorted(seen), sorted(e for shard in run.SHARDS[n] for e in shard))

    def test_list_all_unchanged(self):
        code, out, err = cli("--list")
        self.assertEqual(code, 0, err)
        self.assertEqual(out.split(), [p for p, _ in run.SUITES])

    def test_bad_shards_refused(self):
        for bad in ("0/3", "4/3", "1/4", "1/0", "x", "1/", "/3", "1/3/1", "-1/3"):
            code, out, err = cli("--shard", bad, "--list")
            self.assertEqual(code, 2, bad)
            self.assertEqual(out, "", bad)
            self.assertIn("--shard", err, bad)

    def test_missing_value_and_unknown_option_refused(self):
        self.assertEqual(cli("--shard")[0], 2)
        self.assertEqual(cli("--bogus")[0], 2)

    def test_check_shards(self):
        code, out, err = cli("--check-shards")
        self.assertEqual(code, 0, out + err)


if __name__ == "__main__":
    unittest.main()
