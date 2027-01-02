# 0004: Exact, bounded task store

- **Status:** accepted at the M0 close-out, 30 December 2026; amended
  1 January 2027 (merge fan-in; see the amendment at the end).
- **Date:** 2026-12-30.
- **Brief:** section 9, M0 item 4; sections 10, 11, 13 and 14.
- **Evidence:** [`spikes/store/FINDINGS.md`](../../spikes/store/FINDINGS.md), the spike's tests, and an independent Python oracle.

## Context

At EOF, replay must reconcile every terminal task attempt. The brief requires
four outcomes:

- Repeated task ends are deduplicated exactly, keeping the first arrival.
  Identical repeats count as duplicates, and different ones as conflicts.
- Each (stage attempt, task index) gets one winning successful attempt: the
  earliest finish, then the lowest task ID.
- Each stage attempt gets the exact median and maximum of winner durations,
  and its five slowest tasks.
- Every distinct attempt contributes to the resource totals.

The store must handle up to 10 million distinct task attempts within 4 GiB of
scratch, with a 256 MiB peak RSS target at 1 million. An unbounded in-memory
table is not allowed. The brief prefers SQLite as the high-cardinality
fallback, but asks for a benchmark of the write path before choosing it.

Three options were built and benchmarked:

1. An in-memory compact typed table with a hard cap.
2. SQLite through `bsqlite`, the pure-Blood engine.
3. Sorted spill runs with a k-way merge.

## Decision

1. **Store:** use option 3, an external merge sort over fixed-width records,
   for all three finalisation orders. While input fits one buffer it never
   touches disk, so it also serves as the in-memory path. Each order is a
   separate sort:
   - Identity order (stage attempt, task ID, arrival) deduplicates and totals.
   - Winner order (stage attempt, task index, finish, task ID) selects the
     winners.
   - Duration order (stage attempt, duration descending, task ID ascending)
     gives the median, maximum and slowest five in one pass.
2. **Buffer cap:** start at 262,144 records (33.5 MB per buffer, at most two
   live). Calibrate the default in M2: 65,536 was faster and used 36 MiB at 1M.
   Records are 128 bytes in memory, 128 bytes in identity runs and 48 bytes in
   later runs.
3. **Limits:** check the 10M task-attempt limit before each insertion and
   charge every run's bytes against the 4 GiB scratch budget before writing
   it. Both exit 6 (`RESOURCE_LIMIT`).
4. **Scratch files:** put them in a private directory with a random name,
   created with mode 0700 by an exclusive `mkdir`. Create each run with
   `O_CREAT | O_EXCL` and mode 0600. Delete each order's runs as soon as its
   merge ends, and remove the directory on exit.
5. **Rejected options:**
   - **The in-memory table on its own.** Its cap fits about 1.6M task ends
     within 256 MiB, far below the 10M limit, and uncapped it used 679 MiB at
     5.2M.
   - **SQLite through `bsqlite`.** It is exact and bounded but 5 to 9 times
     slower, and needed workarounds for two engine limits.

## Evidence

Measured on an Apple M2 with macOS 27.2.1 and Blood 0.0.26, under `nice` on a
shared host. Times are insert plus EOF finalisation, generator included. Every
listed run produced a report byte-identical to the independent oracle's.

| Task ends | Shape | In-memory (cap 1.6M) | Spill runs (cap 262,144) | SQLite via `bsqlite` |
| --- | --- | --- | --- | --- |
| 1.04M | Normal | 1.19 s, 138 MiB | 0.93 s, 97 MiB, 138 MB scratch | 7.03 s, 97 MiB, 177 MB database |
| 1.04M | Hot stage | 1.56 s, 137 MiB | 1.65 s, 98 MiB | 8.34 s, 96 MiB |
| 5.2M | Normal | Exit 6 at the cap | 7.95 s, 115 MiB, 877 MB scratch | 47.2 s, 99 MiB, 891 MB database |
| 9.9M | Normal | Exit 6 at the cap | 8.64 s, 135 MiB, 1.69 GB scratch | 68.4 s, 102 MiB, 1.71 GB database |
| 9.9M | Hot stage | Exit 6 at the cap | 9.78 s, 136 MiB, 1.69 GB scratch | 88.7 s, 101 MiB, 1.39 GB database |

