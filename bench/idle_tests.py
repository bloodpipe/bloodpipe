#!/usr/bin/env python3
"""Self-test for the idle-machine gate (slice 004 HST-02 to HST-04; contracts/idle-gate.md).

Offline, on fixed inputs: the denylist against fixed process lists (every
class refused, `--allow-pid` honoured, arguments never printed), mixed-case
and interpreter-hosted agents, the harness's own tree ignored, a Linux list
with dockerd and containerd running, the load parser on fixed `sysctl` and
/proc/loadavg strings, and the gate with a fake clock and load source.

Usage:
    python3 -I bench/idle_tests.py      (also: python3 -I bench/idle.py --self-test)
"""

import io
import json
import os
import sys
import tempfile
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

FAILS = []


def check(cond, msg):
    if not cond:
        FAILS.append(msg)


# pid ppid comm, as `ps -axco pid=,ppid=,comm=` prints them. The harness is
# pid 500; its children are 501 (python) and 502 (java, the server under test).
QUIET_MAC = """\
    1     0 launchd
  100     1 WindowServer
  200     1 Dropbox
  300     1 -zsh
  400   300 sh
  500   400 Python
  501   500 python3.14
  502   500 java
  503   501 time
"""

CLASSES = {
    "containers": ["docker", "dockerd", "containerd", "com.docker.backend", "colima", "limactl", "lima-guestagent",
                   "qemu-system-aarch64", "com.apple.Virtualization.VirtualMachine", "podman"],
    "builds": ["blood", "bloodc", "cc1", "clang", "ld", "make", "cargo", "pytest"],
    "agents": ["opencode", "claude", "node", "bun", "deno", "python3", "Python"],
    "jvms": ["java"],
}


