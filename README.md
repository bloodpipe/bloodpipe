<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/bloodpipe-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/brand/bloodpipe-light.svg">
    <img src="docs/brand/bloodpipe-light.svg" alt="Bloodpipe: where your Spark run spent its time. A stage timeline in which one long crimson task bar outlasts the rest while a heartbeat trace flatlines." width="1280">
  </picture>
</p>

# Bloodpipe

Bloodpipe gives you the Spark History Server's answers for a Spark event log
from one small native binary, with no Java and no server to keep running. It
adds analysis the History Server lacks: findings with the counters behind them,
a comparison of two runs, and a check that CI can fail on.

> **Status: pre-release.** There are no release binaries yet. `analyse` and
> `diff` are complete on `main` and build from source; `api` is in review on a
> branch, and rolling, compressed and Databricks inputs (slice 002) are in
> review on the `002-rolling` branch.

The specification is [`docs/brief.md`](docs/brief.md); read its accepted
changes at the top first. Progress is tracked in [`docs/plan.md`](docs/plan.md).

## Commands

The table shows each command's state and the slice of
[`docs/plan.md`](docs/plan.md) that delivers it:

| Command | What it does | State |
| --- | --- | --- |
| `analyse` | Reports where one run spent its time: wall time, job and task outcomes, resource totals, the longest stage attempts, and findings. | On `main` (slice 001a). |
| `api` | Prints the History Server's `/api/v1` answer for one endpoint, the same JSON as the pinned Spark History Server 4.1.4. | In review (slice 001b). |
| `serve` | Answers the same endpoints over HTTP on loopback, in the foreground, so existing History Server clients work unchanged. | Specified (slice 001c). |
| `diff` | Compares two runs: directional deltas with both values, and the reasons the runs might not be comparable. | On `main` (slice 003). |
| `check` | Gives CI a verdict against limits you set explicitly, with distinct exit codes for pass, breach and inconclusive. | Planned (slice 005). |
| `tui` | Browses one run's stages and tasks in the terminal, read-only. | Planned (slice 006). |

Usage looks like this:

```sh
bloodpipe analyse ./run                       # text report
bloodpipe analyse ./run --summary --json      # about 1 KB, for agents
bloodpipe api ./run /applications             # History Server JSON, no server
bloodpipe serve ./before ./after              # http://127.0.0.1:18080/api/v1
bloodpipe diff ./before ./after --json
bloodpipe check ./before ./after --comparable --max-runtime-increase-pct 10
bloodpipe tui ./run
```

`analyse` and `diff` take each PATH as one of these:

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

The exact contracts (flags, JSON v1, exit codes) are in brief sections 5 to 7,
and the API endpoint list is in
[`docs/shs-compatibility.md`](docs/shs-compatibility.md).

## Install

Bloodpipe runs on macOS on Apple silicon (macOS 15 or later) and Linux on
x86-64 (glibc 2.34 or later, with an AVX2 CPU). There is no release yet, so
for now you [build it from source](#build-from-source).

### Release channels (available from the first release)

From the first release, which follows slice 004's benchmarks and
compatibility matrix, you can install Bloodpipe in three ways:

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

Each release's notes are its section of [`CHANGELOG.md`](CHANGELOG.md).

### Build from source

Building needs a C toolchain (`clang`), which Blood uses to link.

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
versions are not tested.

## Performance

The method is in [`bench/README.md`](bench/README.md) and the full results
will be in [`bench/results/native.md`](bench/results/native.md).

<!-- performance:begin -->
Measurements are pending: they come only from the final idle-machine session
of slice 004, with the History Server run natively on the same machine.
<!-- performance:end -->

## Compatibility, limitations and evaluation

What Bloodpipe reads, and with which tests, is in
[`docs/compatibility.md`](docs/compatibility.md); what it does not read or
answer differently is in [`docs/limitations.md`](docs/limitations.md); how
to build it is in [`docs/build.md`](docs/build.md); and the utility
evaluation of the real binary is in [`eval/results/T22.md`](eval/results/T22.md).

One kind of log gets more memory than these targets. If a log's Zstandard
frames declare a window above 8 MiB, Bloodpipe may use up to 2 × window +
128 KiB more, which is the decoder's bound for that window. At the 64 MiB
window ceiling, that's at most 128.1 MiB. Bloodpipe reads the window from the
frame header before allocating it. Such logs are still read, and a window
above 64 MiB is refused with `RESOURCE_LIMIT`.

How Bloodpipe got here, including the earlier design that failed its utility
test, is in [`docs/history.md`](docs/history.md).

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

## How it is built

Bloodpipe is written in [Blood](https://blood-lang.org/) with the toolchain
pinned in [`BLOOD_VERSION`](BLOOD_VERSION). The rest of the process works as
follows:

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
