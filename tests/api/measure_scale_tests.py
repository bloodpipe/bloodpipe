#!/usr/bin/env python3
"""Tests for measure_scale.py: footprint parsing, the 1.5 GiB budget verdict,
the concurrent schedule, private scratch places and the disk floor.

No ceiling is measured at its real value. The parser is fed fixed
`/usr/bin/time -l` text; the run and measure paths drive a fake `bloodpipe`
(a shell script) over tiny gen_large.py logs, so no Blood build is needed.

Usage:
    python3 -I tests/api/measure_scale_tests.py
"""

import json
import os
import shutil
import stat
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib  # noqa: E402
import measure_scale as ms  # noqa: E402

MAC = sys.platform == "darwin" and os.access(ms.TIME, os.X_OK)

# Captured from /usr/bin/time -l on macOS 27 (arm64).
TIME_L = """\
        0.17 real         0.04 user         0.05 sys
           326320128  maximum resident set size
                   0  average shared memory size
                   0  average unshared data size
                   0  average unshared stack size
               20557  page reclaims
                 179  page faults
                   0  swaps
                   0  block input operations
                   0  block output operations
                   0  messages sent
                   0  messages received
                   0  signals received
                  81  voluntary context switches
                 351  involuntary context switches
           573718909  instructions retired
           273280302  cycles elapsed
           322732680  peak memory footprint
"""

LIMIT = b"bloodpipe: RESOURCE_LIMIT: A resource limit was reached; reduce the input or change the documented build limits.\n"


def fake_binary(directory, max_lines, sleep=0):
    """A stand-in `bloodpipe`: refuses a log above `max_lines` lines with exit 6
    and no stdout byte; otherwise writes a scratch file in a private directory
    under $TMPDIR, removes it, and prints `[]`."""
    path = os.path.join(directory, "fake-bloodpipe")
    with open(path, "w") as f:
        f.write("""#!/bin/sh
n=$(/usr/bin/wc -l < "$2")
d="$TMPDIR/bloodpipe-scratch"
/bin/mkdir -p "$d"
/bin/dd if=/dev/zero of="$d/run" bs=1024 count=64 2>/dev/null
/bin/sleep %s
/bin/rm -rf "$d"
if [ "$n" -gt %d ]; then
  printf '%%s\\n' '%s' >&2
  exit 6
fi
printf '[]\\n'
""" % (sleep, max_lines, LIMIT.decode().strip()))
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
    return path


def setUpModule():
    os.makedirs(lib.OUT, exist_ok=True)


class Parse(unittest.TestCase):
    def test_footprint_and_rss(self):
        got = ms.parse_time_l(TIME_L)
        self.assertEqual(got, {"rss": 326320128, "footprint": 322732680})

    def test_tolerates_tabs_crlf_and_noise(self):
        text = "time: command terminated abnormally\r\n" + TIME_L.replace("  ", "\t").replace("\n", "\r\n")
        self.assertEqual(ms.parse_time_l(text)["footprint"], 322732680)

    def test_missing_footprint_is_an_error(self):
        text = "\n".join(l for l in TIME_L.splitlines() if "footprint" not in l)
        with self.assertRaises(ValueError):
            ms.parse_time_l(text)

    def test_ambiguous_footprint_is_an_error(self):
        with self.assertRaises(ValueError):
            ms.parse_time_l(TIME_L + "  1  peak memory footprint\n")

    def test_split_time_stderr(self):
        err = LIMIT + b"time: command terminated abnormally\n"
        self.assertEqual(ms.split_time_stderr(err), (LIMIT, True))
        self.assertEqual(ms.split_time_stderr(LIMIT), (LIMIT, False))
        self.assertEqual(ms.split_time_stderr(b"time: command terminated abnormally\ntime: signal: Invalid argument\n"),
                         (b"", True))

    @unittest.skipUnless(MAC, "needs macOS /usr/bin/time -l")
    def test_this_hosts_time_prints_footprint(self):
        d = tempfile.mkdtemp(dir=lib.OUT)
        try:
            out = os.path.join(d, "t.txt")
            os.spawnv(os.P_WAIT, ms.TIME, [ms.TIME, "-l", "-o", out, "/usr/bin/true"])
            with open(out) as f:
                self.assertGreater(ms.parse_time_l(f.read())["footprint"], 0)
        finally:
            shutil.rmtree(d)


def rec_with(foot, source=None, largest=None, past=None):
    source = source or ms.FOOTPRINT
    r = {"ceiling": "max_jobs", "at_result": {"footprint": {"max": foot}, "footprint_source": source}}
    if largest is not None:
        r["largest_result"] = {"footprint": {"max": largest}, "footprint_source": source}
    if past is not None:
        r["past_result"] = {"footprint": past, "footprint_source": source}
    return r


