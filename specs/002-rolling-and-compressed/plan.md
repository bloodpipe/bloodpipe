# Implementation plan: rolling, compressed and vendor event logs

**Feature directory**: `specs/002-rolling-and-compressed` (on `main`) | **Date**: 2026-12-31 | **Spec**: [spec.md](./spec.md)

**Governing revision**: `docs/brief.md` revision 1.0 with every accepted change through 30 December 2026; constitution 1.2.0; ADRs 0001 to 0009, in particular ADR 0003 (Zstandard) and ADR 0004 (task store). **Input**: brief section 17 applied to slice 002 ("Apply sections 5, 6 and 9 through 15"), section 18 T11 to T14, and the specifying session's instructions: AC-04, the T03 open questions, codecs gated on framing tests, ZIP from the outset, and every input for `analyse`, `api` and `serve`.

## Summary

Extend the shared reading layer so one PATH can be a single compressed file, a Spark v2 rolling directory, a Databricks rollover directory, or a ZIP of any of these. An inventory module lists a directory through a descriptor without following links, classifies entries by Spark's own grammar (`EventLogFileReaders.scala`, `EventLogFileWriters.scala` at `v4.1.4`), orders segments by index (or Databricks parts by `Rollover Number` from their first record), and reports layout facts that each command maps. A codec module chooses a decoder by signature: Zstandard ported from the T03 spike (ADR 0003), gzip over `std.compress.gzip`, and LZ4, Snappy and LZF behind a framing gate checked against Spark's own decoded digests. Segments stream one at a time through one decoder into 001a's line reader, with lines and locations per segment, truncation and corruption mapped by one fault table, and one 64 GiB budget per input. `analyse` keeps its replay unchanged and adds the slice's codes, the `source` family, segment count and compaction flag, and the Databricks metadata event; its schema takes the next minor version. 001b's engine loads the same segments per file as `FsHistoryProvider` does and writes `/logs` for sets, so `api` and `serve` match the History Server's goldens for every FX1 capture. Expected values come from `oracle/` (new vectors and reducer support, task OR1) and `goldens/shs-4.1.4/` (new synthetic goldens from the goldens owner).

## Technical context

**Language/Version**: Blood 0.0.26, pinned in `BLOOD_VERSION` (ADR 0001).

**Primary dependencies**: Blood `std` (`std.compress.zstd.Decoder` with `DecodeOptions.strict_window`, ADR 0003; `std.compress.gzip.Decoder`; `std.os` directory descriptors: `DirFd`, `BorrowedDirFd.fstatat`, `open_at_bytes`, `list_dir_into`, `o_nofollow`; `std.hash.crc32_from`); `uint` 0.1.0 (ADR 0002). Candidates, each needing a decision record before use: the first-party Blood packages `lz4` and `snappy` for raw block decoding (research R7, R8). No native library.

**Storage**: Unchanged: 001a's spill runs (ADR 0004) and 001b's record log in the private scratch directory. Nothing is extracted to disk.

**Testing**: `blood test` for units beside each module (`source/*_tests.blood`, `codec/*_tests.blood`); the Python harness under `tests/` for end-to-end goldens against `oracle/`, AC-04 equivalence, vendor samples, V09 reconciliation, History Server goldens through `goldens/check.py`, limits, determinism, privacy and offline runs; codec vectors from independent Python encoders and `fixtures/capture/scan.py`'s decoders.

**Target platform**: Apple Silicon macOS 15 or later and Linux x86-64, as 001a.

**Project type**: The existing single native command-line program; new module folder `codec/`, new modules `source/inventory.blood` and `source/rollover.blood`.

**Performance goals**: None claimed (section 14; slice 004). Design inputs from ADR 0003: about 2.5 MiB for Spark's default Zstandard window, about 152 MiB for a 64 MiB window.

**Constraints**: Offline; read-only inputs opened by descriptor without following links; one decoder live at a time; every ceiling checked before insertion or allocation; byte-identical JSON regardless of directory listing order; no names or vendor identifiers in `analyse` output.

**Scale/scope**: Up to 10,000 segments and 32,768 directory entries per input, 64 GiB decoded per input, 64 MiB codec windows, and 001a's and 001b's other ceilings.

No item above is left as "NEEDS CLARIFICATION"; [research.md](./research.md) records each decision, and the toolchain facts are confirmed by setup tasks before code depends on them.

