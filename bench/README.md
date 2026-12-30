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

You need Python 3.14 or later (for `compression.zstd`) and Docker with FX1's
pinned Spark 4.1.4 image. Both scripts use the standard library only.

## Generate the logs

To list the cases and generate one, run:

```bash
python3 -I bench/gen/generate.py list
python3 -I bench/gen/generate.py n100k n1m hot1m
python3 -I bench/gen/generate.py n5m --variants zstd,rolling
```

The cases are:

| Case | Terminal task attempts | Shape | Decoded size |
| --- | --- | --- | --- |
| `smoke` | 2,000 | Two stages; harness self-test only. | 12 MiB |
| `n100k` | 100,000 | 10 executed stages. | 609 MiB |
| `n1m` | 1,000,000 | 100 executed stages. | 6.0 GiB |
| `n5m` | 5,000,000 | 500 executed stages. | 30.0 GiB |
| `hot1m` | 1,000,000 | One stage holds every attempt. | 4.4 GiB |

Each case writes `bench/.out/gen/<case>/`:

| Path | Contents |
| --- | --- |
| `plain/<app-id>` | The log as one uncompressed file. |
| `zstd/<app-id>.zstd` | The same stream as one Zstandard file. |
| `rolling/eventlog_v2_<app-id>/` | The same stream in Spark 4.1's default layout: Zstandard segments of at most 128 MiB decoded, plus the `appstatus` marker. |
| `expected.json` | What the History Server must report: every job, every stage attempt with its task counts and metric totals, and the totals. |
| `manifest.json` | Counts, decoded and encoded sizes, SHA-256 of every file and of its decoded bytes, frame counts, the seed, the rates, and the template digests. |

All three variants decode to the same bytes, so one `expected.json` serves
them all. After writing, the generator decodes every Zstandard file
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

## Run the arms

Each arm reads a generated case and writes
`bench/.out/runs/<stamp>-<arm>-<case>-<variant>/results.json`:

```bash
python3 -I bench/run.py host                          # host facts only
python3 -I bench/run.py shs n1m --variant plain       # (a) the History Server
python3 -I bench/run.py bloodpipe n1m --mode api      # (b) Bloodpipe; skipped until it answers
python3 -I bench/run.py bloodpipe n1m --mode analyse
python3 -I bench/run.py proto n100k                   # (c) the prototype, a non-claim reference
python3 -I bench/report.py bench/.out/runs/*-shs-*/results.json
```

Run the History Server arm first on each case: its validated answers become
the reference the other arms are checked against
(`bench/.out/answers/<case>-<variant>.json`).

The options are:

| Option | Default | Meaning |
| --- | --- | --- |
| `--variant` | `plain` | `plain`, `zstd` or `rolling`. The prototype reads `plain` only. |
| `--reps` | 10 | Warm repetitions after the first run. |
| `--nice` | 10 | Niceness of the measured process; for the History Server, of the JVM inside the container. |
| `--timeout` | 3600 | Seconds before a run counts as failed. |
| `--heap` | `2g` | History Server `SPARK_DAEMON_MEMORY`, which sets `-Xmx`. |
| `--mem` | `2560m` | Container memory cap, with swap disabled. |
| `--cpus` | 2 | Container CPU quota. |
| `--store` | `memory` | `memory` is the History Server's default in-memory store; `disk` sets `spark.history.store.path`. |
| `--warm-passes` | 10 | Passes over the query set in each container after its first answers. |
| `--bin` | `./bloodpipe` | The Bloodpipe binary. |
| `--mode` | `api` | `api` or `analyse` for the Bloodpipe arm. |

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

Each run starts a fresh container with one log in its history directory:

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

### CLI arms

Each query is one process, measured from launch to exit by the harness and
wrapped in `/usr/bin/time` (`-l` on macOS, in bytes; `-v` on Linux, in KiB;
both normalised to bytes). Q04 runs first and is the first answer. Each
process gets a private, owner-only `TMPDIR`, whose size is sampled every
50 ms for the scratch high-water mark; anything left behind is recorded. The
`analyse` mode runs `analyse PATH --json` once per repetition.

Before the timed runs, each binary must answer a probe on FX1's committed
plain capture. If it cannot, the arm records why and is skipped.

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

Each arm records one first run and ten warm repetitions. Summaries give the
first run on its own and the median and range of the ten. Throughput is decoded
bytes and terminal attempts per second of the first answer. Every run records
the load average before it starts; on a busy host, compare medians and ranges,
and rerun before quoting a number.

### Host facts

Every `results.json` records the CPU, core counts, memory, OS and kernel,
power source and low-power mode, storage type and file system, free space, the
load average, the Docker and VM versions, the VM's CPU and memory, and the
number of other running containers. Run `run.py host` to see them.

### Fairness and limits

The comparison is narrower than it looks:

- **Cold CLI against cold server.** The History Server is a long-running
  service; this measures what a user waits for when they start one to read
  one log. Warm retrieval is reported separately, and it is the History
  Server's strength. Brief section 14 forbids claiming a general speed-up from
  a cold comparison.
- **Retained detail differs.** The History Server keeps every task in its
  store and serves the UI; a CLI may keep less.
- **The History Server runs in a Linux VM.** On macOS it pays for
  virtualisation and gets only the VM's CPUs (2 of 4 here), while a CLI runs
  natively. On a Linux host both run natively.
- **Heap.** The VM on the reference Mac has 4 GiB shared with other
  containers, so the container is capped at 2.5 GiB with a 2 GiB heap. A
  larger heap needs a larger VM. When a log does not fit, the run records the
  failure, and `--store disk` measures the History Server's disk-backed store.
- **Page cache.** Logs are generated and staged just before they are read, so
  even the first run reads from a warm cache. No arm drops caches.
- **Niceness.** On a shared host both arms run at the same niceness; the VM
  itself is not niced.

## Honesty rules

- No claim without the full protocol: the same generated log, validated
  answers, one first run and ten warm repetitions, and the host facts.
- Publish the raw data: every `results.json` behind a published table goes to
  `results/raw/`, and the tables are produced from it by `report.py`.
- Publish every result, including losses, failures and runs that failed
  validation.
- The prototype is a reference for the method, never a Bloodpipe result.
- Never compare across hosts, cases, variants or configurations in one claim.
- Record anything that makes a number less comparable, such as load, a
  failed run or a configuration change, next to the number.

## Clean up

Generated logs are large: `n1m` is about 6 GiB plain and `n5m` 30 GiB. Delete
them when you are done and keep only the manifests:

```bash
find bench/.out/gen -mindepth 2 -maxdepth 2 -type d \( -name plain -o -name zstd -o -name rolling \) -exec rm -rf {} +
```

The harness removes its container and volume after each run. Stray ones are
named `bloodpipe-bench-*`.