def main():
    try:
        import idle
    except ImportError as e:
        print("FAIL: bench/idle.py cannot be imported: %s" % e)
        return 1

    procs = idle.parse_ps(QUIET_MAC)
    check(len(procs) == 9 and procs[0] == (1, 0, "launchd"), "parse_ps: %r" % procs[:2])
    res = idle.preflight(procs=procs, root_pid=500, allow_pids=[502])
    check(res == {"preflight": "ok", "denied": []}, "quiet machine with the harness tree: %r" % res)
    res = idle.preflight(procs=procs, root_pid=500)
    check(res["preflight"] == "ok", "java inside the harness's own tree is the server under test: %r" % res)

    for cls, names in CLASSES.items():
        for name in names:
            extra = QUIET_MAC + "  900     1 %s\n" % name
            res = idle.preflight(procs=idle.parse_ps(extra), root_pid=500, allow_pids=[502])
            check(res["preflight"] == "refused" and res["denied"] == [name],
                  "%s: %r must be refused, got %r" % (cls, name, res))

    # Mixed case, a Windows-style suffix and a login-shell dash are normalised.
    for name, want in (("OpenCode", "OpenCode"), ("claude.exe", "claude.exe"), ("NODE", "NODE"), ("Docker", "Docker")):
        res = idle.preflight(procs=idle.parse_ps(QUIET_MAC + "  901     1 %s\n" % name), root_pid=500)
        check(res["preflight"] == "refused" and res["denied"] == [want], "%r must be refused: %r" % (name, res))

    # Not denylisted: names that merely contain a denied word.
    for name in ("blooddhound", "nodeagent-helper", "ldapd", "maker-ui", "javaws-config", "WindowServer"):
        res = idle.preflight(procs=idle.parse_ps(QUIET_MAC + "  902     1 %s\n" % name), root_pid=500)
        check(res["preflight"] == "ok", "%r must not be refused: %r" % (name, res))

    # A java outside the harness's tree is refused unless --allow-pid names it.
    other_java = QUIET_MAC + "  903     1 java\n"
    res = idle.preflight(procs=idle.parse_ps(other_java), root_pid=500)
    check(res["preflight"] == "refused" and res["denied"] == ["java"], "a foreign JVM: %r" % res)
    res = idle.preflight(procs=idle.parse_ps(other_java), root_pid=500, allow_pids=[903])
    check(res["preflight"] == "ok", "--allow-pid must allow that JVM: %r" % res)

    # A python outside the harness's tree is an agent or a build.
    res = idle.preflight(procs=idle.parse_ps(QUIET_MAC + "  904   200 python3\n"), root_pid=500)
    check(res["preflight"] == "refused" and res["denied"] == ["python3"], "a foreign python: %r" % res)

    # Arguments and paths are never printed: comm is reduced to its base name.
    res = idle.preflight(procs=idle.parse_ps(QUIET_MAC + "  905     1 /Users/jdoe/.secret/bin/node\n"), root_pid=500)
    check(res["denied"] == ["node"], "a path in comm must be reduced to its base name: %r" % res)
    buf = io.StringIO()
    with redirect_stdout(buf):
        idle.print_preflight(res)
    check("jdoe" not in buf.getvalue() and "/" not in buf.getvalue(), "preflight printed a path: %r" % buf.getvalue())

    # Linux: /proc listing, with dockerd and containerd running as services.
    with tempfile.TemporaryDirectory() as proc:
        def mk(pid, ppid, comm):
            os.makedirs(os.path.join(proc, str(pid)))
            with open(os.path.join(proc, str(pid), "comm"), "w") as f:
                f.write(comm + "\n")
            with open(os.path.join(proc, str(pid), "stat"), "w") as f:
                f.write("%d (%s) S %d 1 1 0 -1\n" % (pid, comm, ppid))
        mk(1, 0, "systemd")
        mk(700, 1, "dockerd")
        mk(701, 1, "containerd")
        mk(800, 1, "bash")
        mk(801, 800, "python3")
        os.makedirs(os.path.join(proc, "self"))
        lp = idle.read_proc(proc)
        check(sorted(lp) == [(1, 0, "systemd"), (700, 1, "dockerd"), (701, 1, "containerd"), (800, 1, "bash"),
                             (801, 800, "python3")], "read_proc: %r" % lp)
        res = idle.preflight(procs=lp, root_pid=800)
        check(res == {"preflight": "refused", "denied": ["containerd", "dockerd"]}, "linux services: %r" % res)

    # Load parsers.
    check(idle.parse_load("{ 0.98 1.20 1.31 }") == 0.98, "sysctl vm.loadavg")
    check(idle.parse_load("{ 4,75 5,44 9,15 }") == 4.75, "sysctl with a decimal comma")
    check(idle.parse_load("0.52 0.58 0.59 1/123 4567\n") == 0.52, "/proc/loadavg")
    check(idle.parse_load("garbage") is None, "unparseable load")

    # The gate with a fake clock and a fake load source.
    class Fake:
        def __init__(self, loads, censuses=None):
            self.loads, self.censuses, self.slept, self.t = list(loads), censuses, [], 0

        def load(self):
            return self.loads.pop(0) if len(self.loads) > 1 else self.loads[0]

        def census(self):
            if not self.censuses:
                return idle.parse_ps(QUIET_MAC)
            return self.censuses.pop(0) if len(self.censuses) > 1 else self.censuses[0]

        def sleep(self, s):
            self.slept.append(s)
            self.t += s

        def utc(self):
            return "2027-01-01T00:%02d:%02dZ" % (self.t // 60 % 60, self.t % 60)

    def gate(f, **kw):
        return idle.gate(load=f.load, census=f.census, sleep=f.sleep, utc=f.utc, root_pid=500, **kw)

    f = Fake([1.0])
    r = gate(f)
    check(r["accepted"] is True and r["load_1m"] == 1.0 and r["rejections"] == [] and f.slept == [],
          "a load of exactly 1.0 is accepted: %r" % r)
    check(r["session"] == "final" and r["preflight"] == "ok", "final session record: %r" % r)

    f = Fake([1.01, 2.5, 0.7])
    r = gate(f)
    check(r["accepted"] is True and r["load_1m"] == 0.7, "accepted after two rejections: %r" % r)
    check([x["load_1m"] for x in r["rejections"]] == [1.01, 2.5] and f.slept == [60, 60],
          "rejections recorded and retried after 60 s: %r %r" % (r["rejections"], f.slept))
    check(all("at_utc" in x for x in r["rejections"]), "each rejection has its time")

    f = Fake([3.0])
    r = gate(f)
    check(r["accepted"] is False and len(r["rejections"]) == 30 and r["state"] == "incomplete",
          "30 rejections give incomplete: %r" % {k: r[k] for k in ("accepted", "state")})
    check(len(f.slept) == 29 or len(f.slept) == 30, "the gate waits between attempts")

    busy = idle.parse_ps(QUIET_MAC + "  906     1 colima\n")
    f = Fake([0.2], censuses=[busy, busy, idle.parse_ps(QUIET_MAC)])
    r = gate(f)
    check(r["accepted"] is True and len(r["rejections"]) == 2 and r["rejections"][0].get("denied") == ["colima"],
          "a preflight refusal counts as a rejection: %r" % r)

    f = Fake([5.0], censuses=[busy])
    r = gate(f, rehearsal=True)
    check(r["accepted"] is True and r["session"] == "rehearsal" and r["rejections"] == [] and f.slept == [],
          "rehearsal records without refusing: %r" % r)
    check(r["load_1m"] == 5.0 and r["preflight"] == "refused" and r["denied"] == ["colima"],
          "rehearsal still records the load and the census: %r" % r)
    json.dumps(r)  # serialisable

    if FAILS:
        for x in FAILS:
            print("FAIL: " + x)
        return 1
    print("ok: idle gate (denylist, load parser, gate, rehearsal)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