## Constitution check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Each row answers the principle's **Check** line from `.specify/memory/constitution.md` 1.2.0.

| Principle | Check line | Answer | Result |
| --- | --- | --- | --- |
| I. Offline operation | No network, process-spawning or remote-storage dependency other than `serve`'s listener; offline run with network disabled and read-only input; `serve` non-loopback refusal. | No new capability: directory descriptors and decoders need `.Fs` only (confirmed by T010). No decoder is shelled out (ADR 0003). `tests/offline/run.sh` gains the slice's suites over a read-only copy of a rolling directory and a ZIP (T070). `serve`'s refusal test is 001c's, unchanged. | Pass |
| II. Input privacy | Every decoded and emitted text field named; V07 cases for each untrusted text field; every new fixture manifested or synthetic. | Decoded: the Databricks metadata's three approved keys ([data-model.md](./data-model.md#databricksmetadata-approved-keys)); names of entries and members, internal only. Emitted by `analyse`: only ordinals and the validated version and family (PRV-04). `tests/privacy/test_canaries.py` gains canaries and ANSI controls in file names, directory names and ZIP folder and member names (T036) and in the metadata's `Spark Version` and `SparkContext Id` (T053), before the code they cover; T068 re-runs them. New inputs: synthetic vectors under `oracle/vectors/`, FX1 captures with manifests, a compacted capture from the pinned History Server (FX2), and the Sync corpus listed in `fixtures/MANIFEST.md` (local only until reviewed). Symbolic links refused by descriptor checks (INV-03, INV-09). | Pass |
| III. Exact measured counters | Every metric maps to section 11 or to `docs/shs-compatibility.md`; section 12 and V06 cases listed. | No metric changes. The section 12 vectors and the V06 large-integer and overflow vectors run in every generated form (EQ-01, T033), so exactness holds through every codec and split. Index, rollover-number and offset arithmetic is checked (LIM-06; T025). | Pass |
| IV. Visible uncertainty | Each new failure mode has a code, status, exit and test; no unknown becomes zero. | [contracts/registry.md](./contracts/registry.md) lists nine new codes and five `HISTORY_SERVER_CANNOT_LOAD` cause rows, each with status, exit and a test task. Gaps, compaction, isolation and stream damage are partial, never silent; `api`'s silent reading of a compacted set follows the 1.2.0 exception for `api`. | Pass |
| V. Bounded resource use | Every growing structure with its ceiling and the test reaching it; graceful exit 6 at each new ceiling. | Inventory: `max_segments` and `max_directory_entries`; decoders: `max_codec_window_bytes`; decoded total: `max_decoded_bytes` across segments; `LoadedLog.files`: `max_directory_entries`, checked before insertion. The per-input scope of the segment ceiling for `api` and `serve`, against ADR 0009, is recorded with measurements in T073's record. Tests at each ceiling (T031, T082). The new directory-entry ceiling needs a decision record with measurements (T073). | Pass, with T073 before acceptance |
| VI. Deterministic versioned outputs | Schema validation and snapshots under two locales and time zones; published-field changes stated. | Schema 1.N is stated as a minor change: new codes, and values brief section 6 already defines for `source.family`, `segments` and `compacted` (research R16; T050). Bullet 3's "a minor release may only add optional fields" does not cover widening existing fields, so the amendment A1 drafted in research R16 must be committed first. Determinism suites run every new vector, plus directories created in two orders (T069). `api` bodies compared with goldens. | Fail until A1 is committed |
| VII. Native Blood builds | Pinned toolchain; every new dependency with its record; finish gate on both platforms. | Blood 0.0.26. Possible new dependencies `lz4` and `snappy` each get a decision record before use (T015, T016). Final phase runs the finish gate on both platforms (T080). | Pass |
| VIII. Fixture-driven compatibility | Every input variant has a named fixture with a manifest entry and expected outcome; the spec lists what stays unsupported. | Rolling (plain and Zstandard), Zstandard, LZ4, Snappy, LZF and abrupt: FX1 captures with `MANIFEST.json`. Compacted: FX2 capture (T005). gzip and Databricks rollover: Sync Computing (pinned in `fixtures/corpus.lock.json`) plus synthetic vectors. EMR: Sync Computing. Every refusal and partial case: synthetic vectors (T022, T023, T052). Unsupported: spec, Permitted exclusions; codecs failing their gate are recorded (T048). | Pass |
| IX. Independent test oracles | Each expected output names its oracle. | `analyse`: hand-written vectors and the reference reducer (OR1, T020 to T024 and T052); FX1 job outcomes and Spark's decoded digests as cross-checks. `api`: History Server goldens (existing FX1 and new synthetic, T006). Codecs: Spark's decoded digests and `scan.py`'s decoders. AC-04: equivalence between forms, with each form's expectation equal to the plain vector's hand-written one. Order: the approved manifest (T007). Tests precede code. | Pass |
| X. Reproducible performance claims | Any performance statement links its measurement. | None made. SO-12's memory bounds are limit tests. ADR 0003's figures are cited, not restated as claims. | Pass |

