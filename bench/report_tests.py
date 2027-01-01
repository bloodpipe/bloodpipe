#!/usr/bin/env python3
"""Self-test for bench/report.py's format-2 reports (slice 004 T033).

Builds fixed format-2 runs in a temporary directory and checks: only
`validated` repetitions on a matching host with an accepted idle record are
summarised; CellSummary.budget, criterion_6, criterion_7 and full_protocol
follow contracts/bench-results.md, including the boundary cases (exactly a
tenth and exactly a quarter pass) and a disk-store cell with figures and no
ratio verdict; rehearsal files are refused for publication; the README block
follows contracts/readme-performance.md, never says a forbidden phrase and has
a Linux section only when bench/results/linux.md exists; `--linux` and
`--scripted` build their files (the latter ignoring rehearsal raw files); and
`--check` detects a one-character hand edit in each output. Every output goes
under a temporary `--root`; nothing is written into the repository.

Usage:
    python3 -I bench/report_tests.py
"""

import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
REPORT = os.path.join(HERE, "report.py")
sys.path.insert(0, HERE)

FAILS = []
MIB = 2**20


def check(cond, msg):
    if not cond:
        FAILS.append(msg)


PIN = {"model": "Mac14,2", "chip": "Apple M2", "performance_cores": 4, "efficiency_cores": 4,
       "memory_bytes": 24 * 2**30, "os_name": "macOS", "os_version": "27.2.1", "os_build": "26B131",
       "kernel": "27.2.0", "storage_medium": "ssd", "storage_protocol": "Apple Fabric", "storage_internal": True,
       "file_system": "APFS", "power_source": "AC Power", "low_power_mode": False}

QIDS = ["Q04", "Q01", "Q02", "Q03", "Q05", "Q06", "Q07", "Q08", "Q09", "Q10"]


def idle(accepted=True, session="final", day="2027-01-05", rejections=0):
    return {"session": session, "preflight": "ok", "denied": [], "load_1m": 0.42, "threshold": 1.0,
            "at_utc": day + "T03:00:00Z", "rejections": [{"load_1m": 1.7, "at_utc": day + "T02:59:00Z"}] * rejections,
            "accepted": accepted, "state": "accepted" if accepted else "incomplete"}


def spread10(lo, mid, hi):
    """Ten warm values whose median is `mid` and whose mean is not."""
    return [lo] * 4 + [mid, mid] + [hi] * 4


def reps(first, warm, make, states=None, accepted=None, session="final", day="2027-01-05"):
    out = []
    for i, v in enumerate([first] + list(warm)):
        r = {"rep": i, "kind": "first" if i == 0 else "warm"}
        r.update(make(v))
        r["state"] = (states or {}).get(i, "validated")
        r["idle"] = idle(accepted=(accepted or {}).get(i, True), session=session, day=day)
        out.append(r)
    return out


def stop(r, reason=None):
    """The stopping record bench/run.py writes (contracts/stopping-rule.md)."""
    k = len([x for x in r["repetitions"] if x["kind"] == "warm"])
    r["stopping"] = {"rule": "R53 v1", "min_warm": 5, "max_warm": 10, "warm_used": k,
                     "reason": reason or ("maximum of 10 warm repetitions reached" if k == 10 else
                                          "every verdict decided after %d warm repetitions: budget_time pass" % k)}
    return r


def base(arm, case, variant, session="final", host_match=True, host_record="macos-reference.json", host=None):
    return {"format": 2, "arm": arm, "case": case, "variant": variant, "session": session,
            "host": dict(host or PIN, free_bytes=1, load_1m=0.4), "host_record": host_record, "host_match": host_match,
            "log": {"case": case, "variant": variant, "decoded_bytes": 6 * 2**30, "terminal_attempts": 1000000}}


def shs(case, variant, config, first_s, warm_s, jvm_first, jvm_warm, **kw):
    r = base("shs-native", case, variant, **{k: kw.pop(k) for k in list(kw) if k in ("session", "host_match", "host")})
    r.update(mode=None, configuration=config, native_lock={"sha256": "0" * 64, "configuration": config})
    vals = list(zip([first_s] + list(warm_s), [jvm_first] + list(jvm_warm)))
    r["repetitions"] = reps(vals[0], vals[1:], lambda v: {
        "listed_s": round(v[0] * 0.7, 3), "first_answer_s": v[0], "all_answers_s": round(v[0] + 0.4, 3),
        "warm_ms": {}, "memory": {"jvm_peak_rss_bytes": v[1], "tree_peak_rss_bytes": v[1] + 4096}}, **kw)
    return stop(r)


