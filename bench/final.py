#!/usr/bin/env python3
"""The final idle-machine session, unattended (slice 004 T036; research R51; SHC-09, HST-05, HST-06).

Started through bench/final.sh by the owner, with no agent, build, test or
container running. It checks the machine (preflight), the native History
Server against its lock and the generator's case list, then runs every cell
in a fixed order: cases small to large; per case plain, Zstandard, rolling
(and zstd21 for n100k); per variant the native History Server's memory store
and Bloodpipe `api` as one interleaved pair (bench/run.py pair: the History
Server's first run, then api's, then warm pairs whose order alternates), then,
after an in-memory failure, the disk store (if free space allows) and `api`
on its own; then Bloodpipe `analyse` and, on the plain variant, the reference
parser's probe and, where it is measured, the parser; then the diff pairs, the small
real captures, the level-21 capture, and the scripted eval/run.py arms.
Each variant is generated just before its cells and deleted after them.
Every cell has one first run and 5 to 10 warm repetitions under the stopping
rule fixed in bench/stopping.py (research R53), which run.py applies.

The idle gate and the host-record check run inside bench/run.py before every
repetition. A host mismatch (run.py exit 3) stops the session: the owner
re-pins the host and restarts the whole session. Progress is kept in
bench/.out/final/, so `--resume` continues a session split across idle
periods, and an interrupted cell resumes at repetition level.

Usage (through bench/final.sh):
    sh bench/final.sh [--rehearsal] [--resume] [--only CASE,...] [--reps N]
    sh bench/final.sh --dry-run [--dry-run-seconds 600]
"""

import datetime
import json
import os
import shlex
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
OUT = os.environ.get("BLOODPIPE_BENCH_OUT") or os.path.join(HERE, ".out")
FINAL = os.path.join(OUT, "final")
PY = [sys.executable, "-I"]

CASES = [  # small to large (R51); the published cases only (n5m, n10m, hot10m and hot10m-over are untimed)
    ("n100k", ["plain", "zstd", "rolling", "zstd21"]),
    ("n1m", ["plain", "zstd", "rolling"]),
    ("hot1m", ["plain", "zstd", "rolling"]),
]
# Case pairs for `diff`'s peak RSS (slice 003 SO-23), Zstandard to keep disk use small.
DIFF_PAIRS = [("n100k", "n1m"), ("n1m", "hot1m")]
LIMIT_CASES = set()   # The over-ceiling case is an untimed check (T037), never part of the final session.
EXIT_HOST_MISMATCH = 3
EXIT_MEMORY_FAILED = 4
MIN_STORE_BYTES = 1 << 30


def cmd(env_name, default):
    v = os.environ.get(env_name)
    return shlex.split(v) if v else default


RUN = cmd("BLOODPIPE_FINAL_RUN", PY + [os.path.join(HERE, "run.py")])
GEN = cmd("BLOODPIPE_FINAL_GEN", PY + [os.path.join(HERE, "gen", "generate.py")])
IDLE = cmd("BLOODPIPE_FINAL_IDLE", PY + [os.path.join(HERE, "idle.py")])
FETCH = cmd("BLOODPIPE_FINAL_FETCH", PY + [os.path.join(HERE, "shs-native", "fetch.py")])
EVAL = cmd("BLOODPIPE_FINAL_EVAL", PY + [os.path.join(REPO, "eval", "run.py")])


def say(msg):
    print("[%s] %s" % (datetime.datetime.now(datetime.timezone.utc).strftime("%H:%M:%SZ"), msg), flush=True)


def stamp():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


# ------------------------------------------------------------------ captures

def small_captures():
    """(name, path) of every committed real capture under 5 MiB decoded, and the eval cases."""
    if os.environ.get("BLOODPIPE_FINAL_CAPTURES") == "none":
        return []
    out = []
    root = os.path.join(REPO, "fixtures", "spark")
    for v in sorted(os.listdir(root)):
        for case in sorted(os.listdir(os.path.join(root, v))):
            try:
                man = json.load(open(os.path.join(root, v, case, "MANIFEST.json")))
            except (OSError, ValueError):
                continue
            lay = man.get("layout") or {}
            decoded = sum(f.get("decoded_bytes", 0) for f in man.get("files", []))
            target = lay.get("file") or lay.get("directory")
            if target and decoded < 5 * 2**20 and not lay.get("in_progress_marker"):
                out.append(("fx1-%s-%s" % (v, case), os.path.join(root, v, case, target)))
    eroot = os.path.join(REPO, "eval", "cases")
    for v in ("3.5.10", "4.1.4"):
        d = os.path.join(eroot, v)
        if not os.path.isdir(d):
            continue
        for case in sorted(os.listdir(d)):
            ev = os.path.join(d, case, "events")
            if os.path.isdir(ev):
                logs = sorted(os.listdir(ev))
                if len(logs) == 1:
                    p = os.path.join(ev, logs[0])
                    if os.path.getsize(p) < 5 * 2**20:
                        out.append(("eval-%s-%s" % (v, case), p))
    return out


# ------------------------------------------------------------------ the plan