The chosen store has these costs:

- **Time:** O(1) amortised per insert plus O(log c) amortised run sorting,
  with c the buffer cap. Finalisation is O(n log c + n k) with the spike's
  linear head scan over k = ⌈n / c⌉ runs, or O(n log n) with a heap.
- **Memory:** O(c + k blocks), independent of n.
- **Scratch:** O(n), measured at 171 bytes per task end, with 217 bytes per
  task end written in total.

At 10M task ends that is 1.7 GB of the 4 GiB budget. Insertion runs at
2.7 to 2.8 million task ends per second, against 234,000 to 239,000 for
SQLite.

## Consequences

- **No new dependency.** The store needs only `std`, so `bsqlite` does not
  enter the product, and no fork is needed. The expression-index fix on
  `joneslloyd/blood` does not apply in any case.
- **Exact scratch accounting.** Bloodpipe counts every byte it writes and can
  refuse before exceeding the budget. `bsqlite` has no `max_page_count`, so
  its size could only be polled after the fact.
- **Exact finalisation.** Deduplication, winner selection and medians are
  exact by construction: sort and merge only. No hash or probabilistic
  structure is used.
- **Peak RSS.** The 256 MiB target at 1M is met with room to spare. SQLite's
  one advantage was a lower RSS floor (31 MiB with a 16 MiB page cache). The
  spill store reaches 36 MiB with a 65,536-record cap, so this is not a reason
  to prefer SQLite.
- **The brief's wording changes, its behaviour does not.** Brief section 13
  describes the fallback as a "private per-process temporary database" with
  "batched inserts, unique attempt keys and an ordered duration index", and
  section 9 item 4 names SQLite as the preferred fallback. The required
  behaviour is unchanged: the same uniqueness rule, the same ordering, private
  and owner-only scratch, and the same limits and exit codes. Before slice 001,
  the M0 close-out should record an accepted change at the top of
  `docs/brief.md` replacing "database" with "sorted spill runs" in section 13,
  per `AGENTS.md`.
- **Work carried into M1 and M2:**
  - Keep one descriptor per run in a linear `Vec<std.os.Fd>` instead of
    reopening per block.
  - Use a heap for the merge.
  - Accumulate in `uint.U128`, per ADR 0002.
  - Map disk-full errors to `RESOURCE_LIMIT`.
  - Clean up on catchable signals.
  - Make the 128-byte record move-only.
  - Turn a conflicting duplicate into partial status.
  - Repeat the measurements on Linux x86-64.

## Alternatives considered

- **SQLite via `bsqlite`.** This was the brief's preferred fallback and it
  works: exact, with RSS bounded by its page cache. It is 5 to 9 times
  slower end to end, and two engine limits forced workarounds:
  - Ordered result sets are materialised and capped at 128 MiB, so a
    1M-row ordered scan fails with `ResourceLimit`.
  - A compound keyset predicate is not used to seek the index, so naive
    paging was quadratic: 434 s at 1M rows in one stage.

  Paging by duration with a separate tie query fixed both, but the design then
  depends on planner behaviour that is not specified. At 1M task ends its
  store alone took 7 to 8.3 s, 12 to 14% of the brief's 60 s budget for a
  whole analysis, against 0.9 to 1.7 s for the spill store. At 10M task ends
  in one hot stage it took 88.7 s, against 9.8 s.
- **In-memory table with a hard cap.** It is the simplest option and, at 1M,
  as fast as the spill store. Its ceiling is about 1.6 to 1.9M task ends within
  256 MiB, so it would turn most large runs into exit 6. The spill store keeps
  its in-memory behaviour for small inputs anyway.
- **Hash-based deduplication with stored digests.** Rejected without
  benchmarking: a digest collision could classify a conflicting record as a
  duplicate, which breaks exactness, and a hash set of 10M keys costs hundreds
  of MiB.

## Amendment, 1 January 2027: merge fan-in

Approved by the owner on 1 January 2027, after slice 002's scheduled memory
test (SO-12) failed in CI run 53054678980.

