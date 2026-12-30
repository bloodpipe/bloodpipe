# Task store spike findings (T04)

This spike answers brief section 9, M0 item 4: can Bloodpipe keep an exact,
bounded store of task attempts that supports deduplication of repeated task
ends, one winning attempt per task index, and exact medians and maxima of
winner durations, at up to 10 million task attempts? The decision is recorded
in [`docs/decisions/0004-task-store.md`](../../docs/decisions/0004-task-store.md).

## What was built

The spike is its own Blood package, `store_spike`. Its files are:

| File | Contents |
| --- | --- |
| `model.blood` | The 128-byte `Attempt` record, the three sort orders, and the compact run-file encodings (128 bytes for identity order, 48 bytes for the later orders). |
| `gen.blood` | The deterministic synthetic task-end generator (SplitMix64, fixed seed). |
| `stats.blood`, `passes.blood` | Per-stage-attempt accounting and the three finalisation passes shared by every option, plus the canonical report. |
| `mem.blood` | Option 1: the in-memory compact typed table with a hard cap. |
| `sql.blood` | Option 2: SQLite through `bsqlite`. |
| `ext.blood` | Option 3: sorted spill runs with a k-way merge. |
| `main.blood` | The benchmark driver (`key=value` arguments). |
| `oracle.py` | The independent oracle, in Python, sharing no code with the Blood side. |
| `bench.sh`, `campaign.sh` | One measured run, and the full campaign. |

Every option produces the same canonical CSV report per stage attempt: distinct
attempts by outcome, duplicates, conflicts, untimed successes, winner count,
exact median (with `.5` for an even count whose middle values have an odd sum),
maximum, the five slowest winners, and the sum and sample count of every brief
section 11 metric. A run counts as correct only when its report is
byte-identical to the oracle's.

### The finalisation passes

Every option implements the same rules from brief sections 10 and 11:

1. **Identity order** (stage attempt, task ID, arrival): the first arrival of
   each (stage, stage attempt, task ID) is kept. A later copy with an identical
   projection counts as a duplicate, and any other later copy as a conflict.
   Distinct attempts feed the counts and metric totals.
2. **Winner order** (stage attempt, task index, finish, task ID): the first
   timed success in each (stage attempt, task index) wins, which gives the
   earliest finish, then the lowest task ID.
3. **Duration order** (stage attempt, duration descending, task ID ascending):
   the median positions, the maximum and the slowest five fall out of one pass,
   because the winner count per stage attempt is known from pass 2.

### Synthetic data

The generator is seeded with 20261229. It produces 100 stages per million task
indices, or one hot stage. Its other features are:

- About 5% of stages have a failed first stage attempt covering 10% of the
  indices.
- 2% of tasks are retried after a failure, and 0.2% after a kill or an
  "other" end.
- 1% have a speculative copy. In half of those the copy wins and the original
  is killed, in 30% the original wins, in 10% both succeed, and in 10% both
  succeed at the same millisecond, which exercises the task-ID tie-break.
- 0.5% of task ends are exact duplicates and 0.02% are conflicting
  duplicates. Both are delivered 500 to 5,500 records later, so they cross
  run boundaries.
- 1 in 10,000 successes lack a launch time (untimed), and 1% of task ends lack
  Remote Bytes Read.
- 1 in 100,000 input values lie above 2^53.
- A 1,024-record shuffle window interleaves the arrival order.
- `flat=1` sets every duration to 1,000 ms, the worst case for ties.

The size `n` counts task indices. The number of task ends is about 1.04 × n.

## Measurement set-up

| Item | Value |
| --- | --- |
| Host | Apple M2, 8 cores, 24 GiB, internal SSD (APFS), macOS 27.2.1. The machine was shared with other jobs. |
| Compiler | Blood 0.0.26 (`#26b18274`), `blood build` default optimised native build with checked arithmetic on. |
| `bsqlite` | 0.1.0 from `anomalyco/blood` tag `v0.0.26`, commit `5e39bf1df33b` (upstream, not the fork). |
| Process | Every run under `nice`, one at a time. Peak RSS comes from `/usr/bin/time -l` (bytes on macOS). |
| Scratch | Option 3 counts its live run bytes exactly in-process. A 0.2 s `du` sampler gives the sampled high-water for all options. For SQLite, the database, journal, WAL and shared-memory file sizes are also read after the insert phase and after finalisation. |
| Repetitions | Three runs at 100k and 1M (the tables show the median), and one run at 5M and about 10M. |
| Times | Insert times include the generator. Generator-only cost is 5 ms at 100k, 53 to 59 ms at 1M, 297 to 339 ms at 5M and 480 ms at about 10M. |
| Load | The final campaign ran at a 1-minute load average of 2.8 to 6.6, except the 5M rows, which ran at 11.4 to 16.6. A first pass at load 20 to 34 is kept in `.out/results-first-pass.txt` (gitignored); its times were about 2 to 4 times longer, with the same ranking. |

