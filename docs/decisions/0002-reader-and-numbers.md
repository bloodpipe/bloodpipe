# 0002: Bounded reader, JSON projection and exact numbers

- **Status:** proposed (draft from task T02; the M0 close-out accepts or amends it).
- **Date:** 2026-12-29.
- **Brief:** section 9, M0 item 2; sections 10, 11 and 13; verification row V02.
- **Evidence:** [`spikes/reader/FINDINGS.md`](../../spikes/reader/FINDINGS.md) and the 46 tests beside it.

## Context

Bloodpipe reads untrusted Spark event logs that can be many gigabytes long and
can hold single lines of any length. The brief requires the following:

- A bounded UTF-8 line reader with a 16 MiB decoded line ceiling, which
  discards oversized lines incrementally.
- A projection of approved keys only, independent of field order, with a
  nesting limit of 128 and duplicate required keys refused.
- Exact non-negative 64-bit inputs, wider checked accumulators, and overflow
  mapped to exit 6.
- Stable, whitespace-free JSON with exact base-10 strings and ratios rounded
  half away from zero to two places.

Blood 0.0.26 is new and pre-alpha. The question was whether its standard
library and pinned packages can meet these requirements without lossy numeric
conversion or unbounded allocation.

## Decision

1. **Line reader:** use our own push-driven `LineReader`. It takes chunks of
   any size from any source, reserves one `max_line + 1` block at construction,
   and discards oversized lines with `std.bytes.find_byte` while counting their
   length. Do not use `std.io.FdLineReader`: it fails closed after one
   over-long line.
2. **Chunked input:** read with `std.sys.Fs.read_some_max(fd, buf, chunk)`,
   1 MiB by default. Do not use `read_some`, which sizes the read itself.
3. **JSON:** project with `std.json.Pull`, created with
   `Surrogates.Reject`. Do not hand-roll a tokenizer. Do not use
   `std.json.Value`, `Doc` or `decode<T>` on input records: they build whole
   trees and accept duplicate keys silently. Bloodpipe supplies only the
   policy: key matching with `std.json.key_eq`, per-object duplicate bitmasks,
   number classification from `Pull.read_raw`, and enums in place of input
   text.
4. **Numbers:** parse counters as exact `u64` and refuse negatives, `-0`,
   fractions, exponents and overflow with a named reason. Accumulate in
   `uint.U128` (package `uint` 0.1.0, locked to Blood `v0.0.26`, commit
   `5e39bf1df33b`). Subtract only with `std.u64.checked_sub`. Map every
   `ArithOverflow` to exit 6.
5. **Overflow default:** keep Blood's default checked arithmetic, which traps
   `integer_overflow` with exit 101 in both dev and release builds, as a safety
   net. Never use `@overflow(wrap)` on metric paths.
6. **Serialisation:** use a small compact writer whose field order is fixed by
   code. Exact values go out as base-10 strings and counts as bare integers.
   Ratios use integer arithmetic only, and medians are held as twice their
   value so half milliseconds stay exact.

## Evidence

These results were measured on an Apple M2 with macOS 27.2.1 and Blood
0.0.26, under `nice` on a shared machine:

| Check | Result |
| --- | --- |
| A 3.24 GB file with one 3 GiB line and one legal 16 MiB line, 1 MiB chunks. | 19.0 MB peak footprint; oversized line reported as line 3 at byte 16,777,534; other 4 records projected. |
| The legal 16 MiB line alone. | 19.0 MB peak footprint: the ceiling, not the input, sets memory. |
| 1.22 GB of 1.5 million TaskEnd records. | 6.42 s (about 190 MB/s), 2.2 MB peak footprint. |
| Projection allocation. | Zero heap allocations under `@budget(max_heap_allocs: 0)`. |
| Integers above 2^53. | 2^53 + 1 and `u64` max exact through parse, sum and output; 2^64 refused. |
| Chunk boundaries (V02). | Identical outcomes and provenance for all 821 single splits, 20,100 split pairs, one-byte chunks and 1,008 random chunkings. |
| Vector B (section 12). | Hand-checked bytes: 12000, 9000, 1000, 8000, "8.00", 15000, 800, 4096. |
| Overflow by default. | `integer_overflow` trap, exit 101, in dev and release builds. |

## Consequences

- One dependency outside `std` is added: `uint`. It is pure Blood from the same
  repository and tag as the compiler, so it adds no native linkage. It must
  move in step with the toolchain pin.
- Peak reader memory is about the line ceiling plus one chunk. Raising the
  ceiling raises the floor for every log containing a long line, but short-line
  logs stay small because untouched pages are not resident.
- Bloodpipe owns its duplicate-key and number-reason policy, so it needs its own
  tests, but std's parser carries the RFC 8259, UTF-8, escape and depth
  validation.
- The default overflow trap exits 101, not 6. Code review and tests must check
  that every metric addition and subtraction uses the checked helpers.
- Two items move to slice 001:
  - Bounded owned copies for identity strings (`App ID`, `Spark Version`) and the
    `Stage IDs` array.
  - Deciding whether invalid UTF-8 inside an already oversized line needs its
    own warning code.
- Linux x86-64 measurements are still outstanding and follow T01's CI.
