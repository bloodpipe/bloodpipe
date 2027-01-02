<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/bloodpipe-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/brand/bloodpipe-light.svg">
    <img src="docs/brand/bloodpipe-light.svg" alt="Bloodpipe: Debug Spark jobs without standing up a History Server. A stage timeline in which one long crimson task bar outlasts the rest while a heartbeat trace flatlines." width="1280">
  </picture>
</p>

# Bloodpipe

**Your Spark job took 20 minutes yesterday. Today it took an hour. Find out
what changed.**

Bloodpipe is the `git diff` of Spark performance. Give it the event logs of two
runs and it shows what changed between them, with the counters behind every
number: where the wall time went, which resources grew, and whether the two
runs are fairly comparable at all. It also explains a single run, and `check`
turns a comparison into a pass or fail for CI.

It runs offline, as one small binary with no JVM and no server. It reads local
files only, with no network access and no telemetry, so your logs never leave
your machine.

> **Release 0.2.0** has all six commands: `diff`, `analyse`, `check`, `tui`,
> `api` and `serve`. `check` and `tui` are new in 0.2.0. `bloodpipe demo`, on
> `main` for the next release after 0.2.0, runs `diff` and `check` on two
> example logs built into the binary, with no input.

## See what changed

This is `bloodpipe diff` on two of the project's hand-checked test logs, in
which the second run took 3 seconds longer:

```text
$ bloodpipe diff before.jsonl after.jsonl
Comparison: complete, comparability unverified
Reasons: VERSION_UNKNOWN, WORKLOAD_UNVERIFIED
Settings changed: none
Baseline: complete, 22 records, 0 ignored, 0 invalid, 0 unknown, Spark version n/a
Candidate: complete, 22 records, 0 ignored, 0 invalid, 0 unknown, Spark version n/a

Changes (candidate minus baseline):
  wall time: 12.00 s -> 15.00 s, +3.00 s (+25.00%)
  executor run time: 15.00 s -> 15.00 s, 0 ms (0.00%)
  ...
  stage-covered time: 9.00 s -> 9.00 s, 0 ms (0.00%)
  outside all stages: 3.00 s -> 6.00 s, +3.00 s (+100.00%)
  tasks running: 8.00 s -> 8.00 s, 0 ms (0.00%)
  no task running: 4.00 s -> 7.00 s, +3.00 s (+75.00%)
  in a job with no task: 1.00 s -> 1.00 s, 0 ms (0.00%)
  no job: 3.00 s -> 6.00 s, +3.00 s (+100.00%)
  ...
```

The stages did no more work: executor run time and stage-covered time are
unchanged. All 3 extra seconds fell outside every stage while no job was
running, so the place to look is the driver, not the cluster. Bloodpipe
reports that observation with its counters; it never guesses a root cause.

Add `--json` for a machine-readable report, or `--summary --json` for about
1 KB that an agent can read.

Watch the same comparison in 17 seconds: `bloodpipe diff --summary` shows the
wall time rising from 12 to 15 seconds while stage-covered time stays at 9,
then `bloodpipe tui` opens the candidate run and inspects stage 7.

<p align="center">
  <img src="docs/brand/demo.gif" alt="A terminal clip: bloodpipe diff --summary shows wall time rising from 12.00 s to 15.00 s while stage-covered time stays at 9.00 s; then bloodpipe tui opens the candidate run, selects stage 7, and shows its metrics and the DISK_SPILL and LONG_TASK_TAIL findings." width="100%">
</p>

## Or explore one run

`bloodpipe tui` shows the same report as `analyse` in the terminal: every stage
attempt, sortable by duration, shuffle read or disk spill, with each one's
evidence and slowest tasks.