def api(case, variant, q04_first, q04_warm, peak_first, peak_warm, **kw):
    r = base("bloodpipe-api", case, variant, **{k: kw.pop(k) for k in list(kw) if k in ("session", "host_match")})
    r["mode"] = "api"
    exit_ = kw.pop("exit", 0)

    def make(v):
        q = {qid: {"wall_ms": v[0] if qid == "Q04" else 20.0, "peak_rss_bytes": v[1] if qid == "Q08" else v[1] // 2,
                   "scratch_peak_bytes": 4096, "scratch_left_bytes": 0, "exit": exit_} for qid in QIDS}
        return {"query_order": QIDS, "queries": q, "wall_ms": v[0], "peak_rss_bytes": v[1], "scratch_peak_bytes": 4096,
                "scratch_left_bytes": 0, "exit": exit_, "all_queries_wall_ms": v[0] + 180.0}
    vals = list(zip([q04_first] + list(q04_warm), [peak_first] + list(peak_warm)))
    r["repetitions"] = reps(vals[0], vals[1:], make, **kw)
    return stop(r)


def analyse(case, variant, wall_first, wall_warm, peak, exit_=0, scratch=8192, decoded=None, **kw):
    r = base("bloodpipe-analyse", case, variant, **{k: kw.pop(k) for k in list(kw) if k in ("session", "host_match")})
    r["mode"] = "analyse"
    if decoded is not None:
        r["log"]["decoded_bytes"] = decoded
    peaks = kw.pop("peaks", None)
    vals = [wall_first] + list(wall_warm)
    r["repetitions"] = reps(vals[0], vals[1:], lambda v: {
        "wall_ms": v, "peak_rss_bytes": peak, "scratch_peak_bytes": scratch, "scratch_left_bytes": 0,
        "exit": exit_}, **kw)
    if peaks:
        for rp, p in zip(r["repetitions"], peaks):
            rp["peak_rss_bytes"] = p
    return stop(r)


def single(arm, case, variant, state, exit_, **extra):
    """A cell that stopped after its first run, as run.py does when the first run does not validate."""
    r = base(arm, case, variant)
    r["mode"] = arm.split("-")[1]
    r["repetitions"] = [{"rep": 0, "kind": "first", "state": state, "exit": exit_, "wall_ms": 1000.0,
                         "peak_rss_bytes": 200 * MIB, "scratch_peak_bytes": 3 * 2**30, "scratch_left_bytes": 0,
                         "validation_errors": ["exit %s" % exit_], "idle": idle()}]
    r["repetitions"][0].update(extra)
    return r


def write_run(d, stamp, r):
    cfg = "-" + r["configuration"] if r.get("configuration") else ""
    run_dir = os.path.join(d, "%s-%s-%s-%s%s" % (stamp, r["arm"], r["case"], r["variant"], cfg))
    os.makedirs(run_dir)
    p = os.path.join(run_dir, "results.json")
    with open(p, "w") as f:
        json.dump(r, f, indent=1)
        f.write("\n")
    return p


def make_root(tmp):
    root = os.path.join(tmp, "root")
    os.makedirs(os.path.join(root, "bench", "hosts"))
    os.makedirs(os.path.join(root, "bench", "results", "raw"))
    os.makedirs(os.path.join(root, "docs"))
    with open(os.path.join(root, "bench", "hosts", "macos-reference.json"), "w") as f:
        json.dump({"format": 1, "pinned": PIN}, f, indent=1)
    with open(os.path.join(root, "README.md"), "w") as f:
        f.write("# Bloodpipe\n\nIntro.\n\n## Performance\n\nThe method is in bench/README.md.\n\n"
                "<!-- performance:begin -->\nold text\n<!-- performance:end -->\n\n## Next\n\nTail.\n")
    return root


def run(*args):
    p = subprocess.run([sys.executable, "-I", REPORT] + list(args), capture_output=True, text=True)
    return p


def read(p):
    if not os.path.exists(p):
        return ""
    with open(p) as f:
        return f.read()


def block(readme):
    m = re.search(r"<!-- performance:begin -->\n(.*?)<!-- performance:end -->", readme, re.S)
    return m.group(1) if m else ""


FORBIDDEN = ["faster than", "slower than", "speed-up", "speedup", "speed up", "times faster", "x faster",
             "shs-baseline", "6.94 s", "45.1 s", "672 MiB", "1,527 MiB", "baseline"]