**Finding.** The memory line under Evidence, "O(c + k blocks), independent of
n", was wrong: k = ⌈n / c⌉ grows with n. A merge opened every run at once,
each with its own block buffer, so its memory grew with the run count. On the
macOS reference host, `analyse` peaked at 185.5 MiB with 262,144 task ends
(one buffer) and 223.6 MiB with 7,000,000 (about 27 runs), plain or Zstandard
alike. The reading path was flat: 8,000,000 lines the reducer ignores peaked
at about 5 MiB.

**Decision.**

1. **Fixed fan-in.** A merge holds at most `MERGE_FAN_IN` (8) runs of one
   sorter open. Before the final merge, a sorter with more runs merges them in
   passes, 8 at a time, into new runs in scratch, until at most 8 remain.
   This applies to the identity, winner and duration sorters (`Sorter`, with
   their companion tail files) and to the later orders (`KeySorter`).
   `FixedSorter` already merged in passes.
2. **Order of equal records.** Each pass merges contiguous groups of runs in
   their written order, and the merged run takes its group's place. The final
   merge breaks ties towards the earlier source, so records that compare equal
   come out in the same order as one merge over every run. Answers are
   therefore unchanged.
3. **Scratch.** Each intermediate run is charged to the scratch budget before
   it is written, and a group's inputs are deleted once its output is
   complete. A failed pass leaves every surviving run listed, so cleanup still
   removes it.
4. **One block size, recycled.** Every block the store reads from or writes
   to a run (records, tails, and the spare block a tail read fills) is
   `IO_BLOCK_BYTES` (128 KiB) and comes from a pool in `Scratch`. A spill or
   merge returns its blocks when it ends, and the next one reuses them. The
   store therefore holds at most the blocks it ever needed at once: 26 for an
   identity merge at the fan-in (3 per task-end run, plus 2 for a pass's
   output), and 9 for a later order. The counts are the same at 16 runs as at
   64. `FixedSorter`, used only by `api`'s SQL listener, keeps its own blocks.

**Costs.** Each pass reads and writes the runs once more. With a fan-in of 8,
inputs above 8 buffers (2,097,152 records in one order) need one extra pass,
and inputs above 64 buffers need two. At the 10 million ceilings, the scratch
high-water mark is unchanged at 3,700,948,992 bytes, because the passes finish
before the identity pass's peak. The most run files open at once fell from
114 to 16.

