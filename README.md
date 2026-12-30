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

> **Status: pre-release. Nothing is installable yet.** The feasibility work
> (milestone M0) is done, and both utility gates have been run with a throwaway
> Python prototype: the first failed and the second passed. The Blood build,
> slice 001, is starting now. No number on this page comes from the Blood build.

The specification is [`docs/brief.md`](docs/brief.md); read its accepted
changes at the top first. Progress is tracked in [`docs/plan.md`](docs/plan.md).

## Planned commands

None of these commands exists yet. The table shows what each will do and which
slice of [`docs/plan.md`](docs/plan.md) delivers it:

| Command | What it will do | Planned in |
| --- | --- | --- |
| `analyse` | Report where one run spent its time: wall time, job and task outcomes, resource totals, the longest stage attempts, and findings. | Slice 001 (M1). |
| `api` | Print the History Server's `/api/v1` answer for one endpoint, the same JSON as the pinned Spark History Server 4.1.4. | Slice 001 (M1). |
| `serve` | Answer the same endpoints over HTTP on loopback, in the foreground, so existing History Server clients work unchanged. | Slice 001 (M1). |
| `diff` | Compare two runs: directional deltas with both values, and the reasons the runs might not be comparable. | Slice 003 (M2). |
| `check` | Give CI a verdict against limits you set explicitly, with distinct exit codes for pass, breach and inconclusive. | Slice 005 (M3). |
| `tui` | Browse one run's stages and tasks in the terminal, read-only. | Slice 006 (M4). |

The intended usage looks like this:

```sh
bloodpipe analyse ./run                       # text report
bloodpipe analyse ./run --summary --json      # about 1 KB, for agents
bloodpipe api ./run /applications             # History Server JSON, no server
bloodpipe serve ./before ./after              # http://127.0.0.1:18080/api/v1
bloodpipe diff ./before ./after --json
bloodpipe check ./before ./after --comparable --max-runtime-increase-pct 10
bloodpipe tui ./run
```

Slice 001 reads one plain event file, or a ZIP holding one, such as a History
Server `/logs` download. Rolling directories, Zstandard and Databricks rollover
follow in slice 002. The exact contracts (flags, JSON v1, exit codes) are in
brief sections 5 to 7, and the API endpoint list is in
[`docs/shs-compatibility.md`](docs/shs-compatibility.md).

## What we have measured so far

Every figure below comes from the Python prototype in [`proto/`](proto/) or from
the History Server itself, on 30 December 2026. None is a Bloodpipe performance
claim.

### Gate 2: the History Server API (passed)

Utility gate 2 ([`docs/utility-gate-2.md`](docs/utility-gate-2.md), results in
[`eval/results/U3.md`](eval/results/U3.md)) tested a prototype `api` mode
against the pinned History Server 4.1.4. It passed all five criteria in scope:

- **Parity:** on the 18 evaluation logs the History Server can load, 12,091 of
  12,281 responses (98.45%) were byte-identical, the other 190 were equal after
  documented normalisations (file timestamps, durations of still-running tasks,
  and HTML error pages), and none differed.
- **Logs it cannot load:** on the 2 logs the History Server rejects, the
  prototype refused with an error naming the cause and gave no answer.
- **Accuracy:** a coding agent answered 30 of 33 runs correctly with the
  prototype, the same as with the History Server (`jq` over the raw log scored
  31).
- **Cost:** median estimated tokens of tool output were 280 with the prototype
  against 386 with the History Server, at a median of 2 tool calls each.
- **Fabrications:** none, including on the case where a slowdown happens
  outside every stage.

These are three runs per task on one model, with tokens estimated as tool
output bytes divided by four. The method and every per-run result are in the
results file.

### Gate 1: Bloodpipe's own report (failed twice)

Utility gate 1 ([`docs/utility-gate.md`](docs/utility-gate.md)) asked whether a
coding agent does better with a prototype of `analyse` and `diff` than with
`jq` or the History Server REST API, on 15 tasks whose answers were fixed before
any run. It failed:

- **Run 1** ([`eval/results/U0.md`](eval/results/U0.md)): the prototype was less
  accurate than the best baseline on 6 of 15 tasks, mostly because the report
  left out speculative attempts, settings, job groups and hosts.
- **Run 2** ([`eval/results/U0-run2.md`](eval/results/U0-run2.md)), after a
  revised report contract: accuracy fell short on one task, and the cost stayed
  too high, a median of 1,511 estimated tokens against 624 for the History
  Server on the core tasks. Every agent read the help text first.
- **Fabrications:** none in either run.

What it taught us: agents already know the History Server API and ask it for
the few fields they need, and a fixed summary costs more than a targeted query.
So Bloodpipe now answers that API itself, and keeps `analyse`, `diff` and
`check` for what the API does not do.

### The History Server baseline (the target)

[`bench/results/shs-baseline.md`](bench/results/shs-baseline.md) measures the
pinned History Server on generated logs with a 2 GiB heap. These figures are
what the Blood build has to beat:

| Log | First answer from cold | JVM peak memory |
| --- | --- | --- |
| 100,000 task attempts | 6.9 s | 672 MiB |
| 1 million task attempts | 45 s | 1.5 GiB |
| 5 million task attempts | Out of heap after about 375 s; every query returned HTTP 500 | Not applicable |

Gate 2's resource criteria ask `bloodpipe api` for its first answer in a tenth
of that time and with a quarter of that memory. These are one host on one day,
with a heap smaller than a production server might get; the file lists every
limit. Bloodpipe's own numbers will be published only after the Blood build,
measured under the protocol in brief section 14.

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
