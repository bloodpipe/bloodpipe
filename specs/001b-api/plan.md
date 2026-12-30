# Implementation plan: answer the History Server API from a log

**Feature directory**: `specs/001b-api` (on `main`) | **Date**: 2026-12-30 | **Spec**: [spec.md](./spec.md)

**Governing revision**: `docs/brief.md` revision 1.0 with every accepted change through 30 December 2026, including the History Server API direction and the SP1 change; constitution 1.1.0; `docs/shs-compatibility.md` with normalisation N6; ADR 0006 (accepted, commit `677429c`); ADR 0005 for the engine's consumer. **Input**: the owner's instruction of 30 December 2026: reuse the spike's proven formatter, streaming writer and Scala order code, follow `proto/shs_*.py` as a behavioural reference for replay, take every expectation from the pinned History Server, and write the engine contract that `serve` (001c) consumes.

## Summary

Build `bloodpipe api [--] PATH ENDPOINT` on an engine that `serve` shares. ENDPOINT is decoded with Jetty's and Jersey's rules before any I/O (`shs/target.blood`). The engine loads PATH through 001a's reading layer in one pass that feeds three listeners in line order: the History Server's listing listener, `AppStatusListener` in history mode and `SQLAppStatusListener`, decoding each line with `JsonProtocol`'s rules and keeping every echoed string as `JText`, which can hold a lone surrogate (ADR 0006 decision 9). Live entities stay in memory under ceilings; every write point appends a versioned record to a scratch record log, and in-memory indexes point at the latest version, so answers see "the value at the last write" exactly as the History Server's store does (research R8). Requests are routed as Jersey routes them, and each answer is a status, an answer kind and a body produced in bounded steps by a producer with its own cursor; bodies are written by the ported SP2 writer with Java's doubles, Jackson's escapes, hybrid-calendar dates, Scala's map orders and the fixed N6 member order. `/logs` streams a stored ZIP with data descriptors and ZIP64. `api` prints the body and maps the status to the exit code the owner chose; `serve` (001c) frames the same answers over HTTP. Expected outputs come only from the History Server goldens, the parity harness, the JVM ground truth and independent ZIP readers.

## Technical context

**Language/Version**: Blood 0.0.26, pinned in `BLOOD_VERSION` (ADR 0001).

**Primary dependencies**: Blood `std` (`std.json.Pull` with `read_str_raw` and `read_raw`, `std.sys.Fs` positioned reads, `std.sys.Stdio.is_tty`, `std.sys.Signals`, `std.bytes`, `std.hash.crc32_from`, `std.u64.mul_hi` and `wrapping_mul` for Schubfach); `uint` 0.1.0 (ADR 0002), already locked by 001a; 001a's reading layer, `Limits`, scratch directory, spill runs and registry. No new dependency (ADR 0006, Consequences).