def plan(only=None):
    """[(step id, kind, args)] in session order. Kinds: gen, delete, shs, bloodpipe, probe, ref, diff,
    capture, eval."""
    steps = []
    for case, variants in CASES:
        if only and case not in only:
            continue
        for v in variants:
            cell = "%s/%s" % (case, v)
            steps.append((cell + "/gen", "gen", (case, v)))
            if case not in LIMIT_CASES:
                steps.append((cell + "/pair", "pair", (case, v)))
            steps.append((cell + "/analyse", "bloodpipe", (case, v, "analyse")))
            if v == "plain" and case not in LIMIT_CASES:
                steps.append((cell + "/ref-probe", "probe", (case, v)))
                steps.append((cell + "/ref", "ref", (case, v)))
            steps.append((cell + "/delete", "delete", (case, v)))
    for base, cand in DIFF_PAIRS:
        if only and not (base in only and cand in only):
            continue
        pid = "diff/%s-vs-%s" % (base, cand)
        steps.append((pid + "/gen-base", "gen", (base, "zstd")))
        steps.append((pid + "/gen-candidate", "gen", (cand, "zstd")))
        steps.append((pid + "/diff", "diff", (base, cand)))
        steps.append((pid + "/delete-base", "delete", (base, "zstd")))
        steps.append((pid + "/delete-candidate", "delete", (cand, "zstd")))
    if not only:
        for name, path in small_captures():
            steps.append(("capture/%s" % name, "capture", (name, path, "analyse")))
        l21 = os.path.join(REPO, "fixtures", "generated", "4.1.4", "zstd-l21")
        steps.append(("capture/zstd-l21/analyse", "capture", ("fx1-4.1.4-zstd-l21", l21, "analyse")))
        steps.append(("capture/zstd-l21/api", "capture", ("fx1-4.1.4-zstd-l21", l21, "api")))
        steps.append(("eval/scripted", "eval", ()))
    return steps


# ------------------------------------------------------------------ the session

class Session:
    def __init__(self, a):
        self.a = a
        os.makedirs(FINAL, exist_ok=True)
        self.progress_path = os.path.join(FINAL, "progress.json")
        self.cells_path = os.path.join(FINAL, "cells.json")
        if os.path.exists(self.progress_path):
            if not a.resume:
                sys.exit("a session is in progress (%s): continue it with --resume, or remove bench/.out/final/ "
                         "to start a new one" % os.path.relpath(self.progress_path, OUT))
            self.p = json.load(open(self.progress_path))
        else:
            self.p = {"format": 1, "session": ("rehearsal-" if a.rehearsal else "final-") + stamp(),
                      "rehearsal": a.rehearsal, "done": [], "notes": []}
            self.save()
        self.killed_after = int(os.environ.get("BLOODPIPE_FINAL_KILL_AFTER") or 0)
        self.completed_now = 0

    def save(self):
        tmp = self.progress_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.p, f, indent=1)
            f.write("\n")
        os.replace(tmp, self.progress_path)

    def note(self, msg):
        say(msg)
        self.p["notes"].append(msg)
        self.save()

    def common(self, bloodpipe=False):
        c = ["--resume", self.cells_path, "--session", self.p["session"]]
        if bloodpipe and self.a.bin:
            c += ["--bin", self.a.bin, "--binary-record", self.a.binary_record]
        if self.a.rehearsal:
            c.append("--rehearsal")
        if self.a.reps is not None:
            c += ["--reps", str(self.a.reps)]
        return c

    def run(self, argv):
        # Print from the script onwards, with paths reduced to base names (no host path in the log).
        start = next((i for i, x in enumerate(argv) if x.endswith(".py")), 0)
        say("$ %s" % " ".join(os.path.basename(x) if os.path.isabs(x) else x for x in argv[start:]))
        return subprocess.run(argv).returncode

    def free_bytes(self):
        if os.environ.get("BLOODPIPE_FINAL_FREE_BYTES"):
            return int(os.environ["BLOODPIPE_FINAL_FREE_BYTES"])
        return shutil.disk_usage(OUT).free

    def store_estimate(self, case):
        try:
            sizes = json.load(open(os.path.join(FINAL, "store-sizes.json")))
        except (OSError, ValueError):
            sizes = {}
        return max(sizes.get(case) or 0, MIN_STORE_BYTES)

    def step(self, sid, kind, args):
        """Run one step; return its exit status (0 unless the session must stop)."""
        common = self.common()
        if kind == "gen":
            case, v = args
            return self.run(GEN + [case, "--one-variant", "--variants", v])
        if kind == "delete":
            case, v = args
            shutil.rmtree(os.path.join(OUT, "gen", case, v), ignore_errors=True)
            return 0
        if kind == "pair":
            case, v = args
            rc = self.run(RUN + ["pair", case, "--variant", v] + self.common(bloodpipe=True))
            if rc != EXIT_MEMORY_FAILED:
                return rc
            need, free = self.store_estimate(case), self.free_bytes()
            if free < need * 1.1:
                self.note("%s/%s: disk store skipped: %d bytes free, about %d needed" % (case, v, free, need))
                return 0
            rc = self.run(RUN + ["shs", case, "--variant", v, "--native", "--config", "disk"] + common)
            if rc == EXIT_HOST_MISMATCH:
                return rc
            # The disk store's validated answers become api's reference; api then runs alone, with no ratio verdict.
            return self.run(RUN + ["bloodpipe", case, "--variant", v, "--mode", "api"] + self.common(bloodpipe=True))
        if kind == "bloodpipe":
            case, v, mode = args
            return self.run(RUN + ["bloodpipe", case, "--variant", v, "--mode", mode] + self.common(bloodpipe=True))
        if kind == "probe":
            case, v = args
            return self.run(RUN + ["ref-parser", case, "--variant", v, "--probe"] + common)
        if kind == "ref":
            case, v = args
            try:
                measured = json.load(open(os.path.join(OUT, "ref-parser", "probe-%s.json" % case))).get("measured")
            except (OSError, ValueError):
                measured = False
            if not measured:
                self.note("%s: reference parser excluded by its probe" % case)
                return 0
            return self.run(RUN + ["ref-parser", case, "--variant", v] + common)
        if kind == "diff":
            base, cand = args
            return self.run(RUN + ["bloodpipe", base, "--variant", "zstd", "--mode", "diff", "--candidate", cand]
                            + self.common(bloodpipe=True))
        if kind == "capture":
            name, path, mode = args
            return self.run(RUN + ["capture", path, "--name", name, "--mode", mode] + self.common(bloodpipe=True))
        if kind == "eval":
            argv = EVAL + ["--tools", "jq,shs,bloodpipe", "--shs", "native", "--session", self.p["session"]]
            if self.a.rehearsal:
                argv.append("--rehearsal")
            if self.a.bin:
                os.environ["BLOODPIPE"] = os.path.abspath(self.a.bin)
            return self.run(argv)
        raise ValueError(kind)

    def go(self, steps):
        done = set(self.p["done"])
        for sid, kind, args in steps:
            if sid in done:
                continue
            if self.killed_after and self.completed_now >= self.killed_after:
                # Test hook: start the step, then stop as a kill would, before recording it.
                self.step(sid, kind, args)
                say("stopped by BLOODPIPE_FINAL_KILL_AFTER")
                return 75
            rc = self.step(sid, kind, args)
            if rc == EXIT_HOST_MISMATCH:
                self.note("%s: the host no longer matches its pinned record; the session stops. Re-pin the host "
                          "(bench/run.py host --pin), remove bench/.out/final/ and restart the whole session." % sid)
                return EXIT_HOST_MISMATCH
            if rc not in (0, None):
                self.note("%s: exit %d, recorded in its results; continuing" % (sid, rc))
            self.p["done"].append(sid)
            self.save()
            self.completed_now += 1
        say("session %s complete: %d steps" % (self.p["session"], len(self.p["done"])))
        return 0