# ------------------------------------------------------------------ unit checks on summaries and verdicts

def unit_checks():
    import report
    # Eligibility: state, host match, idle record.
    a = analyse("n100k", "plain", 4000.0, spread10(3000.0, 4000.0, 9000.0), 100 * MIB)
    a["repetitions"][3]["state"] = "failed_validation"
    a["repetitions"][3]["wall_ms"] = 1.0
    a["repetitions"][4]["idle"]["accepted"] = False
    a["repetitions"][4]["wall_ms"] = 1.0
    del a["repetitions"][5]["idle"]
    a["repetitions"][5]["wall_ms"] = 1.0
    c = report.cell_summary(a)
    check(c["counts"]["validated"] == 10 and c["counts"]["summarised"] == 8,
          "only validated, accepted repetitions are summarised: %r" % c["counts"])
    check(c["warm"]["wall_ms"]["n"] == 7 and c["warm"]["wall_ms"]["min"] > 1,
          "rejected repetitions never enter the warm figures: %r" % c["warm"]["wall_ms"])
    check(c["full_protocol"] is False and c["budget"] == "not_full_protocol",
          "a cell with a rejected repetition is not full protocol: %r %r" % (c["full_protocol"], c["budget"]))

    a = analyse("n100k", "plain", 4000.0, spread10(3000.0, 4000.0, 9000.0), 100 * MIB, host_match=False)
    c = report.cell_summary(a)
    check(c["counts"]["summarised"] == 0 and c["full_protocol"] is False, "host_match false summarises nothing")

    a = analyse("n100k", "plain", 4000.0, spread10(3000.0, 4000.0, 9000.0), 100 * MIB, session="rehearsal")
    check(report.cell_summary(a)["counts"]["summarised"] == 0, "a rehearsal file summarises nothing")

    # Budgets: boundaries and misses.
    def budget(r):
        return report.cell_summary(r)["budget"]
    check(budget(analyse("n100k", "plain", 6000.0, spread10(4000.0, 5000.0, 9000.0), 192 * MIB)) == "pass",
          "n100k: median exactly 5 s and peak exactly 192 MiB pass")
    check(budget(analyse("n100k", "zstd21", 1000.0, spread10(4000.0, 5000.1, 9000.0), 100 * MIB)) == "miss",
          "n100k: a median over 5 s misses")
    check(budget(analyse("n100k", "plain", 1000.0, [1000.0] * 10, 100 * MIB,
                         peaks=[100 * MIB] * 10 + [192 * MIB + 1])) == "miss",
          "n100k: one repetition's peak over 192 MiB misses (the budget is the peak, not the median)")
    check(budget(analyse("n1m", "rolling", 1000.0, spread10(50000.0, 60000.0, 90000.0), 256 * MIB)) == "pass",
          "n1m: 60 s and 256 MiB pass")
    check(budget(analyse("hot1m", "plain", 1000.0, [61000.0] * 10, 100 * MIB)) == "miss", "hot1m: 61 s misses")
    check(budget(analyse("fx1-4.1.4-plain", "plain", 100.0, [500.0] * 10, 900 * MIB, decoded=4 * MIB)) == "pass",
          "a capture under 5 MiB: 500 ms passes, memory is not budgeted")
    check(budget(analyse("fx1-4.1.4-plain", "plain", 100.0, [501.0] * 10, 50 * MIB, decoded=4 * MIB)) == "miss",
          "a capture under 5 MiB: 501 ms misses")
    # The high-window Zstandard allowance (brief, accepted changes of 1 January 2027): derived from the window the
    # frame headers declared, recorded in log.zstd_max_window_bytes, never from the case or variant name.
    def windowed(peak, window, variant="zstd21"):
        r = analyse("n100k", variant, 1000.0, [1000.0] * 10, peak)
        r["log"]["zstd_max_window_bytes"] = window
        return budget(r)
    check(windowed(int(225.8 * MIB), 64 * MIB) == "pass", "a 64 MiB window: 225.8 MiB is within 192 MiB + 128.1 MiB")
    check(windowed(192 * MIB + 128 * MIB + 128 * 1024, 64 * MIB) == "pass", "exactly the budget plus the allowance passes")
    check(windowed(192 * MIB + 128 * MIB + 128 * 1024 + 1, 64 * MIB) == "miss", "one byte over the allowance misses")
    check(windowed(int(225.8 * MIB), 512 * 1024) == "miss", "a 512 KiB window gets no allowance, whatever the name")
    check(windowed(193 * MIB, 8 * MIB) == "miss", "exactly 8 MiB gets no allowance")
    check(windowed(int(225.8 * MIB), 64 * MIB, variant="plain") == "pass", "the allowance follows the header, not the variant")
    check(windowed(int(225.8 * MIB), None) == "miss", "a plain log (no window) gets no allowance")
    r = analyse("n100k", "zstd21", 1000.0, [1000.0] * 10, 100 * MIB)
    r["log"]["zstd_max_window_bytes"] = 64 * MIB
    check("allowance" in report.cell_summary(r)["budget_rule"]["text"], "the budget text states the allowance")

    # Full protocol under the stopping rule: 5 to 10 warm repetitions, fewer than 10 only when decided.
    c = report.cell_summary(analyse("n100k", "plain", 1000.0, [1000.0] * 5, 100 * MIB))
    check(c["full_protocol"] is True and c["budget"] == "pass", "5 warm repetitions with every verdict decided: %r" % c)
    r = analyse("n100k", "plain", 1000.0, [1000.0] * 7, 100 * MIB)
    stop(r, "undecided: budget_time")
    check(report.cell_summary(r)["full_protocol"] is False, "7 warm repetitions without a decided stop are not enough")
    r = analyse("n100k", "plain", 1000.0, [1000.0] * 4, 100 * MIB)
    check(report.cell_summary(r)["full_protocol"] is False, "4 warm repetitions are never enough")
    r = analyse("n100k", "plain", 1000.0, [1000.0] * 10, 100 * MIB)
    del r["stopping"]
    check(report.cell_summary(r)["full_protocol"] is False, "a cell without its stopping record is not full protocol")
    r = analyse("n100k", "plain", 1000.0, [1000.0] * 6, 100 * MIB)
    r["stopping"]["warm_used"] = 5
    check(report.cell_summary(r)["full_protocol"] is False, "a stopping record that disagrees with the runs")
    c = report.cell_summary(api("n100k", "plain", 100.0, [100.0] * 10, MIB, [MIB] * 10))
    check(c["budget"] is None, "api has no budget row below 5M")

    # Criteria 6 and 7: exactly a tenth and exactly a quarter pass; medians, not means.
    S = shs("n1m", "plain", "memory", 1.9, spread10(1.2, 1.5, 1.9), 500 * MIB,
            spread10(380 * MIB, 400 * MIB, 500 * MIB))
    A = api("n1m", "plain", 300.0, spread10(140.0, 150.0, 200.0), 120 * MIB,
            spread10(90 * MIB, 100 * MIB, 120 * MIB))
    v = report.criteria(report.cell_summary(A), report.cell_summary(S))
    check(v["criterion_6"] == "pass", "criterion 6: exactly a tenth passes: %r" % v)
    check(v["criterion_7"] == "pass", "criterion 7: exactly a quarter passes: %r" % v)
    A2 = api("n1m", "plain", 300.0, spread10(140.0, 150.1, 200.0), 120 * MIB,
             spread10(90 * MIB, 100 * MIB + 1, 120 * MIB))
    v = report.criteria(report.cell_summary(A2), report.cell_summary(S))
    check(v["criterion_6"] == "miss" and v["criterion_7"] == "miss", "just over a tenth and a quarter miss: %r" % v)
    D = shs("n1m", "plain", "disk", 1.9, spread10(1.2, 1.5, 1.9), 500 * MIB, spread10(380 * MIB, 400 * MIB, 500 * MIB))
    v = report.criteria(report.cell_summary(A), report.cell_summary(D))
    check(v["criterion_6"] is None and v["criterion_7"] is None, "a disk-store cell gets no ratio verdict: %r" % v)
    S2 = shs("n1m", "plain", "memory", 1.9, spread10(1.2, 1.5, 1.9), 500 * MIB,
             spread10(380 * MIB, 400 * MIB, 500 * MIB), states={7: "failed"})
    v = report.criteria(report.cell_summary(A), report.cell_summary(S2))
    check(v["criterion_6"] == "not_full_protocol" and v["criterion_7"] == "not_full_protocol",
          "a History Server cell that is not full protocol prints not_full_protocol: %r" % v)