## Results

### Correctness

Every completed run in the final campaign matched the oracle byte for byte:
56 runs across three options, two shapes and four sizes, the configuration
variants, and the flat-duration case. The runs that produced no report are the
deliberate limit cases, each of which exited 6:

- The in-memory table exits 6 at its 1.6M-record cap.
- Option 3 exits 6 at the 10,000,001st task end.
- Option 3 exits 6 when a 512 MiB scratch budget would be exceeded.

One earlier attempt at n = 9.6M also produced no reports, for two reasons:

- Its normal shape generated 10,007,352 task ends, which tripped the 10M
  check. That is correct behaviour, so the size was lowered to n = 9.5M.
- The first version of the SQLite tie handling refused stages with more than
  one page of equal durations. That is fixed, as described under issue 2
  below.

### Normal shape (100 stages per million)

| Option | Task ends | Insert (ms) | EOF finalise (ms) | Insert + finalise (s) | Peak RSS (MiB) | Scratch high-water |
| --- | --- | --- | --- | --- | --- | --- |
| 1 · In-memory, cap 1.6M | 104,834 | 6 | 37 | 0.04 | 16.2 | 0. |
| 3 · Spill runs, cap 262,144 | 104,834 | 8 | 46 | 0.05 | 36.8 | 0 (no runs). |
| 2 · SQLite (`bsqlite`) | 104,834 | 369 | 240 | 0.61 | 42.1 | 17.3 MB database. |
| 1 · In-memory | 1,041,236 | 68 | 1,123 | 1.19 | 137.9 | 0. |
| 3 · Spill runs | 1,041,236 | 380 | 554 | 0.93 | 96.6 | 138.4 MB (3 runs). |
| 2 · SQLite | 1,041,236 | 4,365 | 2,664 | 7.03 | 97.0 | 176.8 MB database. |
| 1 · In-memory | 5,214,805 | Exit 6 at cap | | | 197.9 at exit | 0. |
| 3 · Spill runs | 5,214,805 | 3,636 | 4,313 | 7.95 | 114.7 | 876.6 MB (19 runs). |
| 2 · SQLite | 5,214,805 | 29,868 | 17,349 | 47.2 | 98.7 | 891.4 MB database. |
| 1 · In-memory | 9,903,518 | Exit 6 at cap | | | 197.9 at exit | 0. |
| 3 · Spill runs | 9,903,518 | 3,576 | 5,067 | 8.64 | 135.4 | 1,694.5 MB (37 runs). |
| 2 · SQLite | 9,903,518 | 42,240 | 26,171 | 68.4 | 101.6 | 1,705.2 MB database. |

### Single hot stage

| Option | Task ends | Insert (ms) | EOF finalise (ms) | Insert + finalise (s) | Peak RSS (MiB) | Scratch high-water |
| --- | --- | --- | --- | --- | --- | --- |
| 1 · In-memory | 103,842 | 7 | 47 | 0.05 | 16.0 | 0. |
| 3 · Spill runs | 103,842 | 8 | 60 | 0.07 | 36.5 | 0. |
| 2 · SQLite | 103,842 | 368 | 283 | 0.65 | 37.1 | 14.1 MB database. |
| 1 · In-memory | 1,038,369 | 82 | 1,481 | 1.56 | 137.4 | 0. |
| 3 · Spill runs | 1,038,369 | 581 | 1,071 | 1.65 | 97.9 | 138.4 MB. |
| 2 · SQLite | 1,038,369 | 4,426 | 3,917 | 8.34 | 96.3 | 143.7 MB database. |
| 3 · Spill runs | 5,190,766 | 3,252 | 5,196 | 8.45 | 116.7 | 876.6 MB. |
| 2 · SQLite | 5,190,766 | 27,880 | 26,431 | 54.3 | 98.5 | 723.0 MB database. |
| 3 · Spill runs | 9,862,431 | 3,561 | 6,215 | 9.78 | 135.9 | 1,694.5 MB. |
| 2 · SQLite | 9,862,431 | 39,678 | 49,044 | 88.7 | 101.4 | 1,393.7 MB database. |

The in-memory table exits 6 at its cap in the hot shape too.

### Insert throughput

The figures below come from the 1M and about-10M normal rows, generator
included:

| Option | 1M | About 10M |
| --- | --- | --- |
| 1 · In-memory | 15.3 M task ends/s. | Cap reached. |
| 3 · Spill runs | 2.7 M/s (sort and write at each spill). | 2.8 M/s. |
| 2 · SQLite | 239 k/s. | 234 k/s. |

### Variants at 1M (normal shape)

The variants ran at a load of 2.8 to 3.8 and all matched the oracle:

| Variant | Insert (ms) | Finalise (ms) | Peak RSS (MiB) | Note |
| --- | --- | --- | --- | --- |
| SQLite, `journal_mode=WAL` | 4,828 | 2,536 | 95.4 | No gain over DELETE. |
| SQLite, `WITHOUT ROWID` primary key | 3,811 | 2,462 | 96.2 | About 10% faster than the rowid table with a `UNIQUE` index. |
| SQLite, 16 MiB page cache | 3,921 | 2,491 | 31.1 | RSS follows `cache_size`; time is unchanged at this size. |
| SQLite, 100,000 rows per transaction | 3,817 | 2,472 | 96.1 | |
| SQLite, 1,000 rows per transaction | 4,963 | 2,462 | 96.0 | |
| Spill runs, cap 65,536 (15 runs) | 185 | 257 | 36.3 | Fastest: small sorts stay in cache. Scratch is 173.0 MB. |
| Spill runs, cap 1,048,576 (no runs) | 80 | 900 | 372.8 | All in memory: shows the cost of large sorts and buffers. |
| In-memory, uncapped, 5.2M task ends | 322 | 4,774 | 679.4 | What an unbounded table costs: 2.7 times the RSS target. |
| SQLite, flat durations, hot stage | 3,762 | 2,623 | 99.2 | The worst case for ties is linear after the tie fix. |
| Spill runs, flat durations, hot stage | 314 | 307 | 96.3 | |

### Independent oracle

The Python oracle takes 0.5 s and 90 MiB at 100k, 5 s and 735 to 833 MiB at
1M, 33 to 36 s and 3.0 GiB at 5M, and 45 to 52 s and 4.7 to 5.8 GiB at about
10M. Its memory grows linearly, which is acceptable for an oracle and is the
reason an unbounded table is rejected for the product.

## Time and space complexity

In this section, n is the number of task ends pushed, w the number of winners
(w ≤ n), c the buffer cap in records, and k = ⌈n / c⌉ the number of runs.

### Option 1: in-memory compact typed table

- **Insert:** O(1) per task end into a table preallocated to the cap (virtual
  memory; RSS grows with n).
- **Finalisation:** three stable in-place sorts, O(n log n), plus three linear
  passes. The sort uses a u32 index plane of 4 bytes per record.
- **Space:** 128 bytes per task end plus 4 bytes per record during each sort.
  There is no scratch. 1M task ends fit in 138 MiB. A 256 MiB budget caps the
  table near 1.6 to 1.9M task ends, so 10M would need about 1.3 GB.
- **Verdict:** bounded only by its hard cap, which is far below the 10M
  product limit.

### Option 2: SQLite through `bsqlite`

- **Insert:** O(log n) per task end: an `INSERT OR IGNORE` into the attempt
  table with its unique (stage attempt, task ID) key, plus for each timed
  success an upsert into the winner table keyed by (stage attempt, task index).
  A refused insert reads the stored row back to compare projections.
- **Finalisation:** an index build on `winner(stage, ndur, task)`,
  O(w log w), then a grouped count and a paged ordered scan. Each page costs
  O(log w + P), with page size P = 16,384, so the scan is O(w log w) in total.
- **Memory:** O(page cache + one page of results), independent of n. Measured
  at 96 to 102 MiB with a 64 MiB cache, and 31 MiB with a 16 MiB cache.
- **Scratch:** O(n), measured at 172 bytes per task end for the database.
  The rollback journal stays small because each transaction mostly appends.

### Option 3: sorted spill runs and a k-way merge

- **Insert:** O(1) amortised per task end, plus O(log c) amortised for
  sorting each full buffer.
- **Finalisation:** three merges. The spike scans the k run heads linearly,
  so each merge is O(n k). A binary heap would make it O(n log k). Each later
  order is re-sorted in runs of at most c. Total: O(n log c + n k) as built,
  O(n log n) with a heap.
- **Memory:** O(c + k × 1 MiB read blocks), independent of n. At most two
  128-byte buffers of c records are live, one being merged and one filling.
  Measured at 97 to 136 MiB with c = 262,144 (33.5 MB per buffer).
- **Scratch:** O(n). Identity runs take 128 bytes per task end and later runs
  48 bytes per timed success and per winner. Identity runs coexist with the
  winner-order runs until the identity merge ends, which gives the measured
  high-water of 171 bytes per task end. Total bytes written are 217 per task
  end.