**Evidence.** The table shows `analyse`'s peak resident memory on the same
host, under `nice`, before (`main`'s build) and after, on the inputs of
`tests/limits/test_codec_limits.py`:

| Task ends | Before, plain | After, plain | Before, Zstandard | After, Zstandard |
| --- | --- | --- | --- | --- |
| 262,144 | 185.4 MiB | 185.5 MiB | 185.7 MiB | 185.8 MiB |
| 1,048,576 | 191.3 MiB | 190.8 MiB | 191.0 MiB | 191.1 MiB |
| 4,194,304 | 200.2 MiB | 172.3 MiB | 191.5 MiB | 174.1 MiB |
| 7,000,000 | 207.3 MiB | 174.9 MiB | 202.7 MiB | 188.3 MiB |

macOS peak resident memory varies between runs by tens of MiB: earlier runs
of the same build at 7,000,000 task ends peaked at 223.6 MiB (plain) and
236.3 MiB (Zstandard). The allocation profile is steadier. Before the fix,
the block-buffer allocations grew from 28.6 MiB at 524,288 task ends to
97.2 MiB at 2,097,152, while the sorters' own buffers stayed at 191 MiB.
With the fan-in alone, the scheduled SO-12 test passed on the reference host
and on Linux in CI, but failed on the macOS CI runner (dispatched run
53116288064). There, the 3 GiB Zstandard stream peaked 17.1 MiB above its
cut-short input, and the gzip stream 22.1 MiB above. Two causes remained:

- **Live heap still depended on open runs.** The long input can leave up to
  8 runs per sorter after compaction, and the cut-short input leaves 2. Each
  open run held a block of 8,192 records (1.18 MB for a task-end run), so live
  heap rose from 165.7 MiB at 2 runs to 181.1 MiB at 8.
- **Freed blocks stayed resident.** Every spill and merge source allocated
  its own block and freed it afterwards: 1,023 such allocations for the
  3 GiB stream against 30 for the cut-short input. macOS's allocator keeps
  freed blocks resident, so peak RSS counted them. Disabling its large-block
  cache (`MallocLargeCache=0`) made the runs deterministic and brought the
  deltas down to the live-heap differences. Disabling its medium region
  (`MallocMediumZone=0`), which small-memory Macs such as CI runners lack,
  reproduced CI's Zstandard failure on the reference host: +16.6 and
  +16.0 MiB.

Decision 4 removes both. On the reference host with the medium region
disabled, the long input's peak footprint now exceeds the cut-short one's by
2.2 MiB (Zstandard) and 1.6 MiB (gzip), identically in both repeats. Live
heap peaks at 163.6 MiB at 524,288 task ends and at 166.6 MiB from 2,097,152
to 7,000,000.

Answers are byte-identical to `main`'s build (`f66c5a7`) on two generated
Zstandard logs of about 3.2 million task ends each, 12 or more runs per order.
The logs include retries, speculative copies, repeated and conflicting ends
far from their first arrival, unmatched starts, and heavily tied durations.
The checks covered `analyse` (JSON, text and `--top 50`), `diff` (JSON and
text), and `api` for stages, task summary, task lists by `-runtime` and at
offset 50,000, and executors. Every exit code matched, and no scratch was left
behind.

The unit tests in `store/spill_tests.blood` merge 4, 16 and 64 runs. They
check that at most `MERGE_FAN_IN` runs of a sorter are open at once, whatever
the run count, and that every identity event, tail and later-order record is
identical to the same input merged from memory.

## Amendment, 2 January 2027: sorter buffers from a pool

Approved by the owner on 2 January 2027, after slice 005's memory test (T036,
SO-55) found two-sided commands above `analyse`. At 1,000,000 attempts on
`a14428e`, `diff` peaked at 219.8 MiB and `check` at 220.7 MiB, against 206.3
and 202.0 MiB for `analyse` of each side: above the relative limit of
214.3 MiB.

**Finding.** The excess was not live heap. Sampled with `footprint --sample`
at 100,000 attempts, it sat in macOS's "Malloc Large" region, and with the
large-block cache disabled (`MallocLargeCache=0`) `diff` peaked within
0.3 MiB of `analyse` (56.9 against 56.6 MiB). Two behaviours produced it:

- **Doubling.** A sorter's buffer started at 65,536 records and doubled to
  262,144. Blood grows a buffer by allocating the larger one, copying, and
  freeing the smaller (it imports no `realloc`), and libmalloc keeps each
  freed large block resident for later reuse.
- **No reuse across sides.** Buffers of the full capacity alone removed the
  doubling but made two-sided commands worse. Each side still allocated its
  own sorter buffers, and the candidate's requests were not served from the
  baseline's freed blocks, which libmalloc's cache kept resident. `diff A A`,
  on identical inputs, peaked at 93.9 MiB against `analyse`'s 62.2 MiB. A
  probe freeing and refilling the same set of nine buffers outside Bloodpipe
  reused them perfectly, so the miss depends on the order of a real side's
  frees and requests, which Bloodpipe cannot see or control.

**Decision.**

1. **Full capacity, once.** Each `Sorter` and `KeySorter` buffer, and a
   `Sorter`'s tail buffer, is made at its whole capacity (the tail limit plus
   one widest tail, `MAX_TAIL_BYTES`) and never grows. A sorter takes its
   buffers on its first record, so an order with no records holds none.
2. **A pool in `Scratch`.** The buffers come from a `BufferPool` in the
   scratch and go back to it when the sorter's merge closes, whether the merge
   succeeded or failed to open. A task store that is never merged, because
   replay stopped on a failure or an interrupt, gives its buffers back through
   `TaskStore.release_buffers` in `cli/run.blood`'s `run_side`. Within one
   input, finalisation's sorters reuse the task store's buffers.
3. **One pool per command.** `run_side` moves the pool out of each side's
   scratch before removing it, and `compare_pair` hands the same pool to the
   candidate, so `diff` and `check` reuse the baseline's buffers, pages
   already touched. Reuse no longer depends on the allocator, and it is the
   same on Linux.

