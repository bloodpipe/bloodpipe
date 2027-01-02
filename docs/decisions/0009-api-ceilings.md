# 0009: Provisional ceilings for the History Server engine

- **Status:** accepted by the owner as provisional values, 30 December 2026
  (001b owner item O3). Measured by 001b task T087 on 31 December 2026 (see
  "Measurements"): every ceiling measured at its real value is within section
  13's 4 GiB scratch budget and the brief's 1.5 GiB `api` memory budget, so
  no value changes. The owner's decision of the same day set the task
  ceilings' target as the full 10 million within the 4 GiB scratch budget.
- **Date:** 2026-12-30.
- **Constitution:** 1.2.0, principle V ("Changing a ceiling is a recorded
  decision under `docs/decisions/` with measurements").
- **Brief:** section 13 (the provisional ceilings table, "to calibrate during
  M0 and M2", "No automatic fallback to unlimited memory"); the accepted change
  of 30 December 2026 adding `bloodpipe api` and `bloodpipe serve`.
- **Feature:** `specs/001b-api/` (research R8 and R9, `data-model.md`
  `ShsLimits`, spec API-09).

## Context

`api` and `serve` rebuild the History Server's store from a log. Section 13's
ceilings cover the reader, the decoded volume, jobs, stage attempts, task
attempts and scratch, and the engine reuses all of them through 001a's
`Limits`. The store has five kinds of growing structure that section 13 does
not name: executors, the other store entities, text held in memory, the
number of inputs in one catalogue, and the size of one stored record.
Principle V needs an explicit ceiling for each.

## Decision

The engine adds these ceilings in `ShsLimits`, beside section 13's. Each is
checked before insertion and gives `RESOURCE_LIMIT`, exit 6, at load, with no
body and no scratch left behind:

| Ceiling | Provisional value | What it bounds | Basis |
| --- | --- | --- | --- |
| `max_executors` | 100,000 | Executor IDs, block-manager-only ones included. | Section 13's job and stage-attempt count, 100,000. |
| `max_entities` | 10,000,000 | Every other store index entry: executor-stage summaries, RDDs and their partitions, SQL executions, miscellaneous processes, resource profiles and speculation summaries. | Section 13's task-attempt count, 10 million. |
| `max_resident_text_bytes` | 1,073,741,824 (1 GiB) | Text held by live entities and indexes: names, descriptions, properties, SQL plans, failure reasons and accumulable names. | A design value from 001b research R9, a quarter of section 13's 4 GiB scratch budget; section 13 has no memory ceiling to read it from. |
| `max_paths` | 10,000 | PATHs in one catalogue (`serve PATH...`). | Section 13's 10,000 segments, read per input. |
| `max_loaded_files` | 1,000,000 | Files the catalogue keeps for `/logs` (every input's `LoadedLog.files`), over the whole catalogue. | The owner's decision O3 of 1 January 2027 (brief, accepted change): `serve` held to the 1.5 GiB budget; ADR 0011 measured 210 to 330 bytes per file. Added by 001c task T048. |
| `max_record_bytes` | 67,108,864 (64 MiB) | One stored record: an RDD's partition list, a stage's `killedTasksSummary`, an executor's log map. | Section 13's 64 MiB decoder window. |

Section 13's own ceilings apply unchanged, with one rule for scope: every count
ceiling (section 13's and the five above) counts over the whole catalogue, all
PATHs together, because memory and scratch belong to the process. The input
size, decoded size, line, depth and archive ceilings stay per input, as 001a
defines them.

Two values in `ShsLimits` are not load ceilings and are not decided here:
`max_producer_working_bytes` (4 MiB) is derived from retention and
`max_executors`, so exceeding it is an internal defect; and the `retained_*`
values are the History Server's defaults, which shape answers and never cause
an error.

The binary uses the defaults. Tests lower them only through
`LoadOptions.limits`; no switch or environment variable changes a ceiling.

## How T087 measures them

001b task T087 (`tests/api/measure_scale.py`) measures each ceiling before the
acceptance run T089. Under the brief's accepted change of 31 December 2026
(main `15f46f7`), the 10M cases are untimed ceiling checks: the evidence here
is scratch bytes and peak memory, which machine load barely changes, and no
figure in this record is a performance claim (principle X).

- **Inputs:** logs from `tests/api/gen_large.py` (task T006), deterministic and
  synthetic, one for each ceiling at its real value and one a step past it:
  - section 13's task ceilings: 10 million task ends in one stage
    (`task-ends`), and 10 million task starts with no end (`task-starts`),
    which keeps every task running until the final flush;
  - section 13's job and stage-attempt ceilings: 100,000 of each;
  - `max_executors`: 100,000 executors, the driver included;
  - `max_entities`: 10 million miscellaneous processes, each a store entity
    that stays live;
  - `max_resident_text_bytes`: miscellaneous processes with 1,000-byte IDs,
    totalling just under 1 GiB of key text;
  - `max_record_bytes`: one cached RDD whose partition list makes its record
    just under 64 MiB, the partition count found by bisection.
- **`max_paths` through `serve`:** `api` takes one PATH, so 10,000 PATHs are
  loaded through `serve` (001c task T046, `tests/serve/measure_paths.py`): one
  one-application log per PATH from `tests/api/gen_large.py paths`; `serve`
  loads them, answers `/applications` (10,000 applications, checked) and is
  stopped with SIGTERM; 10,001 PATHs must end with `RESOURCE_LIMIT`, exit 6,
  before any is read.
- **Measures:** for each input at the ceiling, peak physical footprint (the
  "peak memory footprint" of `/usr/bin/time -l`, which counts compressed
  memory), peak resident memory (the child's `getrusage`) and the scratch
  directory's high-water mark (sampled every 50 ms) for one `api` request
  (`/applications`, which forces the whole load); for each input past the
  ceiling, that the run ends with `RESOURCE_LIMIT`, exit 6, no stdout byte
  and no scratch left behind (as 001b task T056 asserts). Wall time is
  recorded as rehearsal-only. Each ceiling gets a verdict against the brief's
  `api` memory budget (accepted change of 31 December 2026: at most 1.5 GiB
  of peak physical footprint at any one ceiling at its real value), taken
  over every run recorded for it, the past-ceiling run included.
- **Runs:** one first run and two warm runs per input: enough to show that
  scratch and memory are stable across runs. Task ends, task starts and the
  record ceiling ran alone; the other ceilings ran three at a time
  (`--jobs 3`), and any ceiling within 20% of the budget was measured again
  alone. Each row below says which.
- **Host:** the reference Apple Silicon Mac of brief section 14, with the host
  record and the commit measured. The Linux x86-64 host is not measured here:
  `docs/plan.md` adds a Linux CI job that rechecks every ceiling against
  memory and scratch. Scratch bytes come from the same record format on both,
  so only memory could differ.
- **Output:** `tests/.out/scale.md` and `scale.json`, copied below.

If a ceiling's peak memory or scratch at its real value breaks section 13's
4 GiB scratch budget, or the memory the host can give, the ceiling is lowered
in a new record before T089, and `docs/shs-compatibility.md` lists the new
value as a documented difference.

## Measurements

### Final figures

Host: Apple M2 (Darwin arm64), macOS 27.2.1, Python 3.15.3. Binary: built
from `a50097d` (001b-api), except `max_resident_text_bytes`, measured on the
text fix of `05dde53`. Request `/applications`; one first run and two warm
runs; figures are the median with the range over every run; MiB. Wall times
are rehearsal-only: the host's load average was 10 to 25.

| Ceiling | Input at the ceiling | Peak footprint | Peak RSS | Scratch | Run | Budget verdict (largest, margin) |
| --- | --- | --- | --- | --- | --- | --- |
| `max_task_ends` | 10,000,000 task ends | 27.4 (27.3 to 27.8) | 27.4 (26.6 to 28.7) | 1,273.9 | alone | pass (27.8; 1,508.2) |
| `max_task_starts` | 10,000,000 task starts, none ended | 816.2 (813.8 to 818.6) | 695.1 (583.7 to 806.6) | 656.0 | alone | pass (818.6; 717.4) |
| `max_executors` | 99,999 executors and the driver | 193.6 (193.0 to 194.0) | 195.2 (194.6 to 195.6) | 59.9 | jobs=3 | pass (194.0; 1,342.0) |
| `max_jobs` | 100,000 jobs | 216.5 (214.7 to 218.3) | 218.3 (216.5 to 220.1) | 2.1 | jobs=3 | pass (218.3; 1,317.7) |
| `max_stage_attempts` | 100,000 stages | 389.1 (386.7 to 389.9) | 391.1 (388.8 to 391.9) | 0.0 | jobs=3 | pass (389.9; 1,146.1) |
| `max_entities` | 9,999,990 processes | 1,045.6 (1,045.3 to 1,046.3) | 1,032.3 (1,027.8 to 1,036.9) | 1,229.1 | jobs=3 | pass (1,046.3; 489.7) |
| `max_resident_text_bytes` | 1,073,000 processes with 1,000-byte IDs | 1,166.1 (1,166.0 to 1,166.1) | 1,183.1 (1,183.0 to 1,183.1) | 1,147.1 | alone | pass (1,166.1; 369.9) |
| `max_record_bytes` | one RDD of 417,187 partitions (the largest that loads, to within 781) | 212.2 | 214.0 | 0.0 | alone | pass (212.5; 1,323.5) |
| `max_paths` (through `serve`) | 10,000 one-application logs, one per PATH | 229.0 (229.0 to 229.0) | 231.1 (231.1 to 231.1) | 7.9 | alone | pass (229.0; 1,307.0) |
| `max_loaded_files` (through `serve`) | 100 rolling sets of 9,999 segments and a status file: 1,000,000 files | 217.7 (216.4 to 218.6) | 208.5 (164.2 to 217.2) | 0.0 | alone | pass (218.6; 1,317.4) |

Past each ceiling (one step beyond each input above), every run ended with
`RESOURCE_LIMIT`, exit 6, no stdout byte and no scratch left behind.
`max_paths` and `max_loaded_files` were measured on 1 January 2027 by 001c
tasks T046 and T048 on the same host (macOS 27.2.1, load average 6.2 before
and 9.7 after), with the binary of 001c's branch at `fa46d94` plus its O3
and Linux changes, pushed together to PR #4; 10,001 PATHs ended with
`RESOURCE_LIMIT`, exit 6, no scratch left, before any PATH was read, and
1,000,001 files ended the load the same way. The budget is the brief's
1.5 GiB, which the owner's decision O3 applies to `serve`; the source is
`tests/.out/measure-files.json`. Every scratch figure is within section 13's 4 GiB, the largest
1,273.9 MiB. The source is `tests/.out/scale.md` and `scale.json`; the
concurrent run's first text figure is in `scale-run1.json`.

### Slice 014: the replay pipeline (1 January 2027)

Every ceiling measured again after slice 014 (ADR 0012) made the full-scope
load parse and decode on worker threads, as ADR 0012 item 4 requires. Host:
Apple M2 (Darwin arm64), macOS 27.2.1, on AC power (`pmset -g batt` at the
start and end), load average 4 to 6, no other measurement running. Binary:
the release build of `d7e04f9` (256 KiB batches, two per worker), at the
host's default of four workers. Request `/applications/APP/environment`
(full scope: since slice 014, `/applications` loads in listing scope and
would not replay the log); one first run and two warm runs with
`tests/api/measure_scale.py --warm 2 --jobs 1`; `serve`'s two ceilings with
`tests/serve/measure_paths.py --warm 2`. Peak physical footprint in MiB,
the median with the range over every run; every run at a ceiling exited 0
(143 for `serve`) and every run past one was refused with exit 6 and no
scratch left.

| Ceiling | Input at the ceiling | Peak footprint | Before (table above) | Budget verdict (largest, margin) |
| --- | --- | --- | --- | --- |
| `max_executors` | 99,999 executors and the driver | 195.0 (194.9 to 195.6) | 193.6 | pass (195.6; 1,340.4) |
| `max_jobs` | 100,000 jobs | 218.5 (218.3 to 219.7) | 216.5 | pass (219.7; 1,316.3) |
| `max_stage_attempts` | 100,000 stages | 419.8 (419.6 to 420.2) | 389.1 | pass (420.2; 1,115.8) |
| `max_task_starts` | 10,000,000 task starts, none ended | 620.7 (620.6 to 820.5) | 816.2 | pass (820.5; 715.5) |
| `max_task_ends` | 10,000,000 task ends | 21.6 (19.3 to 22.5) | 27.4 | pass (22.5; 1,513.5) |
| `max_entities` | 9,999,990 processes | 1,050.5 (1,047.8 to 1,052.3) | 1,045.6 | pass (1,052.3; 483.7) |
| `max_resident_text_bytes` | 1,073,000 processes with 1,000-byte IDs | 1,181.9 (1,176.6 to 1,187.1) | 1,166.1 | pass (1,187.1; 348.9) |
| `max_record_bytes` | one RDD of 417,187 partitions (the largest that loads, to within 781) | 216.0 (215.4 to 216.6) | 212.2 | pass (216.6; 1,319.4) |
| `max_paths` (through `serve`) | 10,000 one-application logs, one per PATH | 229.5 (229.5 to 229.5) | 229.0 | pass (229.5; 1,306.5) |
| `max_loaded_files` (through `serve`) | 100 rolling sets of 9,999 segments and a status file: 1,000,000 files | 217.5 (217.5 to 218.1) | 217.7 | pass (218.1; 1,317.9) |

The smallest margin is still `max_resident_text_bytes`, 348.9 MiB, above
the 307.2 MiB (20% of the budget) at which ADR 0012 item 4 would shrink the
batches in flight; the pipeline added at most about 31 MiB at any ceiling
(`max_stage_attempts`). No ceiling changes.

### What changed to meet the budget

The first measurements (31 December 2026, peak RSS only, which understates
memory once macOS compresses it) were far above research R8's design: task
starts 2,091 MiB, processes 4,699 MiB (3,694 to 5,109), 1,073,000 1,000-byte
IDs 5,471 MiB. Measured per entry at 1M, the causes were:

- **The allocator.** Blood 0.0.26's allocator keeps freed blocks for reuse
  by later allocations of similar size but does not return them to the OS,
  and `std.mem.trim_heap()` returned `false` in a release build on macOS.
  A buffer grown by doubling therefore peaks at about 2.2 times its final
  size: each freed block is smaller than the next one and is never reused.
  Large structures now live in chunks that are never reallocated
  (`shs/store/chunked.blood`), and hash tables are 64 shards that double
  independently, so a freed shard array is reused by its neighbours. This
  finding goes to the Blood maintainers through the owner.
- **Data structures.** The store index was a std `Map` of key to entry:
  300 bytes per entry with a 7-byte key; it is now packed 64-byte slots, the
  text keys in shared chunks, and sharded tables of slot numbers. Running
  tasks were a `Map` of a 56-byte slot: 152 bytes per task; they are now
  24 bytes per table slot, indexed shard by shard at the final flush. Each
  live job and stage held its completed task indices in a std `Set`, about
  40 bytes per index, twice per task: 79 bytes per task on the task-ends
  input, where retention already bounds the task index; they are now
  bitsets. RDD partitions are 40-byte records keyed by split index.
- **Copies.** A live-process map held each process again although only its
  first add time carries between events; `finish_store` cloned every key
  into the ordered lists; `TaskIndex.finish` copied every entry twice; the
  Scala map-order computation allocated 522 bytes per key over its run; the
  process list is now 16-byte record references sorted through the index's
  own text.
- **Text chunks.** A key longer than a sixteenth of the current text chunk
  got a chunk of its own, and only shared chunks grew the size, so 1,000-byte
  keys each became an allocation: 1,625.4 MiB at `max_resident_text_bytes`
  in the concurrent run, 89.4 MiB over the budget. Only keys over 64 KiB now
  get their own chunk, and the same input measures 1,166.1 MiB alone.
- **Time.** RDD block updates found their partition by scanning every
  partition, so 100,000 partitions took 30 s; a lookup by split index takes
  1.1 s for the same answer bytes.

After the fixes, memory on the task-ends input no longer grows with the
number of tasks: retention keeps at most 100,000 tasks per stage in the
index, and 10 million completed indices are 1.25 MB per bitset. A check on
the same build measured 23.1 MB of peak footprint (25.1 MB RSS) at 1 million
task ends and 21.5 MB (23.5 MB RSS) at 2 million, against 27.3 to 27.8 MiB
at 10 million; the first measurements' 544 MiB at 10 million (RSS) was the
two `Set`s of completed indices. Running tasks cost 85.6 bytes each and
processes 109.6 bytes each, from the final figures divided by the count
(the process's fixed 2 to 3 MiB included).

### What the History Server's semantics force

The floors below are what the answers need held in memory; the measured
figures above are within a small factor of them:

| Kind | Floor per entry | Why |
| --- | --- | --- |
| Stored task | 36 bytes, for at most 100,000 tasks per stage | A 32-byte index entry (task ID, record, completion), and 4 bytes of the Scala immutable-Map order that `details` answers iterate. |
| Completed task index | 1 bit | `numCompletedIndices` counts distinct indices per stage and per job. |
| Running task | about 56 bytes | Its record's location by task ID until its end or the final flush, then its index entry. |
| Entity | about 70 bytes, and its key's text once | The latest record per key, for lookups and for the fixed orders of the lists. |
| RDD partition | about 40 bytes | Sizes and executors per partition, which the RDD answer lists. |

## Rejected alternatives

- **One global memory budget.** The engine's structures are not
  allocation-tracked, so a byte budget could not be checked before insertion;
  a count per structure can.
- **No ceiling where the History Server has none.** Principle V forbids an
  unbounded structure. The History Server is bounded only by its JVM heap,
  which Bloodpipe does not have.

## Consequences

- A log that the History Server loads but that reaches one of these ceilings is
  refused with exit 6. `docs/shs-compatibility.md` lists such refusals as
  documented differences, recorded apart by the parity harness, never as
  mismatches.
- 001b's plan, owner item O3, links this record.
- Changing a value needs a new record with measurements.
