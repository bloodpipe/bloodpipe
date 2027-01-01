# Data model: the replay pipeline and the listing scope (slice 014)

Every entity lives on one thread except `Batch` and `BatchOut`, which move
between threads through channels, and the stop flag, which workers read.

## LoadScope (`shs/catalogue.blood`)

`Full` or `Listing` (`specs/001b-api/contracts/engine.md`, `load_scope`).
`LoadOptions.scope` defaults to `Full`.

## AttemptBuild (`shs/catalogue.blood`)

Gains `NotReplayed`: every attempt of a `Listing` catalogue. Only the listing
routes may be answered from it (LSC-04).

## ShsLimits.replay_workers (`shs/limits.blood`)

The largest worker count, default 4. A thread count, not a ceiling (ADR 0009).
`W = min(replay_workers, Tasks.width() - 1)`; `W` = 0 is the single-thread
path.

## Batch (`shs/pipeline.blood`), reader to worker

| Field | Meaning |
| --- | --- |
| `seq` | Sequence number, from 0 within a load. |
| `bytes` | The batch's lines, copied end to end into one owned buffer: at most 262,144 bytes, or one line of at most 1,048,576. |
| `entries` | In read order, at most 256 lines: `Line { item: LineItem, end: u64, listing: bool }` (the line's bytes end at `end`; they start where the previous line ended), `FileStart { ordinal }` or `Corrupt`. |

## LineOut (`shs/replay.blood`), one line's outcome

| Field | Meaning |
| --- | --- |
| `code` | `RP_OK`, `RP_NOT_JSON`, `RP_TOO_DEEP`, `RP_STOP` or `RP_OVERFLOW`; `RP_SKIPPED` when the line was not parsed (a blank or oversized line, or a batch taken after the stop flag was set). |
| `ev` | The decoded event, for `RP_OK`. |
| `note` | The listing note, for a listing line that was parsed. |

## BatchOut (`shs/pipeline.blood`), worker to reader

`seq`, the batch's `entries`, and one `LineOut` per `Line` entry, in order.
The batch's bytes stay with the worker and are freed there.

## ListingNote (`shs/listing.blood`)

What `ListingCollector.offer` recorded for one line, computed without state:
the `ListingEvent` (its `file` filled in by the calling thread when applied)
and the missing field it reports, if any (`start_missing` for a stopped
application start, `AppId` for an application start without an ID). The
calling thread pushes the event and keeps the first missing field.

## Pipe (`shs/pipeline.blood`), the calling thread's handle

| Field | Meaning |
| --- | --- |
| `todo` | Bounded channel of `Batch`, capacity `2W`. |
| `done` | Channel of `BatchOut`. |
| `stop` | `Atomic<bool>`: set on a fault or a signal; a worker answers an empty `BatchOut` for every batch taken after it is set. |
| `workers` | `W`. |
| `sent`, `applied` | Batches sent and applied in this load; in flight is `sent - applied`, at most `2W`. |
| `early` | Results that arrived before their turn, by `seq`; at most `2W`. |
| `filling` | The batch being filled. |

## Growth

Nothing in the pipeline grows with the input (MEM-04): at most `2W` batches of
256 KiB and their results are in flight, plus one batch being filled; each
worker holds one reused `JDoc` for lines up to 1 MiB.
