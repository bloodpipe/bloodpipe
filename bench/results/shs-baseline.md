# Spark History Server baseline

This file records the pinned Spark History Server's cold start, warm retrieval
and memory on the generated scale logs, measured on 30 December 2026 with
`bench/run.py shs` under the method in [`bench/README.md`](../README.md). These
are the figures `docs/utility-gate-2.md` criteria 6 and 7 compare Bloodpipe
against: the first answer in a tenth of the time, and a quarter of the memory.

Every table below is produced by `bench/report.py` from the raw results in
[`raw/`](raw/). The logs' manifests and intended counts are in
[`manifests/`](manifests/); the logs themselves are regenerated from the seed.

## Results

Every History Server answer counted here passed validation: its jobs, stage
attempts, task counts and metric totals equal what the generator intended, and
every warm answer equals the first. Cold-start times run from `docker run` to
the answer. The first run is shown on its own; warm runs give the median and,
in brackets, the range:

| Log | Runs | Listed (s) | First answer (s) | All ten answers (s) | JVM peak RSS (MiB) | Container peak (MiB) | docker stats peak (MiB) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| n100k, plain | first run | 2.06 | 7.75 | 8.02 | 686 | 1113 | 600 |
| n100k, plain | 10 warm runs | 1.60 (1.56 to 1.63) | 6.94 (6.68 to 7.33) | 7.21 (6.95 to 7.61) | 672 (624 to 718) | 665 (617 to 711) | 646 (609 to 685) |
| n100k, zstd | first run | 2.31 | 7.22 | 7.51 | 656 | 649 | 637 |
| n100k, zstd | 10 warm runs | 2.31 (2.25 to 2.51) | 7.51 (7.25 to 7.83) | 7.79 (7.54 to 8.10) | 682 (628 to 722) | 675 (621 to 715) | 663 (607 to 701) |
| n1m, plain | first run | 1.99 | 43.91 | 44.21 | 1502 | 2461 | 1493 |
| n1m, plain | 10 warm runs | 2.09 (1.95 to 2.20) | 45.10 (43.15 to 51.04) | 45.47 (43.51 to 51.38) | 1527 (1446 to 1631) | 2446 (2443 to 2450) | 1517 (1441 to 1624) |
| n1m, zstd | first run | 9.48 | 51.18 | 51.47 | 1601 | 1681 | 1591 |
| n1m, zstd | 10 warm runs | 9.05 (8.83 to 9.16) | 51.68 (48.77 to 53.70) | 52.00 (49.12 to 54.06) | 1522 (1262 to 1577) | 1519 (1258 to 1574) | 1504 (1250 to 1556) |
| n1m, rolling | first run | 1.97 | 44.05 | 44.34 | 1545 | 1624 | 1530 |
| n1m, rolling | 3 warm runs | 1.74 (1.68 to 1.79) | 43.95 (42.11 to 47.95) | 44.26 (42.41 to 48.43) | 1499 (1478 to 1533) | 1496 (1474 to 1530) | 1481 (1463 to 1519) |
| hot1m, plain | first run | 2.08 | 42.16 | 44.22 | 748 | 2441 | 744 |
| hot1m, plain | 10 warm runs | 1.73 (1.64 to 2.01) | 36.38 (34.81 to 39.06) | 38.42 (36.93 to 41.20) | 808 (776 to 1021) | 2440 (2431 to 2445) | 782 (713 to 1014) |
| n5m, zstd, disk store | first run | 40.37 | 908.08 | 908.66 | 1245 | 2439 | 1305 |

The 5-million-attempt log did not load with the default configuration. Both
in-memory-store runs failed with `java.lang.OutOfMemoryError: Java heap space`
during replay, after about 375 s; every application query then returned HTTP
500. The container log is kept in the raw result of the second run:

| Log | Run | Failure |
| --- | --- | --- |
| n5m, zstd (in-memory store, 2 GiB heap) | 1 of 2 | Every query under the application returned 500; the first after 370.5 s. |
| n5m, zstd (in-memory store, 2 GiB heap) | 2 of 2 | The same, after 375.4 s; the log shows `OutOfMemoryError: Java heap space`. |

