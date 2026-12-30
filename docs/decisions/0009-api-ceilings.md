# 0009: Provisional ceilings for the History Server engine

- **Status:** accepted by the owner as provisional values, 30 December 2026
  (001b owner item O3). The measurements are pending: they are added here when
  001b task T087 has run, before the acceptance run T089.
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
acceptance run T089, following brief section 14's protocol where it applies:

- **Inputs:** logs from `tests/api/gen_large.py` (task T006), deterministic and
  synthetic, one for each ceiling at its real value: 100,000 executors;
  10 million store entities; text totalling just under 1 GiB in application,
  job, property and SQL plan fields; 10,000 PATHs of minimal logs; one record
  just under 64 MiB (an RDD with that many partitions). Each also exists at one
  step past the ceiling.
- **Measures:** for each input at the ceiling, peak resident memory, the
  scratch directory's high-water mark and wall time for one `api` request
  (`/applications`, which forces the load); for each input past the ceiling,
  that the run ends with `RESOURCE_LIMIT`, exit 6, no stdout byte and no
  scratch directory left behind (as 001b task T056 asserts).
- **Hosts:** the reference hosts of brief section 14 (macOS arm64 and Linux
  x86-64), with the host record, one cold run and ten warm runs, median and
  range.
- **Output:** `tests/.out/scale.md`. The figures are copied into this record
  under "Measurements" with the host record and the commit measured. No figure
  is published as a performance claim (principle X).

The values stay provisional until those figures exist. If a ceiling's peak
memory or scratch at its real value breaks section 13's 4 GiB scratch budget,
or the memory the host can give, the ceiling is lowered in a new record before
T089, and `docs/shs-compatibility.md` lists the new value as a documented
difference.

## Measurements

None yet. T087 has not run because the engine is not implemented.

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