class Budget(unittest.TestCase):
    def test_constant(self):
        self.assertEqual(ms.BUDGET, 1610612736)

    def test_pass_with_margin(self):
        v = ms.budget_verdict(rec_with(ms.BUDGET - 100))
        self.assertEqual((v["verdict"], v["margin_bytes"], v["max_bytes"]), ("pass", 100, ms.BUDGET - 100))
        self.assertEqual(v["limit_bytes"], 1610612736)
        self.assertEqual(v["measure"], ms.FOOTPRINT)

    def test_exactly_at_budget_passes(self):
        self.assertEqual(ms.budget_verdict(rec_with(ms.BUDGET))["verdict"], "pass")

    def test_fail_negative_margin(self):
        v = ms.budget_verdict(rec_with(ms.BUDGET + 1))
        self.assertEqual((v["verdict"], v["margin_bytes"]), ("fail", -1))

    def test_counts_largest_and_past_runs(self):
        v = ms.budget_verdict(rec_with(10, largest=20, past=ms.BUDGET + 5))
        self.assertEqual((v["verdict"], v["max_bytes"]), ("fail", ms.BUDGET + 5))

    def test_rss_fallback_is_labelled(self):
        v = ms.budget_verdict(rec_with(10, source=ms.RSS_ONLY))
        self.assertEqual(v["measure"], ms.RSS_ONLY)
        self.assertNotIn("footprint", v["measure"].split("(")[0])

    def test_no_figure_is_unknown(self):
        self.assertEqual(ms.budget_verdict({"ceiling": "x"})["verdict"], "unknown")


class Schedule(unittest.TestCase):
    def test_jobs_one_runs_everything_alone_in_order(self):
        names = ["max_jobs", "max_task_ends", "max_executors"]
        self.assertEqual(ms.plan(names, 1, {n: 1 for n in names}), ([], names))

    def test_task_ceilings_always_alone(self):
        names = ["max_jobs", "max_task_starts", "max_task_ends", "max_executors"]
        sizes = {n: 10 for n in names}
        self.assertEqual(ms.plan(names, 4, sizes), (["max_jobs", "max_executors"], ["max_task_starts", "max_task_ends"]))

    def test_large_or_unknown_logs_alone(self):
        names = ["max_jobs", "max_entities", "max_executors", "max_record_bytes"]
        sizes = {"max_jobs": ms.SMALL_LOG - 1, "max_entities": ms.SMALL_LOG, "max_executors": 1,
                 "max_record_bytes": None}
        self.assertEqual(ms.plan(names, 3, sizes),
                         (["max_jobs", "max_executors"], ["max_entities", "max_record_bytes"]))

    def test_a_lone_small_ceiling_is_not_called_concurrent(self):
        names = ["max_jobs", "max_task_ends"]
        self.assertEqual(ms.plan(names, 4, {n: 1 for n in names}), ([], names))


class Disk(unittest.TestCase):
    def test_refuses_below_floor(self):
        with self.assertRaises(ms.DiskError):
            ms.check_disk("max_jobs", [lib.OUT], free=lambda p: ms.FLOOR - 1)

    def test_starts_at_floor(self):
        ms.check_disk("max_jobs", [lib.OUT], free=lambda p: ms.FLOOR)

    def test_generate_counts_other_reservations(self):
        d = tempfile.mkdtemp(dir=lib.OUT)
        try:
            need = ms.estimate("jobs", 10, d)
            free = ms.FLOOR + ms.MARGIN + need
            ms.generate("jobs", 10, d, free=lambda p: free)  # fits exactly
            with ms._reserve(1):
                with self.assertRaises(ms.DiskError):
                    ms.generate("jobs", 10, d, free=lambda p: free)
        finally:
            shutil.rmtree(d)


class Places(unittest.TestCase):
    def test_private_place_cleans_only_its_own_paths(self):
        with ms.Place("max_jobs", private=True) as p:
            self.assertTrue(p.base.startswith(os.path.join(lib.OUT, "scale-tmp") + os.sep))
            self.assertTrue(os.path.isdir(p.logs) and os.path.isdir(p.tmp))
            base = p.base
            keep = os.path.join(p.tmp, "not-mine")
            with open(keep, "w") as f:
                f.write("x")
        # A file the place did not create keeps its directory alive.
        self.assertTrue(os.path.exists(keep))
        os.remove(keep)
        ms.Place.remove_empty(base)
        self.assertFalse(os.path.exists(base))

    def test_two_private_places_differ(self):
        with ms.Place("a", private=True) as a, ms.Place("b", private=True) as b:
            self.assertNotEqual(a.tmp, b.tmp)
            self.assertNotEqual(a.logs, b.logs)

    def test_shared_place_keeps_defaults(self):
        with ms.Place("max_jobs") as p:
            self.assertEqual(p.logs, ms.gen_large.OUT)
            self.assertEqual(p.tmp, os.environ.get("TMPDIR"))


