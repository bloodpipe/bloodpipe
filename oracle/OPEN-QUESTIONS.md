# Open questions

This file records where the brief, slice 001a's spec (`specs/001-analyse-plain-log/`) or slice 003's spec (`specs/003-findings-and-diff/`) leaves a value open that the oracle needs. Closed questions keep their numbers, because `expected.json` files and the spec cite them. For an open question, the oracle takes the most literal reading for now, and the vectors and reducer follow it. To settle one, record the answer in the spec's Clarifications, then update the affected `expected.json` by hand.

## Closed by slice 001's clarifications

Each of these was answered in `spec.md` Clarifications (session 2026-12-30). The oracle follows the answer:

| OQ | Question | Answer | Where the oracle shows it |
| --- | --- | --- | --- |
| OQ-1 | How a half-millisecond median is written. | `"1000.5"`; a whole median stays `"1000"`. | `half-ms-median`. |
| OQ-2 | Whether variant D is partial. | No: complete with one informational `DUPLICATE_EVENT`. | `variant-d`. |
| OQ-3 | The sign of a positive difference. | Closed by slice 003 (below). | `diffs/b-vs-c.json`. |
| OQ-4 | Variant D's coverage counts. | `records` 25, `ignored` 0. | `variant-d`. |
| OQ-5 | Whether a missing counter is a defect. | No: null total, fewer samples, no warning. | `variant-m`. |
| OQ-6 | Which fields are identifiers. | `stage_id`, `attempt_id`, `task_id`, `index`, `attempt`, `slowest_task_id` are strings. | Every stage row. |
| OQ-7 | Which attempts `slowest_tasks` lists. | Winners only. | `speculative-success`. |
| OQ-8 | Counters the brief does not mention. | A measured zero (vector design). | Every section 12 vector. |
| OQ-9 | Reasons outside the brief's list. | `TaskResultLost` failed; `UnknownReason` other with no warning; any other string other, `UNKNOWN_TASK_END_REASON`, partial. | `task-reasons`, `unknown-task-reason`. |
| OQ-10 | The code registry. | `contracts/registry.md`. `INVALID_UTF8` is dropped: invalid UTF-8 makes one line invalid. | Every vector; `check.py` reads the messages from `registry.md`. |
| OQ-11 | Validating `spark_version`. | The grammar in `data-model.md` `ApplicationState`; otherwise null and `INVALID_VERSION`. | `invalid-version`, `many-warnings`. |
| OQ-12 | A terminal attempt with no `Task Metrics`. | Owner decision: unmeasured, counted in `unmeasured_attempts`, no effect on totals or samples. | `killed-no-metrics`. |
| OQ-13 | Task starts. | Used, not ignored; an unmatched start marks partial. | `unmatched-task-start`, `mixed-attempt-ids`. |
| OQ-14 | The diff shape. | Closed by slice 003 (below). | `diffs/`. |

## Closed by slice 003's clarifications

Each of these was answered in `specs/003-findings-and-diff/spec.md` Clarifications (session 2026-12-31). The oracle follows the answer:

