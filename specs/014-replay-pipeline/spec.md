# Feature specification: the multi-threaded replay pipeline and the listing scope (slice 014)

**Feature directory**: `specs/014-replay-pipeline` (branch `api-perf`)

**Created**: 2027-01-01

**Status**: Specified and clarified (session 2027-01-01 below).

**Governing revision**: `docs/brief.md` revision 1.0 with every accepted change through 1 January 2027, in particular **"Accepted change, 1 January 2027 (owner decision on the replay pipeline)"** (ADR 0012, accepted, becomes slice S014, after slice 004 and before slice 008; gate 2's criterion 6 is re-measured after S014 merges), **"Accepted change, 1 January 2027 (owner decision on features before measurement)"** (S014 is active now; slice 004's agent evaluation and idle session measure the release that includes S014), **"Accepted change, 31 December 2026, later still (owner decision on `api` memory)"** (1.5 GiB of peak physical footprint at any one ceiling at its real value) and **"Accepted changes, 1 January 2027 (owner decisions on memory)"** (`serve` held to the same budget). Constitution 1.4.0 (principle V amended on this branch for this slice, spec Q6). ADR 0012 as accepted on 1 January 2027; ADR 0005 (`serve` on one thread); ADR 0009 (the ceilings and the budget).

**Milestone and backlog**: `docs/plan.md` S014. Slice 008 and gate 2's deferred criterion 6 measurement (slice 004, T058 to T061) wait for it.

**Input**: "S014, the multi-threaded replay pipeline designed in `docs/decisions/0012-replay-pipeline.md`: workers parse and decode, one thread applies events in order; output byte-identical at every worker count, tested explicitly, including 1 worker. The listing fast-path spec change on `api-perf` (specification API-16, `specs/001b-api/spec.md` "Session 2027-01-01"; `contracts/engine.md` `load_scope`) belongs to this slice. Aim at gate 2's criterion 6: `api`'s Q04 first answer at most a tenth of the History Server's cold first answer (today 0.30 at n100k and 0.47 at n1m). Measure locally at n100k only, to confirm direction; the published measurement happens later in slice 004. The slice carries a memory budget measured as physical footprint; Blood's allocator never returns freed memory."

## Scope

