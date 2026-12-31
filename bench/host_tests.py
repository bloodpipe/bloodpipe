#!/usr/bin/env python3
"""Self-test for the host record (slice 004 HST-01, HST-06; data-model.md HostRecord).

Feeds fixed `sysctl`, `sw_vers`, `system_profiler` and `pmset` outputs, which
include a host name, a user name and a serial number, to bench/host.py's
collection code, and requires the pinned record to hold exactly the
allowlisted hardware and OS fields and none of the private values. Also
checks the Linux collection on fixed /proc files, the match rule (free
space and load are never compared) and `--pin` writing the file.

Usage:
    python3 -I bench/host_tests.py
"""

import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

FAILS = []

PRIVATE = ["kittens-macbook", "kitten.example.lan", "jdoe", "C02XK1ABCDEF", "1A2B3C4D-0000-1111-2222-333344445555",
           "/Users/jdoe"]

SYSCTL = {
    "hw.model": "Mac14,2",
    "machdep.cpu.brand_string": "Apple M2",
    "hw.perflevel0.physicalcpu": "4",
    "hw.perflevel1.physicalcpu": "4",
    "hw.memsize": "25769803776",
    "kern.hostname": "kittens-macbook",
    "kern.osrelease": "27.2.0",
}
SW_VERS = {"-productName": "macOS", "-productVersion": "27.2.1", "-buildVersion": "26B131"}
HARDWARE = {"SPHardwareDataType": [{
    "_name": "hardware_overview", "chip_type": "Apple M2", "machine_model": "Mac14,2", "machine_name": "MacBook Air",
    "number_processors": "proc 8:0:4:4", "physical_memory": "24 GB", "serial_number": "C02XK1ABCDEF",
    "platform_UUID": "1A2B3C4D-0000-1111-2222-333344445555", "provisioning_UDID": "00008112-000000000000001E"}]}
STORAGE = {"SPStorageDataType": [
    {"_name": "Macintosh HD", "file_system": "APFS", "mount_point": "/",
     "physical_drive": {"device_name": "APPLE SSD AP1024Z", "is_internal_disk": "yes", "medium_type": "ssd",
                        "protocol": "Apple Fabric"}},
    {"_name": "Data", "file_system": "APFS", "mount_point": "/System/Volumes/Data",
     "physical_drive": {"device_name": "APPLE SSD AP1024Z", "is_internal_disk": "yes", "medium_type": "ssd",
                        "protocol": "Apple Fabric"}},
    {"_name": "jdoe backup", "file_system": "ExFAT", "mount_point": "/Volumes/jdoe backup",
     "physical_drive": {"device_name": "USB disk", "is_internal_disk": "no", "medium_type": "rotational",
                        "protocol": "USB"}}]}
PMSET_BATT = "Now drawing from 'AC Power'\n -InternalBattery-0 (id=1234)\t100%; charged; 0:00 remaining present: true\n"
PMSET = "System-wide power settings:\nCurrently in use:\n standby              1\n lowpowermode         0\n hostname kittens-macbook\n"


def fake_mac(argv):
    if argv[0] == "sysctl":
        return SYSCTL.get(argv[-1])
    if argv[0] == "sw_vers":
        return SW_VERS.get(argv[1])
    if argv[0] == "system_profiler":
        return json.dumps(HARDWARE if "SPHardwareDataType" in argv else STORAGE)
    if argv[0] == "pmset":
        return PMSET_BATT if "batt" in argv else PMSET
    if argv[0] == "uname":
        return "27.2.0"
    if argv[0] in ("hostname", "whoami", "id"):
        return "kittens-macbook" if argv[0] == "hostname" else "jdoe"
    return None