With the disk-backed store (`spark.history.store.path`), the same log loaded
and validated in one run, shown in the first table. Its store on the VM's disk
was not measured.

### Warm retrieval

Once a log is loaded, the History Server answers from its store in
milliseconds. Times are per request, inside the container, over ten passes in
each of the eleven containers (110 requests per cell); the first-pass column is
the request right after the first answer. The 1M, plain rows are typical; the
full set for every log is in the raw results:

| Log | Query | First pass (ms) | Warm retrieval (ms) |
| --- | --- | --- | --- |
| n1m, plain | Q01 (applications) | 4 (3 to 5) | 2 (1 to 4) |
| n1m, plain | Q03 (jobs) | 10 (10 to 34) | 2 (1 to 4) |
| n1m, plain | Q04 (stages) | 42332 (41020 to 48928) | 5 (4 to 11) |
| n1m, plain | Q06 (environment) | 20 (18 to 42) | 4 (4 to 12) |
| n1m, plain | Q08 (task summary) | 195 (183 to 264) | 8 (6 to 16) |
| n1m, plain | Q09 (five slowest tasks) | 18 (16 to 25) | 6 (5 to 22) |
| hot1m, plain | Q08 (task summary) | 1904 (1831 to 1984) | 73 (67 to 107) |
| hot1m, plain | Q09 (five slowest tasks) | 77 (72 to 84) | 64 (57 to 108) |
| n5m, zstd, disk store | Q04 (stages) | 867680 | 45 |
| n5m, zstd, disk store | Q10 (SQL executions) | 196 | 112 |

## What Bloodpipe must reach

Criteria 6 and 7 divide the History Server's warm-run median for the same log
by 10 (first answer) and 4 (memory). The memory comparator is the JVM's peak
RSS, the smallest of the three memory figures, so the targets never flatter
Bloodpipe:

| Log | History Server first answer (s) | Target for `bloodpipe api` Q04 (s) | History Server JVM peak (MiB) | Target peak RSS (MiB) | Brief section 14 budget |
| --- | --- | --- | --- | --- | --- |
| n100k, plain | 6.94 | 0.69 | 672 | 168 | 192 MiB, 5 s (`analyse`) |
| n100k, zstd | 7.51 | 0.75 | 682 | 170 | As above. |
| n1m, plain | 45.10 | 4.51 | 1527 | 382 | 256 MiB, 60 s (`analyse`) |
| n1m, zstd | 51.68 | 5.17 | 1522 | 380 | As above. |
| n1m, rolling | 43.95 | 4.40 | 1499 | 375 | As above. |
| hot1m, plain | 36.38 | 3.64 | 808 | 202 | As above. |
| n5m, zstd | Failed (in-memory store); 908.08 with the disk store | None from a failure | 1245 (disk store) | None from a failure | Complete or a documented resource error. |

Two consequences follow:

- At 100k the gate's memory target (168 to 170 MiB) is stricter than the
  brief's 192 MiB budget. At 1M the brief's 256 MiB is the stricter limit.
- At 5M the default History Server cannot answer at all within this heap, so
  any correct Bloodpipe answer is a win on capability, not a ratio. Quote it
  as that. The disk-store run is a single run, not the full protocol, and
  supports no ratio claim.

## Observations

These findings come from the data above:

- **Replay dominates.** Listing an application takes about 2 s (JVM start and
  a scan). Nearly all of the cold start is the first application query
  replaying the whole log: 5.4 s at 100k and 42 s at 1M.
- **Single-file Zstandard lists slowly.** A plain or rolling 1M log is listed
  in about 2 s; one Zstandard file takes about 9 s, at 100k as well as 1M
  (2.3 s against 1.6 s). A likely cause is that the listing has to decompress
  the stream to find the application's end event, where a plain file can
  seek to the end. This is unconfirmed.
