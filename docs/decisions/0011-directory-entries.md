# 0011: The directory-entry ceiling and the per-input scope of slice 002's ceilings

- **Status:** proposed (slice 002 task T073); the ceiling stays provisional
  until a measurement on a quiet reference host replaces the one below.
- **Date:** 2026-12-31.
- **Constitution:** principle V ("Changing a ceiling is a recorded decision
  under `docs/decisions/` with measurements").
- **Brief:** section 13 (ceilings, including 10,000 segments per
  application), section 14 (the measurement rules).
- **Feature:** `specs/002-rolling-and-compressed/` (spec LIM-04, LIM-05,
  INV-11; `data-model.md` `Limits.max_directory_entries`; plan inconsistency
  10).

## Context

Section 13 caps segments at 10,000 per application but names no ceiling on
the entries of a directory. A rolling directory holds more than its event
files: Spark's local file system writes a hidden `.crc` sidecar beside each
file, so a set at the segment ceiling lists about 20,000 entries, and a
directory can hold any number of hidden or unrelated entries. Bloodpipe lists
and stats every entry before it classifies any (spec INV-03), so the entry
count bounds the listing's memory and time. Slice 002 set
`Limits.max_directory_entries` at 32,768, provisionally.

## Measurements

Taken on 31 December 2026 by `tests/limits/measure_inventory.py`, whose raw
output is `eval/results/002-inventory.json`. Each case is one first run and
ten warm runs of `bloodpipe analyse --json`, with the output checked against
the reference reducer before any timing is kept; peak resident memory is the
child's own, from `wait4`.

| Case | Entries | First run | Warm median (range) | Warm peak memory, median (range) |
| --- | --- | --- | --- | --- |
| 10,000 one-line segments and 10,000 hidden sidecars | 20,001 | 4.60 s | 2.32 s (2.04 to 3.02 s) | 11.5 MiB (10.7 to 12.6 MiB) |
| 2 segments, the status file and 32,765 hidden entries | 32,768 | 0.27 s | 0.33 s (0.24 to 0.53 s) | 11.2 MiB (10.5 to 12.8 MiB) |

The host was an Apple M2 (8 cores, 24 GiB, macOS 27.2.1, local SSD) with
Blood 0.0.26 and a default `blood build`. It was **not** quiet: the load
average was 17.2 before and 19.2 after, from other work on the machine, and
the operating system's file cache was not dropped (that needs root), so the
first run is the first after writing the input. These figures bound the
cost; they are not a benchmark.

The first measurement found two quadratic steps, which were fixed before the
figures above were taken: the end-of-input relisting check (INV-09) searched
the earlier listing linearly for each entry (4.1 s at 32,768 entries), and
the read order mapped each read segment back to its entry by name. Both are
now linear or `n log n`. In the 10,000-segment case, 59% of samples are in
`openat` (each segment is opened once to confirm its codec and once to read
it) and 30% in `kevent64` (the signal watcher, polled once per stored chunk,
and a one-line segment is one chunk), so the remaining cost is system calls
per segment.

## Decision

1. `Limits.max_directory_entries` stays **32,768**, provisional. Listing and
   ordering at the ceiling costs about 0.3 s and 11 MiB, and a set at the
   segment ceiling with its sidecars (20,001 entries) fits under it with room
   for a status file and stray hidden files. A larger ceiling would admit no
   valid Spark set that 32,768 refuses, since 10,000 segments with sidecars
   need 20,002 entries at most.
2. For `api` and `serve`, `max_segments`, `max_directory_entries`,
   `max_codec_window_bytes` and `max_decoded_bytes` count **per input**, not
   over the whole catalogue as ADR 0009's count ceilings do. The reason is
   section 13: it sets segments and decoded bytes per application, and each
   input is one application attempt. ADR 0009's catalogue-wide ceilings
   (inputs, executors, store entities, held text) are unchanged and still
   bound the catalogue as a whole.

## Worst case for `serve`, measured at scale (001c tasks T046 and T048)

The worst catalogue LIM-05 allows is 10,000 inputs of 10,000 segments each:
100 million files. 001c task T046 (`tests/serve/measure_paths.py`,
1 January 2027, Apple M2, macOS 27.2.1, not a quiet host: load 2.7 before and
10.4 after) measured `serve` loading rolling sets of one-line segments, each
input its own application, one first run and two warm runs, then answering
`/applications` (every application listed, checked):

| Catalogue | Files | Peak footprint, MiB | Peak RSS, MiB | Scratch | Time to listen (rehearsal only) |
| --- | --- | --- | --- | --- | --- |
| 100 inputs of 1,000 segments | 100,100 | 22.8 (22.8 to 22.8) | 25.0 | 0 | 5.2 to 5.4 s |
| 10 inputs of 10,000 segments | 100,010 | 33.8 (32.9 to 36.3) | 36.1 (35.1 to 38.0) | 0 | 7.5 to 11.5 s |

Memory grows with the number of files the catalogue keeps (each
`LoadedLog.files` entry, for `/logs`): about 210 to 330 bytes per file, over
the process's fixed 2 to 3 MiB. By extrapolation, the worst case of 100
million files would have needed about 20 to 31 GiB, far past the 1.5 GiB
budget.

### The owner's decision (O3, 1 January 2027)

The brief's accepted change of 1 January 2027 holds `serve` to the same
1.5 GiB peak-footprint budget as `api` and adds a catalogue-wide ceiling,
`ShsLimits.max_loaded_files`, of 1,000,000 loaded files: every input's
`LoadedLog.files` counted over the whole catalogue, checked before each
insertion, ending the load with `RESOURCE_LIMIT`, exit 6, beyond it (001c
task T048; ADR 0009 records it with the other engine ceilings). LIM-05's
per-input ceilings are unchanged, but no catalogue can now reach the
100-million-file worst case: the largest loadable one holds 1,000,000 files,
for example 100 inputs at the segment ceiling's order of size.

Measured at its real value on 1 January 2027 (same host; `--warm 2`, one
first run and two warm runs; `tests/serve/measure_paths.py files-max
files-over`): 100 rolling sets of 9,999 segments and their status files,
exactly 1,000,000 files, load and answer `/applications` (100 applications)
with a peak physical footprint of 216.4 to 218.6 MiB (peak RSS 164.2 to
217.2 MiB) and no scratch, about 115 to 122 seconds to listen (rehearsal
only, not a performance figure); and one more single-file log, 1,000,001 files, ends the load with
`RESOURCE_LIMIT`, exit 6, no answer and no scratch left. The binary was built
from 001c's branch at `fa46d94` with its O3 and Linux changes (pushed
together to PR #4); the source is `tests/.out/measure-files.json`.