This extends decision 4 of the amendment of 1 January 2027, which recycles the
128 KiB merge blocks through a pool in `Scratch` for the same reason. `api`'s
`FixedSorter`, the run format, and the merge order are unchanged.

**Costs.**

- A pooled buffer stays resident after its sorter finishes, until the next
  sorter of its kind takes it. With the large-block cache disabled, the
  allocator's floor for `analyse` at 100,000 attempts rose from 54.2 MiB
  (full capacity, no pool) to 56.2 MiB. With the default allocator, which is
  what users run, the pooled build is lower than either (table below).
- A failure during finalisation drops the sorters it had not yet merged, so
  their buffers are freed rather than pooled. The side then fails, and
  `compare_pair` stops before a later side could reuse them.
- Reserving the whole capacity costs macOS page-table and VM metadata for the
  larger address ranges, though Blood does not touch the pages: ten
  262,144-record buffers with one record each have a footprint 0.11 MiB above
  ten 65,536-record buffers, with equal RSS (2.22 MiB). FX1 plain's
  `analyse` footprint rose from 2.98 to 3.08 MiB and its RSS from 5.30 to
  5.34 MiB. The owner accepted this on 2 January 2027: it is a fixed cost of
  about 11 KiB per buffer, whatever the input, and adds no touched pages. The
  condition it was checked against was aimed at a cost that grows with the
  input or that untouched pages would add.
- The pooled buffers waiting between sorters, and finalisation failures
  freeing buffers rather than pooling them, were accepted on the same date.

**Evidence.** The table shows peak physical footprint on the macOS reference
host, under `nice`, at 100,000 attempts, as the median of three runs (spread
under 1 MiB). "Full capacity" is decision 1 without the pool:

| Run | `main` (`9e5dc28`) | Full capacity | Pool | Pool, `MallocLargeCache=0` |
| --- | --- | --- | --- | --- |
| `analyse A` | 84.1 MiB | 62.2 MiB | 57.3 MiB | 56.2 MiB |
| `diff idle A` | 89.7 MiB | 57.6 MiB | 57.3 MiB | |
| `diff A A` | | 93.9 MiB | | |
| `diff A B` | 85.9 MiB | 94.8 MiB | 57.7 MiB | 56.5 MiB |
| `check A B` | 85.9 MiB | | 57.7 MiB | |

The pooled `diff` and `check` peak 0.4 MiB above `analyse`. At 1,000,000
attempts on `b3af39c` (slice 005 research R9, task T036), `check` peaked at
154.0 MiB against `analyse`'s 154.0 and 152.9 MiB, where `a14428e` gave
220.7 MiB against 206.3 and 202.0 MiB. In five interleaved pairs, `diff` was
1.1 MiB above `analyse` with the default allocator and 0.05 MiB above with the
large-block cache disabled. ADR 0009's figures are measured again after this
change and S014's hot-stage scratch change have both landed.

On Linux (Ubuntu 24.04, glibc 2.39, arm64, in a container), the reservation
result holds: reserving 262,144 records or 32 MiB of bytes leaves maximum RSS
at the empty program's 1.25 MiB, and a freed buffer is reused by the next
reservation of its size (14.88 MiB, against 28.62 MiB for two held at once).
FX1 plain's `analyse` RSS was 4.50 MiB on `main` and 4.75 MiB pooled for
4.1.4, and 4.62 MiB on both for 3.5.10, with a run-to-run spread of up to
0.37 MiB.

Answers are byte-identical: `oracle/check.py` (652 runs across 226 vectors,
36 diff pairs and 23 check pairs), the golden vectors, diffs, checks,
captures and views, and `tests/determinism/run.sh` (15,384 runs) all pass on
the pooled build. The unit tests in `store/buffers_tests.blood` check that a
sorter takes one buffer of its whole capacity and never allocates after it,
including after a spill and at the tail limit, and that a closed merge, a
merge that fails to open, and `release_buffers` each give every buffer back.
`cli/run_tests.blood` checks that a candidate makes no buffer of its own
(`made` is unchanged and `reused` rises by at least as many), and that a side
that fails leaves every buffer it made in the pool.