- **Memory follows tasks per stage less than tasks overall.** One hot stage
  of 1M attempts peaks at about 810 MiB of JVM RSS, against about 1.5 GiB for
  1M attempts over 100 stages. The per-stage SQL metric arrays and
  per-stage summaries may explain the difference; this is unmeasured.
- **The container peak is not the process peak.** On plain 1M and hot1m logs
  the cgroup peak sits at the cap (about 2.44 GiB of 2.5 GiB) because it
  counts page cache from reading a 4.4 to 6.0 GiB file, which the kernel
  reclaims at the limit. Use the JVM figure.

## Configuration

The History Server ran as follows:

| Setting | Value |
| --- | --- |
| Image | `apache/spark:4.1.4-scala2.13-java21-python3-ubuntu@sha256:847f91f8bb2f28d632064dfe632d423020f8fd60b27c7704c0e5bf5b0c6432c7` (FX1's pin); Spark 4.1.4, Temurin 21.0.12.1, `linux/arm64`. |
| Heap | `SPARK_DAEMON_MEMORY=2g`, which sets `-Xmx2g` only; default G1 collector. |
| Container | `--memory 2560m --memory-swap 2560m --cpus 2 --network none`; the JVM at niceness 10. |
| Properties | `spark.history.fs.update.interval=1s`, `spark.history.retainedApplications=50`, `spark.history.fs.cleaner.enabled=false`; replay threads and everything else at defaults. |
| Store | The default in-memory store; one 5M run used `spark.history.store.path=/tmp/shs-store` in the container. No persistent cache: every run is a new container. |
| History directory | One log per run, copied (untimed) into a fresh Docker volume on the VM's disk and mounted read-only. |

The heap is smaller than the 4 GiB a production History Server might get.
Docker on this host runs in a colima VM with 4 GiB of memory, no swap and six
other containers using about 0.8 GiB. A 4 GiB heap would need a 5 GiB
container, and capping at 2.5 GiB keeps a VM-wide out-of-memory kill away from
those containers. A rerun with a larger VM or on Linux would show whether the
5M in-memory failure is only a heap limit. At 1M the JVM's whole RSS peaked
at 1.63 GiB, against the 2 GiB heap limit.

## Host

Every raw result records these facts at the time of the run:

| Fact | Value |
| --- | --- |
| Machine | Apple M2 (`Mac14,2`), 4 performance and 4 efficiency cores, 24 GiB. |
| OS | macOS 27.2.1 (26B131), kernel 27.2.0. |
| Power | AC power, low-power mode off. |
| Storage | Internal solid-state disk (Apple Fabric), APFS; about 111 GB free. |
| Docker | colima VM: 4 CPUs, 4 GiB, Ubuntu 24.04.1, kernel 6.8.0-50, Docker 27.4.0, cgroup v2. |
| Concurrent load | A shared host: one-minute load average 4.1 to 7.0 on 8 cores before each run, and six unrelated containers idle in the same VM. |
| Cache state | Warm: each log was generated and staged just before the runs; no caches were dropped. |

## Prototype reference (non-claim)

For the record only, the throwaway Python prototype (`proto/bloodpipe_proto.py
api`) answered all ten queries on n100k, plain identically to the History
Server, which confirms that the harness's answer comparison works. It took
21.6 s for Q04 and up to 2.7 GiB peak RSS per query, in one first run and one
warm run. This is not a Bloodpipe result and supports no claim.

## Limits

These limits apply to every number above:

- One host, one day, on a loaded shared machine. The ranges show the spread.
- The History Server ran in a Linux VM with 2 CPUs; a CLI on the same Mac runs
  natively. A Linux x86-64 reference host is still to be measured.
- The 1M rolling case has 3 warm runs rather than 10, and the 5M cases one run
  each. They are reported, but they are not the full protocol.
- Cold-start times include `docker run` (about 0.1 s) and the helper's 50 ms
  polling interval.
- The logs are generated, not captured: see the model and its departures from
  a real run in `bench/README.md`.
