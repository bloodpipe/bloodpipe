# Research: the replay pipeline and the listing scope (slice 014)

Each entry gives the decision, its rationale and the alternatives considered.
Evidence is from this branch, Blood 0.0.26's documentation (`blood guide
concurrency`), `spikes/pipeline/` and a probe test written and removed during
planning.

## R1. Memory when one thread frees what another allocated

- **Decision:** the calling thread frees each batch's results after applying
  them; results are never sent back to a worker.
- **Rationale:** `spikes/pipeline/FINDINGS.md`: with 4 workers the peak
  physical footprint was 46.2 MiB at 3,200 batches and 47.9 MiB at 12,800,
  so it follows what is in flight, not the total churn. Sending results back
  cost about 6 MiB more and was no faster.
- **Alternatives:** recycling result buffers to workers (rejected on the
  measurement); an arena per batch (Blood's `std.mem.Arena` is a
  `provide` scope on one thread and cannot move between threads).

## R2. What crosses a thread

- **Decision:** a `Batch` (one `std.bytes.Bytes` buffer, its entries and a
  sequence number) goes to workers over a bounded `std.sync.Channel`; a
  `BatchOut` (the entries, and per line an outcome code, an
  `Option<ShsEvent>` and an `Option<ListingNote>`) comes back over a second
  channel. Workers borrow the two channels and one `std.sync.Atomic<bool>`
  (stop); nothing else is shared.
- **Rationale:** a probe test (`PoolTasks`, one fork) sent `LineItem`,
  `Option<ShsEvent>` and `Option<ListingEvent>` through a channel and ran
  `JDoc.parse_into` and `decode_event` inside the fork: they are `Portable`
  and need no service. Forks take `Shareable` captures by borrow; linear and
  owned values move only through channels (`blood guide concurrency`).
- **Alternatives:** `par_map` over a batch (ADR 0012 rejects it for the whole
  input; per batch it would serialise the reader with the workers, losing
  the overlap); a `Shared<Mutex<...>>` queue (more code, the same effect).

## R3. Ordering results

- **Decision:** one shared work channel (any idle worker takes the next
  batch) and one result channel; the calling thread keeps results that arrive
  early in a map by sequence number, at most `2W` entries, and applies them
  in sequence order.
- **Rationale:** lines differ widely in cost (a task end against a
  1 MiB SQL plan), so a fixed round robin would leave workers idle behind a
  slow batch. The reorder map is bounded by the in-flight limit.
- **Alternatives:** a channel per worker, read round robin (simpler ordering,
  worse balance).

## R4. Segment markers

- **Decision:** a batch's entries are lines and markers (`FileStart {
  ordinal }`, `Corrupt`) in read order; markers are applied by the calling
  thread when their position comes up. `SegmentAnswer` is returned at once
  from the boundary, as now.
- **Rationale:** ADR 0012 item 2; waiting for every batch at each file would
  cost a round trip per file, and `max_loaded_files` is 1,000,000 files
  (spec Q3).
- **Alternatives:** draining at each boundary (rejected, above).

## R5. One function for a line's outcome, one for applying it

- **Decision:** `rp_line` splits into `rp_outcome(doc, bytes, listing) ->
  LineOut` (parse, decode, listing note; pure) and `rp_apply(st, w, item,
  listing, out)` (today's rules, in today's order). The single-thread path
  (`W` = 0), the long-line path and the workers all call `rp_outcome`; only
  the calling thread calls `rp_apply`.
- **Rationale:** the same code decides every outcome at every `W`, so
  byte-identical results follow from construction and are then tested
  (RPL-08, RPL-12).
- **Alternatives:** a second implementation of the rules for the pipeline
  (rejected: two copies drift).

## R6. After a fault and on a signal

- **Decision:** a fault (or a signal) sets the shared stop flag; a worker that
  takes a batch while it is set answers an empty result at once. At the end
  of each PATH the calling thread receives every result still in flight
  (applying them if there is no fault, discarding them otherwise), so nothing
  is in flight between PATHs. After a failed PATH, `ld_load` closes the work
  channel and joins every worker.
- **Rationale:** ADR 0012 items 2 and 6: no result after a fault can change
  the outcome, and a signal's delay is bounded by the batch each worker is
  processing (at most 1 MiB each).
- **Alternatives:** cancelling the scope (`CancelToken`): it wakes blocked
  `recv` calls but not a worker in the middle of a parse, so it bounds
  nothing further and adds a second shutdown path.

## R7. Forking once per load

- **Decision:** `ld_load` forks the `W` workers once, inside a `scope`
  around its loop over PATHs, and passes the pipe to `replay_path`.
- **Rationale:** RPL-11: up to 10,000 PATHs; a fork per PATH would cost
  10,000 × `W` thread hand-offs for nothing.

## R8. Choosing `W` in tests

- **Decision:** unit tests set `ShsLimits.replay_workers` to 0, 1, 2 and 4;
  the binary's suites set Blood's `BLOOD_THREADS` to 1, 2 and 3 (so `W` = 0,
  1, 2) and leave it unset for the host's default.
- **Rationale:** `W = min(replay_workers, Tasks.width() - 1)`, and
  `BLOOD_THREADS` sets `PoolTasks`' width (`blood guide perf`). On a host with
  fewer than 5 CPUs, `replay_workers` = 4 gives fewer workers; the unit tests
  still cover `W` = 0, 1 and 2 on CI's 3-CPU macOS runners, and 4 on hosts
  with 5 or more.
- **Alternatives:** a Bloodpipe flag or environment variable (rejected: the
  engine reads none, `shs/limits.blood`).

## R9. Testing the goldens at every worker count without `api`'s cost

- **Decision:** a new suite, `tests/determinism/test_replay_workers.py`, runs
  `serve` over every committed golden input that `serve` loads, at
  `BLOOD_THREADS` = 1, 2 and 3, comparing every golden request through
  `tests/serve/harness.py`'s `parity`; for every other committed input (those
  `serve` refuses or the History Server does not list), it runs `api` on
  every golden request's first 50 at each worker count and requires the same
  status, stdout, stderr and exit code as at `W` = 0. `api` at the host's
  default is already covered by `api/test_goldens.py` and
  `api/test_cases.py`, and `serve` by `serve/test_parity.py`. It also runs
  `api` on one full-scope request per input at each `BLOOD_THREADS` and
  compares it with the golden, so `api`'s own wiring is tested at every `W`.
  The suite is splittable by worker count (`--shard K/3`).
- **Rationale:** `api/test_cases.py` alone takes about 4,400 s on macOS
  because every request reloads the log; three more runs of it would add
  hours. `serve` loads once per input.
- **Alternatives:** the `api` suites three more times (rejected on cost).

## R10. The listing scope

- **Decision:** `LoadOptions` gains `scope: LoadScope = .Full`; `api` passes
  `load_scope(request)`; in `Listing` scope `replay_path` runs on the calling
  thread, calls `rp_outcome` only for lines `listing_line` accepts, applies
  only the listing part, builds no store (no listener, no flush, no
  `finish_store`), and answers `AttemptBuild.NotReplayed`. The scratch
  directory and log writer are still created, as for an empty store, so the
  catalogue's shape is unchanged. `shs_answer` answers `internal_error()` for
  a `NotReplayed` attempt on any route other than the listing routes (LSC-04).
- **Rationale:** API-16 as amended; keeps one replay function.
- **Alternatives:** a separate listing reader (two read paths to keep in
  step).

## R11. Signals mid-replay in unit tests

- **Decision:** `ld_load` and `replay_path` take a test hook called on the
  reader thread for every line read (`on_line`), and the test injects a
  signal (`std.sys.Signals.Test.inject`) at a chosen line of a generated log
  of about 24 MiB, so a poll (every 8 MiB) falls while batches are in flight.
- **Rationale:** the existing signal tests inject before the load, so the
  poll between PATHs finds the signal and the pipeline is never in flight.
- **Alternatives:** a smaller poll interval for tests (changes the reading
  layer's contract; rejected).

## R12. The calling thread's work (story 4)

- **Decision:** after the pipeline passes its tests, profile n100k's full
  load with `sample` at 1 kHz (as ADR 0012's table was made), record the
  calling thread's phases, and change only what keeps every answer
  byte-identical. ADR 0012 names two candidates: the status listener's
  small allocations (26 million on n100k) and the SQL aggregation's sort.
- **Rationale:** spec Q5.

## R13. Memory measurement

- **Decision:** the pipeline's own peak on n100k is measured with
  `/usr/bin/time -l` at `BLOOD_THREADS=1` against the default; every ADR 0009
  ceiling is re-measured with `tests/api/measure_scale.py --warm 2` once the
  implementation is final and slice 004's rehearsal has finished (owner
  instruction of 1 January 2027), alone, under `nice -n 10`.
