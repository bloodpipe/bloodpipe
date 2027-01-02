#!/usr/bin/env python3
"""Shared helpers for the `tui` PTY suites (specs/006-tui tasks T022 to T028).

- `env()`: the fixed environment of a session (harness.base_env plus TERM).
- `session(path, ...)`: `bloodpipe tui PATH` under a PTY (ptysession.py).
- `write_stages_log(path)`: a synthetic log of 300 stage attempts with
  failed stages, failed tasks, equal durations and null shuffle read and
  disk spill, and `expected(path)`, its stage orderings and failure set
  computed here in Python from the log's own events (brief sections 8 and
  11; contracts/screens.md), never from Bloodpipe.
- `listed(screen)`: the stage IDs on screen and which one is selected.
- `check_restored(suite, label, s, result, depth)`: every exit path leaves
  the terminal as it was (TRM-05, TRM-06), and only the palette's colours
  for the terminal's depth were drawn (TUI-13; explore/palette.blood).
"""

import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
sys.path.insert(0, HERE)

import harness  # noqa: E402
import ptysession  # noqa: E402
import vt  # noqa: E402

OUT = os.path.join(harness.OUT, "tui")
B = os.path.join(harness.VECTORS, "baseline-b", "events.jsonl")
TERM = "xterm-256color"

# The palette (explore/palette.blood): text colours, the four views' bars and
# the bar's white text, in true colour; and their 16-colour stand-ins.
PALETTE_RGB = {("rgb",) + tuple(bytes.fromhex(h)) for h in (
    "e81631", "278743", "a46900", "8a5cd6", "1a8474",
    "d0142c", "6b3fb8", "9a6700", "1f7a6c", "ffffff")}
PALETTE_16 = {("16", n) for n in (0, 1, 2, 3, 5, 6, 15)}


def env(**extra):
    e = harness.base_env()
    e["TERM"] = TERM
    e["COLORTERM"] = "truecolor"
    for k, v in extra.items():
        if v is None:
            e.pop(k, None)
        else:
            e[k] = v
    return e


def session(path, cols=80, rows=24, environment=None, args=None):
    argv = [harness.binary(), "tui"] + (args if args is not None else ["--", path])
    return ptysession.Session(argv, cols, rows, env=environment or env())


def drawn(s, timeout=30.0):
    return s.wait_text("Coverage: ", timeout)


def task_end(stage, task, index, launch, finish, reason, metrics):
    info = {"Task ID": task, "Index": index, "Attempt": 0, "Partition ID": index, "Launch Time": launch,
            "Executor ID": "1", "Host": "localhost", "Locality": "PROCESS_LOCAL", "Speculative": False,
            "Getting Result Time": 0, "Finish Time": finish, "Failed": reason != "Success", "Killed": False,
            "Accumulables": []}
    end = {"Event": "SparkListenerTaskEnd", "Stage ID": stage, "Stage Attempt ID": 0, "Task Type": "ResultTask",
           "Task End Reason": {"Reason": reason}, "Task Info": info, "Task Metrics": metrics}
    if reason != "Success":
        end["Task End Reason"].update({"Class Name": "java.lang.RuntimeException", "Description": "synthetic",
                                       "Stack Trace": [], "Full Stack Trace": "", "Accumulator Updates": []})
    return end


def write_stages_log(path, n=300, seed=6):
    """Writes the log and returns its stage facts: {stage: (duration, shuffle, spill, failed_stage, failed_tasks)},
    with shuffle and spill None where a task lacks the counter. The facts are read back by `expected` from
    the events, not from these returns, so the two stay independent."""
    rng = random.Random(seed)
    lines = [{"Event": "SparkListenerApplicationStart", "App Name": "synthetic", "App ID": "app-tui-300",
              "Timestamp": 1000, "User": "synthetic"}]
    lines.append({"Event": "SparkListenerJobStart", "Job ID": 0, "Submission Time": 1001, "Stage IDs": list(range(n))})
    task = 0
    for st in range(n):
        dur = rng.choice([100, 200, 300, 1000, 1500, 2500, 4000]) + rng.randrange(0, 3) * 7
        sub, done = 2000, 2000 + dur
        info = {"Stage ID": st, "Stage Attempt ID": 0, "Stage Name": "s", "Number of Tasks": 2, "RDD Info": [],
                "Parent IDs": [], "Details": "", "Submission Time": sub, "Accumulables": []}
        lines.append({"Event": "SparkListenerStageSubmitted", "Stage Info": info})
        for k in range(2):
            metrics = {"Executor Run Time": 10, "JVM GC Time": 0, "Peak Execution Memory": 0, "Memory Bytes Spilled": 0,
                       "Disk Bytes Spilled": rng.choice([0, 0, 512, 4096, 1 << 20]),
                       "Shuffle Read Metrics": {"Remote Bytes Read": rng.randrange(0, 5000),
                                                "Local Bytes Read": rng.randrange(0, 5000), "Fetch Wait Time": 0},
                       "Shuffle Write Metrics": {"Shuffle Bytes Written": 0}, "Input Metrics": {"Bytes Read": 0}}
            if st % 4 == 0 and k == 1:
                del metrics["Shuffle Read Metrics"]["Remote Bytes Read"]
            if st % 5 == 0 and k == 0:
                del metrics["Disk Bytes Spilled"]
            reason = "ExceptionFailure" if (st % 7 == 3 and k == 1) else "Success"
            lines.append(task_end(st, task, k, sub, sub + 10, reason, metrics))
            task += 1
        done_info = dict(info, **{"Completion Time": done})
        if st % 11 == 5:
            done_info["Failure Reason"] = "synthetic"
        lines.append({"Event": "SparkListenerStageCompleted", "Stage Info": done_info})
    lines.append({"Event": "SparkListenerJobEnd", "Job ID": 0, "Completion Time": 9000,
                  "Job Result": {"Result": "JobSucceeded"}})
    lines.append({"Event": "SparkListenerApplicationEnd", "Timestamp": 10000})
    with open(path, "w", encoding="utf-8") as f:
        for e in lines:
            f.write(json.dumps(e) + "\n")