class Runs(unittest.TestCase):
    def setUp(self):
        os.makedirs(lib.OUT, exist_ok=True)
        self.dir = tempfile.mkdtemp(dir=lib.OUT)

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_run_once_records_footprint(self):
        binary = fake_binary(self.dir, 1000)
        with ms.Place("max_jobs", private=True) as p:
            log = ms.generate("jobs", 5, p.logs)
            with tempfile.TemporaryDirectory(dir=p.tmp) as tmp:
                r = ms.run_once(log, tmp, binary=binary)
            os.remove(log)
        self.assertEqual((r["exit"], r["stdout_bytes"], r["left"], r["stderr"]), (0, 3, [], ""))
        self.assertGreater(r["rss"], 0)
        self.assertGreater(r["footprint"], 0)
        self.assertGreaterEqual(r["scratch"], 0)
        self.assertEqual(r["footprint_source"], ms.FOOTPRINT if MAC else ms.RSS_ONLY)
        if not MAC:
            self.assertEqual(r["footprint"], r["rss"])

    def test_refusal_stderr_is_not_polluted(self):
        binary = fake_binary(self.dir, 1)
        with ms.Place("max_jobs", private=True) as p:
            log = ms.generate("jobs", 5, p.logs)
            with tempfile.TemporaryDirectory(dir=p.tmp) as tmp:
                r = ms.run_once(log, tmp, binary=binary)
            os.remove(log)
        self.assertEqual((r["exit"], r["stdout_bytes"]), (6, 0))
        self.assertEqual(r["stderr"], LIMIT.decode().strip())

    def test_measure_and_write_end_to_end_concurrently(self):
        # Two tiny "ceilings" at 5 items, refused at 6, measured at once.
        lines = {}
        for shape in ("jobs", "executors"):
            with open(ms.gen_large.generate(shape, 5, os.path.join(self.dir, shape))) as f:
                lines[shape] = sum(1 for _ in f)
            os.remove(os.path.join(self.dir, shape))
        # Refuse anything longer than the 5-item log of each shape.
        binary = fake_binary(self.dir, max(lines.values()), sleep=0.3)
        table = {"tiny_jobs": ("jobs", 5, 50, "test", None), "tiny_executors": ("executors", 5, 50, "test", None)}
        seen = []
        lock = threading.Lock()

        def done(rec):
            with lock:
                seen.append(rec["ceiling"])

        results, errors = ms.run_all(list(table), warm=1, jobs=2, binary=binary, ceilings=table, on_result=done)
        self.assertEqual(errors, [])
        self.assertEqual(sorted(seen), sorted(table))
        for rec in results:
            self.assertEqual(rec["run_mode"], "concurrent (jobs=2)")
            self.assertEqual(rec["at_result"]["exit"], 0)
            self.assertEqual(rec["at_result"]["runs"], 2)
            self.assertIn("footprint", rec["at_result"])
            self.assertEqual(rec["budget"]["verdict"], "pass")
            self.assertTrue(rec["past_result"]["refused_cleanly"], rec["past_result"])
            self.assertIn("footprint", rec["past_result"])
        # Nothing of the private places is left behind.
        left = os.path.join(lib.OUT, "scale-tmp")
        self.assertFalse(os.path.isdir(left) and any(n.startswith("tiny_") for n in os.listdir(left)))

        js, md = ms.render(results, "test host")
        json.dumps(js)
        for key in ("rss", "scratch", "wall", "runs", "exit", "stderr", "min_free"):
            self.assertIn(key, js["results"][0]["at_result"])
        self.assertEqual(js["budget_bytes"], ms.BUDGET)
        self.assertIn("| Peak RSS | Scratch high-water | Wall | Runs | Peak footprint |", md)
        self.assertIn("pass", md)
        self.assertIn("1,610,612,736", md)

    def test_disk_refusal_stops_a_ceiling(self):
        binary = fake_binary(self.dir, 1000)
        table = {"tiny_jobs": ("jobs", 5, 6, "test", None)}
        results, errors = ms.run_all(list(table), warm=0, jobs=1, binary=binary, ceilings=table,
                                     free=lambda p: ms.FLOOR - 1)
        self.assertEqual(results, [])
        self.assertEqual(len(errors), 1)
        self.assertIn("refusing to start tiny_jobs", errors[0])


class FullRoute(unittest.TestCase):
    """Slice 014: every at-ceiling run asks a full-scope route naming the
    log's real application, so a load that succeeds exits 0."""

    def test_every_shape_names_its_application(self):
        import gen_large
        with tempfile.TemporaryDirectory() as d:
            for shape in ("rdd-partitions", "misc", "jobs"):
                path = gen_large.generate(shape, 10, os.path.join(d, shape))
                self.assertEqual(ms.full_route(path), "/applications/local-large-%s/environment" % shape)

    def test_a_log_without_an_application_start_falls_back(self):
        with tempfile.NamedTemporaryFile("wb", suffix=".json") as f:
            f.write(b'{"Event":"SparkListenerLogStart","Spark Version":"4.1.4"}\n')
            f.flush()
            self.assertEqual(ms.full_route(f.name), "/applications/_/environment")


if __name__ == "__main__":
    unittest.main()