# ------------------------------------------------------------------ end-to-end checks through the command line

def e2e_checks(tmp):
    root = make_root(tmp)
    runs = os.path.join(tmp, "runs")
    os.makedirs(runs)
    files = [
        write_run(runs, "20270105T030000Z", shs("n1m", "plain", "memory", 1.9, spread10(1.2, 1.5, 1.9), 500 * MIB,
                                                spread10(380 * MIB, 400 * MIB, 500 * MIB))),
        write_run(runs, "20270105T040000Z", api("n1m", "plain", 300.0, spread10(140.0, 150.0, 200.0), 120 * MIB,
                                                spread10(90 * MIB, 100 * MIB, 120 * MIB))),
        write_run(runs, "20270105T050000Z", analyse("n1m", "plain", 30000.0, spread10(20000.0, 24000.0, 61000.0),
                                                    180 * MIB)),
        write_run(runs, "20270105T060000Z", analyse("n1m", "zstd", 30000.0, spread10(50000.0, 61000.0, 70000.0),
                                                    180 * MIB)),
        write_run(runs, "20270106T010000Z", _shs_failed("hot1m", "zstd")),
        write_run(runs, "20270106T020000Z", shs("hot1m", "zstd", "disk", 90.0, [88.0] * 10, 1900 * MIB, [1900 * MIB] * 10)),
        write_run(runs, "20270106T050000Z", _diff()),
        write_run(runs, "20270106T060000Z", _ref()),
    ]
    readme = os.path.join(root, "README.md")
    before = read(readme)
    p = run("--final", *files, "--root", root, "--readme", readme)
    check(p.returncode == 0, "--final runs: %s %s" % (p.stdout, p.stderr))
    native = os.path.join(root, "bench", "results", "native.md")
    check(os.path.exists(native), "--final writes bench/results/native.md under --root")
    raw = sorted(os.listdir(os.path.join(root, "bench", "results", "raw")))
    check("shs-native-n1m-plain-memory-20270105T030000Z.json" in raw and
          "bloodpipe-api-n1m-plain-20270105T040000Z.json" in raw and len(raw) == len(files),
          "raw files are copied with their format-2 names: %r" % raw)
    after = read(readme)
    b = block(after)
    check(after.split("<!-- performance:begin -->")[0] == before.split("<!-- performance:begin -->")[0] and
          after.split("<!-- performance:end -->")[1] == before.split("<!-- performance:end -->")[1],
          "only the text between the markers changes")
    check("old text" not in b, "the block is replaced")
    for fact in ("Apple M2", "Mac14,2", "26B131", "4 performance and 4 efficiency cores", "24 GiB", "SSD", "APFS",
                 "2027-01-05"):
        check(fact in b, "the block names the pinned host and session date: %s" % fact)
    sent = re.search(r"On this machine, for the 1-million-task plain log, the History Server took \[([0-9.]+) s\]"
                     r"\(bench/results/raw/shs-native-n1m-plain-memory-20270105T030000Z\.json\) to its first answer "
                     r"and Bloodpipe took \[([0-9.]+) s\]\(bench/results/raw/bloodpipe-api-n1m-plain-20270105T040000Z\.json\)\.",
                     b)
    check(bool(sent) and sent.group(1) == "1.50" and sent.group(2) == "0.150",
          "the 'On this machine' sentence carries the medians with raw links: %r" % (sent and sent.groups(),))
    order = [b.find(x) for x in ("Mac14,2", "On this machine, for the", "### Section 14 budgets",
                                 "### Misses and limits")]
    check(all(x >= 0 for x in order) and order == sorted(order), "the block's sections are in the contract's order: %r" % order)
    check("docs/limitations.md" in b, "misses link docs/limitations.md")
    check(re.search(r"\| 1-million-task Zstandard log \|.*\| miss \|", b) is not None, "a budget miss is published as miss")
    check(re.search(r"\| 1-million-task plain log \|.*\| pass \|", b) is not None, "a budget pass is published")
    check("5M and 10M" not in b.split("### Misses")[0] and "tested, not timed" in b and "RESOURCE_LIMIT" in b,
          "no 5M or 10M section; the ceilings are stated as tested, not timed")
    comp = b[b.find("On this machine, for the"):b.find("### Section 14")]
    check("single-stage Zstandard" not in comp, "no ratio row where the History Server failed in memory")
    check("Linux" not in b and "linux" not in b, "no Linux section when bench/results/linux.md is absent")
    low = b.lower()
    for phrase in FORBIDDEN:
        check(phrase.lower() not in low, "the block never says %r" % phrase)
    check("—" not in b and "—" not in read(native), "no em dashes in generated text")
    # Every figure in a data row links its raw file.
    for line in b.splitlines():
        if line.startswith("| ") and not line.startswith("| Log") and not line.startswith("| ---"):
            for cell in line.strip("|").split("|")[1:]:
                cell = cell.strip()
                if re.search(r"\d", cell) and not re.fullmatch(r"[0-9.]+|pass|miss|n/a|≤ .*", cell):
                    check("](bench/results/raw/" in cell, "figure without a raw link: %r in %r" % (cell, line))
    nat = read(native)
    check("disk" in nat and "88.0 s" in nat, "native.md prints the disk-store cell's figures")
    check("declare a window above 8 MiB" in b and "2 x window + 128 KiB" in b,
          "the README block states the high-window Zstandard allowance")
    check("ten warm" not in nat and "ten warm" not in b, "no generated text claims ten warm repetitions for every cell")
    check("Why it stopped" in nat and "maximum of 10 warm repetitions reached" in nat,
          "native.md reports each cell's warm repetitions and why it stopped")
    untimed = os.path.join(tmp, "untimed")
    os.makedirs(untimed)
    f5 = write_run(untimed, "20270107T010000Z", analyse("n5m", "zstd", 300000.0, [290000.0] * 10, 300 * MIB))
    p5 = run("--final", f5, "--root", make_root(os.path.join(tmp, "u")), "--out", os.path.join(tmp, "u5.md"))
    check(p5.returncode == 2 and "not published" in p5.stderr + p5.stdout,
          "a 5M or 10M timing file is refused for publication: %d %s" % (p5.returncode, p5.stderr[-200:]))
    check("](raw/" in nat, "native.md links raw files relative to itself")
    check(re.search(r"\| 100,000-task plain log against `n1m` \|.*\| pass \|", nat) is not None,
          "native.md judges diff's peak against SO-23 (larger analyse peak plus 8 MiB passes)")
    check("measured, validated on jobs, terminal attempts" in nat and "Lightweight" not in b,
          "the lightweight parser appears in native.md as a non-claim arm, never in the README block")

    # --check passes, then detects a one-character edit in native.md and in the block, not outside it.
    p = run("--final", *files, "--root", root, "--readme", readme, "--check")
    check(p.returncode == 0, "--check passes on fresh output: %s %s" % (p.stdout, p.stderr))
    edit = after.replace("<!-- performance:end -->\n\n## Next\n\nTail.", "<!-- performance:end -->\n\n## Next\n\nTail!")
    with open(readme, "w") as f:
        f.write(edit)
    check(run("--final", *files, "--root", root, "--readme", readme, "--check").returncode == 0,
          "--check ignores edits outside the markers")
    i = after.find("| pass |")
    with open(readme, "w") as f:
        f.write(after[:i + 2] + "P" + after[i + 3:])
    check(run("--final", *files, "--root", root, "--readme", readme, "--check").returncode == 1,
          "--check detects a one-character edit in the README block")
    with open(readme, "w") as f:
        f.write(after)
    with open(native, "w") as f:
        f.write(nat.replace("Apple M2", "Apple M3", 1))
    check(run("--final", *files, "--root", root, "--readme", readme, "--check").returncode == 1,
          "--check detects a one-character edit in native.md")
    with open(native, "w") as f:
        f.write(nat)
    # Default inputs: the format-2 files already under bench/results/raw (format-1 files there are skipped).
    shutil.copyfile(os.path.join(REPO, "bench", "results", "raw", sorted(
        x for x in os.listdir(os.path.join(REPO, "bench", "results", "raw")) if x.startswith("shs-"))[0]),
        os.path.join(root, "bench", "results", "raw", "shs-n100k-plain-20261230T122224Z.json"))
    p = run("--final", "--root", root, "--readme", readme, "--check")
    check(p.returncode == 0, "--check with the default inputs reads the committed raw files: %s %s" % (p.stdout, p.stderr))

    # A rehearsal file is refused for publication, and nothing is written.
    reh = write_run(runs, "20270107T010000Z", analyse("n100k", "plain", 1.0, [1.0] * 10, MIB, session="rehearsal"))
    os.remove(native)
    p = run("--final", *(files + [reh]), "--root", root, "--readme", readme)
    check(p.returncode == 2 and "rehearsal" in p.stderr and not os.path.exists(native),
          "a rehearsal file is refused for publication: %d %s" % (p.returncode, p.stderr))
    # Two host records in one publication are refused (HST-08).
    other = analyse("n100k", "plain", 1.0, [1.0] * 10, MIB)
    other["host_record"] = "other.json"
    oth = write_run(runs, "20270107T020000Z", other)
    p = run("--final", *(files + [oth]), "--root", root, "--readme", readme)
    check(p.returncode == 2 and "host" in p.stderr, "two host records are refused: %d %s" % (p.returncode, p.stderr))

    # --linux, then the README's secondary section appears only once linux.md exists.
    lroot = os.path.join(root, "bench", "results", "raw", "linux")
    lfiles = []
    for n, (sess, cpu, day, q, f) in enumerate([("linux-a", "AMD EPYC 7763 64-Core Processor", "2027-01-02", 400.0, 3.1),
                                                 ("linux-b", "AMD EPYC 9V74 80-Core Processor", "2027-01-03", 360.0, 2.9),
                                                 ("linux-c", "Intel(R) Xeon(R) Platinum 8370C CPU", "2027-01-04", 440.0, 3.3)]):
        host = {"model": None, "chip": cpu, "os_name": "Ubuntu 24.04.1 LTS", "performance_cores": 4}
        s = shs("n100k", "zstd", "memory", f, [f] * 10, 700 * MIB, [700 * MIB] * 10, session=sess, host=host, day=day)
        s.update(host_record=None, host_match=False)
        a = api("n100k", "zstd", q, [q] * 10, 60 * MIB, [60 * MIB] * 10, session=sess, day=day)
        a.update(host=dict(host), host_record=None, host_match=False)
        d = os.path.join(lroot, sess)
        os.makedirs(d)
        lfiles += [write_run(d, "2027010%dT01000%dZ" % (n + 2, 0), s), write_run(d, "2027010%dT01000%dZ" % (n + 2, 1), a)]
    linux_md = os.path.join(root, "bench", "results", "linux.md")
    p = run("--linux", *lfiles, "--root", root)
    check(p.returncode == 0 and os.path.exists(linux_md), "--linux writes linux.md: %s %s" % (p.stdout, p.stderr))
    lm = read(linux_md) if os.path.exists(linux_md) else ""
    for x in ("AMD EPYC 7763 64-Core Processor", "AMD EPYC 9V74 80-Core Processor", "Intel(R) Xeon(R) Platinum 8370C CPU",
              "not pinned hardware", "spread", "0.400 s", "0.360 s", "0.440 s"):
        check(x in lm, "linux.md has %r" % x)
    check(re.search(r"^#+ .*[Ss]econdary", lm, re.M) is not None, "linux.md has a secondary heading")
    check(run("--linux", *lfiles, "--root", root, "--check").returncode == 0, "--linux --check passes on fresh output")
    with open(linux_md, "w") as f:
        f.write(lm.replace("spread", "spreaD", 1))
    check(run("--linux", *lfiles, "--root", root, "--check").returncode == 1, "--linux --check detects a hand edit")
    with open(linux_md, "w") as f:
        f.write(lm)
    p = run("--final", *files, "--root", root, "--readme", readme)
    b = block(read(readme))
    check(p.returncode == 0 and re.search(r"^### .*[Ss]econdary.*Linux|^### .*Linux.*[Ss]econdary", b, re.M) is not None,
          "the README gains a secondary Linux section when linux.md exists: %s" % p.stderr)
    check("AMD EPYC 7763 64-Core Processor" in b and "spread" in b, "the Linux section names CPU models and the spread")
    check(b.find("### Secondary") > b.find("### Misses and limits"), "the Linux section comes last")
    for line in b[b.find("### Secondary"):].splitlines():
        if line.startswith("| ") and not line.startswith(("| Log", "| Runner |", "| ---")):
            for cell in line.strip("|").split("|")[1:]:
                cell = cell.strip()
                if re.search(r"\d", cell) and not re.fullmatch(r".* \(\d+\.\d%\)|n/a|[A-Za-z ,()]*Q04[A-Za-z ,()]*", cell):
                    check("](bench/results/raw/linux/" in cell, "Linux figure without a raw link: %r" % cell)
    for phrase in FORBIDDEN:
        check(phrase.lower() not in b.lower(), "the block with Linux never says %r" % phrase)

    # --scripted: final-session eval-scripted files only; rehearsal files are ignored.
    sroot = os.path.join(root, "eval", "results", "raw")
    os.makedirs(sroot)

    def scripted(session, instance, wall):
        r = base("eval-scripted", "eval", "scripted", session=session)
        del r["case"], r["variant"], r["log"]
        r["runs"] = [{"task": "T01", "instance": instance, "tool": tool, "correct": True, "steps": 2,
                      "wall_ms": wall + k, "output_bytes": 900 + k, "idle": idle(session=session), "state": "validated"}
                     for k, tool in enumerate(("jq", "shs", "bloodpipe"))]
        return r
    sfiles = []
    for name, r in (("scripted-20270105T070000Z.json", scripted("final", "T01-a", 120.0)),
                    ("scripted-20270105T080000Z.json", scripted("final", "T01-b", 140.0)),
                    ("scripted-20261231T080000Z.json", scripted("rehearsal", "T01-rehearsal-only", 5.0))):
        sfiles.append(os.path.join(sroot, name))
        with open(sfiles[-1], "w") as f:
            json.dump(r, f, indent=1)
    out = os.path.join(root, "eval", "results", "004-scripted.md")
    p = run("--scripted", *sfiles, "--root", root)
    check(p.returncode == 0 and os.path.exists(out), "--scripted writes eval/results/004-scripted.md: %s" % p.stderr)
    sm = read(out) if os.path.exists(out) else ""
    check("T01-a" in sm and "T01-b" in sm and "T01-rehearsal-only" not in sm and "20261231T080000Z" not in sm,
          "--scripted ignores rehearsal files")
    p2 = run("--scripted", *sfiles[:2], "--root", root, "--check")
    check(p2.returncode == 0, "adding or removing a rehearsal file does not change the scripted file")
    with open(out, "w") as f:
        f.write(sm.replace("T01-a", "T01-A", 1))
    check(run("--scripted", *sfiles, "--root", root, "--check").returncode == 1, "--scripted --check detects a hand edit")
    p = run("--scripted", "--root", root, "--check")
    check(p.returncode == 1, "--scripted defaults to eval/results/raw/scripted-*.json")
    for phrase in FORBIDDEN:
        check(phrase.lower() not in sm.lower(), "the scripted file never says %r" % phrase)


