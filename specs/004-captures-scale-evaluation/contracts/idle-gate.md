# Contract: the idle-machine gate

This contract makes the accepted change of 31 December 2026 checkable: the published comparison runs "when no agent, build, test or container is running", and each repetition "is rejected if the one-minute load is above 1.0" (spec HST-02 to HST-05; research R43).

## Preflight

`bench/idle.py preflight [--allow-pid PID]` lists running processes by command name only, outside the harness's own process tree, and refuses when any name matches the denylist, case-insensitively. It prints the matching names, never arguments or paths. This table is the only denylist; research R43 refers to it:

| Class | Command names matched |
| --- | --- |
| Containers and VMs | `docker`, `dockerd`, `containerd`, `com.docker.*`, `colima`, `limactl`, `lima*`, `qemu-system-*`, `com.apple.Virtualization.VirtualMachine`, `podman`. |
| Builds and tests | `blood`, `bloodc`, `cc1`, `clang`, `ld`, `make`, `cargo`, `pytest`. |
| Agents | `opencode`, `claude`; and, because an agent running under an interpreter shows only the interpreter's name, `node`, `bun`, `deno` and any `python*` outside the harness's own process tree. |
| Other JVMs | `java` whose PID is not `--allow-pid`. |

Preflight runs before the session and before every repetition; a refusal before a repetition counts as a rejection of that attempt.

On GitHub-hosted Linux runners, `dockerd` and `containerd` run as services, and the Azure Linux Agent (`walinuxagent`) normally runs as `python3`. The Linux job stops all three (`systemctl stop docker.socket docker containerd walinuxagent`) before its first repetition and records that it did; the preflight is not relaxed and nothing is allowlisted. The first dispatch prints the runner's process census by name; if any other denylisted name persists after the stops, the job records it and ends without measuring, and research R49 records how it is handled before the next dispatch.

## Load gate

`bench/idle.py gate` reads the one-minute load average (`sysctl -n vm.loadavg` on macOS, the first field of `/proc/loadavg` on Linux):

1. If preflight refuses, or the load is above 1.0, record `{load_1m, at_utc}` as a rejection, sleep 60 seconds, and retry.
2. After 30 rejections in a row, mark the repetition `incomplete`; the cell is reported incomplete with every rejection.
3. Otherwise mark the repetition accepted and run it immediately.

The threshold is fixed at 1.0. Changing it needs an accepted change in the brief.

## Rehearsal mode

`--rehearsal` runs preflight and the load reading, records both, and never refuses or retries, so rehearsals can run while an agent implements the slice. Every run it produces is marked `session: rehearsal`, and `bench/report.py` refuses to publish one.

## Dry run

`bench/final.sh --dry-run` runs preflight, verifies the native lock and every generated case's manifest, then samples the load every 10 seconds for 10 minutes and prints the minimum, median and maximum and the ten command names using most CPU, so the owner can close background work before the real session. It measures nothing that is published.

## Records

Each repetition's `IdleRecord` ([data-model.md](../data-model.md#idlerecord)) goes into its run's `results.json`. `bench/report.py` refuses to summarise a repetition without an accepted record, and prints every cell's rejection count next to its figures.

## Self-test

`bench/idle.py --self-test` checks the denylist against fixed process lists (including a Linux list with `dockerd` and `containerd` running, which must refuse, and mixed-case names), the load parser against fixed `sysctl` and `/proc/loadavg` strings, and the retry bound with a fake clock and fake load source. It runs in `tests/run.py`'s offline suite.