## bsqlite issues found

1. **Ordered queries are materialised and capped at 128 MiB.** A prepared
   `SELECT stage, ndur, task FROM winner ORDER BY stage, ndur, task` over about
   1M rows fails with `ResourceLimit` ("query exceeds resource limit"), even
   when an index supplies the order. The cap is `MAX_RETAINED = 134_217_728`
   in `pkg/bsqlite/query/results.blood`. `Statement.step` does not stream large
   ordered results, so any whole-table scan must be paged.
2. **A compound keyset predicate is not used to seek the index.** The
   predicate was `stage = ?1 AND ndur >= ?2 AND (ndur > ?2 OR task > ?3)
   ORDER BY ndur, task LIMIT ?4`. Each page rescanned the stage attempt, which
   made finalisation quadratic: 433.6 s for 1M winners in one hot stage. Paging
   by `ndur >= ?` alone, skipping the boundary rows already ranked, and draining
   ties of one duration with `ndur = ? AND task > ?` makes it linear: 3.9 s at
   1M, and correct for 9.8M winners, including the case where every duration is
   equal.
3. **There is no in-engine size cap.** `journal_mode` accepts only `delete`
   and `wal`, `temp_store=memory` is refused, and `max_page_count` is not
   implemented. Bloodpipe could therefore enforce its 4 GiB scratch budget only
   by polling file sizes after the fact.
4. **Integers are signed 64-bit only.** Values above 2^63 − 1 cannot be
   stored. That is acceptable for Spark, whose counters are Java longs, but it
   is a narrower domain than the u64 projection.
5. **The fork is not needed.** The expression-index fix on
   `joneslloyd/blood@bsqlite-expression-index` and the correlated `EXISTS`
   gap do not matter here. The schema stores the negated duration as a column
   rather than indexing an expression, and no query uses `EXISTS`. Upstream
   `v0.0.26` passed every correctness check.

## Blood traps hit

- A generic helper `fn io<T>(r: Result<T, IoError>)` is refused for a linear
  `T` such as `std.os.Fd` (`type_argument`). Use `catch { _ => fail ... }` at
  each call instead.
- `let src = m.srcs[i]` holds a view, so a later `m.srcs[i].blk.clear()` is
  refused as `live_view`. Read scalars into locals first.
- A struct field default must be a closed literal: `budget: u64 = 4 << 30`
  is refused (`field_default`). Write `4_294_967_296`.
- `try` wraps exactly one failure type. A function that fails with both
  `bsqlite.Error` and `StoreError` cannot be wrapped, so the SQLite path maps
  everything to `bsqlite.Error`.
- `bsqlite.Statement` and `bsqlite.Database` are `linear`. Every `?` after a
  `prepare` would leak the statement (`linear_not_consumed`), so each
  statement gets its own helper that prepares, runs the body under `try`,
  finishes, and then propagates. A `_ =>` arm over `StatementEnd`, which can
  carry a linear `WrongOwner(Statement)`, is refused; name every arm.
- `std.test.TempDir` has a private `path` field and is linear: call
  `t.path()`, and consume it with `defer std.r#test.TempDir.close_quiet(move t)`.
- An `if` with bare integer literals inside string interpolation is an
  `untyped_literal`.
- Lint advises against `@derive(Copy)` on the 128-byte `Attempt` and the
  328-byte `StageSum` (`large_copy_struct`). The spike keeps `Copy` for
  simplicity; production code should make them move-only.
- Not a Blood trap but a harness one: zsh does not word-split an unquoted
  `$var`, so `mode=$m` with `m="mem cap=..."` becomes one argument.

## Limitations

- **Spike shortcuts:**
  - Run files are reopened for every 1 MiB block rather than holding a
    descriptor per run. The directory is private and owner-only, but
    production code should keep descriptors in a linear `Vec<std.os.Fd>`.
  - Metric sums use checked `u64`. ADR 0002 chose `uint.U128` accumulators,
    and the product should follow it.
- **Out of scope:** cleanup on signals, disk-full mapping to
  `RESOURCE_LIMIT`, and Linux x86-64 measurements.
- **Measurement method:** this is a store benchmark with an in-process
  generator, so parse and I/O costs are excluded. Ten warm repetitions per
  brief section 14 were not run on this shared host. The `du` sampler can miss
  short peaks; the option 3 figure is exact.

## Reproduce

```sh
export PATH="$HOME/.blood/bin:$PATH"
cd spikes/store
blood test
blood build -o .out/store_spike
./campaign.sh 100000 1000000 5000000 9500000   # appends to .out/results.txt
```