def _shs_failed(case, variant):
    r = base("shs-native", case, variant)
    r.update(configuration="memory", native_lock={"sha256": "0" * 64, "configuration": "memory"})
    r["repetitions"] = [{"rep": 0, "kind": "first", "state": "failed", "error": "server exited before listing the application",
                         "listed_s": 600.0, "memory": {"jvm_peak_rss_bytes": 2200 * MIB}, "idle": idle()}]
    return r


def _diff():
    r = base("bloodpipe-diff", "n100k", "plain")
    r.update(mode="diff", candidate={"case": "n1m", "variant": "plain"})
    r["repetitions"] = [{"rep": 0, "kind": "first", "state": "validated", "exit": 0, "wall_ms": 9000.0,
                         "peak_rss_bytes": 158 * MIB, "scratch_peak_bytes": 0, "scratch_left_bytes": 0, "idle": idle(),
                         "sides": {"baseline": {"peak_rss_bytes": 120 * MIB, "exit": 0, "wall_ms": 1.0},
                                   "candidate": {"peak_rss_bytes": 150 * MIB, "exit": 0, "wall_ms": 1.0}}}]
    return r


def _ref():
    r = analyse("n100k", "plain", 2000.0, [2100.0] * 10, 300 * MIB)
    r.update(arm="ref-parser", claim=False, validated_on=["jobs", "terminal_attempts"])
    del r["mode"]
    return r


def legacy_checks():
    raw = sorted(glob.glob(os.path.join(REPO, "bench", "results", "raw", "shs-*.json")))
    if not raw:
        return
    p = run(raw[0])
    check(p.returncode == 0 and "| Log | Runs | Listed (s) |" in p.stdout, "format-1 files still print their tables: %s" % p.stderr)


def main():
    tmp = tempfile.mkdtemp(prefix="report-tests-")
    try:
        try:
            unit_checks()
        except Exception as e:  # a missing function fails the test, not the run
            FAILS.append("unit checks raised %r" % e)
        e2e_checks(tmp)
        legacy_checks()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    check(not os.path.exists(os.path.join(REPO, "bench", "results", "native.md")),
          "the tests never write bench/results/native.md into the repository")
    if FAILS:
        for x in FAILS:
            print("FAIL: " + x)
        return 1
    print("ok: report summaries, verdicts, README block, --linux, --scripted, --check")
    return 0


if __name__ == "__main__":
    sys.exit(main())