Requirement IDs from the brief and from slice 001b keep their numbering. Requirements this spec adds carry a prefix naming their subject: `RPL` (the replay pipeline, ADR 0012), `LSC` (the listing scope, API-16 as amended on 1 January 2027), `CAL` (the calling thread's own work), `MEM` (the memory budget) and `RSO` (measurable outcomes of this slice; a slice-local prefix, so the global `SO` numbering that slices 005, 006 and 011 extend in parallel cannot collide).

| Kind | In scope |
| --- | --- |
| Stories | Story 1 (the first full answer on a large log, through the pipeline); story 2 (listing routes answered from a listing-scope load); story 3 (memory, signals and `serve` unchanged in their guarantees); story 4 (the calling thread's remaining work). |
| Requirements | RPL-01 to RPL-12, LSC-01 to LSC-05, CAL-01 to CAL-03, MEM-01 to MEM-04. |
| Amended requirements | API-16 (already amended on `api-perf`, "Session 2027-01-01"; implemented here). |
| Verification | Constitution VI (byte-identical answers for the same input, flags and build, at every worker count); constitution V (every ceiling within the budget at the default worker count); brief V07 (interrupt: safe termination and cleanup) for the pipeline; V11 (ceilings and high-water marks) re-measured. |
| Depends on | Slice 001b and 001c (merged: the engine, `api` and `serve`); slice 002 (merged: the reading layer's `read`, segments and boundaries); the single-thread speed-up (merged, `3a4b06f` and `50dc9ed`). |

### Permitted exclusions

| Excluded | Basis | Where it lands |
| --- | --- | --- |
| Parallelising `analyse` and `diff` (001a's reducer). | ADR 0012 concerns `load` only; `analyse` is already within gate 2's reach (2.6 billion cycles on n100k). | Not planned. |
| Reading the input in parallel byte ranges. | ADR 0012, rejected alternatives. | Not planned. |
| Parallel listeners. | ADR 0012, rejected alternatives: their state depends on event order. | Not planned. |
| A decoder without a document tree. | ADR 0012, rejected alternatives; possible later inside the workers. | Not planned. |
| The published criterion 6 figure and gate 2's verdict. | Brief, "features before measurement": slice 004's idle session measures the release that includes S014. | Slice 004, T058 to T061. |
| A command-line flag or environment variable of Bloodpipe's own for the worker count. | `shs/limits.blood`: no switch or environment variable changes engine behaviour; Blood's own `BLOOD_THREADS` already sets the pool width (clarification Q1). | Not planned. |

## Clarifications

### Session 2027-01-01

These were answered within the slice, choosing the most thorough defensible option; none changes product behaviour beyond the owner's accepted decisions, so none needed the owner.

- Q1: How is the worker count chosen, and how do tests run the binary at 0, 1, 2 and N workers? → A: As ADR 0012 item 8 states, `W = min(ShsLimits.replay_workers, Tasks.width() - 1)` with `replay_workers` defaulting to 4. The pool's width follows Blood's `BLOOD_THREADS` (default: every CPU), so the binary runs at `W` = 0, 1 and 2 under `BLOOD_THREADS` = 1, 2 and 3, and at the host's default otherwise. Unit tests set `replay_workers` through `LoadOptions.limits`. Bloodpipe adds no flag and reads no environment variable of its own.
- Q2: Does `serve` use the pipeline? → A: Yes. `serve` and `api` load through the one engine (API-16), and `serve` always loads in full scope. Every worker is joined before `load` returns, so `serve` still answers on one thread (ADR 0005).
- Q3: Do segment starts and corrupt boundaries travel in the batch stream, or does the reader wait for every batch in flight at each boundary? → A: In the stream, as ADR 0012 item 2 states. Waiting at each boundary would be simpler, but it costs one round trip per file, and slice 001c's `max_loaded_files` ceiling loads 1,000,000 files.
- Q4: After the consumer records a fault, does the reader still parse later lines? → A: No. ADR 0012 item 2: no later result can change the outcome, so the reader stops sending lines, but it still reads the input to its end through the reading layer, so a later reading-layer refusal keeps its precedence.
- Q5: Is the calling thread's own work (the status listener's small allocations, the SQL aggregation's sort) in scope? → A: Yes, as story 4, because the input asks the slice to aim at criterion 6 and ADR 0012's estimate leaves the calling thread at about 3.5 billion cycles on n100k against `analyse`'s 2.6 billion. It is done after the pipeline, measured first, and only through changes that keep every answer byte-identical (CAL-03).
- Q6: Constitution principle V says "one sequential decoder and one reducer are used initially", and brief section 9 says the same. Does the pipeline need an exception? → A: No exception: the owner accepted ADR 0012 and the brief's accepted change of 1 January 2027 makes it a slice, so the brief has moved, and the constitution's governance rule says the constitution is then amended to match. The amendment (one reducer on one thread, in input order; decoding on worker threads that decide nothing) is drafted as its own commit for the coordinator, who orders constitution versions across the parallel slices.
- Q7: Which memory figure binds, and how is the pipeline's own cost known? → A: Peak physical footprint (`/usr/bin/time -l`), never RSS, at every ceiling of ADR 0009 at `--warm 2` at the default worker count on the macOS reference host, plus the pipeline's peak on n100k and n1m (ADR 0012 item 4). Spike `spikes/pipeline/` showed on 1 January 2027 that the footprint follows what is in flight, not the total churn, when the calling thread frees what workers allocated.
- Q9 (coordinator, 1 January 2027, after the first n100k measurement): gate 2's criterion 7 holds `api`'s footprint to a quarter of the History Server JVM's, 480 to 583 MiB at n100k, and the pipeline had raised n100k's peak from 47 to 121 MiB. Where does it go, and how is it bounded? → A: About 15 to 19 MiB per worker, linear in `W`: the batches in flight, their decoded events, and the free blocks each thread's allocator keeps after them; plus about 17 MiB at every `W` from a copy of the SQL sorter's keys, now read in place. Batches of 256 KiB or 256 lines, two per worker, bring the pipeline's addition at `W` = 4 to about 16 MiB (n100k, 62 MiB in all, against 47 single-threaded); the long-line threshold stays 1 MiB (RPL-05). The Q04 time against 1 MiB batches is checked on a quiet host (T026), with three batches per worker as the fallback if it is more than 5% slower.
- Q8: What does "1 worker" test, given that 0 workers is the old path? → A: `W` = 1 runs the whole pipeline (batches, the queue, markers, in-order application) with one worker, so it isolates the pipeline's logic from any ordering between workers. `W` = 0 stays the single-thread path and is tested as the reference.

## User scenarios and testing *(mandatory)*

### User story 1: the first full answer on a large log comes sooner (priority P1)

A coding agent asks `bloodpipe api LOG /applications/APP/stages` on a large log. The answer needs the whole replay. Parsing and decoding each line now run on worker threads while the calling thread reads the input and applies the decoded events in line order, so the first answer arrives sooner, and its bytes are exactly those the single-thread build gives.

**Why this priority**: Gate 2's criterion 6 measures exactly this answer (Q04 in `bench/run.py`), and slice 008 is written into this structure.

**Independent test**: Run every committed golden and synthetic case at `W` = 0, 1, 2 and the host's default and compare the bytes; run the n100k bench case's Q04 locally against the single-thread build.

**Acceptance scenarios**:

1. **Given** any committed golden input, **When** `api` or `serve` answers any golden request at `W` = 1, 2 or the default, **Then** the status, body and exit code are byte-identical to the History Server's golden and to `W` = 0.
2. **Given** a unit log that puts each line outcome (not JSON, too deep, arithmetic overflow, a decoding stop, a blank line, an oversized line, a corrupt boundary, a file end with a pending line that is not JSON) at the first line, at a batch boundary and at the last line, **When** it loads at `W` = 0, 1, 2 and 4, **Then** every `LoadResult` and every `LoadError` is identical.
3. **Given** the n100k bench case on the reference host, **When** Q04 is asked at the default worker count, **Then** its first answer takes measurably less time than the single-thread build's on the same machine, and the ratio to the History Server's recorded cold start is recorded as a direction, not a verdict.

### User story 2: listing routes answer from the listing (priority P1)

A coding agent asks `bloodpipe api LOG /applications`. The History Server answers this from its listing, which parses only four kinds of line. `api` now loads in listing scope for the listing routes: it reads every line through the reading layer but parses and decodes only the listing's lines, so it answers without replaying the rest, and it answers a log whose other lines the History Server cannot replay just as the History Server does.

**Why this priority**: Owner decision of 1 January 2027 (API-16, "Session 2027-01-01"), already specified on this branch; slice 004's bench asks for the listing first.

**Independent test**: The synthetic cases refused for depth or arithmetic answer their listing routes exactly as their goldens, and refuse every other route; `/applications` on n100k parses only the listing lines.

**Acceptance scenarios**:

1. **Given** `synthetic-sql-plan-deep`, `synthetic-number-fraction`, `synthetic-total-above-2p63` or `synthetic-value-above-2p63`, **When** `api` is asked `/version`, `/applications`, `/applications/[app-id]`, `/applications/[app-id]/[attempt-id]` or a `/logs` route, **Then** the answer matches the History Server's golden byte for byte; **When** it is asked any other route, **Then** it refuses with the same code and exit 6 as today.
2. **Given** a log with a line above 16 MiB, an input changed during the read, a corrupt stream, an unlisted cause, or a nesting depth above 128 or an arithmetic overflow on a listing line, **When** a listing route is asked, **Then** `api` refuses exactly as a full load does.
3. **Given** `serve PATH...`, **When** it starts, **Then** it loads in full scope, as before.

### User story 3: memory, signals and cleanup keep their guarantees (priority P1)

An operator runs `api` or `serve` on a log at a ceiling, or interrupts a load. The pipeline stays within the 1.5 GiB budget at every ceiling, and an interrupt ends the load with the same error, the same exit code and no scratch left, at any worker count.

**Why this priority**: Constitution V and the owner's budget decisions bind every slice; a faster load that breaks the budget cannot merge.

**Independent test**: Re-measure every ADR 0009 ceiling at `--warm 2` at the default worker count; inject SIGINT and SIGTERM mid-replay at every `W`.

**Acceptance scenarios**:

1. **Given** each ceiling of ADR 0009 at its real value, **When** `api` loads it at the default worker count, **Then** the peak physical footprint is at most 1.5 GiB, and the margin is recorded.
2. **Given** a load in progress at `W` = 0, 1, 2 or 4, **When** SIGINT or SIGTERM arrives, **Then** `load` fails with `INTERRUPTED` and the signal's kind, every worker has been joined, and no scratch directory remains.
3. **Given** the largest single line (`max_record_bytes`' worst case, a 212.5 MiB line), **When** it loads, **Then** its peak footprint is no higher than the single-thread build's plus the pipeline's fixed cost.

### User story 4: the calling thread's remaining work (priority P2)

With parsing and decoding moved to workers, the calling thread's own work (reading, the listeners, the store) bounds the replay. The slice profiles it on n100k and removes work that does not change any answer, aiming at criterion 6.

**Why this priority**: ADR 0012's estimate alone leaves criterion 6 short; the input asks the slice to aim at it.

**Independent test**: Cycle counts and wall time of the calling thread on n100k before and after, with every golden byte-identical.

**Acceptance scenarios**:

1. **Given** the pipeline build, **When** n100k's full load is profiled, **Then** the calling thread's phases are recorded with their shares.
2. **Given** a change to the calling thread's work, **When** the goldens and synthetic cases run, **Then** every answer is byte-identical, and the change's effect on n100k's cycles is recorded.

### Edge cases

- An empty input, an input of one line, and an input whose only line is longer than 1 MiB: no batch, or one partial batch, or only the long-line path.
- A line of exactly 1 MiB (1,048,576 bytes) and one of 1 MiB + 1 byte: the threshold is the one `RP_KEEP_DOC_BYTES` uses; the first goes to a worker, the second runs on the calling thread.
- A batch that fills on its 256th line and one that fills on bytes, and a line between 256 KiB and 1 MiB, which fills a batch alone.
- A fault on the last line of a batch, with later batches already at workers: their results are discarded and no later state changes.
- A decoding stop followed by listing lines and by lines that are too deep: the listing still sees the later listing lines; a later depth or arithmetic fault still fails the load.
- A line that is not JSON as the last line of a file in the middle of a rolling set, in progress and not.
- A corrupt boundary after a batch still in flight whose results hold an earlier fault: the earlier fault wins.
- A signal while the reader waits for results because `2W` batches are in flight.
- Many tiny files (the 1,000,000-file ceiling): a batch spans files, and the markers keep each file's end in order.
- A host with one CPU, or `BLOOD_THREADS=1`: `W` = 0.
- A listing-scope load of a log whose listing lines are all valid and whose other lines are not JSON: listed, and no attempt is `CannotBuild`.

## Requirements *(mandatory)*

### Functional requirements

- **RPL-01**: `load`'s full-scope replay MUST split into a reader on the calling thread, `W` worker tasks and an in-order consumer on the calling thread, as ADR 0012 item 1 states. The reader reads through the reading layer as now and cuts lines into batches; each worker parses (`JDoc.parse_into`, into a document it reuses) and decodes (`decode_event`) every line of a batch, and for a listing line also computes its listing note (LSC-05); the calling thread applies results in batch order to the listeners, the listing collector and the store.
- **RPL-02**: Workers MUST decide nothing. A worker's result for a line is the outcome the single-thread replay's parse and decode give (OK, not JSON, too deep, stop or overflow), with the event if there is one. The calling thread MUST apply today's per-line rules in line order: the earliest fault wins; a stop keeps everything before it and still offers later listing lines to the listing; a line that is not JSON is pending, then makes the attempt `CannotBuild` when any later line of the same file follows it, or when its file ends in a log that is not in progress; a blank line stops the replay; an oversized line refuses with `RESOURCE_LIMIT`.
- **RPL-03**: A file's start and a corrupt boundary MUST travel in the batch stream as markers, so a file's end (the pending line that is not JSON) and `CORRUPT_STREAM` take effect in line order. The reader MUST answer the reading layer's `SegmentAnswer` from the boundary alone, as now.
- **RPL-04**: A batch MUST hold at most 256 KiB (262,144 bytes) of line bytes or 256 lines, or one line of at most 1 MiB, copied into one owned buffer (clarification Q9; ADR 0012 item 3 set 1 MiB or 1,024 lines). At most `2W` batches MUST be in flight (sent and not yet applied); when that many are, the reader applies results before it reads on.
- **RPL-05**: A line longer than 1 MiB MUST NOT be sent to a worker. The reader sends its partial batch, waits until every earlier batch is applied, then parses, decodes and applies the long line itself with the calling thread's document, which is dropped after any such line as now. So a long line is never held twice, and `max_record_bytes`' worst case is today's.
- **RPL-06**: Once the consumer has a fault, the reader MUST stop sending lines to the workers and MUST still read the input to its end, so a later reading-layer refusal keeps its precedence.
- **RPL-07**: Signals: the reading layer MUST keep polling its SIGINT-only watcher on the calling thread every 8 MiB of decoded lines, and the engine its SIGTERM-only watcher on the same budget, as now; workers MUST never poll. On a signal the calling thread closes the batch channel, discards every result, and joins every worker, each of which finishes at most its current batch; `load` then fails with the same `LoadError` and signal as now, with the scratch directory removed.
- **RPL-08**: Determinism: workers MUST run only `JDoc.parse_into`, `decode_event` and the listing note, which read no clock, randomness, file system or environment; every state change MUST happen on the calling thread in line order. The worker count MUST change timing only, never a byte of any answer, any `LoadResult` or any `LoadError`.
- **RPL-09**: The worker count MUST be `W = min(ShsLimits.replay_workers, Tasks.width() - 1)`, with `replay_workers` defaulting to 4; `W` = 0 MUST run the single-thread path. `replay_workers` is not a load ceiling (ADR 0009).
- **RPL-10**: `load` and `shs_load` MUST gain `needs { std.tasks.Tasks }`; `main` MUST provide `std.tasks.PoolTasks`; the package MUST add the `.Scheduler` capability and no other. Every worker MUST be forked inside `load` and joined before `load` returns or fails, so `serve` answers on one thread (ADR 0005). Every test that loads MUST provide `PoolTasks`.
- **RPL-11**: Workers MUST be forked once per `load`, not once per PATH, so a catalogue of many PATHs (up to `max_paths`, 10,000) pays the fork cost once.
- **RPL-12**: Tests MUST be written before the pipeline (ADR 0012 item 9): the same `LoadResult` at `W` = 0, 1, 2 and 4 over unit logs that put each outcome of RPL-02 and RPL-03 at the first line, at a batch boundary and at the last line; a signal injected mid-replay at each `W`, giving the same `LoadError` and no scratch; the committed goldens and synthetic cases byte-identical at `W` = 0, 1, 2 and the host's default, through `api` and through `serve`.
- **LSC-01**: `api` MUST load with the scope `load_scope(request)` gives (`contracts/engine.md`): `Listing` for `/version`, `/applications`, `/applications/[app-id]`, `/applications/[app-id]/[attempt-id]` and the two `/logs` routes; `Full` otherwise, unmatched targets included. `serve` MUST always load `Full`.
- **LSC-02**: A `Listing` load MUST read every line through the reading layer, MUST parse and decode only the lines `listing_line` accepts, MUST build no store, and MUST give each attempt `AttemptBuild.NotReplayed`. It MUST keep every fault it can still find (API-16, "Session 2027-01-01"): every reading-layer refusal, `INPUT_CHANGED`, every `Unlisted` cause, a depth or arithmetic fault on a listing line, `DUPLICATE_ATTEMPT`, `AMBIGUOUS_LOG_NAME`, the PATH count and signals.
- **LSC-03**: A `Listing` load MUST run on the calling thread, with no workers (ADR 0012 item 5).
- **LSC-04**: No answer other than those `load_scope` gives `Listing` for MUST be created from a `Listing` catalogue; an attempt that is `NotReplayed` and reached by any other route is an internal defect (`INTERNAL_ERROR`), never a wrong answer.
- **LSC-05**: `ListingCollector.offer` MUST split into a pure part (`listing_note(doc, event, stopped)`, giving what `offer` records, including the missing field of a stopped application start) and the state change, which the calling thread applies in line order.
- **CAL-01**: After the pipeline works, the calling thread's work on n100k MUST be profiled and its phases recorded with their shares.
- **CAL-02**: Changes that reduce the calling thread's work MAY be made in this slice; each MUST be measured on n100k and recorded with its effect.
- **CAL-03**: No change under CAL-02 may change a byte of any answer; the goldens and synthetic cases decide.
- **MEM-01**: At the default worker count, `api`'s peak physical footprint MUST stay at most 1.5 GiB at every ceiling of ADR 0009 at its real value, measured at `--warm 2` on the macOS reference host, and ADR 0009's figures MUST be updated in that measurement's record.
- **MEM-02**: The pipeline's own peak (the difference from `W` = 0) MUST be recorded on n100k, and on n1m when the host allows it.
- **MEM-03**: If any ceiling's margin falls below 20% of the budget (about 307 MiB), the number of batches in flight MUST shrink before any ceiling changes.
- **MEM-04**: No structure the pipeline adds may grow with the input: its memory is bounded by `2W` batches and their results, `W` reused documents for lines up to 1 MiB, and `W` task stacks.

### Key entities

- **Batch**: up to 256 lines or 256 KiB of line bytes (or one line of at most 1 MiB) in one owned buffer, each line with its `LineItem` and whether it is a listing line, plus the markers (file start, corrupt boundary) in their positions; a sequence number.
- **Line result**: the outcome of parse and decode for one line, the decoded event if any, and the listing note for a listing line.
- **Batch result**: a batch's sequence number and its line results in order, with the batch's markers.
- **LoadScope**: `Full` or `Listing` (`contracts/engine.md`).
- **AttemptBuild.NotReplayed**: the build of every attempt in a `Listing` catalogue.
- **ShsLimits.replay_workers**: the largest worker count, default 4; a thread count, not a ceiling.

## Success criteria *(mandatory)*

### Measurable outcomes

- **RSO-01**: Every committed golden and synthetic case answers byte-identically at `W` = 0, 1, 2 and the host's default, through `api` and `serve`, on macOS arm64 and Linux x86-64 in CI.
- **RSO-02**: Every unit outcome-placement test gives identical `LoadResult`s and `LoadError`s at `W` = 0, 1, 2 and 4, and every signal test leaves no scratch directory at any `W`.
- **RSO-03**: Every ADR 0009 ceiling's peak physical footprint at the default worker count is at most 1.5 GiB, with each margin recorded; the pipeline's own peak on n100k is recorded.
- **RSO-04**: On n100k on the reference host, Q04's first answer at the default worker count is faster than the single-thread build's on the same machine, in the same session; the ratio to the History Server's recorded cold first answer is recorded as a direction, labelled as measured on a busy machine if it was, and is not a published figure or a gate verdict.
- **RSO-05**: On n100k, `/applications` parses and decodes only the listing lines (a unit or profile check), and the four refused synthetic cases' listing routes match their goldens.

## Assumptions

- Blood 0.0.26's `PoolTasks` runs forks on OS threads up to `Tasks.width()`, and values cross threads only through channels (`blood guide concurrency`).
- `JDoc.parse_into`, `decode_event` and the listing note need no service (`needs` is empty), so they can run in a fork.
- The History Server's cold first answer for n100k and n1m is the figure recorded in slice 004's rehearsal (`bench/`), re-measured in slice 004's idle session.
- CI's macOS and Linux runners have at least 3 CPUs, so the default worker count there is at least 2.
