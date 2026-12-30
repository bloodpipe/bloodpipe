# Implementation plan: analyse one plain Spark event log

**Feature directory**: `specs/001-analyse-plain-log` (on `main`) | **Date**: 2026-12-30 | **Spec**: [spec.md](./spec.md)

**Governing revision**: `docs/brief.md` revision 1.0 with the accepted changes of 29 and 30 December 2026, including the owner decisions on slice 001 (unmeasured task ends, ZIP input, `UNTESTED_VERSION`) and the revised report contract after the failed U0 gate (speculative count, `LEGACY_ATTEMPT_ID`, `settings`, `--summary`, `--fields`, self-describing help). **Input**: brief section 17, "Apply sections 5, 6 and 9 through 15 for slice 001. Use the pinned Blood toolchain and M0 storage decision. Define the schema, reducer keys, safe reader, error registry, fixtures, offline test commands and platform checks. Record any inconsistency before implementation."

## Summary

Build `bloodpipe analyse PATH [--json] [--top N] [--summary | --fields NAMES] [--strict]` for one plain Spark listener JSON Lines file, given directly or as the one event member of a ZIP archive read by a bounded streaming reader of our own (research R16). A bounded line reader feeds a zero-allocation `std.json.Pull` projection of approved keys; a replay state machine keeps application, job and stage-attempt state in memory and sends every task start and end to the sorted spill-run store of ADR 0004; at end of input three sorted passes give exact deduplication, winner selection, medians and totals in `uint.U128` checked arithmetic; a frozen report is ranked, given findings and warnings, and rendered as section 6 JSON (full, summary or selected-fields view) or section 5 text, with `settings`, `tasks.speculative` and `unmeasured_attempts` from the accepted changes. Every outcome maps to a registry code and a section 5 exit code. Expected values come from `oracle/` only.

## Technical context

**Language/Version**: Blood 0.0.26, pinned in `BLOOD_VERSION` (ADR 0001); `toolchain: "0.0.26"` in `package.blood`.

**Primary dependencies**: Blood `std` (`std.json.Pull` with `Surrogates.Reject`, `std.sys.Fs`, `std.sys.Signals`, `std.sys.Random`, `std.bytes`, `std.compress.gzip.Decoder` and `std.hash.crc32_from` for ZIP members); `uint` 0.1.0 from tag `v0.0.26` for `U128` accumulators (ADR 0002). No native library.

**Storage**: Sorted spill runs with a k-way merge in a private per-process scratch directory, created only when input exceeds one buffer (ADR 0004; research R8). No database, no cache, nothing persistent.

**Testing**: `blood test` for units beside each module; a Python 3 standard-library harness under `tests/` for end-to-end goldens against `oracle/`, damaged inputs, determinism, privacy, limits, offline runs and source policy; `jsonschema` (pinned, test harness only) for schema validation (research R11).

**Target platform**: Apple Silicon macOS 15 or later and Linux x86-64 (glibc 2.34 or later, x86-64-v3), per ADR 0001.

**Project type**: Single native command-line program (the existing root package `bloodpipe`).

**Performance goals**: None claimed in this slice (brief section 14; SC-05 belongs to slice 004). Design inherits the measured M0 characteristics: about 190 MB/s projection (ADR 0002) and about 2.7 million task ends per second into the store (ADR 0004).

**Constraints**: Offline; read-only input; exact arithmetic with exit 6 on overflow; every section 13 ceiling enforced before insertion; byte-identical JSON; no raw input text in output.

**Scale/scope**: Up to 10 million task attempts, 100,000 stage attempts and 100,000 jobs per log; 16 MiB per line; 64 GiB per input; 4 GiB scratch.

No item above is left as "NEEDS CLARIFICATION"; [research.md](./research.md) records each decision.

## Constitution check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Each row answers the principle's **Check** line from `.specify/memory/constitution.md` (version 1.1.0, amended on 30 December 2026 in commit `4693d90`).