<p align="center">
  <a href="docs/brand/tui-stage-list-light.svg"><picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/tui-stage-list-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/brand/tui-stage-list-light.svg">
    <img src="docs/brand/tui-stage-list-light.svg" alt="bloodpipe tui showing a Spark 4.1.4 run: a crimson header bar, coverage complete with 658 records, 30 jobs succeeded and 1 failed, then 31 stage attempts sorted by duration, with stage 15 selected, stage 46 marked FAILED, and the finding codes LTT and FA in violet." width="32%">
  </picture></a>
  <a href="docs/brand/tui-stage-detail-light.svg"><picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/tui-stage-detail-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/brand/tui-stage-detail-light.svg">
    <img src="docs/brand/tui-stage-detail-light.svg" alt="bloodpipe tui showing stage 15's detail under a violet header bar: 8 successful tasks, a median duration of 903.5 ms against a maximum of 5.70 s, eight metrics with their sample counts, and a LONG_TASK_TAIL finding whose slowest task took 6.31 times the median." width="32%">
  </picture></a>
  <a href="docs/brand/tui-failures-light.svg"><picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/tui-failures-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/brand/tui-failures-light.svg">
    <img src="docs/brand/tui-failures-light.svg" alt="bloodpipe tui with the failures filter on: only stage 46 is listed and selected, its outcome FAILED with 3 successful and 2 failed tasks and the finding code FA, and the header reads Filter: with failures, Row 1 of 1." width="32%">
  </picture></a>
</p>
<p align="center"><sub><code>bloodpipe tui</code> on a Spark 4.1.4 run: the stage attempts, one stage attempt's evidence, and only the failures.</sub></p>

## What has been measured

These results do not depend on the machine or its load:

| Check | Result |
| --- | --- |
| Answers compared byte for byte with the pinned Spark History Server 4.1.4 | 91,712 responses across three parity records; 0 differ |
| Expected outputs for `analyse`, `diff` and `check` | Hand-written vectors and an independent reference reducer in Python, never Bloodpipe itself |
| Same input under a different locale, time zone or terminal width | Byte-identical output |
| What you install | One binary, linked only against the system C library; no JVM |