**Storage**: A private scratch directory (001a's `store/scratch.blood`) holding an append-only record log of written entity versions and sorted spill runs of SQL metric values, charged to the 4 GiB budget; in-memory indexes to the latest versions (research R8). Nothing persistent.

**Testing**: `blood test` for units beside each module, with formatter vectors from the JVM ground truth; the Python harness under `tests/` for `goldens/check.py` runs, the ZIP wrapper, terminal and stream behaviour, determinism, privacy canaries, ceilings and offline runs; `tests/jvm/` regenerates the ground truth in the pinned containers (research R3, R17).

**Target platform**: Apple Silicon macOS 15 or later and Linux x86-64, as 001a.

**Project type**: The existing single native command-line program; new module folders `shs/`, `jackson/`, `scala/` and the command `cli/api.blood`.

**Performance goals**: None claimed (gate 2's resource criteria belong to slice 004). Design inputs from ADR 0006: the writer streams about 1 GB/s with constant memory on Apple M2.

**Constraints**: Offline; read-only inputs; no clock; byte-exact bodies; every growing structure under a ceiling; producers in bounded steps; no input text on stderr; no terminal controls on a terminal.

**Scale/scope**: Inputs up to 64 GiB, 10 million task starts and ends, 100,000 jobs and stage attempts, 100,000 executors, 10 million other store entities, 1 GiB of resident text, 4 GiB of scratch; up to 10,000 PATHs per catalogue for `serve`.

No item above is left as "NEEDS CLARIFICATION"; [research.md](./research.md) records each decision.

## Constitution check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Each row answers the principle's **Check** line from `.specify/memory/constitution.md` 1.1.0. A row fails where the design needs a rule the constitution does not yet allow; the owner record that resolves it is named.

| Principle | Check line | Answer | Result |
| --- | --- | --- | --- |
| I. Offline operation | No network, process-spawning or remote-storage dependency other than `serve`'s listener; an offline run with the network disabled and a read-only input directory; for `serve`, a non-loopback refusal test. | `api` and the engine open no socket and spawn nothing; `.Net` is not granted by this feature (research R1). `tests/offline/run.sh` gains the `api` suites (task T086). The JVM runs only in `tests/jvm/`, in pinned containers. The non-loopback test is 001c's. | Pass |
| II. Input privacy | Every decoded and emitted text field named; V07 fake-secret and ANSI cases for each untrusted text field; every new fixture manifested or synthetic. | The Check line itself is met: decoded fields are listed in [data-model.md](./data-model.md#decoded-events); emitted text is History Server bodies, redacted as Spark redacts, and fixed stderr lines ([contracts/registry.md](./contracts/registry.md)); `tests/privacy/test_api_canaries.py` (T058) covers every echoed field; new inputs are synthetic or FX1 captures in `fixtures/spark/MANIFEST.json`. Two MUST rules are not met and the 1.1.0 exception does not cover them: "raw environment updates, arbitrary properties and SQL descriptions MUST NOT be captured" (parity needs them) and "untrusted text is displayed only from an allowlist" (API-13 is a refusal on terminals, not an allowlist). The amendment of research R21 (O6) replaces both for `api` and `serve`; T061 pins the boundary. | Fail until O6 is committed |
| III. Exact measured counters | Every metric maps to a section 11 row; section 12 vectors and V06 cases listed. | `api` reports no section 11 metric; its values follow the History Server's derivations, which the section 11 bullets and the rounding rules do not describe, and one output conversion (`Long` to `Double` in task summaries and distributions, research R20) is lossy above 2^53. Checked arithmetic and the refusal of lossy input narrowing are kept, all at load. V06-style tests: a value above 2^53 (T045, T053), overflow to exit 6 (T040, T056), an empty sample (T045). The amendment of research R21 (O6) adds the exception and its Check line; T061 pins the boundary. | Fail until O6 is committed |
| IV. Visible uncertainty | Each new failure mode has a registry code, status, exit and test; no path turns unknown or missing into zero. | Every new failure mode has a code, exit and test (`HISTORY_SERVER_CANNOT_LOAD`: T039, T053; `DUPLICATE_ATTEMPT` and `AMBIGUOUS_LOG_NAME`: T043; `UNSAFE_TERMINAL_OUTPUT`: T054; the `api` kinds of existing codes: T019). But parity requires Spark's `JsonProtocol` defaults (all-zero metrics for a task end without `Task Metrics`, -1 end time, -1 partition), skipping unknown events and stopping at a missing required field, which turn missing values into numbers and drop records without a warning. The amendment of research R21 (O6) scopes IV for `api` and `serve`; T061 shows `analyse` unchanged on the same log. | Fail until O6 is committed |
| V. Bounded resource use | Every growing structure with its ceiling and the test that reaches it; graceful exit 6 at each ceiling the feature introduces. | [research.md](./research.md) R9 lists every structure, its ceiling, its scope (per catalogue) and its test; T020, T021, T040 and T043 reach each at a lowered limit and T056 at the real limit, with exit 6 and no body. Producers' working sets are bounded by construction (4,268,032 bytes each, `contracts/engine.md`), and answers cannot fail on a ceiling. The store's complexity is recorded in R8. The new ceilings need recording before acceptance (O3). | Pass |
| VI. Deterministic versioned outputs | Schema validation and stdout snapshots under two locales and time zones; published-field changes stated. | Determinism: `tests/determinism/run_api.sh` (T059) under two locales, two time zones and a pseudo-terminal. Schema validation cannot apply: `api`'s documents are the History Server's, compared byte for byte with goldens (T050), and they carry no `schema_version` or `tool_version`, are pretty-printed and are not always one object. The amendment of research R21 (O6) scopes VI's format bullets and its Check line. | Fail until O6 is committed |
| VII. Native Blood builds | Pinned toolchain and every new dependency with its record; tasks end with the finish gate on both platforms. | Blood 0.0.26; no new dependency. The final phase runs `blood check`, `blood lint`, `blood test`, `blood build` and `tests/run.py` on macOS arm64 and Linux x86-64 (T090, T091). | Pass |
| VIII. Fixture-driven compatibility | Every input variant in scope has a named fixture with a manifest entry and expected outcome; the spec lists what stays unsupported. | Plain logs: the FX1 `plain` and `abrupt-plain` captures and the U1 eval cases, with committed goldens. ZIP: a single-file ZIP of each (`tests/api/zipwrap.py`) against the same goldens. Multi-PATH: 001c's two-attempt pair with its capture. Unsupported inputs: spec, Permitted exclusions; refusals in 001a's tests and T052. The corner cases of research R17 (lone surrogates, missing `User`, missing metrics, values above 2^53, retention, number forms) have no expected outcome until their goldens are captured (O4). | Fail until O4 is done |
| IX. Independent test oracles | Each expected output names its oracle. | History Server goldens (with each response's own normalisation list) for every body and status; the JVM ground truth (Jackson 2.21.2, Scala 2.13.17) for formatter units; Python `zipfile` and Info-ZIP for ZIP structure; 001c's History Server capture, transcribed with its SHA-256, for merge unit tests; hand derivation from Spark's source for intermediate state. Nothing from `proto/`, `oracle/` or Bloodpipe. Tests are written to fail first. | Pass |
| X. Reproducible performance claims | Any performance statement links its raw measurement. | No claim is made. The figures quoted from ADR 0006 cite `spikes/shsjson/FINDINGS.md`, which holds the raw measurements and host. | Pass |

**Gate result**: fail on II, III, IV and VI until the constitution amendment of research R21 is committed (O6), and on VIII until the corner-case goldens exist (O4). `/speckit.implement` waits for O6; acceptance (T089) waits for O4. Both are now resolved (Owner items): O6 by commit `64a1b13`, O4 in `goldens/synthetic/` and `goldens/shs-4.1.4/synthetic-*/`.

**C1: principles II, III, IV and VI against the History Server's documents.** The brief's accepted change of 30 December 2026 requires `api` and `serve` to return "the same JSON the pinned History Server returns". That needs: VI's format, envelope and schema rules and its Check line set aside for those documents; IV's null-versus-zero and no-silent-loss rules set aside for Spark's defaults and replay stops; III's section 11 and rounding rules set aside, with one `Long`-to-`Double` output conversion; and II's capture and allowlist rules replaced by parity plus API-13; the Scope section's "a History Server replacement" also needs the brief's "for this purpose only" lift. Governance says the brief wins and the constitution is amended to match. Research R21 drafts the amendment (MINOR, 1.2.0) covering all four principles, by bullet number, with their Check lines and the Scope sentence, ready to adopt as is; the Complexity tracking rows below link it, and T061 is its boundary regression test. The amendment route is chosen over a written exception in `docs/decisions/` because the brief itself sets these rules for two commands; R21 records the comparison.

**Re-check after Phase 1 design**: unchanged. The design adds no dependency, no network or process use and no clock.

## Brief and document inconsistencies recorded before implementation

Brief section 17 asks the plan to record these:

1. **Principles II, III, IV and VI and `api`'s documents (C1).** See above; owner item O6.
2. **Principle III and JVM arithmetic.** The History Server wraps `Long` arithmetic and narrows numbers with loss; the engine refuses such logs with `ARITHMETIC_OVERFLOW`, exit 6, at load (research R20). `docs/shs-compatibility.md` should list it beside the ceiling differences (O5).
3. **Accepted changes the spec relies on but the brief lacks.** The owner's split of slice 001, `api`'s exit codes (2 for 400 and 404, 3 for 500 and 503), the empty Jersey 404 body with its note, and `UNSAFE_TERMINAL_OUTPUT` are decisions of 30 December 2026 recorded in specs, not at the top of the brief. Governance requires an accepted change before behaviour diverges (O7).
4. **Section 5's synopsis** lists neither `api` nor `serve` (001c records the same); O7 can add both lines.
5. **Section 13's terminal rule for `api`.** "Reject terminal escapes by displaying allowlisted values only" cannot hold for History Server bodies; API-13 refuses on a terminal instead, and the amendment states it (O6).
6. **Depth ceiling and SQL plans.** The 128-level depth ceiling refuses SQL plans deeper than about 63 operators, which the History Server loads; a documented ceiling difference (O5).
7. **`INPUT_CHANGED` differs by command.** For `analyse` it marks a report partial (exit 4); for `api` it refuses (exit 3); `contracts/registry.md` lists the `api` kind explicitly.
8. **A growing `.inprogress` log and `/logs`.** The History Server streams the current bytes; `api` and `serve` answer from the load snapshot and fail `/logs` if the file grew (brief section 10's snapshot rule); a documented difference (O5).
9. **`docs/shs-compatibility.md` table formatting.** The N6 row follows a blank line, so it renders outside the normalisations table (O5).
10. **`goldens/README.md` check command.** It shows `{logdir}`, a directory, which `api` refuses; the command is `bloodpipe api {log} {endpoint}` (O4).
11. **Scratch content.** Principle II's "only projected fields" means, for `api`, the History Server's fields, SQL text and host names included, in the private owner-only directory, removed on every exit; the amendment states it (O6).

## Owner items

ADR 0006's two items are done: N6 is in `docs/shs-compatibility.md` (commit `677429c`), and `eval/parity/diff.py` compares members in order with N6 and ignores the History Server's HTML error bodies under N3 and N4 (commit `3c5b83c`, owner items O1 and O2, both resolved there). `api`'s empty Jersey 404 body is therefore a choice, not a constraint (spec clarification); T088 guards the comparison's sensitivity.

| Item | What | Gates | Status |
| --- | --- | --- | --- |
| O3 | Record the new ceilings of research R9 (`max_executors`, `max_entities`, `max_resident_text_bytes`, `max_paths`, `max_record_bytes`) as provisional values beside section 13's, in a decision record with T087's measurements. | T089. | Resolved: `docs/decisions/0009-api-ceilings.md` records the five ceilings as provisional values and how T087 measures them; its measurements are added when T087 runs. |
| O4 | In `goldens/`: correct the README's check command to `{log}`; add the synthetic cases of research R17 (`tests/api/make_cases.py`, `cases.json`) to `golden_inputs.py` and capture their goldens from the pinned server. | T089; VIII. | Resolved: `goldens/README.md` uses `{log}`; the R17 cases are generated by `goldens/synthetic/make_cases.py` (listed in `goldens/synthetic/cases.json`, family `synthetic` in `goldens/golden_inputs.py`), and their goldens are under `goldens/shs-4.1.4/synthetic-*/`. |
| O5 | In `docs/shs-compatibility.md`: move the N6 row into its table; add the arithmetic difference (R20), the SQL plan depth example and the growing-log `/logs` difference to the documented differences; state that logs with lone surrogates are answered (API-11). | T089. | Resolved: `docs/shs-compatibility.md` (N6 row inside its table; arithmetic, SQL plan depth, growing-log `/logs` and lone-surrogate entries). |
| O6 | Commit the constitution amendment 1.2.0 drafted in research R21 (II, III, IV, VI with their Check lines, and the Scope sentence), on its own. | `/speckit.implement`. | Resolved: constitution 1.2.0, commit `64a1b13`. |
| O7 | Add an accepted change at the top of `docs/brief.md`. Draft: "**Accepted change, 30 December 2026 (owner decisions on `api`):** slice 001 is split into 001a (`analyse` and shared reading), 001b (`api`, every endpoint including SQL) and 001c (`serve`). `bloodpipe api PATH ENDPOINT` prints the History Server's body on stdout and exits 0 for 2xx, 2 for 400 and 404, and 3 for 500 and 503; for Jersey's own 404 it prints an empty body and a fixed note on stderr; on a terminal it refuses a body holding terminal controls, or a ZIP, with `UNSAFE_TERMINAL_OUTPUT`, exit 2. Section 5's synopsis gains `bloodpipe api PATH ENDPOINT` and `bloodpipe serve [--port N] [--bind ADDR]... PATH...`." | `/speckit.implement`. | Resolved: brief accepted change "owner decisions on `api`", commit `0c7b791`. |

## Needed changes in 001a's reading layer

These five additions change nothing in `analyse` (research R19). They must be accepted into 001a's `specs/001-analyse-plain-log/contracts/reading-layer.md`, with RL-03's "so 001b can rely on it unchanged" read as "unchanged after N1 to N5", by 001a's owner; this feature does not edit 001a's files, and `/speckit.implement` waits for the acceptance.

- **N1**: `json.pull_with(bytes, surrogates)`.
- **N2**: `Location.start_offset`.
- **N3**: `reopen(path, snapshot, limits)` with the identity check, skipping a ZIP's verification pass.
- **N4**: `LogSource.byte_cursor()`, the pull form of `bytes`.
- **N5**: `LogSource.size()` and `LogSource.member_crc32()`.

001a's files this feature edits once 001a's tasks have created them: `tests/contract/test_registry.py` and `report/registry.blood` (T019, T031), `report/limits.blood` is extended without editing (T032), `store/spill.blood` (T023, T033), and `cli/args.blood`, `cli/help.blood`, `main.blood`, `main_tests.blood` (T082, T084), where `api` stops being marked unavailable (001a CLI-04).

## Project structure

### Documentation (this feature)

```text
specs/001b-api/
├── spec.md                  # Behaviour, with Clarifications
├── plan.md                  # This file
├── research.md              # R1 to R21
├── data-model.md            # ShsLimits, JText, Request, Route, Catalogue, decoded events, StoreRecord, Answer, ZipPlan
├── quickstart.md            # Validation guide
├── contracts/
│   ├── engine.md            # The engine interface api and serve share (001c depends on it)
│   ├── cli.md               # api synopsis, parsing, streams, exit codes
│   └── registry.md          # Codes, notes and 500 explanations this feature adds
├── checklists/
│   └── requirements.md
└── tasks.md                 # /speckit.tasks output
```

### Source code (repository root)

The root package stays `bloodpipe`. New folders follow 001a's convention: modules with `*_tests.blood` beside them, no manifest of their own.

```text
main.blood                   # dispatches api
cli/
├── args.blood               # gains the api grammar
├── api.blood                # the api command: decode, load, answer, terminal check, write, exit
└── help.blood               # api --help; root help lists api as available
jackson/                     # ADR 0006, ported from spikes/shsjson/
├── writer.blood             # JWriter: DefaultPrettyPrinter layout, streaming
├── jdouble.blood            # Java's Double.toString (Schubfach)
├── pow10_table.blood        # generated by tools/gen_pow10.py
├── escape.blood             # Jackson's string escapes, over JText
├── jdate.blood              # SimpleDateFormat over the hybrid calendar
├── text.blood               # JText (WTF-8), UTF-16 views, ASCII case-insensitive search
└── ground_truth_tests.blood # the full JVM ground truth when tests/.out/gt/ exists
scala/
└── order.blood              # Scala 2.13 Map, HashMap, HashSet and mapFromJson order
shs/                         # the engine (contracts/engine.md)
├── engine.blood             # facade: decode_target, match_path, load, answer, close
├── limits.blood             # ShsLimits
├── target.blood             # request targets (from spikes/serve/wire.blood)
├── route.blood              # Jersey matching and parameter conversion
├── catalogue.blood          # PATH outcomes, merge of attempts, duplicates
├── listing.blood            # AppListingListener, prefix filter, halt and tail rule
├── decode.blood             # JsonProtocol decoding into events with JText
├── replay.blood             # ReplayListenerBus rules, last-line tolerance, stop points
├── status/
│   ├── live.blood           # live entities
│   ├── listener.blood       # AppStatusListener (history mode), write points, retention
│   ├── sql.blood            # SQLAppStatusListener
│   ├── plan_graph.blood     # SparkPlanGraph numbering
│   └── metric_format.blood  # MetricUtils.stringValue and Java's half-up formats
├── store/
│   ├── kv.blood             # record log, versions, indexes, positioned reads
│   └── tasks.blood          # per-stage task index, orders, quantile columns
├── answer.blood             # Answer, AnswerKind, Producer, Failure, Explanation
├── resources/               # applications, jobs, stages, tasks, executors, storage,
│                            # environment, sql, misc, threads, streaming
└── logs_zip.blood           # /logs: stored members, data descriptors, ZIP64
tools/
└── gen_pow10.py             # generates jackson/pow10_table.blood from its definition
tests/
├── api/                     # lib.py, zipwrap.py, make_cases.py, gen_large.py, measure_scale.py,
│                            # test_goldens.py, test_zip_input.py, test_cli.py, test_cases.py,
│                            # test_terminal.py, test_streams.py, test_ceilings.py,
│                            # test_logs_zip.py, test_oracle_sensitivity.py
├── jvm/                     # GroundTruth.java, run.sh, jars.sh (from spikes/shsjson/jvm/)
├── jackson/                 # test_ground_truth.py, test_pow10.py
├── determinism/run_api.sh
├── privacy/test_api_canaries.py
└── policy/                  # test_api_policy.py, test_exception_boundary.py
```

**Structure decision**: one package, as 001a. The engine is a module folder (`shs/`) behind one facade, so 001c imports `shs/engine.blood` only. The JSON writer and Scala order are separate folders because they have their own oracle (the JVM) and no History Server knowledge. Spikes are ported, never imported.

## Complexity tracking

The first four rows are the exceptions the constitution amendment of research R21 (owner item O6) records; each needs that amendment committed and its boundary test (T061) passing. The last three sit near a principle and are recorded for reviewers:

| Item | Why needed | Simpler alternative rejected because |
| --- | --- | --- |
| Principle VI's format, envelope and schema bullets and its Check line do not apply to `api` and `serve` bodies. Record: R21 (O6). | The brief requires the History Server's documents byte for byte. Boundary: T061 (`analyse` still compact with version fields), T050 (bodies equal goldens). | Wrapping bodies in Bloodpipe's envelope breaks every existing History Server client, which is the point of the command. |
| Principle IV's null-versus-zero and no-silent-loss rules give way to Spark's defaults and replay stops in `api` and `serve`. Record: R21 (O6). | The History Server shows zeros, -1 and skipped events; a different answer would be a parity difference. Boundary: T061 (`analyse` reports the same task as unmeasured). | Adding warnings to bodies changes the documents; refusing such logs refuses most real logs. |
| Principle III's bullet 1 "non-negative", bullet 3 and bullets 4 to 6 do not apply to `api` and `serve`; bullet 2 permits three classes of conversion (`Amount` read as a JSON double; `Long` to `Double` in task summaries and distributions; `Long` formatted as SQL metric text as Spark's `MetricUtils` and `Utils` format it), confined to the six functions R20 names. Record: R21 (O6). | The History Server's derivations are the contract; Spark's integers are signed and summaries are declared `Double`. Boundary: T061 (the conversions only in the six listed functions; `analyse` still non-negative), T045 (2^53 + 1). | Refusing a stage summary for one large value makes the endpoint unanswerable where the History Server answers. |
| Principle II's capture and allowlist rules are replaced for `api` and `serve` by parity, fixed stderr and API-13's terminal refusal. Record: R21 (O6). | Parity needs environment, properties and SQL text; a terminal allowlist cannot show History Server bodies. Boundary: T058 (stderr carries no input text), T054 (terminal refusal), T061 (`analyse` still prints no application name). | Redacting or allowlisting bodies breaks parity. |
| `@overflow(wrap)` in `scala/order.blood`'s hash functions, which 001a's source-policy test forbids elsewhere (principle III). | MurmurHash3, `Hashing.improve` and `String.hashCode` are defined as wrapping 32-bit arithmetic; they hash keys, never input counters. `tests/policy/test_api_policy.py` lists the allowed functions, so a new use fails. | Emulating wrap with checked 64-bit arithmetic and masks doubles the code the JVM vectors already prove. |
| An in-memory task index of 28 bytes per stored task, up to 10 million entries (about 280 MiB; principle V, LIM-03). | Answers need tasks per stage in task-ID order and retention needs completion order; payloads stay on disk. Bounded by `Limits.max_task_ends`, checked before insertion; T021 reaches it at a lowered limit and T056 at the real one. | Sorting the record log on disk at end of input needs about twice the scratch and still needs an index for retention during replay. |
| `INPUT_CHANGED` refuses `api` rather than marking it partial (principle IV). | An answer has no partial state to report; a body built from bytes that no longer exist would be a wrong answer. | Answering anyway hides the change from the caller. |
