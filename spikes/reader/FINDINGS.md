# T02 findings: bounded reader and exact numbers

This spike answers brief section 9, M0 item 2: can Blood 0.0.26 safely provide
a bounded UTF-8 line reader, a projection parser for Spark listener JSON, exact
numbers with checked arithmetic, and stable serialisation? It can. Every item
below passed under the pinned compiler, with one stated gap per item where one
exists.

## Environment

The measurements and tests ran on this set-up:

| Item | Value |
| --- | --- |
| Compiler | `blood 0.0.26 (#26b18274, store vintage #33f2e756)`. |
| Package | `uint 0.1.0`, commit `5e39bf1df33b`, `blake3:f8a460d1…c83e`, from the Blood repository at tag `v0.0.26` (see `package.lock`). |
| Host | Apple M2, 24 GiB RAM, macOS 27.2.1 (26B131), arm64. |
| C toolchain | Apple clang 21.0.0. |
| Load | Shared machine, every run under `nice`. Treat timings as indicative. |
| Linux x86-64 | Not measured in this spike. |

## How to reproduce

From `spikes/reader/`:

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood test                      # 46 tests, dev build
blood test --release            # the same 46 tests at -O3
blood test -k 'random chunkings' --seeds 1000
blood check && blood lint       # both clean
blood build -o .out/spike_reader
.out/spike_reader scan FILE [CHUNK_BYTES]
.out/spike_reader overflow      # default arithmetic, u64 max + 1
.out/spike_reader wrap          # the same under @overflow(wrap)
```

The 3 GiB test file came from `head -c … /dev/zero | tr '\0' 'a'` inside a
JSON string, framed by valid records. Generated files live in `.out/`, which is
gitignored, and the multi-GiB ones were deleted after measurement.

## Verdict per item

### 1. Bounded UTF-8 line reader: works

`lines.blood` holds `LineReader`, a push-driven reader. The caller feeds chunks
of any size and gets one callback per finished line, so the reader never owns
I/O and the same code serves plain files and a future Zstandard decoder.

- LF and CRLF are both terminators; one CR before LF is dropped, and a mid-line
  CR stays.
- Whitespace-only lines (space, tab, CR) are skipped, counted, and still
  advance the line number.
- A final line without LF is reported by `finish`.
- A UTF-8 BOM is stripped only at byte 0 of the segment, including when chunk
  boundaries split it. A partial BOM is line content. A BOM at the start of a
  later line stays content, and JSON parsing then rejects it.
- The ceiling is exact: a body of 16 MiB passes, and 16 MiB + 1 is oversized.
  The buffer holds at most `max + 1` bytes, the extra byte being a possible CR.
  Once a line passes the ceiling, the reader stops copying, counts the
  remaining bytes, and finds the next LF with `std.bytes.find_byte`. It never
  buffers the line whole.
- Oversized lines and invalid UTF-8 are reported with the one-based,
  segment-relative line number and the byte offset of the line start. Invalid
  UTF-8 is detected with `std.bytes.validate_utf8` and never coerced.
- **Gap:** UTF-8 is not validated inside an oversized line, because the line
  is discarded and already reported. If the product must distinguish "oversized
  and invalid" from "oversized", add an incremental validator to the discard
  path.

`std.io.FdLineReader` does not meet the requirement: on `TooLong` it "fails the
reader closed" and every later call fails without I/O. The brief needs
discard-and-continue, so the reader is our own (165 lines).

#### Memory and throughput

These figures come from `/usr/bin/time -l` on the release build:

| Input | Chunk | Wall time | Peak footprint | Max RSS |
| --- | --- | --- | --- | --- |
| 3,238,003,795 bytes: 5 lines, one of 3,221,225,515 bytes and one legal line just under 16 MiB. | 1 MiB | 2.74 s | 19,038,592 B | 19,775,488 B |
| The first 16,777,534 bytes of the same file: the legal 16 MiB line alone. | 1 MiB | 0.02 s | 18,989,440 B | 19,824,640 B |
| A 274-byte mixed file. | 1 MiB | 0.01 s | 1,261,952 B | 2,080,768 B |
| 1,221,000,000 bytes: 1.5 million 813-byte TaskEnd records. | 1 MiB | 6.42 s | 2,228,608 B | not recorded |

Peak memory on the 3 GiB line is the same as on a single legal 16 MiB line: the
footprint is the ceiling plus the chunk, not the input. The record run is about
190 MB/s, or 234,000 projected records per second, on one core.

The buffer strategy was measured three ways on the 3 GiB file:

| Strategy | Line buffer capacity | Peak footprint |
| --- | --- | --- |
| `Bytes.push_bytes` with std growth. | 24,379,392 B (1.45 × the ceiling). | 41,042,352 B with 64 KiB chunks. |
| `Bytes.reserve` capped at the ceiling. | 24,379,392 B: `reserve` still applies std's growth policy. | 39,535,000 B with 1 MiB chunks. |
| Exact `with_capacity` regrowth with a copy. | 16,777,217 B. | 48,578,992 B: old and new blocks overlap during the copy. |
| **Chosen:** one `with_capacity(max + 1)` block at construction, never regrown. | 16,777,217 B. | 19,038,592 B. |

The chosen block costs nothing for short-line logs, because untouched pages are
not resident (1.26 MB footprint on the small file).

### 2. Projection parser: works, on `std.json.Pull`

`project.blood` projects one line onto the approved keys of brief sections 10
and 11 with one pass of `std.json.Pull`:

- Keys are matched with `std.json.key_eq` on the raw key, which decodes escapes
  without allocating. `"\u0045vent"` matches `Event`.
- The parser takes approved keys only inside their correct parent. Examples are
  `Stage Info`.`Stage ID`, `Task Info`.`Launch Time`, and
  `Task Metrics`.`Shuffle Read Metrics`.`Remote Bytes Read`. A `Stage ID`
  inside `Task Info` is ignored.
- Field order is irrelevant, including `Event` last.
- Unknown keys, nested objects and arrays are skipped with
  `Pull.skip_value`, which validates them fully and allocates nothing.
- Duplicate approved keys are refused at every level, including a duplicate
  spelled with an escape. Unknown keys may repeat, because they are never read.
- Nesting is limited to 128 levels, counting the record itself. A record
  with 127 nested arrays under the root object passes; 128 fails; 100,000 fails
  safely without stack growth.
- Strings are validated as UTF-8. Lone surrogate escapes are refused by
  creating the parser with `Surrogates.Reject`; the default, `Replace`, would
  coerce them to U+FFFD.
- Event names and end reasons map to enums. No input text is kept: the
  `Failure Reason` string is reduced to a presence flag, and errors name a key
  identity, never a value.
- `null` for an approved object (for example `"Task Metrics":null`) means
  absent. `null` for a number is refused as a wrong type.
- Trailing data after the record, arrays at the top level, and a missing
  `Event` are refused.
- **Allocation:** the projection runs 100 times inside a function marked
  `@budget(max_heap_allocs: 0)`, and `std.perf.heap_allocs()` does not move. A
  control test confirmed that the budget traps on a real allocation.
- **Gap:** the projection covers the TaskEnd, stage and application fields
  needed for section 12. `Job Result`.`Result`, `Stage IDs` (an array),
  `Spark Version`, and `App ID` are not projected yet. `App ID` needs a bounded,
  owned copy for identity; that is a product decision for slice 001, not a
  feasibility risk.

#### std.json verdict

These properties of `std.json` were pinned by tests in
`std_json_probe_tests.blood`:

| API | Lazy or streaming | Integers above 2^53 | Duplicate keys | Verdict |
| --- | --- | --- | --- | --- |
| `std.json.Pull` | Yes: in-place pull parser, zero heap allocations for skip, raw reads, numbers and keys. | `read_u64` is exact to `u64` max and refuses negatives, `-0`, fractions, exponents and overflow. | Yielded in source order; the caller detects them. | **Use.** |
| `std.json.Cursor` | Lazy, but rescans each child. | `as_u64` exact. | Not detected. | Not needed. |
| `std.json.Value` and `Doc` | No: builds a whole tree. | Exact, because numbers keep their text. | Kept silently; `get_view` answers the **last** one. | Reject for projection. |
| `std.json.decode<T>` | No: whole document. | Exact for `u64`; overflow refused. | Not detected. | Reject for projection. |

**Recommendation: `std.json.Pull`, not a hand-rolled tokenizer.** Nothing in
`std.json` rounds through `f64` for integer reads. Write only the policy on top
of it: key matching, duplicate detection, number classification, and the depth
budget (which is `std.json.MAX_DEPTH`, 128). The spike reads numbers through
`Pull.read_raw` and its own `parse_counter`, so a refusal names its reason
(negative, fraction, exponent, out of range). `Pull.read_u64` gives the same
accept and refuse decisions without the reason.

### 3. Exact numbers: works, with the `uint` package

- Counters parse exactly up to 18,446,744,073,709,551,615. The values
  9,007,199,254,740,993 (2^53 + 1) and `u64` max round-trip through parse,
  projection and output.
- Refused, never coerced: `-1`, `-0`, `1.5`, `1.0`, `1e3`, `1E+3`, `01`,
  18,446,744,073,709,551,616, and a 23-digit value. Each refusal carries the
  key and the reason.
- Blood 0.0.26 has **no `u128` primitive**. Accumulators use `uint.U128` behind
  a small `Sum` type with checked addition. Two additions of `u64` max give
  36,893,488,147,419,103,230 exactly, and overflow of the 128-bit accumulator is
  reported, not wrapped.
- Subtractions use `std.u64.checked_sub`. An end before its start fails instead
  of clamping to zero.

#### Default overflow behaviour

This table shows what `u64` max + 1 does with default arithmetic:

| Build | Default `+` | Under `@overflow(wrap)` |
| --- | --- | --- |
| `blood build --dev` | Trap `integer_overflow`, backtrace, **exit 101**. | `0`, exit 0. |
| `blood build` (release) | Trap `integer_overflow`, backtrace, **exit 101**. | `0`, exit 0. |

Overflow is never silent unless code opts into wrapping. Exit 101 is not the
brief's exit 6, so the product must use explicit checked operations (`Sum`,
`checked_add`, `checked_sub`) and map `ArithOverflow` to exit 6. The default
trap is a safety net, not the contract.

### 4. Serialisation: works

`emit.blood` holds `JsonOut`, a compact writer. Field order is the order of the
calls, so it is fixed by code. Durations and bytes go out as exact base-10
strings, counts as bare integers, and nothing passes through a float. String
escaping uses `std.json.push_str_with` with `escape_del`, so ESC becomes
`\u001b` and DEL becomes `\u007f`.

- Ratios and percentages use integer arithmetic in 128 bits:
  `floor((200 × num + den) / (2 × den))`, then two decimal places. This gives
  8000/1000 = "8.00", 3000/12000 as a percentage = "25.00", 1/8 = "0.13",
  2/3 = "0.67", and 1/200 = "0.01".
- An even-count median is kept as twice its value, so a half millisecond is
  exact: 2001/2 = "1000.5".
- An end-to-end test runs vector B from brief section 12 through the reader,
  the projection and a throwaway reduction. It produces these hand-checked
  bytes: `runtime_ms` "12000", stage `duration_ms` "9000", median "1000", max
  "8000", ratio "8.00", `executor_run_ms` "15000", `shuffle_read_bytes` "800",
  and `disk_spill_bytes` "4096".

### 5. Chunk-boundary properties (brief V02): pass

`split_tests.blood` uses a ten-line, 820-byte corpus. It covers a BOM, CRLF, blank lines,
escapes, a multi-byte character, unknown nested fields, invalid UTF-8, an
oversized line, a duplicate key, a negative number, and a final record without
LF. Splitting it gives outcomes and provenance (line number and offset)
identical to the unsplit run in each of these cases:

- Every single split point (all 821 positions, 0 to 820).
- Every pair of split points in the first 200 bytes (20,100 pairs).
- One-byte chunks.
- Random chunkings drawn from `std.Tape`: the default 8 seeds, plus 1,000 seeds
  in a separate run.

## Blood traps hit

These are the exact errors and surprises, in the order met:

1. No `u128`: `unbound_name: u128`. A literal above `u64` max is a load error,
   `syntax_error: decimal magnitude out of range`. Use `uint.U128`.
2. `fail_msg` is not bare: `unbound_name: fail_msg is not bound; did you mean
   std.test.fail_msg`. Also, `let … else { std.test.fail_msg(..) }` is refused
   with `let_else_falls_through`; end the block in `return` or `fail`.
3. `Bytes.capacity()` does not exist (`dot_call`); it is `.cap()`. A fixed
   array `[u8; 1]` has no `.view_of()`; range-index it instead.
4. `std.bytes.validate_utf8(x) is .Err(..)` is refused with
   `unhandled_failure`; write `(try std.bytes.validate_utf8(x)) is .Err(..)`.
5. `validate_utf8` reports `Malformed { at }` at the first byte that cannot
   continue a sequence, not at the sequence start: `ab C3 28` gives `at: 3`.
6. `??` applies to a failing call or an `Option`, not to a `Result` value:
   `type_mismatch: ?? needs an Option-shaped enum`.
7. `try` wraps exactly one failure type. For two, write
   `let r: Option<T> = try f()`.
8. A `try { … }` block's type can stay open: `type_mismatch: found ?2`.
   Annotate it, for example `Result<u8, std.sys.IoError>`.
9. `Vec.append_copy` takes a `Vec`, not a slice; build byte strings with
   `std.bytes.Bytes.push_bytes`.
10. A `Copy` enum cannot hold a non-`Copy` struct (`invalid_copy`), and lint
    flags `Copy` structs over 64 bytes (`large_copy_struct`).
11. `std.sys.Fs.read_some` reserves `std.sys.READ_SPARE` itself, ignoring the
    caller's capacity: a 7-byte request read 274 bytes into a 7,168-byte block.
    Use `std.sys.Fs.read_some_max(fd, buf, max)` for a strict chunk size.
12. `Bytes.reserve` cannot pin an exact capacity; std's growth policy took a
    16 MiB + 1 request to 24,379,392 bytes. `Bytes.with_capacity(n)` is exact.
13. `std.io.FdLineReader` fails closed on an over-long line (see item 1).
14. `std.json.Pull` defaults to `Surrogates.Replace`, which coerces lone
    surrogates; use `Pull.with_surrogates(src, .Reject)`.
15. `std.json.Value` keeps duplicate keys silently, and `get_view` returns the
    last one.
16. `blood lint` raises `unwired_export` for public functions only tests reach.
    The spike wires them into `scan` or makes them `priv`.
17. Default overflow traps exit 101 (see item 3).

## Recommendation

Proceed with Blood for the reader, the projection, the numbers and the
serialiser. Use `std.json.Pull` with `Surrogates.Reject`, our own
`LineReader`, the `uint` package for 128-bit accumulators, and explicit checked
arithmetic mapped to exit 6. Carry the two gaps into slice 001: projecting the
remaining identity fields with bounded copies, and deciding whether invalid
UTF-8 inside an oversized line needs its own code. Linux x86-64 numbers still
need to be taken once T01's CI exists.
