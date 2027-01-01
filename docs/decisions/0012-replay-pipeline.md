# 0012: Parse and decode replay lines on worker threads

> **Scheduled as S014.** Owner decision of 1 January 2027 (main `d6c3bbd`):
> this pipeline is deferred to its own slice, S014 in `docs/plan.md`, after
> slice 004 and before slice 008. Nothing below is implemented yet. The work
> so far, this ADR and the listing fast-path spec change, is on branch
> `api-perf`.

- **Status:** accepted as written by the owner on 1 January 2027 (decision of
  that day: build the replay pipeline; gate 2's criterion 6 is decided in the
  final session and is not changed). Implementation waits for slice 001c's
  PR #4 to merge.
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