LINUX_FILES = {
    "/proc/cpuinfo": "processor\t: 0\nmodel name\t: AMD EPYC 7763 64-Core Processor\nprocessor\t: 1\n"
                     "model name\t: AMD EPYC 7763 64-Core Processor\n",
    "/proc/meminfo": "MemTotal:       16365456 kB\nMemAvailable:   14000000 kB\n",
    "/etc/os-release": 'PRETTY_NAME="Ubuntu 24.04.3 LTS"\nNAME="Ubuntu"\nVERSION_ID="24.04"\n',
    "/proc/sys/kernel/hostname": "fv-az1234-567\n",
}


def fake_linux(argv):
    if argv[0] == "uname":
        return "6.11.0-1018-azure"
    if argv[0] == "findmnt":
        return "ext4"
    if argv[0] == "lsblk":
        return "0"
    return None


def check(cond, msg):
    if not cond:
        FAILS.append(msg)


def main():
    try:
        import host
    except ImportError as e:
        print("FAIL: bench/host.py cannot be imported: %s" % e)
        return 1

    rec = host.collect(run=fake_mac, platform="darwin", repo="/System/Volumes/Data/Users/jdoe/src/bloodpipe")
    pinned = host.pinned_fields(rec)
    want = {"model", "chip", "performance_cores", "efficiency_cores", "memory_bytes", "os_name", "os_version",
            "os_build", "kernel", "storage_medium", "storage_protocol", "storage_internal", "file_system",
            "power_source", "low_power_mode"}
    check(set(pinned) == want, "pinned keys %s, want %s" % (sorted(pinned), sorted(want)))
    check(pinned.get("model") == "Mac14,2", "model %r" % pinned.get("model"))
    check(pinned.get("chip") == "Apple M2", "chip %r" % pinned.get("chip"))
    check(pinned.get("performance_cores") == 4 and pinned.get("efficiency_cores") == 4, "cores")
    check(pinned.get("memory_bytes") == 25769803776, "memory %r" % pinned.get("memory_bytes"))
    check((pinned.get("os_name"), pinned.get("os_version"), pinned.get("os_build")) == ("macOS", "27.2.1", "26B131"),
          "os fields")
    check(pinned.get("storage_medium") == "ssd" and pinned.get("file_system") == "APFS",
          "the storage of the repository's volume, not the USB disk: %r" % pinned)
    check(pinned.get("power_source") == "AC Power" and pinned.get("low_power_mode") is False, "power fields")
    text = json.dumps(rec)
    for p in PRIVATE:
        check(p not in text, "the record holds the private value %r" % p)

    # Per-run fields exist on the run record but are never pinned or matched.
    check("free_bytes" in rec and "load_1m" in rec, "run record lacks free_bytes or load_1m")
    other = dict(rec, free_bytes=1, load_1m=9.9)
    check(host.match(pinned, other) == (True, []), "free space and load must not be compared")
    changed = dict(rec, os_build="26C5")
    ok, diffs = host.match(pinned, changed)
    check(not ok and diffs == ["os_build"], "an OS build change must mismatch: %r" % (diffs,))

    lin = host.collect(run=fake_linux, platform="linux", read=LINUX_FILES.get, repo="/home/runner/work/bloodpipe")
    check(lin.get("chip") == "AMD EPYC 7763 64-Core Processor", "linux cpu %r" % lin.get("chip"))
    check(lin.get("memory_bytes") == 16365456 * 1024, "linux memory")
    check(lin.get("os_name") == "Ubuntu 24.04.3 LTS", "linux os %r" % lin.get("os_name"))
    check("fv-az1234-567" not in json.dumps(lin) and "runner" not in json.dumps(lin), "linux record holds the host or user")

    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "pin.json")
        host.write_pin(out, rec)
        got = json.load(open(out))
        check(set(got) == {"format", "pinned"} and got["pinned"] == pinned, "pin file shape %r" % got)
        check(open(out).read().endswith("}\n"), "pin file must end with LF")

    if FAILS:
        for f in FAILS:
            print("FAIL: " + f)
        return 1
    print("ok: host record (%d pinned fields, no private values)" % len(want))
    return 0


if __name__ == "__main__":
    sys.exit(main())
