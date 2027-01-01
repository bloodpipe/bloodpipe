# Pipeline spike: memory when one thread frees what another allocated

Slice 014 (ADR 0012 item 4). Blood's allocator never returns freed memory to
the system (`docs/blood-upstream.md`). If a block freed on one thread were
never reused by another, a pipeline whose workers allocate decoded events and
whose calling thread frees them would grow with the total churn, not with
what is in flight. This spike checks that before the design depends on it.

## Method

`main.blood`: the calling thread copies 1,024 lines (200 to 2,000 bytes each,
about 1.1 MiB) into one buffer per batch, as ADR 0012 item 3 does; `W` worker
tasks each take a batch and "decode" every line into an event of about 60
small strings and a vector; the calling thread takes results back in batch
order, reads every event, and frees it. At most `2W` batches are in flight.

Modes: `s` one thread; `c` the calling thread frees each result; `r` it sends
each result back to a worker, which frees it; `p` each worker frees its own
results (no value crosses a thread after decoding). Blood 0.0.26, release
build, macOS arm64 (4 performance and 4 efficiency cores), `nice -n 10`, peak
physical footprint from `/usr/bin/time -l`, 1 January 2027.

## Results

| Mode | Workers | Batches | Wall (s) | Peak footprint (MiB) |
| --- | --- | --- | --- | --- |
| `s` | 0 | 3,200 | 3.08 | 8.0 |
| `c` | 1 | 3,200 | 2.70 | 14.4 |
| `c` | 2 | 3,200 | 2.20 | 36.9 |
| `c` | 4 | 3,200 | 1.81 | 46.2 |
| `c` | 4 | 12,800 | 7.51 | 47.9 |
| `r` | 4 | 3,200 | 1.87 | 54.1 |
| `r` | 4 | 12,800 | 8.57 | 53.8 |
| `p` | 4 | 3,200 | 2.20 | 42.7 |

An earlier version, whose calling thread built 1,024 separate line vectors
per batch, gave 35.8, 36.1, 38.3 and 42.3 MiB at 200, 800, 3,200 and 12,800
batches with 4 workers.

## Findings

1. **Memory stays bounded when the calling thread frees what workers
   allocated.** Four times the churn (3,200 to 12,800 batches, about 14 GiB
   of line bytes decoded) adds 1.7 MiB. The footprint follows what is in
   flight (`2W` batches and their results, and one free list per thread),
   not the total. ADR 0012's design stands as written: the calling thread
   frees each result after applying it.
2. **Sending results back to a worker to free them costs more memory**
   (about 54 MiB against 47 to 48) and is no faster, so the design does not
   recycle results.
3. **The fixed cost per worker is a few MiB to about 10 MiB** of free lists
   and buffers here. ADR 0012's estimate of well under 100 MiB at 4 workers
   holds for this shape; the real figure is measured on n100k and at every
   ceiling (slice 014's memory tasks).
4. **Scaling was not measured.** The host's load average was 21 during these
   runs (other agents), so the wall times say nothing about the allocator's
   parallel cost. The slice measures scaling on the real replay.