**Gate result (pre-research)**: pass on every principle except VI, which fails until the owner commits amendment A1 (research R16); `/speckit.implement` waits for it.

**Re-check after Phase 1 design**: unchanged: pass, except VI until A1. The design adds no network, process or clock use; the only new ceilings are recorded; the reading layer's split between refusals and facts (research R3) keeps `analyse`'s section 10 rules while letting `api` follow the History Server under the 1.2.0 exceptions.

## Brief and document inconsistencies recorded before implementation

Brief section 17 asks the plan to record these:

1. **"ZIP is a fixture transport only" (section 10)** is superseded by the accepted change "ZIP input from the outset". No action.
2. **"Require index 1 without compaction" versus "a gap marks partial" (section 10) and AC-03.** This plan reads a missing first segment as a gap (partial), not a refusal (spec clarification), which is a reading of the brief rather than a departure from it. Because "require" can also be read as a refusal, the owner confirms the reading (escalation E3), and a brief clarification records it.
3. **Directory recognition.** Spark recognises a rolling directory by its `eventlog_v2_` prefix; section 7's workflow uses `./before`. Recognition is by content (research R1); `docs/shs-compatibility.md` should list it for `api`.
4. **Unrelated files in a rolling directory.** Section 10 refuses them for `analyse`; the History Server ignores them, so `api` does (research R3). Recorded as a per-command mapping, not a brief change.
5. **Codec corruption in `api`.** The History Server's behaviour on a damaged stream depends on where its exception lands and is not reproducible; `api` refuses with `CORRUPT_STREAM`. A documented difference for `docs/shs-compatibility.md`.
6. **Zstandard windows above 64 MiB.** zstd-jni decodes a level-22 (128 MiB) window; Bloodpipe refuses it (section 13). A documented ceiling difference.
7. **gzip and Databricks rollover in `api`.** The History Server cannot list them; `api` refuses with a named cause (escalation E1). A rolling set with two status files is also refused, a documented difference: Spark's choice between them follows its listing order.
8. **`emr` evidence.** Section 6's "positive format evidence" is read as the `-amzn-` version tag (escalation E2).
9. **Schema minor version and slice 003.** Both slices add to the schema; the first to land takes 1.1 (research R16). The `tool_version` of the M2 build is an orchestrator decision.
10. **Section 13's ceiling list** has no directory-entry ceiling; T073 records the provisional 32,768 with measurements (constitution V).
11. **`docs/shs-compatibility.md` "Codecs" and "Compacted rolling logs" paragraphs** describe the prototype; they need rewriting for the product once this slice's goldens pass.

## Gate record

Filled in during implementation (tasks T048 and T073), so reviewers can see each conditional decision:

| Gate | Outcome | Evidence |
| --- | --- | --- |
| LZ4 framing (COD-06) | Passed, 31 December 2026: FX1 digests, 15 vectors, 9,000 fuzz cases with no unsafe acceptance. | `docs/decisions/0010-codecs.md`. |
| Snappy framing (COD-06) | Passed, 31 December 2026: FX1 digests, 10 vectors, 9,000 fuzz cases with no unsafe acceptance. | `docs/decisions/0010-codecs.md`. |
| LZF framing (COD-06) | Passed, 31 December 2026: FX1 digests, 11 vectors, 9,000 fuzz cases with no unsafe acceptance. | `docs/decisions/0010-codecs.md`. |
| Schema minor number (T019) | 1.2 (`schema/report-1.2.schema.json`): slice 003 merged first with 1.1 on 31 December 2026, and 1.2 is 1.1 with this slice's `source` changes. | `docs/plan.md` coordination notes. |
| Directory-entry ceiling measurements | 32,768 kept, provisional: about 0.3 s and 11 MiB at the ceiling, 2.3 s and 11.5 MiB for 10,000 segments with sidecars, on a loaded host (31 December 2026); two quadratic steps found and fixed. The `serve` worst case waits for phase 5. | `docs/decisions/0011-directory-entries.md`, `eval/results/002-inventory.json`. |