def preflight(a):
    rc = subprocess.run(IDLE + ["preflight"]).returncode
    if rc != 0 and not a.rehearsal:
        sys.exit("preflight refused: close the processes it names, then start again")
    if subprocess.run(FETCH + ["verify"]).returncode != 0:
        sys.exit("the native History Server does not verify against bench/shs-native/lock.json")
    listed = subprocess.run(GEN + ["list"], capture_output=True, text=True).stdout
    missing = [c for c, _ in CASES if c not in listed.split() and c not in listed]
    if missing:
        sys.exit("the generator does not know these cases: %s" % ", ".join(missing))


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rehearsal", action="store_true", help="record the idle gate without refusing; never published")
    ap.add_argument("--resume", action="store_true", help="continue the session in bench/.out/final/")
    ap.add_argument("--only", default=None, help="comma-separated cases (rehearsals only)")
    ap.add_argument("--reps", type=int, default=None,
                    help="the most warm repetitions (rehearsals only; default 10, with the stopping rule from the 5th)")
    ap.add_argument("--bin", default=None, help="rehearsals only: a release build other than ./bloodpipe")
    ap.add_argument("--binary-record", default=None, help="rehearsals only: that build's provenance record")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--dry-run-seconds", type=int, default=600)
    ap.add_argument("--list", action="store_true", help="print the plan and exit")
    a = ap.parse_args(argv)
    if (a.bin or a.binary_record) and not (a.rehearsal and a.bin and a.binary_record):
        sys.exit("--bin and --binary-record go together, in rehearsals only: the final session measures the frozen binary")
    if (a.only or a.reps is not None) and not a.rehearsal and not a.list:
        sys.exit("--only and --reps are for rehearsals: the final session runs every cell with up to 10 warm "
                 "repetitions under the stopping rule")
    only = set(a.only.split(",")) if a.only else None
    if a.list:
        for sid, _, _ in plan(only):
            print(sid)
        return 0
    preflight(a)
    if a.dry_run:
        p = subprocess.run(IDLE + ["dry-run", "--seconds", str(a.dry_run_seconds)])
        say("dry run done: preflight ok, lock verified, cases known; nothing was measured")
        return p.returncode
    return Session(a).go(plan(only))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
