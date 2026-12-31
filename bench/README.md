# Scale benchmark

This directory holds the benchmark tooling for brief section 14 and for the
resource criteria of `docs/utility-gate-2.md`:

- **Criterion 6 (startup):** `bloodpipe api` answers its first query in at
  most a tenth of the History Server's cold start to the same answer.
- **Criterion 7 (memory):** Bloodpipe's peak memory is at most a quarter of
  the History Server's for the same log and queries.

It has three parts: a deterministic log generator (`gen/`), a measurement
harness (`run.py`), and a report script (`report.py`). Published results live
in `results/`. Everything else, including every generated log, goes to the
gitignored `.out/`.

You need Python 3.14 or later (for `compression.zstd`). The published History
Server arm runs natively from the pinned Apache Spark 4.1.4 distribution on
Temurin 21, fetched once by an opt-in script (see
[Install the native History Server](#install-the-native-history-server)).
Docker with FX1's pinned image is needed only for the superseded container
arm and for `run.py validate`. Every script uses the standard library only.

Published figures come only from the final idle-machine session
([The final session](#the-final-session)); anything run earlier is a
rehearsal and is never published (brief, accepted changes of 31 December
2026).

## Generate the logs

To list the cases and generate one, run:

```bash
python3 -I bench/gen/generate.py list
python3 -I bench/gen/generate.py n100k n1m hot1m
python3 -I bench/gen/generate.py n5m --variants zstd,rolling
python3 -I bench/gen/generate.py n10m --one-variant --variants zstd
python3 -I bench/gen/generate.py n100k --one-variant --variants zstd21
```

The cases are:

| Case | Terminal task attempts | Shape | Decoded size |
| --- | --- | --- | --- |
| `smoke` | 2,000 | Two stages; harness self-test only. | 12 MiB |
| `n100k` | 100,000 | 10 executed stages. | 609 MiB |
| `n1m` | 1,000,000 | 100 executed stages. | 6.0 GiB |
| `n5m` | 5,000,000 | 500 executed stages. | 30.0 GiB |
| `hot1m` | 1,000,000 | One stage holds every attempt. | 4.4 GiB |
| `n10m` | 10,000,000 | 1,000 executed stages. | About 60 GiB (estimate). |
| `hot10m` | 10,000,000 | One stage holds every attempt. | About 44 GiB (estimate). |
| `hot10m-over` | 10,000,001 | `hot10m`'s plan, from the same seed, plus one successful task in the same stage. Plain only. | About 44 GiB (estimate). |

Only `n100k`, `n1m` and `hot1m` (every variant) are timed and published, for
both tools (brief, accepted changes of 31 December 2026 on the scope of the
published comparison). `n5m`, `n10m`, `hot10m` and `hot10m-over` are generated
only for untimed ceiling checks, and no figure from them is a performance
figure; `report.py` refuses to publish one.

The 10M cases sit exactly at section 13's ceiling of 10 million distinct task
attempts; `hot10m-over` passes it by one, so Bloodpipe must end it with
`RESOURCE_LIMIT`, exit 6. For every case the generator counts the task starts
and task ends it writes, and stops before writing the manifest unless both
equal the intended terminal attempts and the decoded size is under 64 GiB.

Two options control disk use:

- **Free-space guard:** the generator refuses to start unless free space is at
  least the estimated size of the variants it writes plus 10%. The estimate is
  `n1m`'s committed bytes per attempt for that variant
  (`results/manifests/n1m.json`; `zstd21` uses level 1's figure) times the
  case's attempts. Space taken by the outputs it replaces counts as free.
- **`--one-variant`:** writes exactly one variant, replaces only that
  variant's directory, and keeps the case's other files. The manifest keeps
  the entries of variants written earlier for the same stream, so the harness
  can delete each variant after its cells and keep its record.

Each case writes `bench/.out/gen/<case>/`:

| Path | Contents |
| --- | --- |
| `plain/<app-id>` | The log as one uncompressed file. |
| `zstd/<app-id>.zstd` | The same stream as one Zstandard file. |
| `zstd21/<app-id>.zstd` | `n100k` only, on request: the same stream at Zstandard level 21 (a 64 MiB window), with the same frames. |
| `rolling/eventlog_v2_<app-id>/` | The same stream in Spark 4.1's default layout: Zstandard segments of at most 128 MiB decoded, plus the `appstatus` marker. |
| `expected.json` | What the History Server must report: every job, every stage attempt with its task counts and metric totals, and the totals. |
| `manifest.json` | Counts, decoded and encoded sizes, SHA-256 of every file and of its decoded bytes, frame counts, the seed, the rates, and the template digests. |

All variants decode to the same bytes, so one `expected.json` serves them
all. After writing, the generator decodes every Zstandard file
independently and checks its frame count, its decoded SHA-256, and that the
files decode, in order, to the plain stream. A failed check stops the run.

### Model

Every event comes from a real Spark 4.1.4 capture made in FX1's pinned
container, so every event type and field set is Spark's own. The generator
checks each template against the SHA-256 in its committed manifest before use:

- `fixtures/spark/4.1.4/plain` supplies every event type, including
  `SparkListenerEnvironmentUpdate` and the SQL execution events.
- `eval/cases/4.1.4/speculation` supplies the standalone executor shape and a
  killed task end.
- `eval/cases/4.1.4/retry` supplies a `FetchFailed` task end and its failed
  stage.

The generator renumbers identifiers, retimes events and varies metric values;
it never invents a field. Its model is as follows:

- **Application:** a standalone cluster of 50 executors with 4 cores each,
  starting at a fixed time.
- **Units:** the repeating unit is SQL execution 0 of the plain capture. Job 0
  runs a map stage; job 1 runs a reduce stage and skips a third stage, as
  adaptive query execution does. Every unit renumbers accumulators, stages,
  jobs, RDDs and the execution, so the SQL plan's metrics still match the task
  accumulables.
- **Scale:** 100 executed stages per million terminal attempts, with the
  attempts split evenly across stages. `hot1m` has one unit with only the map
  stage.
- **Task outcomes**, drawn per task index from the fixed seed:
  - 2% fail once (`ExceptionFailure`) and succeed on attempt 1.
  - 1% run a speculative copy; in half of those the copy wins, in the other
    half the original wins, and the loser is killed.
  - 0.2% take eight times the stage median.
- **Stage retries:** executed stages with ordinal 25 mod 50 (2%) fail once on
  a `FetchFailed` after 10% of their partitions, and attempt 1 reruns the
  missing partitions. Cases with fewer than 50 stages retry one stage.
- **Failed job:** the last reduce stage aborts after one index fails four
  times (`spark.task.maxFailures`).
- **Spill:** the reduce stage of every fourth unit spills to memory and disk.
- **Scheduling:** tasks are list-scheduled onto the 200 slots, and task
  starts and ends are written in time order, with task IDs in launch order.
- **Zstandard:** level 1, one frame per Spark flush. Frames end after exactly
  the events Spark 4.1's `EventLoggingListener` flushes (log start, resource
  profile, executor and block manager events, application start and end, job
  start and end, stage completion, and every SQL event). This matches FX1's
  Zstandard capture frame for frame.
- **Rolling:** a new segment starts before an event that would take the
  current one past 128 MiB of decoded bytes, Spark's default
  `spark.eventLog.rolling.maxFileSize`. Only the first segment holds the log
  start event.

The generator departs from a real run in these ways, none of which the History
Server checks:

- A stage retry reruns only the failed stage; Spark would also resubmit the
  parent map stage.
- SQL metrics follow the local-mode template, so remote shuffle reads appear
  in the internal metrics and task metrics but not as a SQL metric.
- The environment records Spark 4.1's default rolling Zstandard settings for
  every variant, so all three variants decode to identical bytes.
- Spark counts rolling size through a buffered stream, so its segments run a
  few KiB past the limit; the generator's never do.

### Validate in the History Server

To check that a generated log loads in the pinned History Server and that the
REST API reports exactly the intended counts, run:

```bash
python3 -I bench/run.py validate n1m --variant plain
```

The check compares every job's status and, for every stage attempt including
skipped ones, its status, task count, completed, failed and killed tasks,
executor run time, shuffle read and write bytes, and memory and disk spill. It
also checks the total of terminal attempts, the executor count, the five
slowest tasks, and the SQL execution count. The result goes to
`bench/.out/gen/<case>/validation-<variant>.json`.

## Install the native History Server

The History Server runs on the host itself, from the same disk as Bloodpipe.
To fetch it once (this uses the network), run:

```bash
python3 -I bench/shs-native/fetch.py fetch     # download, check against lock.json, extract
python3 -I bench/shs-native/fetch.py verify    # offline re-check, run before every session
```

`fetch` downloads `spark-4.1.4-bin-hadoop3.tgz` from the Apache archive and the
Temurin 21.0.12.1 JDK for this platform from Adoptium, and refuses to extract
unless the SHA-512 and SHA-256 equal both [`shs-native/lock.json`](shs-native/lock.json)
and the publishers' own digest files, and Spark's detached signature verifies
with a temporary keyring holding only Spark's `KEYS` and the lock's key
fingerprint. It extracts into a new `bench/.out/shs-native/<platform>/` and
refuses archive members with absolute paths, `..` or links leaving the tree.
`BLOODPIPE_OFFLINE=1` makes it refuse any URL. The lock also records the JVM
command Spark's own launcher builds for the History Server on each platform
(`fetch.py record-command`, maintainers only).

## Run the arms

Each arm reads a generated case and writes
`bench/.out/runs/<stamp>-<arm>-<case>-<variant>[-<configuration>]/results.json`:

```bash
python3 -I bench/run.py host                                       # this host's record and its match
python3 -I bench/run.py shs n1m --variant plain --native --rehearsal  # (a) the native History Server
python3 -I bench/run.py bloodpipe n1m --mode api                   # (b) Bloodpipe
python3 -I bench/run.py bloodpipe n1m --mode analyse
python3 -I bench/run.py proto n100k                                # (c) the prototype, a non-claim reference
python3 -I bench/idle.py preflight                                 # is the machine idle?
```

Run the History Server arm first on each case: its validated answers become
the reference the other arms are checked against
(`bench/.out/answers/<case>-<variant>.json`).

The options are:

| Option | Default | Meaning |
| --- | --- | --- |
| `--variant` | `plain` | `plain`, `zstd`, `rolling`, or `zstd21` for `n100k`. The prototype reads `plain` only. |
| `--reps` | 10 | Warm repetitions after the first run. |
| `--nice` | 0 native, 10 otherwise | Niceness of the measured process. The final session runs every arm at 0. |
| `--timeout` | 3600 | Seconds before a run counts as failed. |
| `--native` | off | The native History Server from the lock (the published arm). |
| `--config` | `memory`, then `disk` | Native only: one store configuration. Without it, an in-memory failure on the first run is followed by the disk store. |
| `--rehearsal` | off | Records the idle gate without refusing and marks the run `session: rehearsal`. |
| `--resume` | none | A progress file: repetitions it records are skipped and the cell's `results.json` is extended. |
| `--warm-passes` | 10 | Passes over the query set in each server run after its first answers. |
| `--bin` | `./bloodpipe` | The Bloodpipe binary. |
| `--mode` | `api` | `api` or `analyse` for the Bloodpipe arm. |
| `--heap`, `--mem`, `--cpus`, `--store` | | The superseded container arm only. |

## Method

### Queries

Every arm answers the same ten History Server REST queries. `{s}/{a}` is the
stage attempt with the most terminal task attempts:

| ID | Query |
| --- | --- |
| Q01 | `/applications` |
| Q02 | `/applications/{app}` |
| Q03 | `/applications/{app}/jobs` |
| Q04 | `/applications/{app}/stages` |
| Q05 | `/applications/{app}/allexecutors` |
| Q06 | `/applications/{app}/environment` |
| Q07 | `/applications/{app}/stages/{s}/{a}?details=false` |
| Q08 | `/applications/{app}/stages/{s}/{a}/taskSummary` |
| Q09 | `/applications/{app}/stages/{s}/{a}/taskList?sortBy=-runtime&length=5` |
| Q10 | `/applications/{app}/sql?details=false&length=1000000` |

Q04 is the **first answer**: the History Server lists an application from the
start and end of its log, but answers Q04 only after replaying all of it.

### History Server arm

The History Server runs natively, on the same host and disk as Bloodpipe
([`contracts/native-shs.md`](../specs/004-captures-scale-evaluation/contracts/native-shs.md)).
Each repetition is a cold start with nothing reused:

1. **Stage the log (untimed).** Each case and variant is hard-linked into a
   fresh directory on the generated case's own volume, so both arms read the
   same files from the same disk. A link across volumes refuses the run.
2. **Configure.** Each run gets a fresh `SPARK_CONF_DIR` whose
   `spark-defaults.conf` holds the pinned properties
   (`spark.history.fs.update.interval=1s`,
   `spark.history.retainedApplications=50`, the cleaner off, default replay
   threads), the history directory, a fresh `spark.local.dir`, a free port, and
   for the disk configuration a fresh `spark.history.store.path`.
   `SPARK_DAEMON_MEMORY=2g` (`-Xmx2g`), `SPARK_LOCAL_IP=127.0.0.1` and
   `TZ=UTC`.
3. **Launch.** The harness runs the lock's launcher command directly, in the
   foreground, under `/usr/bin/time` and in its own process group, so the
   measured process is the JVM itself. Before the first answer it checks with
   `lsof` that every listener is on loopback; otherwise the run stops with
   `non_loopback_listener`, recording only addresses and ports.
4. **Cold start.** The clock starts at launch. The harness polls
   `/applications` over loopback every 50 ms until the application is listed
   (**listed**), then asks Q04 (**first answer**), then the other nine
   queries (**all ten answers**).
5. **Warm retrieval.** Ten more passes over the query set, each request timed.
6. **Memory.** The JVM's peak RSS from `/usr/bin/time` (the comparator for
   criterion 7) and the process group's summed RSS, sampled every 250 ms, so
   child processes count.
7. **Stop.** SIGTERM to the server; after 30 seconds the group is killed and
   the run records it.

A failed run keeps the last 4,000 bytes of the server's log. Before anything is
written, `scrub()` replaces the user name, host names, home, repository and
temporary paths with placeholders.

### CLI arms

Each query is one process, measured from launch to exit by the harness and
wrapped in `/usr/bin/time` (`-l` on macOS, in bytes; `-v` on Linux, in KiB;
both normalised to bytes). Q04 runs first and is the first answer. Each
process gets a private, owner-only `TMPDIR`, whose size is sampled every
50 ms for the scratch high-water mark; anything left behind is recorded. The
`analyse` mode runs `analyse PATH --json` once per repetition.

Before the timed runs, each binary must answer a probe on FX1's committed
plain capture. If it cannot, the arm records why and is skipped.

### Lightweight parser arm

Section 14 asks for an existing lightweight parser where it exposes comparable
output. The arm runs Sync Computing's `spark_log_parser` (Apache-2.0) at commit
`798e2c2`, installed by `bench/shs-native/fetch.py fetch-ref` into an isolated
environment under `bench/.out/` with a pinned CPython 3.11 and every
dependency installed by its digest (`shs-native/ref-parser-requirements.txt`).
The source comes from a shallow `git fetch` of the full commit SHA, and the
fetch refuses unless the checked-out commit and its tree (`git rev-parse
HEAD^{tree}`) equal the lock's, so the pin does not depend on how GitHub
generates archive files.
It is a non-claim reference: it is run, never read, and supports no claim about
Bloodpipe.

`run.py ref-parser CASE --probe` compares the totals its output exposes with
the generator's: jobs, stage attempts and terminal task attempts. The arm is
measured only on the totals that match. On `n100k` (probe of 31 December
2026), its job count matches (10 of 10); its stage count does not (10 stages
against 11 stage attempts, because it keys stages by ID and not by attempt),
nor does its task count (99,999 against 100,000, because it keys tasks by ID).
So the arm is measured, validated on the job count only.

### Validation

No timing is accepted without validation:

- The History Server's answers must equal what the generator intended (see
  [Validate in the History Server](#validate-in-the-history-server)), and
  every warm answer must equal the first.
- A CLI's `api` answers must equal the History Server's for the same log and
  query, after parsing and dropping only `lastUpdated` and `lastUpdatedEpoch`,
  which the History Server takes from the file's modification time.
- A CLI's `analyse` report must have status `complete` and the generator's
  task outcome, speculative and job counts.

A run that fails validation is kept in the results with its errors and left
out of every summary. If the first run fails, the arm stops.

### Repetitions and statistics

Each cell records one first run, then 5 to 10 warm repetitions. From the 5th,
before each next one, the stopping rule in `stopping.py` (research R53,
[`contracts/stopping-rule.md`](../specs/004-captures-scale-evaluation/contracts/stopping-rule.md))
ends the cell when every verdict it contributes to is decided: a budget when
the 95% bootstrap interval of the median lies wholly on one side of it,
criteria 6 and 7 when the interval of the ratio of medians does, and a peak
budget when the largest peak is already over it or at most 90% of it. The
History Server's memory store and Bloodpipe `api` on the same case and
variant run as one interleaved pair (`run.py pair`): the History Server's
first run, then `api`'s, then warm pairs whose order alternates, so slow
drift in the host's state reaches both arms alike; the rule then applies to
the pair. Every History Server repetition is still a fresh cold start. The rule
is a stated 95% rule, not a proof that more repetitions could not change a
verdict. A cell whose median is published without a verdict (the disk store,
the reference parser, `api` on its own, every cell on a Linux runner) runs
all 10. Each
`results.json` records `stopping`: the warm repetitions used and why. Summaries
give the first run on its own and the median and range of the warm runs. Throughput is decoded
bytes and terminal attempts per second of the first answer. Every run records
the load average before it starts; on a busy host, compare medians and ranges,
and rerun before quoting a number.

### Host facts

Every format-2 `results.json` records the host record: model, chip,
performance and efficiency cores, memory, OS name, version and build, kernel,
the storage medium, protocol and file system of the repository's volume, power
source and low-power mode, and the free space and load at the start. The
reference host is pinned in [`hosts/macos-reference.json`](hosts/macos-reference.json)
(`run.py host --pin PATH`); before every repetition the harness compares this
host with it, and a mismatch fails the repetition with `host_mismatch`. No host
name, user name, serial number or path enters the record. Run `run.py host` to
see the record and the match.

### The idle gate

Before every repetition of every arm, `bench/idle.py` refuses while any
container runtime or VM, build or test tool, agent (including `node`, `bun`,
`deno` and any `python` outside the harness's own process tree) or other JVM
is running, and while the one-minute load is above 1.0. A refused attempt is
recorded with its load and time and retried after 60 seconds; after 30 in a
row the repetition is `incomplete`. Each repetition's record goes into its
`results.json` as `idle`. `--rehearsal` records the same facts without
refusing; such runs are never published. The denylist is in
[`contracts/idle-gate.md`](../specs/004-captures-scale-evaluation/contracts/idle-gate.md).

### Results format 2

Format 2 adds `format: 2`, the host record with `host_record` and
`host_match`, `native_lock` (the lock's SHA-256 and the configuration),
`binary` provenance for the Bloodpipe arms, `session` (the final session's ID,
or `rehearsal`), and per repetition its `idle` record and `state`:
`validated`, `failed_validation`, `failed` or `incomplete`. Only `validated`
repetitions on a matching host with an accepted idle record enter a summary.
Files without `format` are the superseded container records. The contract is
[`contracts/bench-results.md`](../specs/004-captures-scale-evaluation/contracts/bench-results.md).

### The final session

Every published macOS figure comes from one unattended session, started by the
owner with no agent, build, test or container running, using the release
binary frozen for the slice and the lock above. `bench/final.sh` runs every
cell in a fixed order and keeps a progress file, so the session can be split
across several idle periods with `--resume`; `bench/final.sh --dry-run`
checks the machine first and samples its load for ten minutes.

### Fairness and limits

The comparison is narrower than it looks:

- **Cold CLI against cold server.** The History Server is a long-running
  service; this measures what a user waits for when they start one to read
  one log. Warm retrieval is reported separately, and it is the History
  Server's strength. Brief section 14 forbids claiming a general speed-up from
  a cold comparison.
- **Retained detail differs.** The History Server keeps every task in its
  store and serves the UI; a CLI may keep less.
- **Heap.** The History Server gets a 2 GiB heap, as in the superseded
  record. When a log does not fit, the run records the failure and the disk
  store is measured as a separate configuration, which gets no ratio verdict.
- **Page cache.** Logs are generated and staged just before they are read, so
  even the first run reads from a warm cache. No arm drops caches.
- **Niceness.** Both arms run at the same niceness, 0 in the final session.

## Honesty rules

- No claim without the full protocol: the same generated log, validated
  answers, one first run and 5 to 10 warm repetitions under the stopping rule,
  and the host facts.
- Publish the raw data: every `results.json` behind a published table goes to
  `results/raw/`, and the tables are produced from it by `report.py`.
- Publish every result, including losses, failures and runs that failed
  validation.
- The prototype is a reference for the method, never a Bloodpipe result.
- Never compare across hosts, cases, variants or configurations in one claim.
- Record anything that makes a number less comparable, such as load, a
  failed run or a configuration change, next to the number.

## Superseded: the History Server in a container

The baseline of 30 December 2026 ([`results/shs-baseline.md`](results/shs-baseline.md))
ran the History Server in FX1's pinned container under Colima. It is kept as an
earlier record and is never a comparator. Its method, still available as
`run.py shs` without `--native`:

Each run started a fresh container with one log in its history directory:

1. **Stage the log (untimed).** The log is copied into a new Docker volume on
   the VM's own disk and mounted read-only. On this host the VM reaches the
   home directory over sshfs, which would make the History Server's reads
   slow for reasons that are not its own.
2. **Cold start.** The clock starts just before `docker run`. A helper inside
   the container polls `/applications` every 50 ms until the application is
   listed (**listed**), then asks Q04 (**first answer**), then the other nine
   queries (**all ten answers**). Each is measured from `docker run`.
3. **Warm retrieval.** The helper then asks the whole query set ten more
   times. Per-request times are taken inside the container, so they exclude
   the `docker exec` round trip.
4. **Memory.** The run records the JVM's peak RSS (`VmHWM`), the container's
   cgroup peak (`memory.peak`, which also counts page cache and the helper),
   250 ms cgroup samples, and `docker stats` samples. The JVM peak is the
   figure to compare with a CLI's peak RSS; it is the smaller of the two, so
   the comparison never flatters Bloodpipe.

The configuration is pinned in every `results.json`: the image digest, the
JVM command line, `spark.history.fs.update.interval=1s`,
`spark.history.retainedApplications=50`, the cleaner off, the default number
of replay threads, and the store. With the in-memory store there is no
persistent cache: each repetition is a new container.

## Clean up

Generated logs are large: `n1m` is about 6 GiB plain and `n5m` 30 GiB. Delete
them when you are done and keep only the manifests:

```bash
find bench/.out/gen -mindepth 2 -maxdepth 2 -type d \( -name plain -o -name zstd -o -name rolling \) -exec rm -rf {} +
```

The native arm removes its staging, configuration and store directories after
each run. The container arm removes its container and volume; stray ones are
named `bloodpipe-bench-*`.
