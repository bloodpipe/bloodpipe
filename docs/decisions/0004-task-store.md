# 0004: Exact, bounded task store

- **Status:** accepted at the M0 close-out, 30 December 2026.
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
