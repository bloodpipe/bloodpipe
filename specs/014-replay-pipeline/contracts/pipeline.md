# Contract: the replay pipeline inside `load` (slice 014)

This contract adds to `specs/001b-api/contracts/engine.md`, whose `load` and
`load_scope` rows stay authoritative for what `load` answers. It states how
`load` runs, which no caller observes except through time and memory.

## Signatures

| Operation | Change |
| --- | --- |
| `shs_load(paths, options) -> LoadResult fails { LoadError }` | Gains `needs { std.tasks.Tasks }`. `options.scope` (`LoadScope`, default `Full`) is new (API-16). |
| `ShsLimits.replay_workers: u64 = 4` | New. Not a ceiling. |
| `AttemptBuild.NotReplayed` | New: every attempt of a `Listing` load. |
| `main` | Provides `std.tasks.PoolTasks`; the package gains the `.Scheduler` capability, and no other. |

## Behaviour

1. **Threads.** `W = min(replay_workers, Tasks.width() - 1)` workers are forked
   once per `load`, inside it, and joined before it returns or fails. `W` = 0,
   and every `Listing` load, run on the calling thread alone.
2. **Work split.** Workers run only `JDoc.parse_into`, `decode_event` and
   `listing_note` on lines of at most 1 MiB. Reading, signal polling, every
   listener, the listing collector, the store and every ceiling check run on
   the calling thread, in line order.
3. **Bounds.** A batch holds at most 256 lines or 256 KiB of line bytes, or
   one line of at most 1 MiB. At
   most `2W` batches are in flight. A longer line is parsed and applied on the
   calling thread after every earlier batch has been applied.
4. **Equivalence.** For every input, options and `W`, `load` answers the same
   `LoadResult` (every answer created from the catalogue is byte-identical)
   or the same `LoadError`, as at `W` = 0.
5. **Signals.** Polled only on the calling thread (the reading layer's SIGINT
   watcher and the engine's SIGTERM watcher, every 8 MiB of decoded lines).
   After a signal, at most one batch per worker is still parsed before
   `load` fails; the scratch directory is removed.
6. **Memory.** The pipeline holds at most `2W` batches and their results, one
   batch being filled, and `W` documents for lines up to 1 MiB. Nothing it
   adds grows with the input.

## Tests

| Property | Test |
| --- | --- |
| Equivalence over line outcomes and their positions | `shs/pipeline_tests.blood`, `W` = 0, 1, 2, 4. |
| Signals mid-replay | `shs/pipeline_tests.blood`, each `W`, SIGINT and SIGTERM. |
| Goldens and synthetic cases at every `W` | `tests/determinism/test_replay_workers.py` (`serve` and `api`, `BLOOD_THREADS` = 1, 2, 3) with the existing suites at the default. |
| Listing scope | `shs/replay_tests.blood`, `shs/engine_tests.blood`, `tests/api/test_cases.py`. |
| Memory | `tests/api/measure_scale.py --warm 2` at every ceiling; n100k's pipeline peak. |