def expected(path):
    """From the log's events: the three orders and the failure set (contracts/screens.md, research R9)."""
    stages = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            e = json.loads(line)
            ev = e["Event"]
            if ev == "SparkListenerStageSubmitted":
                stages[e["Stage Info"]["Stage ID"]] = {"sub": e["Stage Info"]["Submission Time"], "tasks": [],
                                                       "failed_stage": False}
            elif ev == "SparkListenerStageCompleted":
                s = stages[e["Stage Info"]["Stage ID"]]
                s["dur"] = e["Stage Info"]["Completion Time"] - s["sub"]
                s["failed_stage"] = "Failure Reason" in e["Stage Info"]
            elif ev == "SparkListenerTaskEnd":
                stages[e["Stage ID"]]["tasks"].append(e)
    facts = {}
    for sid, s in stages.items():
        shuffle, spill, failed = 0, 0, 0
        for t in s["tasks"]:
            m = t["Task Metrics"]
            r = m["Shuffle Read Metrics"]
            if shuffle is not None:
                shuffle = shuffle + r["Local Bytes Read"] + r["Remote Bytes Read"] if "Remote Bytes Read" in r else None
            if spill is not None:
                spill = spill + m["Disk Bytes Spilled"] if "Disk Bytes Spilled" in m else None
            failed += t["Task End Reason"]["Reason"] != "Success"
        facts[sid] = (s["dur"], shuffle, spill, s["failed_stage"] or failed > 0)

    def by(k):
        return sorted(facts, key=lambda sid: (facts[sid][k] is None, -(facts[sid][k] or 0), sid))
    return {"orders": [by(0), by(1), by(2)], "failing": {sid for sid, f in facts.items() if f[3]}}


def listed(screen):
    """(stage IDs of the list rows on screen, the selected one or None)."""
    ids, sel = [], None
    for y in range(6, screen.rows - 1):
        row = screen.row(y)
        parts = row[2:].split()
        if not parts or not parts[0].isdigit():
            continue
        ids.append(int(parts[0]))
        if row.startswith(">") and screen.reverse_at(y):
            sel = int(parts[0])
    return ids, sel


def check_restored(suite, label, s, result, depth="rich"):
    """The terminal after the run: termios as before (PENDIN masked), the
    alternate screen left, the cursor shown, every private mode set also
    reset, no mouse mode ever set, no sequence outside vt.py's allowlist, and
    only the palette's colours for `depth` ("rich", "16" or "none")."""
    suite.check("%s: every byte within the allowlist" % label, s.rejected is None, s.rejected)
    suite.check("%s: termios restored" % label, result.get("restored") is True, result)
    suite.check("%s: alternate screen left" % label, not s.screen.on_alt, s.raw[-200:])
    suite.check("%s: cursor shown" % label, s.screen.modes.get(25, True) is True, s.screen.mode_log)
    suite.check("%s: no private mode left set" % label, s.screen.open_private_modes() == [], s.screen.open_private_modes())
    mouse = [m for m, on in s.screen.mode_log if on and m in vt.MOUSE_MODES]
    suite.check("%s: no mouse reporting" % label, not mouse, mouse)
    allowed = {"rich": PALETTE_RGB, "16": PALETTE_16, "none": set()}[depth]
    suite.check("%s: only the palette's colours" % label, s.screen.colours_used <= allowed,
                sorted(map(str, s.screen.colours_used - allowed)))
