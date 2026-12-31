#!/usr/bin/env python3
"""The host record every run carries, and the pinned reference host (slice 004 HST-01, HST-06).

`collect()` reads an allowlisted set of hardware and OS facts and nothing
else: no host name, user name, serial number, UUID or path enters the record.
`pinned_fields()` keeps the fields a run must match on; free space, load and
the Blood version are per-run facts and are never pinned. `match()` compares
a run's record with the pinned one. bench/run.py calls these; `run.py host
--pin PATH` writes the pinned file.

Usage (normally through bench/run.py):
    python3 -I bench/host.py            print this host's record
    python3 -I bench/host.py --pin PATH write the pinned record to PATH
"""

import json
import os
import re
import shutil
import subprocess
import sys

PINNED = ("model", "chip", "performance_cores", "efficiency_cores", "memory_bytes", "os_name", "os_version",
          "os_build", "kernel", "storage_medium", "storage_protocol", "storage_internal", "file_system",
          "power_source", "low_power_mode")

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)


def _run(argv):
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout.strip() if p.returncode == 0 else None


def _read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return None


def _int(s):
    try:
        return int(str(s).strip())
    except (TypeError, ValueError):
        return None


def _storage_mac(run, repo):
    """The storage entry whose mount point holds the repository (the longest prefix)."""
    raw = run(["system_profiler", "-json", "SPStorageDataType"])
    try:
        vols = json.loads(raw)["SPStorageDataType"] if raw else []
    except (ValueError, KeyError):
        vols = []
    best = None
    for v in vols:
        mp = v.get("mount_point") or ""
        if mp and (repo == mp or repo.startswith(mp.rstrip("/") + "/") or mp == "/"):
            if best is None or len(mp) > len(best.get("mount_point", "")):
                best = v
    if not best:
        return {"storage_medium": None, "storage_protocol": None, "storage_internal": None, "file_system": None}
    d = best.get("physical_drive") or {}
    return {"storage_medium": d.get("medium_type"), "storage_protocol": d.get("protocol"),
            "storage_internal": {"yes": True, "no": False}.get(d.get("is_internal_disk")),
            "file_system": best.get("file_system")}


def _collect_mac(run, repo):
    q = lambda k: run(["sysctl", "-n", k])  # noqa: E731
    rec = {"model": q("hw.model"), "chip": q("machdep.cpu.brand_string"),
           "performance_cores": _int(q("hw.perflevel0.physicalcpu")),
           "efficiency_cores": _int(q("hw.perflevel1.physicalcpu")),
           "memory_bytes": _int(q("hw.memsize")),
           "os_name": run(["sw_vers", "-productName"]), "os_version": run(["sw_vers", "-productVersion"]),
           "os_build": run(["sw_vers", "-buildVersion"]), "kernel": run(["uname", "-r"])}
    # system_profiler confirms the chip; only these two keys are read from it.
    raw = run(["system_profiler", "-json", "SPHardwareDataType"])
    try:
        hw = json.loads(raw)["SPHardwareDataType"][0] if raw else {}
    except (ValueError, KeyError, IndexError):
        hw = {}
    rec["chip"] = rec["chip"] or hw.get("chip_type")
    rec["model"] = rec["model"] or hw.get("machine_model")
    rec.update(_storage_mac(run, repo))
    batt = run(["pmset", "-g", "batt"]) or ""
    m = re.search(r"Now drawing from '([^']+)'", batt)
    rec["power_source"] = m.group(1) if m else None
    m = re.search(r"lowpowermode\s+(\d)", run(["pmset", "-g"]) or "")
    rec["low_power_mode"] = (m.group(1) == "1") if m else None
    return rec


def _collect_linux(run, read, repo):
    cpu = read("/proc/cpuinfo") or ""
    m = re.search(r"model name\s*:\s*(.+)", cpu)
    mem = read("/proc/meminfo") or ""
    mt = re.search(r"MemTotal:\s+(\d+)", mem)
    osr = dict(l.split("=", 1) for l in (read("/etc/os-release") or "").splitlines() if "=" in l)
    rot = run(["lsblk", "-ndo", "ROTA", run(["findmnt", "-no", "SOURCE", "--target", repo]) or "/"])
    return {"model": None, "chip": m.group(1).strip() if m else None,
            "performance_cores": len(re.findall(r"^processor\s*:", cpu, re.M)) or None, "efficiency_cores": 0,
            "memory_bytes": int(mt.group(1)) * 1024 if mt else None,
            "os_name": osr.get("PRETTY_NAME", "").strip('"') or None, "os_version": osr.get("VERSION_ID", "").strip('"') or None,
            "os_build": None, "kernel": run(["uname", "-r"]),
            "storage_medium": {"0": "ssd", "1": "rotational"}.get((rot or "").strip()), "storage_protocol": None,
            "storage_internal": None, "file_system": run(["findmnt", "-no", "FSTYPE", "--target", repo]),
            "power_source": None, "low_power_mode": None}


def collect(run=_run, platform=sys.platform, read=_read, repo=REPO, free_path=None):
    """This host's record: the pinned fields plus per-run free space and load."""
    rec = _collect_mac(run, repo) if platform == "darwin" else _collect_linux(run, read, repo)
    rec = {k: rec.get(k) for k in PINNED}
    try:
        rec["free_bytes"] = shutil.disk_usage(free_path or repo).free
    except OSError:
        rec["free_bytes"] = None
    try:
        rec["load_1m"] = round(os.getloadavg()[0], 2)
    except OSError:
        rec["load_1m"] = None
    return rec


def pinned_fields(rec):
    return {k: rec.get(k) for k in PINNED}


def match(pinned, rec):
    """(True, []) when every pinned field equals the run's; else the differing field names."""
    diffs = [k for k in PINNED if pinned.get(k) != rec.get(k)]
    return (not diffs, diffs)


def write_pin(path, rec):
    with open(path, "w") as f:
        json.dump({"format": 1, "pinned": pinned_fields(rec)}, f, indent=1)
        f.write("\n")


def load_pin(path):
    with open(path) as f:
        return json.load(f)["pinned"]


def main(argv):
    rec = collect()
    if argv[:1] == ["--pin"] and len(argv) == 2:
        write_pin(argv[1], rec)
        print("pinned: %s" % os.path.relpath(argv[1], REPO))
        return 0
    if argv:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    print(json.dumps(rec, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