## Escalations for the owner

Each default below applies until the owner decides; each is brief-conformant.

| Item | Question | Default | Alternative |
| --- | --- | --- | --- |
| E1 | Should `api` and `serve` answer gzip files and Databricks rollover sets, which the pinned History Server cannot list? | Refuse with `HISTORY_SERVER_CANNOT_LOAD` and a named cause, as gate 2's "loads more" rule asks ("a clear error, never a wrong answer"). | Answer them as a documented extension, with no golden to check against; `docs/shs-compatibility.md` would list it. |
| E2 | Which evidence makes `source.family` `emr`? | Only the `-amzn-<digits>` tag in the validated Spark version; the Sync `emr_missing_sql_events` sample (`2.4.4`) reports `spark`. | Read a further approved key (for example a property name such as `spark.emr.*` in `Spark Properties`), which needs an accepted change, because the settings allowlist forbids reading other properties. |
| E3 | Is a rolling set whose first index is above 1 (no compaction) partial or refused? | Partial with `MISSING_SEGMENT`, as AC-03 treats a missing segment; recorded as a brief clarification or accepted change once confirmed. | Refused, reading section 10's "require index 1" as a validity rule. |

## Needed changes outside this feature

This feature edits only `specs/002-rolling-and-compressed/`. These changes belong to other owners:

| Owner | Change | Gates |
| --- | --- | --- |
| Goldens (GOLD) | Capture goldens from the pinned History Server for the synthetic inputs T006 lists (the one canonical list), add them to `goldens/golden_inputs.py`, extend the README's input list, and correct its sentence "`bloodpipe api` takes one log file or ZIP, never a directory". | T081, T082 (acceptance). |
| Fixtures (FX) | FX2: a compacted Zstandard rolling capture made by running the pinned 4.1.4 History Server's compactor (`spark.history.fs.eventLog.rolling.maxFilesToRetain=2`) over a copy of a rolling capture, with its manifest; and the approved Databricks order manifest `fixtures/vendor/databricks-rollover-order.json`, reviewed by hand before any Bloodpipe run. Optionally a redaction review of `sync-computing-logs`, so its expectations can run in pull-request tests. | T005, T007. |
| Oracle (OR1) | The vectors and reducer support listed in tasks T020 to T024 and T052, and the `schema_version` change in every expectation. | Phases 3 and 4. |
| `docs/shs-compatibility.md` | Rewrite "Codecs" and "Compacted rolling logs"; add the documented differences of inconsistencies 3, 5, 6 and 7, and SHS-09's unsuffixed files. | T076, T082. |
| `docs/decisions/` | A codec decision record (gate outcomes, `lz4` and `snappy` package choices) and a ceiling record for `max_directory_entries`; numbered at the next free number when written, since slice 003 may add records too. | T048, T073. |
| `specs/001-analyse-plain-log/contracts/` | `reading-layer.md` accepts N6 to N13; `fields.md`, `text-output.md` and `cli.md` take [contracts/cli.md](./contracts/cli.md)'s changes; the registry's `UNSUPPORTED_LAYOUT`, `UNSUPPORTED_INPUT`, `UNSUPPORTED_CODEC` and `NO_USABLE_EVENTS` messages and meanings change. Done by this slice's task T019 after 001a's owner accepts N6 to N13. | Phase 2. |
| `specs/001b-api/contracts/engine.md` and `specs/001c-serve/contracts/cli.md` | Accept [contracts/engine-additions.md](./contracts/engine-additions.md) and the PATH table; applied by T067. | Phase 5. |
| `schema/` | `report-1.N.schema.json`, new fixtures, README's version list. | T050. |
| Constitution | Amendment A1 to principle VI bullet 3 (research R16), committed on its own by the owner. | `/speckit.implement`. |
| `docs/plan.md` | S002's status; the coordination of the schema minor version with S003. | Orchestrator. |
| `docs/brief.md` | Once the owner decides E3: a clarification or accepted change on a missing first segment (inconsistency 2). Once E1 or E2 is decided against the default: an accepted change. | Orchestrator; the defaults are readings of the brief, so they do not block implementation, and a different decision changes only the tests named in tasks T022, T052 and T061. |