One early speed and memory comparison was measured on a busy machine, so treat
it as preliminary. On a 100,000-task log, the History Server took 8.61 s to its
first answer and used 480 to 583 MiB; `analyse` took 0.93 s and used 77 MiB.
The full tables, with the build, host, protocol and load for every run, are
under [Performance](#performance). Idle-machine figures replace them in a later
release.

## Quick start

### macOS (Apple silicon, macOS 15 or later)

```sh
brew install haemodynamics/tap/bloodpipe
bloodpipe diff ./yesterday ./today
```

### Linux (x86-64, glibc 2.34 or later, AVX2)

```sh
curl -fsSL https://raw.githubusercontent.com/haemodynamics/bloodpipe/main/install.sh | sh
bloodpipe diff ./yesterday ./today
```

Each PATH is one application's event log: a single file, plain or compressed,
a Spark rolling directory, a Databricks rollover directory, or a ZIP of one of
these. To find your platform's logs, see
[Where event logs come from](#where-event-logs-come-from). Other install
options are under [Install](#install).

## Commands

Bloodpipe has these commands, comparison and analysis first:

| Command | What it does |
| --- | --- |
| `demo` | Runs `diff` and `check` on two example Spark event logs built into the binary, with no input, so you can see both reports on a real regression straight away. On `main` for the next release after 0.2.0; not in 0.2.0. |
| `diff` | Compares two runs: directional deltas with both values, the change in work per unit of input, and the reasons the runs might not be comparable, such as a change in input bytes. Stage IDs are never matched across runs. |
| `analyse` | Reports where one run spent its time: wall time split into stage-covered, busy, idle and outside-stage time, job and task outcomes, resource totals, work per unit of input read, the longest stage attempts, and findings with the counters behind them. |
| `check` | Compares two runs as `diff` does, then gives a CI verdict against limits you set. New in 0.2.0. |
| `tui` | Explores one run in the terminal, read-only: the same report as `analyse`, sortable by duration, shuffle read or disk spill. New in 0.2.0. |
| `api` | Prints the History Server's `/api/v1` answer for one endpoint, the same bytes as the pinned Spark History Server 4.1.4, with no server and no Java. |
| `serve` | Answers the same endpoints over HTTP on loopback, so existing History Server clients work unchanged. It loads each PATH once, listens on `127.0.0.1` and `::1` by default (port 18080), and refuses any non-loopback address. Stop it with Ctrl-C (exit 130) or SIGTERM (exit 143). |

Usage looks like this:

```sh
bloodpipe demo                                 # bundled example logs, no input
bloodpipe diff ./before ./after --json
bloodpipe analyse ./run                       # text report
bloodpipe analyse ./run --summary --json      # about 1 KB, for agents
bloodpipe tui ./run                           # explore in the terminal
bloodpipe api ./run /applications             # History Server JSON, no server
bloodpipe serve ./before ./after              # http://127.0.0.1:18080/api/v1
```

## Gate a regression in CI or an agent

`check` compares two runs as `diff` does, then applies limits you choose
before you see the candidate. It gives a verdict only when you assert, with
`--comparable`, that the two runs did the same work on the same data in the
same environment; Bloodpipe never infers that, and a detected change (input
bytes, Spark version, source or settings) still withholds the verdict.

```sh
bloodpipe check ./before ./after --comparable --max-runtime-increase-pct 10 \
  --max-disk-spill-increase-bytes 0 --max-failed-attempts-increase 0 --json
```

The runtime limit is required; limits on stage-covered time, disk spill and
failed task attempts are optional and have no default. A value strictly
greater than a limit breaches, and equality passes. The exit codes are:

| Exit | Meaning |
| --- | --- |
| 0 | Every limit passed. |
| 5 | A limit was breached. |
| 4 | Inconclusive: a report is partial, `--comparable` is missing, the runs differ in a way Bloodpipe detects, a run has a failed job or none that succeeded, or a limited figure is missing. `result.policy.reasons` says which. |
| 2, 3, 6, 1, 130 | A usage error, a refused input, a resource ceiling, an internal or output failure, or an interrupt, as for `diff`. |

One pair of runs measures one observed difference, so treat the verdict as
advisory until you know your pipeline's run-to-run variance. Two recipes show
how to wire it in without a false pass:
[`recipes/check-gate.sh`](recipes/check-gate.sh) with the GitHub Actions
example [`recipes/github-actions-check.yml`](recipes/github-actions-check.yml)
(advisory by default, one line to enforce), and
[`recipes/opencode-check.md`](recipes/opencode-check.md) for a coding agent.

## Explore a run in the terminal

`bloodpipe tui PATH` reads the log as `analyse` does, then shows a fixed header
(coverage, wall time, jobs, warnings, and the sort and filter in words) above
the stage attempts. It needs a terminal of at least 80 × 24 on both standard
input and output; otherwise it exits 2 with `NOT_A_TERMINAL` and suggests
`analyse`.

| Key | Action |
| --- | --- |
| Up and Down, `k` and `j`, Page Up and Page Down, Home and End, `g` and `G` | Move through the stage attempts, or scroll a text view. |
| Enter | Open the selected stage attempt: its metrics with sample counts, durations, findings with their evidence, and its five slowest successful tasks. |
| Esc | Return to the list, with the selection where you left it. |
| `s` | Sort by duration, shuffle read or disk spill, largest first; missing values sort last. |
| `f` | Show only the stage attempts with a failure, or all of them. |
| `w`, `?` | The warnings, with counts and first locations; the keys. |
| `q`, Ctrl-C | Quit: exit 0 for a complete report, 4 for a partial one, 130 for Ctrl-C. |

Colour marks status, finding codes and their key figures, and each view's
header bar; it follows your terminal (true colour, 256 or 16 colours), and
`--no-color` or the `NO_COLOR` environment variable turns it off. Nothing
depends on colour: every status and value is in the text. The explorer leaves
mouse reporting off, so your terminal's own selection copies any value. It draws nothing from the log but numbers,
registry codes and the validated Spark version, and it restores the terminal
on every exit, including SIGINT, SIGTERM, SIGHUP and SIGQUIT
([decision 0014](docs/decisions/0014-terminal-explorer.md)).

The exact contracts (flags, JSON, exit codes) are in brief sections 5 to 7,
and the API endpoint list and every documented difference from the History
Server are in [`docs/shs-compatibility.md`](docs/shs-compatibility.md).

## Inputs

Every command takes each PATH as one of these:

* **A single event file**, plain or compressed with Zstandard, gzip, LZ4,
  Snappy or LZF. Bloodpipe recognises the codec from the file's content, so a
  renamed file still reads, and refuses a file whose name and content name
  different codecs. LZ4, Snappy and LZF ship because each passed a gate
  against Spark's own reader ([decision 0010](docs/decisions/0010-codecs.md)).
* **A Spark rolling directory** (`eventlog_v2_<app>/`, with
  `spark.eventLog.rolling.enabled=true`), read in index order, including one
  that the History Server has compacted.
* **A Databricks classic rollover directory**, read in the order its metadata
  records number the parts, never by name or time.
* **A ZIP holding one of these**, at its root or in one top-level folder, such
  as a History Server `/logs` download.

Give the log of one application attempt. A report is marked partial, not
refused, when segments are missing from a rolling or rollover set, when it
starts from a compacted file (whose finished jobs Spark has already dropped),
when the input is one segment of a set, or when a compressed stream ends early
or is damaged after usable events.

`api` and `serve` answer as the History Server answers the same files. For an
input it cannot load, such as gzip content or Databricks rollover parts, `api`
refuses with `HISTORY_SERVER_CANNOT_LOAD` and the cause, and `serve` leaves the
input out of its listing with a note. `analyse` and `diff` read those inputs.

## Correctness in detail

These results do not depend on the machine or its load:

- **The same answers as the History Server.** `api` is compared byte for byte
  with answers the pinned Spark History Server 4.1.4 recorded for the same
  logs. Over every Spark capture and rolling-set case, 56,327 responses:
  56,018 identical and 309 equal after a documented normalisation, such as a
  timestamp taken from the file's modification time; 0 differ. The same holds
  when each input is wrapped in a ZIP, stored or deflated
  ([slice 002's parity record](eval/results/002-parity.md)). Over the
  committed slice 001 goldens, 9,196 responses: 8,937 identical, 0 differ
  ([slice 001b's parity record](eval/results/001b-parity.md)). Through
  `serve`, over five fetched real-world logs, two of them from Amazon EMR,
  26,189 responses: 26,126 identical and 63 normalised, 0 differ, in each of
  two locales ([slice 001c's parity record](eval/results/001c-parity.md)).
- **Expected outputs never come from Bloodpipe.** `analyse` and `diff` are
  checked against hand-written vectors and a reference reducer written in
  Python ([`oracle/`](oracle/)).
- **Refusals.** An input Bloodpipe cannot read is refused, never answered in
  part, with a fixed code, a fixed message that names no path or input value,
  and a documented exit status: 3 for an unreadable or unsupported input. A
  report with a detected defect is marked partial (exit 4), and `--strict`
  refuses it instead.
- **Ceilings.** Every structure has a ceiling, checked before it grows:
  16 MiB per line, a 64 MiB codec window, 10,000 segments, 100,000 jobs and
  100,000 stage attempts, 10 million task attempts, and 4 GiB of scratch per
  process, among others ([brief](docs/brief.md) section 13,
  [ADR 0009](docs/decisions/0009-api-ceilings.md)). Reaching one ends the run
  with `RESOURCE_LIMIT`, exit 6, with no partial output and no scratch left.
- **Memory budgets.** `api` and `serve` are held to a peak footprint of at
  most 1.5 GiB on the macOS reference host at any one ceiling at its real
  value; a ceiling that breaks the budget is fixed or lowered, never the
  budget raised ([brief](docs/brief.md), accepted
  changes of 31 December 2026 and 1 January 2027).
- **Deterministic output.** The same input and flags give byte-identical
  output, whatever the locale, time zone or terminal width.

## Performance

Apart from the one preliminary comparison below, this release publishes no
performance figures. They follow from the idle-machine measurement session
under brief section 14's protocol, in a later release, with the method and
raw data.

### Preliminary comparison (preliminary, measured on a busy machine)

This is one early comparison, **preliminary, measured on a busy machine**. It
makes no general speed claim and passes no verdict on the project's budgets.
The idle-session figures in a later release replace it.

- **Build:** `main` at `b4f7d3f`, a pre-0.1.1 release build with
  `--lto full`, SHA-256 prefix `99c2041ab23a`. It predates 0.1.1's `serve`
  and merge changes and 0.2.0's multi-threaded replay, so its `api` figures
  are single-threaded, and it is byte-identical to neither release's binary.
- **Host:** the macOS reference host, a Mac14,2 with an Apple M2 (4
  performance and 4 efficiency cores) and 24 GiB of memory, on macOS 27.2.1
  with an internal SSD (APFS), on AC power with Low Power Mode off, measured
  on 1 January 2027 while other work ran.
- **History Server:** the pinned Spark History Server 4.1.4. "First answer"
  is the time from launching it to its first correct answer for the log
  (brief section 14).
- **Protocol:** one first run, then 5 warm runs, for each arm. The History
  Server and `api` runs were interleaved in pairs, all under `nice 10`.
  Memory is macOS's peak physical footprint: of the JVM for the History
  Server, and for `api` the largest of its ten query processes.
- **Logs:** generated synthetic plain (uncompressed) event logs.
- **Load:** the one-minute load average at each run, first run first, is
  listed beside each result.

On this machine, with the 100,000-task log (`n100k`, 608.8 MiB), the History
Server took 8.61 s to its first answer and Bloodpipe's `api` took 2.60 s for
one query, as warm medians. Every run is in this table:

| Arm | First run | Warm median (range) | Peak footprint | One-minute load per run |
| --- | --- | --- | --- | --- |
| History Server, first answer | 7.20 s | 8.61 s (6.58 to 9.67 s) | 480 to 583 MiB | 4.1, 6.4, 6.8, 6.8, 5.4, 6.0 |
| `api`, one query (Q04) | 2.82 s | 2.60 s (2.54 to 4.04 s) | 50.6 to 52.3 MiB | 4.0, 6.6, 8.5, 6.3, 5.5, 5.7 |
| `analyse` | 0.87 s | 0.93 s (0.84 to 1.05 s) | 77.4 MiB | 4.7, 4.7, 4.7, 4.7, 4.5, 4.5 |

On this machine, with the 1,000,000-task log (`n1m`, 6.1 GiB), the History
Server took 61.03 s to its first answer and Bloodpipe's `api` took 28.75 s for
one query, as warm medians. Every run is in this table:

| Arm | First run | Warm median (range) | Peak footprint | One-minute load per run |
| --- | --- | --- | --- | --- |
| History Server, first answer | 73.46 s | 61.03 s (44.21 to 66.86 s) | 1,190 to 1,330 MiB | 5.2, 4.4, 5.2, 7.3, 3.8, 4.2 |
| `api`, one query (Q04) | 34.32 s | 28.75 s (26.12 to 32.74 s) | 110.5 to 116.8 MiB | 7.4, 4.6, 5.2, 5.0, 4.1, 3.8 |
| `analyse` | 9.23 s | 12.09 s (9.73 to 15.06 s) | 193.0 to 194.8 MiB | 5.5, 5.3, 5.1, 4.9, 5.3, 5.2 |

Each `api` call reads the whole log, so ten separate queries took about ten
times as long as one: warm medians of 26.6 s for `n100k` and 299.8 s for
`n1m`. To ask several questions of one log, use `serve`, which loads it
once.

## Known limitations

This release has these known limitations:

- **Several questions with `api`.** Each `api` call replays the whole log, on
  up to four worker threads, so several separate queries of a large log each
  repeat that work. To ask several questions, use `serve`, which loads the log
  once.
- **Memory for high-window Zstandard.** A log whose Zstandard frames declare a
  window above 8 MiB, as Zstandard levels 20 and 21 write, needs extra memory
  for the decoder: up to twice the window plus 128 KiB, at most 128.1 MiB at
  the 64 MiB window ceiling. The memory budgets allow exactly that, read from
  the frame header before allocation. Such logs are still read, not refused; a
  window above 64 MiB, such as level 22's, is refused with `RESOURCE_LIMIT`
  ([ADR 0003](docs/decisions/0003-zstandard.md)).
- **`serve` loads at most 1,000,000 files.** Across all its PATHs, `serve`
  loads at most 1,000,000 files; beyond that, loading ends with
  `RESOURCE_LIMIT`, exit 6. It also takes at most 10,000 PATHs
  ([ADR 0009](docs/decisions/0009-api-ceilings.md)).
- **Directory entries.** A rolling or rollover directory may hold at most
  32,768 entries, a provisional value
  ([ADR 0011](docs/decisions/0011-directory-entries.md)).
- **No tailing.** Bloodpipe reads the bytes present when it starts. It never
  follows a growing log, and never orders parts by modification time. An
  in-progress log is reported partial.
- **Tested versions.** Spark 3.5.10 and 4.1.4 are tested. Other versions are
  read, and `analyse` adds the `UNTESTED_VERSION` warning. Databricks runtimes
  and EMR releases other than the tested samples, Photon-specific behaviour,
  and the Fabric and Synapse diagnostic-emitter envelope are outside the
  tested scope.
- **Not read.** Archives other than ZIP (tar, tgz, 7z, rar), a whole
  `spark.eventLog.dir` of several applications, Zstandard frames that need a
  dictionary, and Databricks serverless and SQL warehouse query profiles.
- **Host names and job groups.** `analyse` and `diff` leave out host names,
  user names, application names, paths and SQL text, so they cannot answer
  questions that need them; `api` and `serve` return those fields as the
  History Server does.

## Where event logs come from

Bloodpipe needs an Apache Spark event log, which most platforms can give you,
though rarely by default and rarely as one plain file. The survey in
[`docs/research/log-availability.md`](docs/research/log-availability.md) has
the details and sources; in short:

| Platform | Event log | How you get it |
| --- | --- | --- |
| Local, YARN, standalone or Kubernetes | Yes, opt-in. | Set `spark.eventLog.enabled=true` and read `spark.eventLog.dir`. |
| Databricks classic | Yes. | Turn on compute log delivery; files arrive in a vendor rollover format. |
| Databricks serverless and SQL warehouses | No. | Only query profiles, which Bloodpipe does not read. |
| Amazon EMR on EC2 and EMR Serverless | Yes, on by default. | Copy from HDFS or S3, or download from the History Server. |
| Google Dataproc | Yes, on by default on Compute Engine. | Copy from the cluster's temp bucket; on Serverless, set `spark.eventLog.dir` yourself. |
| AWS Glue | Yes, on by default for console jobs. | Read the path in `--spark-event-logs-path`. |
| Microsoft Fabric | Yes. | Download a ZIP from the monitoring hub or the REST API. |
| Azure Synapse | Only through the diagnostic emitter. | Events arrive wrapped in a vendor envelope. |

## Principles

The constitution in
[`.specify/memory/constitution.md`](.specify/memory/constitution.md) holds these
in full:

- **Offline:** Bloodpipe reads local files only, with no network access, no
  telemetry and no update checks. `serve` listens on loopback only, and only
  while you keep it running.
- **Exact:** counters are reported exactly as Spark recorded them, as exact
  integers, and missing evidence is reported as missing, never as zero.
- **No invented causes:** findings are observations, such as a long task tail
  or spill, with the counters behind them. They never name a root cause or
  promise a saving.
- **Privacy:** `analyse`, `diff` and `check` leave out application names,
  hosts, users, paths and SQL text. `api` and `serve` return what the History
  Server returns for the same log, which includes those fields.
- **Deterministic output:** the same input and flags give byte-identical JSON,
  whatever the locale, time zone or terminal width.

## Install

Bloodpipe runs on macOS on Apple silicon (macOS 15 or later) and on Linux on
x86-64 (glibc 2.34 or later, with an AVX2 CPU). Each release is one binary,
linked only against the system C library. You can install it in three ways:

- **Install script:** picks the binary for your machine, verifies its SHA-256
  checksum (and its build attestation if the GitHub CLI is installed and
  signed in), and installs it to `~/.local/bin` without `sudo`:

  ```sh
  curl -fsSL https://raw.githubusercontent.com/haemodynamics/bloodpipe/main/install.sh | sh
  ```

  To choose the version or directory, add `-s -- --version X.Y.Z --prefix DIR`
  after `sh`. To uninstall, delete the binary it names.
- **Homebrew:** `brew install haemodynamics/tap/bloodpipe`. To uninstall, run
  `brew uninstall bloodpipe`.
- **GitHub Releases:** download `bloodpipe-<version>-<target>.tar.gz` for
  `aarch64-apple-darwin` or `x86_64-unknown-linux-gnu` from the
  [releases page](https://github.com/haemodynamics/bloodpipe/releases), with
  `SHA256SUMS`. To check a download of version `X.Y.Z`, run these commands,
  then copy `bloodpipe` anywhere on your `PATH`:

  ```sh
  shasum -a 256 -c SHA256SUMS --ignore-missing
  gh attestation verify bloodpipe-X.Y.Z-<target>.tar.gz \
    --repo haemodynamics/bloodpipe \
    --signer-workflow haemodynamics/bloodpipe/.github/workflows/release.yml \
    --source-ref refs/tags/vX.Y.Z
  ```

  The `--source-ref` option matters: it accepts only an attestation made while
  the release workflow ran on that version's tag, not one from a test run.

Release binaries are built by CI from the tagged commit, with full link-time
optimisation, and CI checks that a second build from a fresh store gives the
same bytes. Before anything is published, each target's full test suite runs
on the packaged binary on a clean machine, macOS 15 for the macOS binary and
Ubuntu 24.04 for the Linux one, and the Linux binary also runs smoke checks in
a stock Ubuntu 22.04 (glibc 2.35).

## Build from source

Bloodpipe is written in [Blood](https://blood-lang.org/), a pre-alpha language. You need its toolchain only to build from source; release binaries
do not depend on it.

To build Bloodpipe yourself, you need a C toolchain (`clang`), which Blood
uses to link.

To install the pinned Blood toolchain, run:

```sh
curl -fsSL https://raw.githubusercontent.com/anomalyco/blood/v0.0.26/tools/install/install.sh \
  | sh -s -- --version "$(curl -fsSL https://raw.githubusercontent.com/haemodynamics/bloodpipe/main/BLOOD_VERSION)"
export PATH="$HOME/.blood/bin:$PATH"
```

To build and run Bloodpipe, run:

```sh
git clone https://github.com/haemodynamics/bloodpipe.git
cd bloodpipe
blood pkg fetch
blood build
./bloodpipe --version
./bloodpipe analyse path/to/eventlog
```

The result is one binary, `bloodpipe`, linked only against the system C
library. Copy it anywhere on your `PATH`; to uninstall, delete it. Blood is
pre-alpha, so use the exact version in [`BLOOD_VERSION`](BLOOD_VERSION): other
versions are not tested. On Linux, a default build needs glibc 2.36 wherever it
runs; release binaries are linked to need only 2.34
([ADR 0001](docs/decisions/0001-toolchain.md)).

## Specification and progress

The specification is [`docs/brief.md`](docs/brief.md); read its accepted
changes at the top first. Progress is tracked in [`docs/plan.md`](docs/plan.md),
and each release's changes are in [`CHANGELOG.md`](CHANGELOG.md).

## How it is built

The development process works as follows:

- **Spec Kit:** every slice after the feasibility spike goes through
  [GitHub Spec Kit](https://github.com/github/spec-kit) under
  [`specs/`](specs/), and keeps the brief's requirement IDs.
- **Feasibility evidence:** the M0 decisions are recorded under
  [`docs/decisions/`](docs/decisions/), with the spikes under
  [`spikes/`](spikes/).
- **Independent oracle:** expected outputs come from hand-checked vectors and a
  reference reducer in [`oracle/`](oracle/), written in Python, never from
  Bloodpipe itself.
- **Differential harness:** [`eval/parity/`](eval/parity/) compares answers
  request by request with the pinned Spark History Server 4.1.4, running in a
  container with no network.
- **Fixtures:** Spark 3.5 and 4.1 logs are captured in pinned containers, and
  public logs are listed with their source, licence and digest in
  [`fixtures/`](fixtures/).

Features drawn from other Spark tools are reimplemented from their documented
behaviour, never from their code; [`docs/research/existing-tools.md`](docs/research/existing-tools.md)
records which.

## Licence and credit

Bloodpipe is released under the MIT licence; see [`LICENSE`](LICENSE).

Apache Spark, Spark and the Spark logo are trademarks of the Apache Software
Foundation. Bloodpipe is an independent project and is not affiliated with or
endorsed by the Apache Software Foundation. Its test corpus includes public
event logs from Apache Spark, SparkDoctor and Sync Computing, each credited with
its source and licence in [`fixtures/MANIFEST.md`](fixtures/MANIFEST.md).
