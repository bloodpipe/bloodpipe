# 0012: Parse and decode replay lines on worker threads

> **Implemented in S014** (`specs/014-replay-pipeline/`, branch `api-perf`).
> Owner decision of 1 January 2027 (main `d6c3bbd`) made the pipeline its own
> slice, after slice 004 and before slice 008. "Implementation (slice 014)"
> at the end records what was built, where the mechanism differs from the
> text, the calling thread's further cuts, and the measurements so far.

- **Status:** accepted as written by the owner on 1 January 2027 (decision of
  that day: build the replay pipeline; gate 2's criterion 6 is decided in the
  final session and is not changed). Implemented in slice 014 (see
  "Implementation (slice 014)").
- **Date:** 2027-01-01.
- **Constitution:** principle V (memory stays within the ceilings' budget),
  principle VI (byte-identical output for the same input, flags and build).
- **Feature:** `specs/001b-api/` (spec API-16, `contracts/engine.md` `load`);
  ADR 0005 (`serve` on one thread), ADR 0009 (the 1.5 GiB memory budget per
  ceiling).
- **Branch:** `api-perf`.

## Context

Slice 004's rehearsal measured `api`'s first answer on the n100k bench case
(100,000 tasks, 609 MiB) at about 12 times `analyse`'s time. The single-thread
work on `api-perf` (commits `cbdaa84` and `27c22b9`) brought the replay from
32.6 to 9.6 billion cycles, against `analyse`'s 2.6 billion. What remains is
spread over the whole replay, so no single fix is left that matters. Shares of
one n100k replay (`sample` at 1 kHz):

| Phase | Share |
| --- | --- |
| Reading and line splitting, with the signal poll | about 6% |
| Parsing each line into a document tree (`JDoc.parse_into`) | 30% |
| Decoding the tree into an event (`decode_event`) | 36% |
| SQL listener (`SqlListener.on_event`, its aggregation and sort) | 15% |
| Status listener (`StatusListener.on_event`) and store writes | about 14% |

Parsing and decoding, two-thirds of the time, are functions of one line's
bytes alone. The listeners are not: each event changes state that the next
event reads, so they must see events in line order, on one thread.

## Decision

1. **Split `load`'s replay into a reader, workers and one consumer.** The
   calling thread reads the input through the reading layer, as now, and
   cuts its lines into batches. `W` worker tasks each take a batch, and for
   every line parse it (`JDoc.parse_into`, into a document each worker
   reuses) and decode it (`decode_event`). For a listing line, a worker also
   extracts what the listing needs (see item 5). The calling thread takes the
   results back in batch order and applies them to the listeners, the
   listing collector and the store exactly as `rp_line` applies them now.
   All state lives on the calling thread; workers touch only their batch.
2. **Keep every line's semantics by deciding nothing in the workers.** A
   worker's result for a line is the outcome `rp_parse` and `rp_decode` give
   now (`RP_OK`, `RP_NOT_JSON`, `RP_TOO_DEEP`, `RP_STOP` or `RP_OVERFLOW`),
   with the event if there is one. The calling thread runs today's `rp_line`
   logic on these outcomes, in line order: the earliest fault wins; a stop
   keeps everything before it and still offers later listing lines to the
   listing; a line that is not JSON becomes `pending_bad`, then
   `cannot_build` when a later line follows; `Blank` stops the replay and
   `Oversized` refuses, as now. Segment starts and ends travel in the batch
   stream as markers, so `rp_file_end` and a corrupt boundary's
   `CORRUPT_STREAM` take effect in order. The reader answers the reading
   layer's `SegmentAnswer` from the boundary alone, as now. The input is
   still read to its end after a replay fault, so a later reading-layer
   refusal still takes precedence as it does now. Once the consumer has a
   fault, the reader stops sending lines to the workers, because no later
   result can change the outcome.
3. **Bound the queue.** A batch holds up to 1 MiB of line bytes or 1,024
   lines, copied into one owned buffer with each line's `LineItem`. At most
   `2W` batches are in flight (sent but not yet applied); when that many
   are, the reader applies results before it reads on. A line longer than
   1 MiB (the threshold at which replay already drops a document's buffers)
   is not sent: the reader waits until every earlier batch is applied, then
   parses, decodes and applies the long line itself. So a long line is never
   held twice, and the largest line's cost is today's. This keeps
   `max_record_bytes`' worst case (one line of 417,187 RDD partitions,
   212.5 MiB, ADR 0009) where it is.
4. **Memory inside the 1.5 GiB budget.** The pipeline adds, at most: `2W`
   batches of 1 MiB of line bytes and their decoded events; `W` reused
   documents, each for lines up to 1 MiB; and `W` task stacks. The decoded
   event of a line is a few times its bytes (accumulables are the largest
   part). So at the default of at most 4 workers the addition is estimated
   at well under 100 MiB, beside the smallest margin in ADR 0009
   (`max_entities`, 489.7 MiB). The implementation measures it: every
   ceiling is measured again at `--warm 2` at the default worker count, and
   the pipeline's own peak is recorded on n100k and n1m. If a ceiling's
   margin falls below 20% of the budget, the batch count shrinks before any
   ceiling changes.
5. **Listing lines.** `ListingCollector.offer` reads the parsed document when
   a listing line stops the replay (`start_missing`). It is split into a pure
   part, which the worker runs (`listing_note(doc, event, stopped)`, giving
   what `offer` records), and the state change, which the calling thread
   applies in order. A listing-scope load (`LoadScope.Listing`, spec
   "Session 2027-01-01") parses only listing lines, so it runs on the calling
   thread with no workers.
6. **Signals.** The reading layer keeps polling on the calling thread, where
   the input and its watcher live, every 8 MiB of decoded lines (commit
   `27c22b9`). Workers never poll. On a signal the read fails with
   `INTERRUPTED`; the calling thread closes the batch channel, discards every
   result, and joins the workers, each of which finishes at most its current
   batch (1 MiB). The scratch directory is then removed and `load` fails with
   the same `LoadError` and signal as now. The added delay is bounded by one
   batch per worker.
7. **Determinism.** Workers run only `JDoc.parse_into`, `decode_event` and
   `listing_note`. These declare no effect (no clock, randomness, file system
   or environment), so each result is a function of the line's bytes. Every
   state change happens on one thread in line order. The worker count
   therefore changes timing only, never a byte of any answer. Tests check
   this (item 9).
8. **Threads and their wiring.** Blood's tasks need the `std.tasks.Tasks`
   service, which only `main` or a test can provide (`PoolTasks`). So `load`
   and `shs_load` gain `needs { std.tasks.Tasks }`, `main` provides
   `std.tasks.PoolTasks`, and `package.blood` adds the `.Scheduler`
   capability, the one capability this needs. Tests that load provide
   `PoolTasks` too. The worker count is
   `W = min(ShsLimits.replay_workers, Tasks.width() - 1)`, with
   `replay_workers` defaulting to 4; `W = 0` runs today's single-thread path.
   `replay_workers` sets a thread count, not a ceiling, so, like
   `step_budget_bytes`, it is not a load ceiling under ADR 0009. The pool's
   width follows Blood's `BLOOD_THREADS` (default: every CPU). Every worker
   is forked inside `load`'s scope and joined before `load` returns, so
   `serve` still answers on one thread (ADR 0005).
9. **Tests first.** Before the pipeline, tests are written for:
   - the same `LoadResult` at `W` = 0, 1, 2 and 4 over unit logs that place
     each outcome (not JSON, too deep, overflow, a stop, blank, oversized, a
     corrupt boundary, a file end with a pending bad line) at the first line,
     at a batch boundary and at the last line;
   - a signal injected mid-replay, at each `W`, giving the same `LoadError`
     and no scratch;
   - the committed goldens and synthetic cases, byte-identical at 1, 2 and
     `N` workers (`N` the host's default);
   - the memory measurements of item 4.

## Expected effect

The calling thread keeps reading (about 6%) and the listeners and store
(about 29%): roughly 3.5 billion cycles of today's 9.6 billion on n100k,
against `analyse`'s 2.6 billion. With enough workers to keep pace (the
estimate is 2 to 3), `api`'s replay approaches 1.3 to 1.5 times `analyse`'s
wall time. That is an estimate, to be measured. It does not by itself give
a first answer at one-tenth of the History Server's 6.9 s cold start. Gate 2's
criterion 6 is decided on the measurements, not on this estimate. Further
savings on the calling thread (the status listener's 26 million small
allocations, the SQL aggregation's sort) stay open and are independent of
this decision.

## Rejected alternatives

- **Single-thread work only.** Each remaining fix is worth a few per cent;
  the gap to `analyse` is 3.7 times.
- **A decoder without a document tree.** It would walk each line once and
  build events directly. It is a rewrite of the `JsonProtocol` port, with
  the most risk to byte-identical answers, and it does not use the idle
  cores. It stays possible later, inside the workers.
- **Parallel listeners.** Their state depends on event order (Spark's
  listeners are sequential), so they cannot be split without changing
  answers.
- **Splitting the input into byte ranges read in parallel.** Line boundaries,
  compressed frames, ZIP members, rolling segments and the reading layer's
  guarantees (snapshots, boundaries, ceilings) are defined over one ordered
  read, and would all need reworking.
- **`par_map` over all lines.** Unbounded memory, and no in-order streaming.

## Consequences

- `load` needs `std.tasks.Tasks`: 001c's `serve` path and every test that
  loads must provide `PoolTasks`. This lands after 001c's PR #4 merges, in
  the merge of `main` into `api-perf`.
- The package gains the `.Scheduler` capability.
- `replay.blood` gains the batch, worker and consumer code; `listing.blood`
  splits `offer`; `ShsLimits` gains `replay_workers`.
- Every ceiling is measured again (item 4), and ADR 0009's figures are
  updated in that measurement's record.

## Implementation (slice 014)

Built as decided, in `shs/pipeline.blood`, `shs/replay.blood` and
`shs_load` (`shs/catalogue.blood`). The mechanism differs from the text in
these places; none changes what `load` answers:

- **One function decides each line.** `rp_line` is split into `rp_outcome`
  (parse, decode and the listing note: pure) and `rp_apply` (every rule of
  item 2, in today's order). Workers, the single-thread path (`W` = 0) and
  the long-line path all call `rp_outcome`; only the calling thread calls
  `rp_apply`.
- **SIGTERM travels as a marker too.** Item 2 names file starts and corrupt
  boundaries. The engine's SIGTERM poll (commit `27c22b9`) is also a marker,
  so an earlier line's fault still wins over it, as at `W` = 0. After the
  reading layer's own refusal (SIGINT among them), which wins over every
  line's fault at `W` = 0 too, the results in flight are discarded.
- **Forks live in `shs_load`, not `load`'s helpers.** A closure passed to a
  function that needs `std.tasks.Tasks` may capture only shareable services,
  and the test signal layer is not one. So `shs_load` forks the workers and
  `ld_load` and `replay_path` take the pipe and need no `Tasks`; tests that
  run workers fork them in their own body.
- **Applied results are freed on a worker.** The calling thread sends each
  applied batch back through a third channel, and a worker frees it before
  taking its next batch. Freeing each event was about a tenth of the calling
  thread on n100k. `spikes/pipeline/` had found no gain from this, but there
  the calling thread was not the bottleneck; here it is, and the n100k peak
  fell from about 136 to 121 MiB with it.
- **The bound is checked on every batch.** More than `2W` batches in flight,
  or held for their turn, is `INTERNAL_ERROR` (MEM-04), so every test and
  every golden run proves the bound.
- **`.Scheduler` is confined.** `tests/policy/test_source_policy.py`
  allows forks and task scopes only in `shs/catalogue.blood`, `std.sync`
  only in the pipeline's three files, and `PoolTasks` only in `main.blood`
  and `testhooks/main.blood`.

### Tests

`shs/pipeline_tests.blood` puts every line outcome at the first line, the
last line of batch 1, the first of batch 2, a batch cut by bytes and the last
line, with lines of exactly 1 MiB and 1 MiB + 1, rolling sets of 318 files,
three PATHs and a corrupt stream, and injects SIGINT and SIGTERM mid-replay,
at `W` = 0, 1, 2 and 4. Two mutants (file starts dropped, results applied in
arrival order) fail it. `tests/determinism/test_replay_workers.py` runs every
committed golden through `serve` and `api` at `BLOOD_THREADS` = 2, 3 and the
default against `BLOOD_THREADS` = 1; the arrival-order mutant fails it too.

Shorter loads broke three tests that acted "during the load" after a fixed
sleep (`tests/api/test_streams.py`'s growing and unreadable inputs and
SIGINT at load, `tests/serve/test_signals.py`'s signals at load): since the
listing scope, `/logs` on a 95 MB log loads in well under a tenth of a
second. They now stop the process at a moment it provably loads
(`tests/api/loadphase.py`: the input open and a scratch file open for
writing, which only the load holds) and act while it is stopped. PR #16's
first Linux run also counted one descriptor more than the catalogue's
record log while a load's catalogue was open; it did not reproduce on Linux
arm64 at width 4, where the runtime held no descriptor of its own, so
`shs/catalogue_tests.blood` counts the descriptors that name files (on
Linux, by `/proc/self/fd`) and prints the whole table if that count is
off, and a second test loads a 1,000-file set ten times and requires every
descriptor count, the runtime's included, to stay the same.

### The calling thread (story 4)

Profiled on n100k with `sample` at 1 kHz at the default `W`, with the
pipeline in place, the calling thread spent about 83% applying results:
the SQL listener about 37% (its sorts about 18%), the status listener's task
ends and starts about 30% (copying each task end's accumulables alone about
12%), and freeing each event about 9%. Three changes, each checked
byte-identical on the goldens it touches:

| Change | Single-thread n100k instructions (billions) |
| --- | --- |
| Pipeline only | 45.9 |
| Task records written from the event, not from a copy of it (`task_record`) | 43.3 |
| The SQL sorters' in-memory order is a stable radix sort on order-preserving keys (`FixedKey`), tested equal to each comparator | 41.4 |
| Applied results freed on a worker; `metrics_add` sized once | 41.1 |

Cycles fell from about 10.3 to 8.6 billion over the same steps. What is left
on the calling thread at the default `W`: the SQL listener about 35% (its
aggregation at each execution's end about 21%), the status listener's task
ends and starts about 30%, reading about 10%, and waiting for workers about
12% on a busy host. The SQL aggregation is Spark's algorithm on external
sorts, bounded for the ceilings; reworking it is possible later and is not
part of this slice.

### Memory at small sizes (criterion 7)

Gate 2's criterion 7 holds `api`'s peak footprint to a quarter of the
History Server JVM's, which measured 480 to 583 MiB at n100k. The pipeline
as first built raised n100k's peak from 47 to about 121 MiB. Measured by
`W` (`BLOOD_THREADS` = 1 to 5, n100k, Q04), the footprint was 61 to 67, 77
to 86, 97, 108 to 113 and 123 to 125 MiB: about 15 to 19 MiB per worker,
linear, for the batches in flight, their decoded events, and the free blocks
each thread's allocator keeps after them; and 14 to 20 MiB at `W` = 0 from
the radix sort's copy of the keys (story 4), kept for good once freed.

Two changes, each checked byte-identical as before:

- The radix sort reads each key from the record buffer in every pass
  instead of copying the keys out: it holds two position arrays (4 MiB at
  262,144 records). `W` = 0 is back to 47.0 MiB.
- A batch holds at most 256 KiB or 256 lines (item 3 said 1 MiB or 1,024),
  or one line of at most 1 MiB; two per worker are in flight, as before.
  The long-line threshold stays 1 MiB.

n100k at `W` = 4, four repetitions each, interleaved, load average 7 to 9:

| Batch | In flight per worker | Mean peak (MiB) | Mean Q04 (s) |
| --- | --- | --- | --- |
| 1 MiB, 1,024 lines | 2 | 105.0 | 2.21 |
| 256 KiB, 256 lines | 2 | 62.5 | 2.23 |
| 256 KiB, 256 lines | 3 | 69.2 | 2.14 |
| 128 KiB, 128 lines | 2 | 57.7 | 2.28 |

The first row already has the radix change; before both changes the build
measured 123 to 128 MiB. On this busy host the wall times differ by less
than their spread (about 20%), so the 5% question is settled on a quiet host
(slice 014 T026), with three batches per worker as the fallback. The
pipeline's addition at `W` = 4 is now about 16 MiB: 62 MiB is about 0.11 to
0.13 of the History Server's n100k figure.

### Measurements so far (not published figures)

Before the memory changes above. On the macOS reference host on 1 January 2027, while slice 004's rehearsal
ran (load average about 5), release builds without LTO, Q04
(`/applications/APP/stages`) on n100k, each run once in one session:

| Build | `W` | Wall (s) | Peak footprint (MiB) |
| --- | --- | --- | --- |
| Before the pipeline (`BLOOD_THREADS=1`) | 0 | 2.95 | 47.1 |
| Pipeline only | 4 | 1.42 | 113.8 |
| Slice 014 | 0 | 2.63 | 64.5 |
| Slice 014 | 4 | 1.15 | 120.8 |

The pipeline's own peak at `W` = 4 is about 56 MiB over `W` = 0, and the
radix sort's key arrays add about 17 MiB at every `W` (one 262,144-record
buffer's keys, a fixed cost). Against the History Server's 6.9 s cold first
answer, 1.15 s is a ratio of 0.17 on this busy host; gate 2's criterion 6 is
decided on slice 004's idle-machine measurement of the release that
includes S014. Scaling with `W` and every ceiling at `--warm 2` are measured
on a quiet host once slice 004's rehearsal has finished.

### The quiet window (1 January 2027, after slice 004's rehearsal)

Engineering measurements on the macOS reference host, not published
figures: no other measurement ran, but the host was not idle (load average
4 to 7 from shared containers and desktop work). Release build of
`d7e04f9` (256 KiB batches, two per worker), no LTO. Every answer below was
the same at every `W`, and `bench/run.py`'s Bloodpipe arm checked every
query's answer against the History Server's reference answers from slice
004's rehearsal (the generated logs' 21 and 107 file hashes match).

**Power source.** The host ran on battery from 20:06:55 to 20:09:55 UTC
(`pmset -g log`: the switch to battery, then the charger's attach chime
and the return to AC), which stopped slice 004's rehearsal; it was on AC
before and after. Every timing in this ADR ran on AC: the first direction
runs (about 19:08 UTC), the batch-size variants and instruction counts
(19:18 to 19:30 UTC), and this window's runs (20:34 to 20:42 UTC); so did
slice 004's History Server runs compared here (17:41 and 17:52 UTC). None
was taken on battery, so none is redone. Later timing runs record
`pmset -g batt` with each run.

**Batch size (Q9's 5% check).** Q04 on n100k at the default `W`, eight
interleaved runs each: 256 KiB batches median 0.955 s, mean 1.042 s, mean
peak 62.4 MiB; 1 MiB batches median 0.99 s, mean 1.078 s, mean peak
101.5 MiB. The smaller batches are not slower, so they stay.

**Scaling with `W`** (Q04; n100k the median of three runs, n1m one run):

| `W` | 0 | 1 | 2 | 3 | 4 |
| --- | --- | --- | --- | --- | --- |
| n100k (s) | 2.62 | 2.30 | 1.36 | 0.99 | 0.99 |
| n100k peak (MiB) | 47.2 | 52.5 | 56.3 | 59.3 | 61.9 |
| n1m (s) | 28.11 | 23.64 | 14.01 | 10.61 | 9.98 |
| n1m peak (MiB) | 104.8 | 108.1 | 119.9 | 114.1 | 124.3 |

One worker gains little: the calling thread then still waits on one
thread's parsing. Three and four workers differ little at n100k, where the
calling thread bounds the replay.

**Gate 2's criteria, as a direction.** Against slice 004's latest rehearsal
of the History Server (runs `20270101T174111Z` and `20270101T175251Z`: at
n100k a first answer of 7.95 to 8.21 s and a JVM peak footprint of 476 to
549 MiB; at n1m 46.0 to 85.9 s and 1,200 to 1,225 MiB):

| Case | Q04 first answer | Criterion 6 ratio | Peak over the ten queries | Criterion 7 ratio |
| --- | --- | --- | --- | --- |
| n100k | 0.94 to 1.12 s | 0.11 to 0.14 | 62.9 to 66.6 MiB | 0.11 to 0.14 |
| n1m | 11.0 to 13.2 s | 0.13 to 0.29 | 122.9 to 124.1 MiB | 0.10 |

Before the slice the criterion 6 ratios were 0.30 and 0.47. Criterion 6
still misses a tenth at both sizes on this host; criterion 7 passes with
room. Both are decided on slice 004's idle-machine measurement of the
release that includes S014.

**Every ceiling** at `--warm 2` at the default `W`, on AC: all pass; the
smallest margin is `max_resident_text_bytes`, 348.9 MiB, above the 20% line
(307.2 MiB), so the batches in flight stay at two per worker. Figures in
ADR 0009, "Slice 014: the replay pipeline".