| Principle | Check line | Answer | Result |
| --- | --- | --- | --- |
| I. Offline operation | No network, process-spawning or remote-storage dependency; tests include an offline run with the network disabled and a read-only input directory. | No network or storage dependency; `.Net` is not a granted capability, so `blood check` refuses network use. `.Process` is granted only because `std.sys.Signals.Live` needs it (research R2); a source policy test forbids process-spawning calls. `tests/offline/run.sh` runs the suite under a network sandbox with a read-only input directory. | Pass |
| II. Input privacy | The plan names every decoded field and every emitted text field; tests include V07 canaries for each untrusted text field touched; every new fixture has a manifest entry or is synthetic. | Decoded fields: [data-model.md](./data-model.md#approved-keys). Emitted text is only numbers, registry codes, fixed messages, the validated version string and the eleven allowlisted settings in their validated plain form; ZIP member names are never emitted ([contracts/registry.md](./contracts/registry.md), [contracts/text-output.md](./contracts/text-output.md)). `tests/privacy/test_canaries.py` plants canaries and ANSI controls in `App Name`, `App ID`, `User`, `Spark Version`, `Failure Reason`, `Kill Reason`, stack traces, SQL descriptions, environment properties (allowlisted keys with non-plain values and every other key), ZIP member names, host names and the file name. New inputs are synthetic vectors under `oracle/vectors/` or reviewed FX1 captures. | Pass (constitution 1.1.0) |
| III. Exact measured counters | Every metric maps to a section 11 row; section 12 vectors and V06 cases are listed as tests. | Eight metrics map one to one onto section 11 ([data-model.md](./data-model.md#metricaggregate)). Tests: all nine oracle vectors; V06 empty samples (idle), half-millisecond median, a `u64`-max counter, accumulator overflow to exit 6. Zero baseline, threshold equality and just-over belong to `diff` and `check` (slices 003 and 005). | Pass |
| IV. Visible uncertainty | Each new failure mode has a registry code, a status, an exit code and a test; no path turns unknown or missing into zero. | [contracts/registry.md](./contracts/registry.md) lists every code with status and exit; tasks give each a test. Null and zero stay distinct through `MetricAggregate` (`samples` versus `measured_attempts`, with `unmeasured_attempts` reported separately). | Pass (constitution 1.1.0) |
| V. Bounded resource use | Every growing structure has a ceiling and a test that reaches it; tests show graceful exit 6 at each ceiling. | [research.md](./research.md) R9 lists every structure, its ceiling and its test. | Pass |
| VI. Deterministic versioned outputs | Schema validation and stdout snapshots under two locales and time zones; published-field changes state major or minor. | `tests/contract/test_schema.py`; `tests/determinism/run.sh` (research R10). Schema 1.0 is the first publication; codes are pattern-typed so later codes are minor changes (research R14). | Pass |
| VII. Native Blood builds | Pinned toolchain and every new dependency with its decision record; tasks end with the finish gate on both platforms. | Blood 0.0.26 (ADR 0001); `uint` 0.1.0 (ADR 0002); no other product dependency. The final phase runs `blood check`, `lint`, `test`, `build` and `tests/run.py` on macOS arm64 and Linux x86-64 in CI. | Pass |
| VIII. Fixture-driven compatibility | Every input variant in scope has a named fixture with a manifest entry and expected outcome; the spec lists what stays unsupported. | Plain 3.5.10 and 4.1.4: FX1 `plain` and `abrupt-plain` captures with their `MANIFEST.json`. Synthetic variants: `oracle/vectors/`. ZIP: synthetic ZIP vectors built by `oracle/vectors/generate.py` from the plain vectors, the Sync Computing `emr.zip` and `databricks.zip` from the fetched corpus (manifested in `fixtures/MANIFEST.md`), and a History Server `/logs` ZIP captured from the pinned FX1 Spark 3.5.10 image (fixture task in tasks.md). Unsupported inputs: spec, Permitted exclusions; each refusal has a test input (a real FX1 `zstd`, `lz4`, `snappy` and `lzf` file, synthetic unsafe, nested, rolling, encrypted and corrupt ZIPs, an array and a pretty-printed file). | Pass |
| IX. Independent test oracles | Each expected output names its oracle. | JSON goldens name `oracle/vectors/<name>/expected.json`; capture goldens name `oracle/reduce.py`; text goldens name [contracts/text-output.md](./contracts/text-output.md) worked examples or hand derivations recorded beside them. Tests are written to fail before the code (tasks). | Pass |
| X. Reproducible performance claims | Any performance statement links to its raw measurement. | This slice makes no performance statement; the figures in Technical context cite ADRs 0002 and 0004, which hold their raw measurements. | Pass |

**Gate result (pre-research)**: pass, with no exception.

**C1 (resolved): constitution amendment.** Constitution 1.0.0 (ratified 2026-12-29) conflicted with two accepted changes of 30 December 2026: principle II excluded all environment values from output, while `settings` emits eleven allowlisted `Spark Properties` values (spec FR-01.9), and principle IV nulled a total when any terminal attempt lacked a counter, while an attempt without `Task Metrics` is now unmeasured (spec FR-01.4a). Governance says the brief wins and the constitution is amended to match. The orchestrator committed version 1.1.0 on its own in `4693d90`, using the wording drafted here, and scoped principle II's exclusions to the output of `analyse`, `diff`, `check` and `tui`, which leaves room for the later `api` and `serve` direction.

Section 2 of the brief also lists a "live History Server replacement" as out of scope. The later direction change (`bloodpipe api` and `serve`) lifts that for those commands only and is not part of this specification (see below).

**Re-check after Phase 1 design**: pass against constitution 1.1.0. The design adds no dependency, no network or process use, and no unbounded structure. One item needs watching rather than an exception: the `.Process` capability (principle I), guarded by the source policy test and recorded in research R2.

## Brief inconsistencies recorded before implementation

Brief section 17 asks the plan to record these before implementation. Only item 6 makes behaviour stricter than the brief, and only at the 10-million ceiling; none of the others changes product behaviour, so none needs an accepted change before this slice proceeds; the orchestrator may still choose to note items 1 and 2 in the brief.

1. **Slice scope versus section 12.** Section 17 assigns FR-04 and AC-05 to no slice-001 story, but asks slice 001 to "include the section 12 baseline", whose expected result includes two findings; section 18 places T15 and T16 in slice 003. This plan implements the three findings in slice 001 (spec Clarifications) and leaves slice 003 the comparison work.
2. **Spark 4.1.4 defaults.** Section 10 notes that Spark 4.1.4 writes Zstandard rolling logs by default, yet M1 reads one plain file. A default 4.1.4 log is therefore refused until slice 002. Recorded in [quickstart.md](./quickstart.md).
3. **ADR 0001 decision 6.** Its placeholder exit 1 for unimplemented commands is superseded by exit 2 (spec CLI-04); ADR 0001 labelled the placeholder as lasting "until slice 001".
4. **Oracle readings.** The reference reducer differs from the clarified spec in the twenty-five places listed in research R12, from whole-file `INVALID_UTF8` to the validation of the extra task counters. Task OR1 updates the oracle by hand before the affected goldens are trusted (T006 in [tasks.md](./tasks.md)). The new report fields change all nine committed expectations, which OR1 updates by hand.
5. **Section 9 SQLite preference and section 13 "database" wording.** Already resolved by the accepted change of 30 December 2026 (ADR 0004).
6. **"10 million distinct task attempts" (section 13).** Distinctness is known only after the identity merge, but section 13 asks for the check before insertion. The plan therefore counts task-end records and task-start records separately, repeats included (research R8). That is stricter than the brief by the number of repeated records, which section 12's variant D shows to be rare. Recorded rather than changed.
7. **Task record width versus ADR 0004.** The spike's 128-byte record packs identifiers into u32, which would reject valid u64 identifiers that section 11 and spec IN-04 accept. This slice uses 144-byte task-end records and separate 64-byte task-start runs (research R8). The store design in ADR 0004 is unchanged. Its scratch figures (about 171 bytes per task end) rise to an estimated 2.8 GB at both 10-million ceilings, still inside 4 GiB. T033 measures the real figure.
8. **The section 6 idle example.** Section 6 calls its idle report a complete contract test, but the accepted changes of 30 December 2026 add `settings`, `tasks.speculative` and `unmeasured_attempts`, which it lacks. The contract test therefore uses the example with those fields added (all null or 0, as an idle log implies), and the brief's example should be updated to match. Nothing else in the brief needs changing for this slice.
9. **Missing `Task End Reason` on skeletal logs.** U0 found that the SparkDoctor skeletal logs lack `Task End Reason` as well as `Stage Attempt ID`. The accepted change defaults only the attempt ID, so their task ends stay invalid records, and those U1 tasks may still fail. Recorded for the owner, not changed.
10. **SC-01 and SC-06.** Replaced by the utility evaluation on 29 December 2026; U0 failed twice (`eval/results/U0.md`, `eval/results/U0-run2.md`); this slice's implement step now waits for utility gate U3 (`docs/utility-gate-2.md`) and the re-specification `docs/plan.md` schedules after it.

## Project structure

### Documentation (this feature)

```text
specs/001-analyse-plain-log/
├── plan.md                  # This file
├── spec.md                  # Behaviour, with Clarifications
├── research.md              # Phase 0 decisions
├── data-model.md            # Phase 1: entities, approved keys, orderings
├── quickstart.md            # Phase 1: validation guide
├── contracts/
│   ├── report.schema.json   # JSON Schema 2020-12, analyse envelope and errors
│   ├── registry.md          # The finite code registry
│   ├── cli.md               # Synopsis, parsing, streams, exit codes
│   ├── text-output.md       # Text layout and worked examples
│   ├── fields.md            # The JSON field dictionary that analyse --help prints
│   ├── reading-layer.md     # The shared reading layer interface (001a to 001b)
│   └── examples/            # Hand-written error envelopes
├── checklists/
│   └── requirements.md      # Spec quality checklist
└── tasks.md                 # Phase 2 (/speckit.tasks)
```

### Source code (repository root)

The root package stays `bloodpipe` (namespace `bloodpipe`, entry `bloodpipe.main`). Internal folders keep the namespace without their own manifest, following `blood guide style`; each module has its tests beside it in `*_tests.blood`. The module split follows brief section 9's suggested modules.

```text
package.blood                # caps [.Env, .Fs, .Stdio, .Random, .Process]; deps: uint
package.lock
main.blood                   # entry: provide host layers, run, write, exit
main_tests.blood             # existing --version and --help tests, updated
cli/
├── args.blood               # CommandLine parsing (CLI-01 to CLI-06)
├── run.blood                # analyse pipeline wiring, Outcome and exit mapping
├── fields.blood             # the field dictionary (contracts/fields.md) for help
└── help.blood               # root and self-describing analyse help
source/
├── open.blood               # open, fstat snapshot, change detection, limits on size
├── sniff.blood              # codec, archive and format signatures (research R4)
├── zip.blood                # bounded streaming ZIP reader and membership rules (research R16)
├── reading.blood            # the shared reading layer facade (contracts/reading-layer.md), used by analyse and 001b's api
├── json.blood               # shared JSON pull parser: parse_counter and read_raw (Phase 2)
└── lines.blood              # bounded LineReader (ported from spikes/reader)
spark/
├── project.blood            # approved-key projection, reading numbers through source/json.blood
├── events.blood             # event, reason and job-result enumerations
├── version.blood            # Spark Version grammar and tested matrix
└── settings.blood           # allowlisted settings and their plain-value grammar
metrics/
├── exact.blood              # parse_counter, Sum over U128, checked ops, ratio, half-ms
└── aggregate.blood          # MetricAggregate and DurationStats
store/
├── record.blood             # 144-byte task-end record, 64-byte task-start and 56-byte later-run encodings
├── scratch.blood            # private directory, budget, clean-up
└── spill.blood              # sorted runs, heap merge, three orders
replay/
├── reducer.blood            # application, job and stage-attempt state; feeds the store
└── finalise.blood           # identity, winner and duration passes; EOF resolution
report/
├── model.blood              # frozen report types
├── registry.blood           # codes, messages, effects, exits
├── warnings.blood           # tally and grouping
├── findings.blood           # LONG_TASK_TAIL, DISK_SPILL, FAILED_ATTEMPTS
├── rank.blood               # stage ordering and top N
└── limits.blood             # Limits with brief defaults
render/
├── json.blood               # compact writer and envelope (ported emit.blood)
├── views.blood              # summary and fields views from the frozen report
└── text.blood               # text layout, summary layout and units
schema/
├── report-1.0.schema.json   # published copy of contracts/report.schema.json (FR-08.3)
├── fixtures/                # hand-written report and per-error-code envelopes
└── README.md                # section 6 version rules
tests/
├── run.py                   # runs every suite below
├── setup.sh                 # opt-in: .venv with pinned jsonschema
├── requirements.txt         # hash-pinned test-harness dependencies
├── lib/harness.py           # build path, run binary, compact JSON, oracle loading
├── golden/                  # test_vectors.py, test_captures.py, test_views.py, text/*.txt
├── inputs/                  # test_damaged.py, test_zip.py; make_inputs.py for refused formats
├── contract/                # test_schema.py, test_registry.py, test_fields.py
├── cli/                     # test_exit_codes.py
├── determinism/run.sh
├── privacy/test_canaries.py
├── limits/                 # test_ceilings.py, test_zip_memory.py
├── offline/run.sh
└── policy/test_source_policy.py
oracle/                      # OR1: new vectors and reducer updates (hand-written)
.github/workflows/ci.yml     # adds tests/run.py and the root package's new tests
```

**Structure decision**: one Blood package with module folders, plus a Python end-to-end harness. Spikes stay where they are and are ported, not imported, because spike packages are not product dependencies. New expectations live in `oracle/` under its own rules, never in `tests/`.

## Complexity tracking

No constitution principle is violated under version 1.1.0, so no exception record is needed. The table records the one design choice that sits near a principle, for reviewers:

| Item | Why needed | Simpler alternative rejected because |
| --- | --- | --- |
| `.Process` capability granted (principle I). | `std.sys.Signals.Live` requires it; clean-up on SIGINT and SIGTERM is a section 13 requirement. | Leaving signals at their default leaves scratch files behind on Ctrl-C, which section 13 forbids. The capability is unused otherwise, and `tests/policy/test_source_policy.py` fails on any process-spawning call. |

## Split of slice 001 (30 December 2026)

After gate U3 passed (`eval/results/U3.md`), the owner split slice 001 into three Spec Kit features:

| Part | Feature directory | Contents | Plan gate |
| --- | --- | --- | --- |
| 001a | `specs/001-analyse-plain-log/` (this plan) | `analyse`, the shared reading layer (RL-01 to RL-03), the counter projection (CNT-01). | Planned here. |
| 001b | `specs/001b-api/` | `api`, every endpoint in `docs/shs-compatibility.md`, SQL included; acceptance by the parity harness `eval/parity/`. | ADR 0006 (spike SP2). |
| 001c | `specs/001c-serve/` | `serve` on loopback. | ADR 0005 (spike SP1). |

What the split changes here:

- **Shared reading layer.** The modules `source/open.blood`, `source/sniff.blood`, `source/zip.blood` and `source/lines.blood`, with the JSON pull parser and exact integer reads, form a layer with no event semantics, behind the facade `source/reading.blood` fixed in [contracts/reading-layer.md](./contracts/reading-layer.md). 001b plans its Spark-faithful decoding against that contract; the layer's own unit tests (RL-03) keep it stable.
- **Counter projection (CNT-01).** The projection now decodes and validates all 36 `Task Metrics` counters Spark 4.1.4 writes ([data-model.md](./data-model.md#approved-keys)), but the task store keeps only the nine counters behind the eight metrics `analyse` reports. Storing the other 27 would add about 220 bytes per task end, roughly 2.2 GB more at the 10-million ceiling, which the 4 GiB scratch budget cannot absorb with the other runs, so storing them waits for slice 003, which exposes them (research R18). Validating them is deliberately stricter: a malformed value in any of them makes the task end an invalid record (spec clarification on CNT-01).
- **No network in 001a.** `serve`'s loopback listener belongs to 001c, so the source policy test T092 stays as it is: it forbids `.Net` and network APIs in this build. 001c amends it.
- **Commands.** `api` and `serve` are commands this build lacks until 001b and 001c land (spec CLI-04).