## Project structure

### Documentation (this feature)

```text
specs/002-rolling-and-compressed/
├── spec.md                  # Behaviour, with Clarifications
├── plan.md                  # This file
├── research.md              # R1 to R20
├── data-model.md            # Inventory, segments, codecs, boundaries, rollover, LoadedLog
├── quickstart.md            # Validation guide
├── contracts/
│   ├── registry.md          # New codes, widened codes, api causes
│   ├── reading-layer.md     # N6 to N13 on 001a's reading layer
│   ├── engine-additions.md  # Changes to 001b's engine
│   └── cli.md               # PATH forms, help, text, fields, schema 1.N
├── checklists/
│   └── requirements.md
└── tasks.md
```

### Source code (repository root)

The root package stays `bloodpipe`; new folders follow 001a's convention (modules with `*_tests.blood` beside them, no manifest of their own).

```text
codec/
├── stream.blood             # CodecStream interface, StreamBoundary, the fault table
├── zstd.blood               # ported from spikes/zstd/codec.blood (ADR 0003)
├── gzip.blood               # std.compress.gzip wrapper and fault classifier
├── lz4.blood                # Spark's LZ4 block stream (gated)
├── snappy.blood             # snappy-java stream (gated)
├── lzf.blood                # compress-lzf chunks (gated)
├── xxhash32.blood           # XXHash32 for LZ4 checksums
└── vectors/                 # committed synthetic codec vectors and expected.tsv
source/
├── inventory.blood          # directory listing, grammar, ordering, InventoryReport (new)
├── rollover.blood           # Databricks first records and ordering (new)
├── open.blood               # directory descriptors (changed)
├── sniff.blood              # codec selection instead of refusal (changed)
├── zip.blood                # set membership, multi-member verification (changed)
├── lines.blood              # per-segment numbering (changed)
└── reading.blood            # facade: multi-segment LogSource (changed)
spark/
├── events.blood             # DBCEventLoggingListenerMetadata (changed)
├── project.blood            # its approved keys (changed)
└── version.blood            # version from metadata; -amzn- tag (changed)
replay/reducer.blood         # segment-aware locations; family evidence (changed)
report/                      # registry.blood, model.blood, limits.blood, warnings.blood (changed)
render/                      # json.blood, text.blood, views.blood: source and segment locations (changed)
cli/                         # help.blood, fields.blood (changed)
shs/                         # 001b's engine: catalogue, listing, replay, logs_zip (changed after 001b lands)
schema/report-1.N.schema.json
tests/
├── codec/                   # make_vectors.py, zframes.py, fuzz_diff.py (unit tests stay in codec/*_tests.blood)
├── inputs/                  # test_rolling.py, test_codecs.py, test_equivalence.py, test_vendor.py, make_sets.py
├── golden/                  # test_captures.py (extended), test_v09.py
├── api/                     # test_goldens.py and zipwrap.py (extended), make_set_cases.py, test_sets.py
├── serve/                   # test_sets.py
├── limits/                  # test_codec_limits.py, test_inventory_limits.py, measure_inventory.py
└── ...                      # 001a's and 001b's suites, extended where named in tasks.md
```

**Structure decision**: decoders in their own `codec/` folder (brief section 9's `codec` module), independent of Spark semantics and tested against Spark's digests; inventory beside the existing `source/` modules, behind the same facade, so `analyse` and the engine consume one interface.

## Complexity tracking

No principle is violated, so no exception record is needed. These choices sit near a principle and are recorded for reviewers:

| Item | Why needed | Simpler alternative rejected because |
| --- | --- | --- |
| The reading layer reads Databricks first records (event semantics in the layer, against 001a's RL-01 "no event semantics"). | Order must be known before replay; the brief forbids ordering by name or time. Bounded to one line per part and three approved keys (RL-06). | Replaying parts in an arbitrary order and sorting afterwards needs every part's events held at once. |
| `api` ignores files `analyse` refuses (principle IV's "classified separately"). | The History Server ignores them; refusing would fail gate 2's "loads more". The 1.2.0 exception for `api` covers it. | One policy for both commands breaks either section 10 or parity. |
| A new provisional ceiling (`max_directory_entries`). | A directory copied from HDFS holds a `.crc` file per segment. T073 records it with measurements. | Reusing 10,000 entries would cap such directories at about 5,000 segments. |