| OQ | Question | Answer | Where the oracle shows it |
| --- | --- | --- | --- |
| OQ-3 | The sign of a positive difference. | JSON keeps no plus sign and a leading `-` for a negative value; a percentage that rounds to zero is `"0.00"`, never `"-0.00"`. Text mode writes `+` (TXT-06), which the oracle does not render. | `diffs/b-vs-c.json`, `diffs/c-vs-b.json`. |
| OQ-14 | The diff shape. | `data-model.md` `DiffResult`: `baseline` and `candidate` (each side's full result at five stage rows), `comparability`, `reasons`, `settings_changes` and the 15 `deltas`, in the full envelope with `command` `diff`; errors carry `error.side`; `--summary` is `DiffSummaryResult`. | Every file in `diffs/`. |

## Readings for slice 003

These are places where slice 003's spec leaves a case open; each states the reading the oracle takes.

### OQ-26: settings of different kinds always differ

The owner's E1 decision compares sizes as bytes, booleans ignoring case and numbers by exact value, but does not say what happens when the two values are of different kinds. Spec CMP-07 and its Clarifications read the decision as "values of different kinds always differ": a plain number against a size (`4096` against `4g`) raises `SETTINGS_CHANGED`, because a bare number's unit depends on the property's default, which Bloodpipe does not read. The oracle follows that reading (`settings-kind-differs`). It also applies it to a boolean against a number (`1` against `true`), which no pair tests.

### OQ-27: `settings_changes` for an inconclusive comparison

Spec CMP-08 says comparability and `reasons` are still reported when a side is partial, but does not name `settings_changes`. The oracle computes it in every non-error comparison, partial sides included, because it is the evidence behind `SETTINGS_CHANGED` in `reasons`, and the two must agree. No pair has both a partial side and a setting change.

### OQ-28: local and remote shuffle bytes compared separately in duplicate detection

001a's `TaskRecord.metric_values` stores `Local Bytes Read` and `Remote Bytes Read` as separate values, and slice 003 says a repeat is exact only when every projected field is equal. The oracle before slice 003 compared only their sum. It now compares them separately, so a repeat that moves bytes between local and remote is a `CONFLICTING_EVENT`. No vector moves bytes that way, so no expectation changed.

### OQ-29: a zero-length task interval

A task attempt with `Finish Time` equal to `Launch Time` is timed (001a) with duration 0. Clipped, its interval is empty, so it adds nothing to `busy_ms` or to the job-and-task union, and it is not counted in `untimed_task_attempts`. The spec says an empty clipped interval contributes nothing; the oracle applies that to intervals empty before clipping too. `task-time` holds one.

### OQ-30: what JSON mode recognises in a `diff` usage error

Spec CLI-12 recognises JSON mode when `--json` precedes any `--`. The oracle treats any argument equal to `--json` before the first `--` as recognising JSON mode, including one in the position of `--fields`'s value (`--fields --json`), which is then an unknown field name. No view tests that case.

### OQ-31: the envelope rows of `diff --help`

Slice 003's `contracts/cli.md` says `diff --help` prints "every row of fields.md's `diff` sections", which are the full and summary result. A `diff` document's envelope (`schema_version` to `error.message`, and `error.side`) is also part of what a consumer reads and of the 1.1 schema's `diff` shape. Bloodpipe prints the envelope rows of `analyse --help` (001a's, with slice 003's envelope changes), adds `error.side` after `error.message`, then the full and summary rows. `tests/contract/test_fields.py` checks that set against the schema's `diff` paths, view by view (task T066 reading).

### OQ-32: where the 1.1 schema fixtures live

`contracts/schema-1.1.md` section 6 adds 1.1 fixtures to `schema/fixtures/`, two of them rewritten 1.0 names (`analyse-idle.json`, `analyse-summary-baseline-b.json`), while task T054 still validates "the 1.0 fixtures against the 1.0 schema". Both sets are kept: the 1.0 fixtures stay where they were, and the 1.1 ones are in `schema/fixtures/1.1/`. An `analyse` error under 1.1 differs from its 1.0 fixture only in `schema_version`, so the schema test compares Bloodpipe's errors with the 1.0 fixtures after that one substitution (task T066 reading).

### OQ-33: how the order of the two scratch directories is observed

Task T052 names a test-only `scratch_events()` log. Blood has no global mutable state for a test-only switch, so each scratch directory records its own creation and removal, and the library entry point `run_diff` returns both sides' events in order beside the outcome; the binary ignores them. `cli/run_tests.blood` asserts that the baseline's directory is created and removed before the candidate's is created (task T066 reading).

### OQ-34: the constructed worst case of `diff --summary`

Research R27 sizes the worst case with every metric delta at `U128` maxima (4,806 bytes complete, 3,804 inconclusive). A delta with a baseline of 1 and a value of 2^128 - 1 has no printable percentage: 100 times the difference overflows, which is `ARITHMETIC_OVERFLOW`. The largest delta Bloodpipe can print uses the largest reachable total, 10^7 task ends of 2^64 - 1 each, against a baseline of 1. Built that way, with three stage rows of four codes per side, every changing reason and the maximum counts, the worst cases are 3,958 bytes complete and 3,758 bytes inconclusive (`compare/diff_tests.blood`), within the 6,144-byte ceiling (task T066 reading).

### OQ-35: the side of an interrupt during `diff`

Spec CMP-11 gives an error `side` when it is "raised while reading that input". A signal belongs to neither input, so Bloodpipe gives `INTERRUPTED` no side. `INTERRUPTED` writes no stdout document and its stderr line is 001a's, so the reading is not visible in any output (task T066 reading).

### OQ-36: how SO-23's peak memory is measured on macOS

SO-23 compares the peak resident memory of `diff` with the larger of two `analyse` peaks plus 8 MiB. On the macOS 15 runners (Darwin 24.6) the maximum resident set of `diff` came out 15 to 20 MB above `analyse` in every sample, while Linux agreed to within 50 KB. The same runs' peak physical footprint (CI run 52927670349 and quickstart run 52927662894) put `diff` at about 60.0 MB against `analyse` at 57.1 to 59.0 MB, within 1 MB: on macOS 15 the resident set also counts 35 to 55 MB of pages the allocator has freed and marked reusable, which the kernel's footprint leaves out. The excess is therefore not memory `diff` holds, and no product change was made. `tests/limits/test_diff_memory.py` takes the median of three runs of each command, compares the footprint on macOS and the maximum resident set on Linux, prints both for every sample, and keeps SO-23's bound unchanged (task T068 reading).

## Open

These arose while implementing slice 001a's clarified spec. Each states the reading the oracle takes.

### OQ-15: the order in which `--strict` detects defects

`registry.md` says located defects found while reading are detected in line order. Unlocated defects come after the last line: quarantines first, then registry row order. Three cases are not fixed by that:

- **Task-record conflicts.** Bloodpipe's task store finds repeated and conflicting task records only in the end-of-input merge (data-model.md `TaskRecord`). Literally, those defects are found after the last line, not while reading. The oracle treats every located defect as found at its own line, whatever the internal moment. It also treats the deferred legacy records the same way, so `--strict` never depends on when the store merges.
- **A fatal condition while reading.** An example is `MULTIPLE_APPLICATIONS` at line 23. The oracle gives `--strict` the first partial-marking defect on an earlier line, and otherwise the fatal code. Tolerant mode always gives the fatal code.
- **`NO_USABLE_EVENTS`.** It is decided after the last line. The oracle places it after the located defects and before the quarantines and unlocated codes. `invalid-only` therefore gives `INVALID_RECORD` under `--strict`, and `NO_USABLE_EVENTS` without it.

The alternative for the first case is to order task-record conflicts after every reading-time defect. That would change `--strict` on logs holding both kinds.

### OQ-16: which ZIP refusal wins when several apply

`data-model.md` lists the archive rules but not their precedence across members. The oracle scans the central directory in order. For each member, it checks an unsafe name or symbolic link first (`UNSAFE_ARCHIVE_MEMBER`), then encryption, method or disk (`UNSUPPORTED_ARCHIVE`). The first offending member decides. The feature checks apply to ignored members too: a `.DS_Store` stored with bzip2 refuses the archive. The alternative is to check every member's name before any member's features, or to apply feature checks only to the event member.

### OQ-17: layout before ambiguity in a ZIP

A rolling log has two or more candidates. Counted first, it would be `AMBIGUOUS_ARCHIVE`, but spec IN-09 and T057 expect `UNSUPPORTED_LAYOUT`. The oracle therefore checks every candidate's layout (rolling name, or deeper than one folder) before counting candidates. `zip-rolling` depends on this.

### OQ-18: case in nested-archive suffixes

`data-model.md` names `.zip`, `.jar`, `.tar`, `.tgz`, `.7z` and `.rar` without saying whether case matters. The oracle compares case-insensitively, so `EVENTS.ZIP` is nested. It treats codec suffixes (research R4) case-sensitively, as written. No vector tests either case.

### OQ-19: a repeated log start with the same version

`SparkListenerLogStart` is metadata, not a lifecycle or terminal record, so spec RP-04's duplicate rule does not obviously apply. The oracle uses a repeat of the same valid version silently, with no `DUPLICATE_EVENT`. A differing valid version is `CONTRADICTORY_VERSION`. No vector repeats an identical version.

### OQ-20: whether `finding_counts` includes findings beyond the cap

`data-model.md` says each summary stage's `findings` includes codes beyond the 50-finding cap. It does not say whether `finding_counts` does. The oracle counts every finding, capped or not, so the counts agree with the per-stage codes. No vector has more than 50 findings.

### OQ-21: comparing two unknown task end reasons

`data-model.md` stores `reason` as the `TaskReason` enumeration, so two different unrecognised strings map to the same value. The oracle therefore treats a repeat of a task end that differs only in which unknown reason it names as an exact repeat (`DUPLICATE_EVENT`), not a conflict. The alternative is to compare the raw strings. That would need Bloodpipe to keep reason text, which section 13 discourages.

### OQ-22: a metric parent object of the wrong type

`data-model.md` lists `Input Metrics`, `Shuffle Read Metrics` and `Shuffle Write Metrics` as parents, not as approved keys. The oracle reads a non-object parent (for example `"Input Metrics": 5`) as "the counters inside are absent". The record stays valid and the affected totals become null. The alternative is to make the record invalid. No vector tests it. The same reading applies to the parents of the 27 further counters (research R12 difference 25): a non-object `Push Based Shuffle` or `Output Metrics` holds no counters, and the record stays valid.

### OQ-23: how nesting depth is counted

Spec IN-04 refuses nesting deeper than 128 levels, and T010 accepts 128. The oracle counts the record's own object as level 1, so an object holding 127 nested arrays is accepted and one holding 128 is refused (`deep-nesting`). If `std.json.MAX_DEPTH` counts differently, the vector's two lines move by one level.

### OQ-24: what `LEGACY_ATTEMPT_ID` counts

The registry counts "each stage or task record read as attempt 0". The oracle counts exact repeats among them too, because each is still a record read as attempt 0. No vector has a repeat on the legacy path.

### OQ-25: bytes after the end of a Deflate stream

`data-model.md` covers clean data, damaged data and size or CRC mismatches. It does not cover a member whose Deflate stream ends cleanly before its declared compressed size, leaving extra bytes. The oracle treats that as `CORRUPT_ARCHIVE` (an inconsistent member). No vector tests it.

## Observations

These need no decision, but tests and readers should know them:

- **A first line of `{` alone is a format refusal.** Research R4 treats it as a pretty-printed document (`UNSUPPORTED_FORMAT`), even when the rest of the file is a normal log. A log whose first record is that truncated fragment is therefore refused, not reported as partial. `invalid-only` was redesigned to avoid it.
- **`ARITHMETIC_OVERFLOW` cannot be reached from any input within the ceilings.** A total is at most 10 million task ends × (2^64 - 1), which is below 2^128. Medians and subtractions cannot overflow either. The code stays in the registry as a safety net, but no oracle vector can produce it; only Blood unit tests with injected values can.
- **Codes no static vector produces:** `INPUT_UNREADABLE` (needs a permission change at run time), `INPUT_CHANGED` (needs a file that changes while it is read), `INTERNAL_ERROR`, `OUTPUT_FAILED` and `INTERRUPTED`. `USAGE` is tested through `baseline-b`'s views. Every other registry code has at least one vector.
- **T057 suggests Python's `zipfile` for the central directory.** The reducer parses the central directory itself, because `zipfile` truncates names at the first NUL and rewrites path separators. Either would hide an unsafe name that spec IN-10 must refuse. It still uses `zlib` for Deflate, fed one byte at a time, as T006 asks.
- **The 27 further `Task Metrics` counters are validated (research R12 difference 25, spec CNT-01).** The reducer checks each of them under the approved-key rules (type, sign, fraction, exponent, range and duplicates). Since slice 003 it also reports them, at application scope (`counters` and `counter_samples`). `bad-extra-counter` holds one malformed counter in each of three parents (`Task Metrics`, `Shuffle Write Metrics` and `Push Based Shuffle`) and is refused three times; the reducer without this check reported it complete.
- **The `diff` summary sizes meet SO-21.** Over the 21 non-error pair summaries, the median is 965 bytes and the largest 1,643 bytes (`fx1-3.5-vs-4.1`, whose sides each list three stage attempts); `b-vs-c` is the 958-byte contract example byte for byte, and `b-vs-r`, with two metric deltas, is 1,152 bytes, as the spec estimates. `check.py` prints every size.
- **`fx1-3.5-vs-4.1` is the one expectation taken from the reducer.** Task T007 allows it for the FX1 plain captures, with `VERSION_CHANGED` hand-checked. The captures also differ in measured input bytes, so the pair raises `INPUT_BYTES_CHANGED` too; that and the equal settings were hand-checked as well.
- **The 1.1 schema validates every expectation.** `uv run --no-project --with jsonschema python3 -I oracle/check.py --schema` (task T066) validates all 362 runs over the 135 vectors and 24 diff pairs against `schema/report-1.1.schema.json`; so does the same command under the harness `.venv`.
- **The summary sizes meet SO-06.** Over the 69 non-error summaries of the vectors, the median is under 1,024 bytes. `baseline-b`'s summary equals the 879-byte contract example byte for byte.
