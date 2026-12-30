# Feature specification: analyse a Spark event log and answer the History Server API

**Feature directory**: `specs/001-analyse-plain-log` (the project works on `main`; no feature branch)

**Created**: 2026-12-30

**Status**: Draft; re-specified on 2026-12-30 for `api` and `serve` after gate U3 passed (`eval/results/U3.md`)

**Governing revision**: `docs/brief.md` revision 1.0, including the accepted changes of 29 December 2026 (the name Bloodpipe, the utility evaluation in place of interviews, and the U0 gate) and of 30 December 2026 (the M0 close-out: sorted spill runs for the task store, ADRs 0001 to 0004), and the owner decisions on slice 001 of 30 December 2026: task ends without `Task Metrics` are unmeasured, ZIP input from the outset, and `UNTESTED_VERSION`; and the revised report contract accepted after the failed U0 gate (30 December 2026; `eval/results/U0.md`): a speculative count, `LEGACY_ATTEMPT_ID`, the `settings` allowlist, `--summary`, `--fields` and self-describing help; the History Server API direction (`bloodpipe api` and `bloodpipe serve`) and the tool-survey decision on exact projection of every task counter, both accepted on 30 December 2026; constitution 1.1.0.

**Milestone and backlog**: M1 developer preview; brief section 18, slice 001, tasks T05 to T10.

**Input**: User description: "Read the Bloodpipe master brief in docs/. Specify slice 001 only. A data engineer opens one plain Spark listener log and receives a safe human or JSON summary of one application attempt. Cover US1, the single-file parts of US2, FR-01, FR-02, FR-05 and FR-08, and AC-01 through AC-03 where applicable. Include the idle example and section 12 baseline. Preserve IDs. Exclude compressed directories, diff, policy, TUI and provider APIs."

## Scope

Requirement IDs from the brief keep their brief numbering. Requirements this spec adds carry a prefix that names their brief section (`CLI`, `IN`, `RP`, `TXT`, `LIM`, `PRV`).

The slice covers these brief IDs:

| Kind | In scope |
| --- | --- |
| Stories | US1; the single-file parts of US2, including a ZIP archive holding one plain event file (accepted change of 30 December 2026); US5 for FR-08, with the `--summary` and `--fields` views and self-describing help accepted after U0; US7, `api`, and US8, `serve`, added by the History Server API change. |
| Requirements | FR-01, FR-02, FR-05, FR-08; FR-04, pulled forward because the section 12 baseline includes its findings (see Clarifications); API-01 to API-10, SRV-01 to SRV-08 and CNT-01 for the History Server API change and the counter projection. |
| Acceptance | AC-01, AC-02, the single-file parts of AC-03, and AC-05 (pulled forward with FR-04). |
| Product criteria | SC-02, SC-03, SC-04. |
| Verification | V01, V02, V03, V05, V06, V07 and V08, for the cases that apply to one plain file; for `api` and `serve`, the differential parity harness `eval/parity/` against the pinned History Server is the acceptance test. |
| Backlog | T05 to T10. |

### Permitted exclusions

The slice excludes the following, each with its brief basis:

| Excluded | Brief basis | Where it lands |
| --- | --- | --- |
| FR-03 and AC-04: rolled segments, numeric order, provenance across files. | Section 17 input; section 18 slice 002. | Slice 002. |
| Compressed inputs (Zstandard, LZ4, LZF, Snappy, gzip), directories, rolling and compacted layouts, and ZIP archives whose members are rolling segments or compressed files, the `databricks_classic` and `emr` families. | Section 17 input ("compressed directories"); section 2 M2; section 18 T11 to T14. | Slice 002. |
| `diff`, FR-06, FR-07 and AC-06. | Section 17 input. | Slice 003. |
| `check`, FR-09 and AC-07. | Section 17 input ("policy"); section 18 T23 to T25. | Slice 005. |
| `tui`, FR-10 and AC-08. | Section 17 input. | Slice 006. |
| Provider APIs and adapters: Databricks query profiles, Snowflake exports. (Answering the History Server REST API from a log is now in scope as `api` and `serve`.) | Section 17 input; section 16. | Later decisions. |
| `api` and `serve` on rolling, compressed, directory or multi-file ZIP inputs, although the prototype reads Zstandard and rolling logs. | Slice scope set on 30 December 2026: plain single files and single-file ZIPs. | Slice 002. |
| History Server endpoints `taskTable` and `/metrics/.../prometheus`, and every UI page. | `docs/shs-compatibility.md`, Endpoints; the API accepted change ("the UI pages are out of scope"). | Not planned. |
| Exposing the newly projected task counters (nanosecond counters included) in `analyse` reports. | Tool-survey decision: projection in slice 001, exposure in slice 003 (`docs/research/existing-tools.md`, recommendation C02). | Slice 003. |
| Gate 2's resource criteria 6 and 7 (startup and memory against the History Server). | `docs/utility-gate-2.md`, "Resource criteria (Blood build, later)". | Slice 004. |
| SC-05 performance budgets and every performance claim. | Section 14; section 18 slice 004. | Slice 004. This slice publishes no timing. |
| SC-01 and SC-06. | Replaced on 29 December 2026 by the utility evaluation (U1); U0 gates this slice's implement step. | U0 and U1. |
| V04, V09 to V13. | Section 18 ship gate for slice 001. | Slices 002 to 006. |

## Clarifications

### Session 2026-12-30

The orchestrating session answered these questions itself, taking the most literal reading of the brief and checking the accepted M0 decisions (ADRs 0001 to 0004), `oracle/OPEN-QUESTIONS.md` (OQ-1 to OQ-14), `docs/research/log-availability.md` and `docs/plan.md`'s list for this slice. Each answer gives its source. Where an answer is a product decision rather than a reading of the brief, it says **escalated**: the default stands until the owner decides. Where it differs from the oracle's current reading, it says **oracle update**: task OR1 changes the oracle by hand before the affected golden test is trusted.

#### Scope

- Q: Does slice 001 emit findings, given that FR-04 and AC-05 belong to US3? → A: Yes. The section 17 input says "include the section 12 baseline", and section 12's expected result for B includes "Emit LONG_TASK_TAIL and DISK_SPILL only"; V01 also requires ratios, which only `LONG_TASK_TAIL` carries. All three section 11 rules and AC-05 are therefore in this slice. The brief's section 18 still lists T15 and T16 under slice 003; slice 003 keeps only the comparison work.
- Q: Which input forms does this slice accept? → A: One plain JSON Lines file, given directly or as the one event member of a ZIP archive (owner decision, 30 December 2026). Zstandard, LZ4, LZF, Snappy and gzip files, directories and rolling layouts are refused with exit 3 (section 17 excludes them; section 18 puts the decoder and inventory in slice 002). The Zstandard tail policy and the 64 MiB window's memory cost (ADR 0003) therefore do not arise until slices 002 and 004.
- Q: Is a ZIP download accepted, given that History Server `/logs` and Fabric deliver ZIPs (U2)? → A: Yes, by the owner's accepted change of 30 December 2026: a ZIP archive holding one plain event file is accepted in this slice, read in a bounded, streaming way with no extraction to disk. ZIPs holding rolling segments or compressed members wait for slice 002. (This replaces the session's earlier answer, which refused ZIP and escalated the question.)
- Q: Which Spark versions does this slice claim? → A: Plain logs from Spark 3.5.10 and 4.1.4, the versions FX1 pins (section 16: "selected 3.5.x and 4.1.x"; constitution principle VIII), whether given as a file or inside a ZIP. A 4.1.4 log is plain only when the user turned off its default compression and rolling. Logs from other versions are analysed by the same rules and carry the informational `UNTESTED_VERSION` warning (owner decision, 30 December 2026); they carry no compatibility claim.
- Q: What happens to the commands this build lacks (`diff`, `check`, `tui`)? → A: Exit 2, with a message on stderr saying the command is not available in this build. Section 5's only caller action for a command that cannot run is "fix command" (exit 2); exit 1 means an internal failure, which this is not. This supersedes ADR 0001 decision 6's placeholder, which applied only "until slice 001".

#### Command line

- Q: What do `--help` and `--version` return? → A: Exit 0 with the text on stdout, as ADR 0001 already does; `bloodpipe analyse --help` behaves the same. Extra arguments after either exit 2 (ADR 0001).
- Q: What forms does `--top` accept? → A: `--top N` only, with N written as a decimal integer from 1 to 100 without a sign or leading zero (section 5). Anything else, or a repeated `--top`, `--json` or `--strict`, exits 2.
- Q: When is JSON mode recognised for errors? → A: When the command is `analyse` and `--json` appears among its arguments before `--`. A usage error then prints the envelope with code `USAGE` and exit 2 (section 5: "Errors in JSON mode use the same envelope once JSON mode is recognised").
- Q: How are URLs, `-`, devices and symbolic links handled? → A: A lone `-` is read as a path, never as an option. A path that starts with a URL scheme (`name://`) or is `-` is refused with `UNSUPPORTED_INPUT`, exit 3. The path the user names is followed once when opened; every later check uses the open descriptor, so a substituted file cannot be read (section 13). A non-regular file is refused with `UNSUPPORTED_INPUT`; a missing path gives `INPUT_NOT_FOUND` and a permission or read failure `INPUT_UNREADABLE`, all exit 3.

#### Records and coverage

- Q: Is invalid UTF-8 fatal for the whole file? → A: No. It makes only its line invalid (`INVALID_RECORD`, counted, located, partial), because section 10 says to skip malformed complete lines in tolerant mode and never to coerce invalid UTF-8, and ADR 0002's reader validates per line. **Oracle update**: `reduce.py` currently ends the run with `INVALID_UTF8`.
- Q: How is an oversized line reported, including one that also holds invalid UTF-8? → A: A line over 16 MiB is invalid with its own code, `OVERSIZED_RECORD`, and marks the report partial (section 13). It is discarded unread, so no UTF-8 verdict is given for it and no separate code exists (the open item from ADR 0002).
- Q: How is a truncated last event reported (AC-03)? → A: An unterminated final line that does not parse is invalid with code `TRUNCATED_RECORD`, located at its line, and marks the report partial. A terminated malformed line is `INVALID_RECORD`. **Oracle update**: the reducer reports both as `INVALID_RECORD`.
- Q: Are integers above 2^64 - 1 accepted? → A: No. Section 11 requires checked non-negative 64-bit inputs, so such a value makes its record invalid. **Oracle update**: the reducer accepts any size of integer.
- Q: How are records counted for variant D (OQ-4)? → A: `records` 25 and `ignored` 0. `ignored` counts recognised unused event types (section 6), and a repeat is a used type.
- Q: Does a `SparkListenerTaskStart` count as used (OQ-13)? → A: Yes, because section 10 gives it an action. A task start with no task end marks the report partial with `UNMATCHED_TASK_START`.
- Q: Is a missing `Stage Attempt ID` defaulted to zero? → A: Only when no record in the log carries one, by the accepted change after U0, which documents section 10's "legacy path with no ambiguity": every stage and task record is then read as attempt 0 and the report carries an informational `LEGACY_ATTEMPT_ID`. If any record carries the field, records without it are still quarantined as `INVALID_RECORD` (partial). (This replaces the session's earlier answer, which had no legacy default.)
- Q: Do unknown extension events raise a warning? → A: No. They are counted in `coverage.unknown` and are informational (AC-03); the count is the signal.
- Q: What is `NO_USABLE_EVENTS`? → A: An error with exit 3 when no line is a valid used event: an empty or whitespace-only file, a file of only metadata (`SparkListenerLogStart`), ignored, unknown or invalid lines (sections 5 and 10).

#### Replay and outcomes

- Q: Is variant D, an exact duplicate, partial (OQ-2)? → A: No. It is complete with one informational `DUPLICATE_EVENT` warning (sections 10 and 12). Only conflicting repeats mark partial.
- Q: Does an unknown task end reason make the report partial (OQ-9 and `docs/plan.md`)? → A: Yes. Section 11 says unknown reasons "trigger a coverage warning and partial status", so the attempt counts as other, `UNKNOWN_TASK_END_REASON` is raised, and the run exits 4. A later `check` is then inconclusive, because section 7 requires complete reports.
- Q: How are `TaskResultLost` and `UnknownReason` classified (OQ-9)? → A: `TaskResultLost` is failed, being a Spark task failure reason; `UnknownReason` is other without a warning, because it is a reason Spark writes and Bloodpipe recognises.
- Q: Is a job end without a job start a defect? → A: No. It counts by its result; section 10 makes only unmatched starts a defect.
- Q: What if task records name a stage attempt with no stage events? → A: The stage attempt gets a provisional row that stays `unresolved` at end of input, which marks the report partial with `UNRESOLVED_STAGE` (section 10, "resolve pending rows at EOF").
- Q: What if a stage completes before its submission time? → A: Its `duration_ms` is null and the report is partial with `CONTRADICTORY_ENDPOINTS`, the same as for the application (section 10, "contradictory endpoints mark partial"). **Oracle update**: the reducer leaves such a stage untimed without a warning.
- Q: When is a task attempt timed? → A: When it has both `Launch Time` and a nonzero `Finish Time` no earlier than the launch. Spark writes `Finish Time` 0 for an attempt that has not finished.
- Q: How is `Spark Version` validated (OQ-11)? → A: It must match `MAJOR.MINOR` with up to two further numeric parts, each part a decimal of at most nine digits without leading zeros, optionally followed by `-` and a suffix of ASCII letters and digits in parts separated by `.` or `-`, at most 64 bytes in all. That covers `3.5.10`, `4.1.4`, `3.0.0-preview` and `3.5.1-amzn-0`. Any other value, including one longer than 64 bytes, gives a null `spark_version` and an informational `INVALID_VERSION` warning; the record stays valid, nothing is truncated, and the report is not partial because of it. A valid version appears in text and JSON output. The grammar admits only ASCII letters, digits, `.` and `-`, so it cannot carry control bytes, but a suffix is passed through as written.
- Q: How are application identities compared, and how much of an `App ID` is kept? → A: The identity is (`App ID`, `App Attempt ID`), held in a bounded internal copy of at most 1,024 bytes per field and never emitted. A longer value makes the record invalid. A repeat with the same identity and timestamp is a `DUPLICATE_EVENT`; the same identity (both `App ID`s present) with a different timestamp is a `CONFLICTING_EVENT`, first kept, partial, following section 10's rule for conflicting records; a different identity is `MULTIPLE_APPLICATIONS`; a non-identical repeat where either side lacks an `App ID` is `AMBIGUOUS_APPLICATION` (section 10: "a second non-identical application start without reliable identity"). **Oracle update**: the reducer makes the conflicting case `AMBIGUOUS_APPLICATION`.

#### Metrics and durations

- Q: How is a half-millisecond median written (OQ-1)? → A: As the shortest exact decimal, `"1000.5"`; a whole median stays `"1000"`.
- Q: Which fields are identifiers and so strings (OQ-6)? → A: `stage_id`, `attempt_id`, `task_id`, `index`, `attempt` and `slowest_task_id` are strings; `duration_samples`, `measured_attempts`, `failed_count` and `total_attempts` are integers. Section 6 makes identifiers strings, and `attempt` is the task-level counterpart of `attempt_id`.
- Q: Does `slowest_tasks` list every successful attempt or only winners (OQ-7)? → A: Winners only, so `slowest_tasks[0]` agrees with `max_ms`; section 11 excludes superseded attempts from the duration population.
- Q: Does one missing counter make the report partial (OQ-5)? → A: No. The total is null and the sample count drops, with no warning (section 11: missing optional metrics do not invalidate wall time; section 12 M needs a complete report).
- Q: Does a terminal attempt with no `Task Metrics` object null every total in its scope (OQ-12)? → A: No, by the owner's accepted change of 30 December 2026. Such an attempt counts towards task outcomes but is unmeasured: it adds nothing to any total or sample count, and `unmeasured_attempts` counts it at application and stage scope. A `Task Metrics` object that is present but lacks a known counter still makes that counter's total null (section 11). (This replaces the session's earlier literal reading, which nulled every total and was escalated.)
- Q: How do the vectors treat counters the brief does not mention (OQ-8)? → A: As a measured zero, which is how Spark writes them; this is vector design and changes no product rule.
- Q: What does `spark.eventLog.excludedPatterns` (Spark 4.1) do to a report (U2)? → A: Nothing special is detected. If task ends are excluded, the ordinary rules apply: unmatched task starts mark the report partial, and with no task records at all, task counts are zero and every metric is null with zero samples. Section 10 reserves `NO_USABLE_EVENTS` for files with no usable event.

#### Errors, limits and exit codes

- Q: Which code and exit does arithmetic overflow use (`docs/plan.md`, T02)? → A: `ARITHMETIC_OVERFLOW`, status `error`, exit 6 (section 11). Every operation on input values uses explicit checked arithmetic; Blood's default overflow trap, which exits 101, is a safety net that no test may reach.
- Q: What does `--strict` return? → A: For the first defect that would mark the report partial, status `error` with that defect's own code (for example `TRUNCATED_RECORD`), a null result, and exit 3 (section 5: "strict rejection"). Informational warnings (`DUPLICATE_EVENT`, `INVALID_VERSION`) and unknown events never trigger it.
- Q: What is the finite code registry (OQ-10)? → A: The codes listed in the plan's `contracts/registry.md`: the reducer's provisional names, plus `OVERSIZED_RECORD`, `TRUNCATED_RECORD`, `INVALID_VERSION`, `INPUT_CHANGED`, `IN_PROGRESS_INPUT`, `USAGE`, `INPUT_NOT_FOUND`, `INPUT_UNREADABLE`, `UNSUPPORTED_INPUT`, `UNSUPPORTED_FORMAT`, `UNSUPPORTED_CODEC`, `CODEC_CONFLICT`, `UNSUPPORTED_ARCHIVE`, and, after the owner decisions, `UNSAFE_ARCHIVE_MEMBER`, `NESTED_ARCHIVE`, `AMBIGUOUS_ARCHIVE`, `UNSUPPORTED_LAYOUT`, `CORRUPT_ARCHIVE`, `CORRUPT_ARCHIVE_DATA`, `UNTESTED_VERSION`, after U0 `LEGACY_ATTEMPT_ID`, and for `api` and `serve` `HISTORY_SERVER_CANNOT_LOAD`, `PORT_UNAVAILABLE` and `DUPLICATE_ATTEMPT`, `ARITHMETIC_OVERFLOW`, `INTERNAL_ERROR`, `OUTPUT_FAILED` and `INTERRUPTED`. `INVALID_UTF8` is dropped (see above). A condition detected only at end of input carries a null segment and line.
- Q: How is a file that changes while it is read, or is still being written, reported? → A: Bloodpipe reads only up to the length seen at open and re-checks length, modification time and identity at end of input; a change, or a path that has disappeared (as when Spark renames a finished `.inprogress` file), gives `INPUT_CHANGED`, and a name ending in `.inprogress` gives `IN_PROGRESS_INPUT`. Both mark the report partial (section 10, "flag in-progress markers or changed file identity").
- Q: What does an interrupt or a broken pipe return? → A: SIGINT or SIGTERM removes the private temporary directory and exits 130 without a stdout document; a failed write to stdout exits 1 (`OUTPUT_FAILED`, on stderr), as ADR 0001 already does (section 5).
- Q: How is text mode rendered? → A: Without colour or other control sequences in this slice, which satisfies section 5's rule for redirected output and `NO_COLOR` in every case. Durations below one second show in milliseconds, whole or half (`850 ms`, `999.5 ms`), durations of one second or more as seconds with two decimals (`12.00 s`), bytes below 1 KiB as raw bytes (`800 B`), larger values in the largest IEC unit not above the value with two decimals (`4.00 KiB`), all rounded half away from zero, and missing values as `n/a`. The exact layout is in the plan's `contracts/text-output.md`.

### Session 2026-12-30 (owner decisions)

The owner decided the three escalated questions; they are accepted changes at the top of `docs/brief.md`. These answers apply them.

- Q: Where does the report show attempts without metrics? → A: As `unmeasured_attempts`, an integer placed after `samples` in the result and in each stage row. It sits beside the sample counts it qualifies rather than in `tasks`, whose four keys partition attempts by outcome. A metric's total is non-null exactly when every measured attempt in scope carried that counter and at least one did; its sample count is the number of measured attempts that carried it.
- Q: Which files in a ZIP count, and when is it refused? → A: Directory entries, members under `__MACOSX/`, members whose final name component starts with `.` (such as `.DS_Store`, AppleDouble `._` files and `.crc` sidecars) and Spark `appstatus_` sidecars are ignored. Every other member is a candidate, and there must be exactly one, at the archive root or inside one top-level folder, which is the layout Spark's History Server writes for a single-file log (`EventLogFileReaders.scala` v4.1.4, lines 48 to 56 and 200 to 202) and the layout of a zipped folder. Two or more candidates (for example a History Server download of an application with two attempts) give `AMBIGUOUS_ARCHIVE`; a rolling layout or deeper folders give `UNSUPPORTED_LAYOUT`; a candidate that is itself an archive gives `NESTED_ARCHIVE`; a compressed candidate gives `UNSUPPORTED_CODEC` (slice 002); no candidate gives `NO_USABLE_EVENTS`. All exit 3.
- Q: Which member names are unsafe? → A: An absolute name (leading `/` or a drive letter), a `..` component, a backslash, an empty component, a NUL or other control character, a name that is not valid UTF-8, a name longer than 1,024 bytes, or a member whose Unix mode marks a symbolic link. Any of these, in any member, refuses the archive with `UNSAFE_ARCHIVE_MEMBER`, exit 3, because a directory with such an entry would also be refused (section 10).
- Q: Which ZIP features are supported? → A: Stored and Deflate members, ZIP64, data descriptors (sizes and CRC come from the central directory) and archive comments. Encryption, other compression methods, and split or multi-disk archives give `UNSUPPORTED_ARCHIVE`, exit 3.
- Q: How do ZIP-bomb ratios count against section 13? → A: The member's decoded bytes count against the 64 GiB decoded-per-application ceiling: a declared size above it is refused with `RESOURCE_LIMIT` before decoding, and decoding stops with `RESOURCE_LIMIT` if the budget is reached. The line ceiling bounds memory whatever the ratio. Decoding stops one byte past the declared size, so more or fewer bytes than declared is corruption, never extra input.
- Q: What happens when member data is corrupt? → A: The member is verified in a first, bounded pass that decodes it and discards the output, before any record is replayed, because a CRC can only be checked at the end. If the CRC or size does not match while the data decoded cleanly, the damage could be anywhere, so the run ends with `CORRUPT_ARCHIVE`, exit 3, and no counter from that member is ever reported. If Deflate data is structurally damaged or ends early, replay covers the complete lines that end at or before the last LF within the bytes the decoder had emitted when it detected the damage; the incomplete text after that LF is dropped, is not counted as a record, and raises no `TRUNCATED_RECORD`, as for a corrupt compressed frame (section 10). Only the detection point is knowable, so bytes between the real damage and its detection can still be replayed, as section 10 accepts for compressed frames: the report is partial with `CORRUPT_ARCHIVE_DATA` when that prefix holds a useful event, and `CORRUPT_ARCHIVE` otherwise. A damaged or inconsistent central directory or local header is `CORRUPT_ARCHIVE`.
- Q: When does `UNTESTED_VERSION` appear? → A: When `spark_version` is a valid version that is not exactly `3.5.10` or `4.1.4`; it is located at the `SparkListenerLogStart` record, informational, not partial, and does not trigger `--strict`. A log with no version or an invalid one carries no `UNTESTED_VERSION` (an invalid one carries `INVALID_VERSION`), because the decision applies to "a Spark version outside the tested matrix", which needs a known version.
- Q: Does the report count speculative attempts, which U1 task T06 could not answer? → A: Yes, now that the accepted change after U0 adds `tasks.speculative` (see the next session); the open item this question first recorded is closed.

### Session 2026-12-30 (revised report contract after the failed U0 gate)

The U0 gate failed criterion 1 (`eval/results/U0.md`; a second run on this revised contract, `eval/results/U0-run2.md`, failed criteria 1, 3 and 4 again, mostly on cost, with the help text about 80% of what agents read, and the owner then redirected the product towards the History Server API, which `docs/plan.md` schedules as a later re-specification of this slice after gate U3): agents could not count speculative attempts (T06), lost tasks to quarantined skeletal logs (T02, T03), could not see settings (T13), and paid more tokens reading whole reports than baselines paid for targeted queries. The owner accepted a revised contract at the top of `docs/brief.md`. These answers apply it.

- Q: What exactly does `tasks.speculative` count, and where? → A: The distinct terminal attempts whose `Task Info.Speculative` is `true`, whatever their outcome, at application and stage scope, as a fifth key after `other`. It is not part of the outcome partition: `success + failed + killed + other` still equals the terminal attempts, and `speculative` overlaps them. A missing or `false` flag is not counted; a non-boolean flag already makes the record invalid.
- Q: When does `LEGACY_ATTEMPT_ID` apply, and is it partial? → A: Only when no stage or task record in the whole log carries `Stage Attempt ID`; then every such record is read as attempt 0, and one informational warning counts them, located at the first. It does not make the report partial, because section 10 permits the default "on a documented legacy path with no ambiguity" and the accepted change documents that path. Because the condition depends on the whole log, these records are held provisionally and decided at end of input (data-model.md, Legacy attempt IDs).
- Q: How are the allowlisted settings read and shown? → A: From the first valid `SparkListenerEnvironmentUpdate`'s `Spark Properties`, only the eleven named keys, each shown exactly as written when it is a plain number, a size (`4g`, `2048M`) or a boolean, otherwise null, in a `settings` object placed after `source`. The event moves from ignored to used, but like `SparkListenerLogStart` it is metadata and does not by itself make a log usable. A later environment update with different values for those keys is `CONFLICTING_EVENT` (partial), first kept; with equal values it is used silently, because Spark repeats the event when jars or files are added. `SETTINGS_CHANGED` belongs to `diff` (slice 003).
- Q: What does `analyse --summary` contain, and how big is it? → A: The envelope with a summary `result`: coverage, runtime, job and task counts (with `speculative`), `unmeasured_attempts`, metric totals, `stage_count`, the three longest stage attempts with only their non-zero standout values and their finding codes, and finding and warning counts per code. The envelope's `warnings` list is empty and `warnings_omitted` counts every group. The brief asks for "at most about 1 KB". The JSON is 879 bytes for section 12 baseline B, U0 run 2 measured a median of 1,006 and a maximum of 1,140 bytes for a similar shape on 20 real inputs, and the shape cannot exceed 4,096 bytes (a constructed worst case at the schema maxima is 3,863). So 4,096 bytes is the hard ceiling; "about 1 KB" is checked as SO-06 states: a median of at most 1,024 bytes over the non-error summaries of the oracle vectors, with the FX1 capture and fetched real-log sizes reported separately and every size recorded. In text mode `--summary` prints the same in about ten lines. `--summary` cannot be combined with `--top` or `--fields`.
- Q: What does `--fields` select, and in which order? → A: Top-level `result` keys only, named in a comma-separated list, emitted in the full report's order with their full values, inside the normal envelope with its normal warnings. Unknown, repeated or nested names are usage errors (exit 2). It requires `--json`, because text mode has no field structure.
- Q: What must `analyse --help` list? → A: Every JSON field of the full and summary views, with its path, type, unit and meaning, exactly as `contracts/fields.md` lists them, so an agent can choose `--fields` or a `jq` path without reading a report.
- Q: What is "stage-covered time"? → A: The length of the union of the timed stage attempts' [submission, completion] intervals, clipped to the application window, never a sum; the remainder of `runtime_ms` is time outside all stages. It is defined in `data-model.md` now and emitted by `diff --summary` in slice 003.

### Session 2026-12-30 (History Server API, after gate U3)

Gate U3 passed (`eval/results/U3.md`): the prototype's `api` matched the pinned History Server on 12,281 of 12,281 responses after the documented normalisations, and agents answered at least as well as with the History Server at lower median cost. The brief's accepted change makes `docs/shs-compatibility.md` the contract for `api` and `serve`, and the slice scope set by the owner is `analyse` plus `api` and `serve` for plain single files and single-file ZIPs. These answers come from the brief, constitution 1.1.0, `docs/shs-compatibility.md`, `docs/utility-gate-2.md`, `eval/parity/` and the U3 results. **Escalated** marks a product decision.

- Q: Does `api` follow `analyse`'s record rules? → A: No. `api` replays with Spark 4.1.4's own semantics as `docs/shs-compatibility.md` records them: `JsonProtocol` defaults for missing optional fields (`Stage Attempt ID` 0, `Attempt` 1, an all-zero metrics object for a task end without `Task Metrics`), replay stopping at a missing required field with everything before kept, unknown events skipped, a non-JSON line tolerated only as the last line of an in-progress log, and the listener's write points and orders. `analyse` keeps every rule in this spec unchanged. The two commands share only reading: path checks, sniffing, the ZIP reader, the line reader and the JSON parser.
- Q: Which inputs do `api` and `serve` accept in this slice? → A: A plain single file or a ZIP holding one plain event file, under the same inventory, sniffing and ZIP rules as `analyse` (IN-01 to IN-13); everything else is refused as `analyse` refuses it, exit 3. Zstandard, rolling and directory inputs, which the prototype reads, wait for slice 002.
- Q: For a ZIP input, what is the log's file name and modification time? → A: The event member's final name component is the file name (it decides `.inprogress` handling and the `/logs` member name), and the archive file's modification time stands for the log's (N1 and N2 below). The ZIP's own stored member times are never used, because they carry no time zone.
- Q: Which endpoints must `api` answer? → A: Every endpoint marked "Yes" or "Yes, as the same error" in `docs/shs-compatibility.md`, with every documented query parameter, field derivation, order and error text, including SQL executions, environment, executors, storage, `/logs`, thread dumps and streaming; `taskTable` and the Prometheus endpoint are not served. That file is the contract the brief names. **Escalated** with the slice split below: the SQL endpoints carry much of the work (plan graph, metric formatting), and the owner may prefer to stage them.
- Q: What does Bloodpipe put where the History Server uses its own clock or file system (N1, N2)? → A: `lastUpdated` and `lastUpdatedEpoch` are the input file's (or ZIP archive's) modification time in milliseconds, and "now" for a running task, SQL execution or driver duration in an incomplete log is the same time. Every answer is then repeatable and independent of when it is asked, as `docs/shs-compatibility.md` states.
- Q: What exactly does `bloodpipe api` print, and with which exit code? → A: The response body, byte for byte, on stdout, followed by LF unless the body is a `/logs` ZIP; nothing on stderr unless Bloodpipe itself refuses the input. Exit 0 for a 2xx status; 2 for 400 and 404, because the request names something that is absent or malformed and the caller must fix it (brief section 5, "fix command"); 3 for 500 and 503, because the answer is not available from this log (brief section 5, "obtain a supported export"). The prototype exited 1 for every non-200 status, which section 5 reserves for internal failures. **Escalated**: the mapping of HTTP statuses to exit codes is a public contract the brief does not fix.
- Q: How is ENDPOINT written? → A: As the path after `/api/v1`, starting with `/` (`/applications`), with an optional query string; a leading `/api/v1` is also accepted. Anything else is a usage error, exit 2, before the log is read.
- Q: What happens to a log the History Server cannot load? → A: A log it never lists (for example an application start without `User`) is refused with exit 3 and the new code `HISTORY_SERVER_CANNOT_LOAD`, whose message names the missing field from a fixed list and never a value, and no body is printed, as the prototype did and U3 counted as correct. A log it lists but cannot build answers status 500 with a plain-text explanation, the documented normalisation N4, and exit 3.
- Q: Do `api` and `serve` keep section 13's privacy rules? → A: No, by the accepted change and constitution 1.1.0, principle II, which scopes the exclusions to `analyse`, `diff`, `check` and `tui`: they return what the History Server returns, including application names, hosts, properties and SQL text, redacted with Spark's default `spark.redaction.regex`. Bloodpipe's own messages on stderr still name no path or value.
- Q: Do section 13's ceilings apply to `api` and `serve`? → A: Yes (constitution 1.1.0, principle V). A ceiling reached gives `RESOURCE_LIMIT`, exit 6, with no partial body. Where a ceiling makes Bloodpipe refuse a log the History Server would load (for example a line above 16 MiB), that is a documented difference and needs an entry in `docs/shs-compatibility.md`; the History Server's retention defaults (1,000 jobs, 1,000 stages, 100,000 tasks per stage, 100 dead executors, 1,000 SQL executions) apply as output semantics.
- Q: How is `serve` started, bound and stopped? → A: `bloodpipe serve [--port N] [--] PATH...` with N a decimal from 1 to 65535, default 18080. It binds `127.0.0.1` only, with no option to bind anything else, reads and replays every PATH before listening, never re-reads them (logs are snapshotted, never tailed, brief section 10), answers only `/api/v1` paths with exactly the status and body `api` gives for the same path, writes one line naming the URL on stderr, and stops on SIGINT or SIGTERM with exit 130, removing its scratch directory. A port that cannot be bound gives `PORT_UNAVAILABLE`, exit 3. HTTP framing, headers, methods and concurrency follow ADR 0005 (spike SP1).
- Q: What if a `serve` PATH is refused, or two PATHs hold the same application attempt? → A: Any PATH Bloodpipe refuses (unsupported, unsafe, ambiguous, damaged) stops startup with its code, exit 3, before listening, so a server never runs with silently missing inputs. A PATH the History Server could not list is left out of the listing with a note on stderr, as the History Server leaves it out. Attempts of one application in different PATHs are merged as the History Server merges them; the same application attempt in two PATHs gives `DUPLICATE_ATTEMPT`, exit 3. **Escalated**: whether one bad PATH should stop the whole server is a usability choice.
- Q: What does "exact projection of every task counter, including nanosecond ones" add to this slice? → A: The projection decodes every counter Spark 4.1.4 writes in `Task Metrics` (the list in `data-model.md`), nanosecond counters such as `Executor CPU Time`, `Executor Deserialize CPU Time` and `Shuffle Write Time` included, as exact integers, because `api` returns them in stage and task data. `analyse`'s report keeps its eight metrics; exposing the rest there is slice 003 (`docs/research/existing-tools.md`, recommendation C02).
- Q: Where do expected outputs come from? → A: For `api` and `serve`, from the pinned History Server through the parity harness `eval/parity/`, never from the prototype or from Bloodpipe (`docs/utility-gate-2.md`, honesty rules; constitution IX). For `analyse`, from `oracle/` as before. The prototype in `proto/` is a behavioural reference only.
- Q: Should slice 001 split? → A: Recommended, not decided. **Escalated**: (a) 001a, `analyse` as specified plus the shared reading layer; (b) 001b, `api` over that layer, with all endpoints or with SQL staged later; (c) 001c, `serve`, once ADR 0005 lands. Each part has its own acceptance test (oracle goldens, the parity harness, and the parity harness over HTTP), and `api` and `serve` replay semantics share nothing with `analyse`'s beyond reading. This spec keeps all three as stories US1, US2 and US5, then US7 and US8, so either shape can follow.

## User scenarios and testing *(mandatory)*

### User story 1: inspect a run (priority P1), brief US1

A data engineer has one plain Spark listener log from a finished batch run. They run `bloodpipe analyse` on it and read where the application spent its time: wall time, job and task outcomes, resource totals, and the longest stage attempts with their duration evidence. They can check every number against the underlying counters.

**Why this priority**: This is the brief's first proof and the M1 outcome. Every later slice (comparison, policy, explorer) consumes this report.

**Independent test**: Run `analyse` on the section 6 idle log and the section 12 vectors under `oracle/vectors/`, and compare the JSON byte for byte with the hand-written expectations.

**Acceptance scenarios**:

1. **Given** the section 6 idle log (one application start and one end, 1000 ms apart), **When** I run `bloodpipe analyse idle --json`, **Then** stdout is exactly the section 6 report in compact form, with the accepted fields `settings` (all null), `tasks.speculative` (0) and `unmeasured_attempts` (0) added, followed by LF, and the exit status is 0.
2. **Given** section 12 baseline B, **When** I run `bloodpipe analyse B` (AC-01), **Then** the text shows 12 seconds of application time, eight successful task attempts and 800 bytes of shuffle read, and with `--json` the report carries `"runtime_ms":"12000"`, `"success":8` and `"shuffle_read_bytes":"800"`.
3. **Given** baseline B, **When** I run `analyse --json`, **Then** the report shows stage 7 attempt 0 with `duration_ms` 9000, `executor_run_ms` 15000, `shuffle_read_bytes` 800, `disk_spill_bytes` 4096, `median_ms` 1000, `max_ms` 8000, and exactly two findings, `DISK_SPILL` and `LONG_TASK_TAIL` with ratio `"8.00"`, matching `oracle/vectors/baseline-b/expected.json`.
4. **Given** two overlapping jobs that both name one stage attempt (AC-02), **When** I analyse the log, **Then** that stage attempt's task metrics are counted once in the application totals, and no stage duration is summed into `runtime_ms`.
5. **Given** candidate C, **When** I analyse it, **Then** `runtime_ms` is 15000 and every stage figure equals B's, so the report does not attribute the extra 3000 ms to the stage.
6. **Given** variant R (AC-05), **When** I analyse it, **Then** the report shows nine terminal attempts (eight successful, one killed), eight duration samples, 900 shuffle bytes and an unchanged median of 1000 ms.
7. **Given** variant M, **When** I analyse it, **Then** `shuffle_read_bytes` is null with seven samples at application and stage scope, `runtime_ms` stays 12000, and the status is `complete`.
8. **Given** the seven-task vector (AC-05), **When** I analyse it, **Then** no `LONG_TASK_TAIL` finding appears.
9. **Given** an even number of winning durations whose middle values sum to an odd number, **When** I analyse it, **Then** `median_ms` is written as a half millisecond, as in `oracle/vectors/half-ms-median/expected.json`.
10. **Given** a log with more stage attempts than `--top N`, **When** I analyse it, **Then** the report returns N stage rows ranked by duration descending, then stage ID and attempt ascending, with untimed rows after timed rows, and `stage_count` and `stages_omitted` give the total and the remainder.
11. **Given** the FX1 `plain` captures for Spark 3.5.10 and 4.1.4, **When** I analyse each one, **Then** the status is `complete`, `spark_version` is the captured version, the job outcomes match the capture's `expected/job-status.json`, and the whole report equals the reference reducer's report for the same file.
12. **Given** a killed attempt with no `Task Metrics` beside measured attempts, **When** I analyse it, **Then** task outcomes count it, every metric total and sample count covers the measured attempts only, `unmeasured_attempts` is 1 at application and stage scope, and the status is `complete`.
13. **Given** a log whose `Spark Version` is `3.4.1`, **When** I analyse it, **Then** `spark_version` is `"3.4.1"`, one informational `UNTESTED_VERSION` warning is located at its log-start record, and the status is `complete` with exit 0.
14. **Given** a log with one killed speculative attempt and one successful speculative attempt, **When** I analyse it, **Then** `tasks.speculative` is 2 at application scope and in the stage row, and the outcome counts are unchanged.
15. **Given** an FX1 plain capture, **When** I analyse it, **Then** `settings` shows `spark.sql.shuffle.partitions` `"16"` and `spark.driver.memory` `"1g"`, as the capture's own `SparkListenerEnvironmentUpdate` records (hand-checked; the first also appears in its `MANIFEST.json`), and null for the other nine settings.
16. **Given** a log in which no record carries `Stage Attempt ID`, **When** I analyse it, **Then** its stages and tasks are reported as attempt 0 with one informational `LEGACY_ATTEMPT_ID` warning, and the status is unaffected by it.

---

### User story 2: trust an imperfect single-file export (priority P1), brief US2

The engineer's log may be truncated, damaged, from a different tool, delivered as a ZIP download, or not a single plain log at all. Bloodpipe tells them which: an incomplete log gives a partial report with locations and reasons, a corrupt record is counted and located rather than lost, an unsupported input is refused with a stable code, and an ambiguous input is refused rather than guessed.

**Why this priority**: The brief's SC-04 forbids silent loss, and real exports are often incomplete. Without this story the numbers in story 1 cannot be trusted.

**Independent test**: Run `analyse` on each damaged or unsupported input listed below and check the status, the exit code, the warning codes and their first locations, and that `coverage.records` equals the number of nonblank physical lines.

**Acceptance scenarios**:

1. **Given** a log whose last event is truncated after valid records (AC-03; the FX1 `abrupt-plain` captures), **When** I analyse it, **Then** the status is `partial`, the exit code is 4, and a warning gives the code, segment 1 and the one-based line of the truncated record.
2. **Given** a log with a malformed line in the middle, **When** I analyse it in the default tolerant mode, **Then** the line is skipped, counted in `coverage.invalid`, reported with its line number, and the report is `partial` with exit 4.
3. **Given** the same log, **When** I add `--strict`, **Then** the result is `error` with no result payload, the error code names the defect, and the exit code is 3.
4. **Given** a log holding two different application identities (AC-03), **When** I analyse it, **Then** Bloodpipe refuses to combine them: status `error`, code `MULTIPLE_APPLICATIONS`, exit 3.
5. **Given** a complete standard run plus an unknown extension event (AC-03), **When** I analyse it, **Then** the status is `complete`, exit 0, and `coverage.unknown` counts the event.
6. **Given** variant D, an exact repeat of R's killed task end, **When** I analyse it, **Then** the results equal R's apart from `coverage.records` 25 and one `DUPLICATE_EVENT` warning at segment 1, line 22, and the status stays `complete`.
7. **Given** an empty file, a whitespace-only file, or a file holding only metadata or unknown events, **When** I analyse it, **Then** the status is `error` with code `NO_USABLE_EVENTS` and exit 3.
8. **Given** a JSON array, a pretty-printed multi-line document, a directory, a missing path, or a compressed file, **When** I analyse it, **Then** the status is `error` with the input's specific code and exit 3, and no partial payload.
9. **Given** a line longer than 16 MiB, invalid UTF-8, a duplicate approved key, a negative counter, or an integer above the 64-bit range, **When** I analyse the log, **Then** that record is invalid, located, and never coerced, and the report is `partial`.
10. **Given** a ZIP holding one plain event file, as a History Server `/logs` download for one attempt writes it, with Deflate or Stored data, at the root or in one folder, with or without `__MACOSX/` and `.DS_Store` entries, **When** I analyse the ZIP, **Then** the JSON report is byte-identical to the report for the extracted file, no member bytes are extracted to disk (only the private scratch store of section 13 may be used), and memory stays bounded whatever the compression ratio.
11. **Given** a ZIP with two candidate event files (two application attempts), **When** I analyse it, **Then** the status is `error`, code `AMBIGUOUS_ARCHIVE`, exit 3.
12. **Given** a ZIP with an unsafe member name, a nested archive, a rolling layout, an encrypted or unsupported member, or a declared decoded size above 64 GiB, **When** I analyse it, **Then** it is refused with `UNSAFE_ARCHIVE_MEMBER`, `NESTED_ARCHIVE`, `UNSUPPORTED_LAYOUT`, `UNSUPPORTED_ARCHIVE` or `RESOURCE_LIMIT` respectively, with exit 3 or 6, before any record is replayed.
13. **Given** a ZIP whose Deflate data ends early or is structurally damaged after valid records, **When** I analyse it, **Then** the report covers the complete lines before the detected damage and is `partial` with `CORRUPT_ARCHIVE_DATA`, exit 4. **Given** a member whose CRC or size does not match, damage before any useful event, or a damaged central directory, **Then** it is `error` with `CORRUPT_ARCHIVE`, exit 3, and no counter from the member is reported.

---

### User story 5: use the analyse output in an agent or CI job (priority P2), brief US5, FR-08 only

A coding agent or CI script runs `bloodpipe analyse --json` and relies on the exit code and on a versioned, deterministic JSON document it can validate. FR-09 and the `check` command are not part of this slice.

**Why this priority**: The JSON contract and exit codes are what later slices and the U1 evaluation consume. They must be frozen before slices 002 and 003 proceed independently (brief section 18).

**Independent test**: Validate every report and error fixture against the published JSON Schema, run the same input under different locales, time zones and terminal widths and compare bytes, and check each exit code in the section 5 table that this slice can produce.

**Acceptance scenarios**:

1. **Given** any vector, **When** I run `analyse --json` under at least two locales (`LC_ALL=C` and a UTF-8 locale), the time zones `UTC` and `Asia/Kolkata`, terminal widths 40 and 200, and with stdout redirected or on a terminal, **Then** every run's stdout is byte-identical (SC-03).
2. **Given** any report or error this slice can produce, **When** I validate it against the published JSON Schema 2020-12, **Then** it validates, and the schema rejects documents with a missing envelope key or an unknown status.
3. **Given** `--json` and an invalid option such as `--top 0`, **When** I run `analyse`, **Then** stdout holds one error envelope with code `USAGE`, and the exit code is 2, before any file is opened.
4. **Given** a report written to a closed pipe, **When** the write fails, **Then** the exit code is 1 and never 0.
5. **Given** an analysis interrupted by SIGINT or SIGTERM, **When** the signal arrives, **Then** the process removes its private temporary directory, writes no partial JSON document, and exits 130.
6. **Given** baseline B, **When** I run `analyse --summary --json`, **Then** stdout is exactly `contracts/examples/summary-baseline-b.json` (879 bytes), with the status and exit code of the full report.
7. **Given** baseline B, **When** I run `analyse --json --fields tasks,runtime_ms`, **Then** `result` holds only `runtime_ms` then `tasks`, in full-report order, with their full values, and `--fields tasks` without `--json`, `--fields nope` or `--summary --top 3` exit 2 with `USAGE`.
8. **Given** `bloodpipe analyse --help`, **When** an agent reads it, **Then** it finds every JSON field of the full and summary views with its type, unit and meaning, matching `contracts/fields.md` line for line.

---

### User story 7: answer the History Server API from a log (priority P1), added by the accepted change of 30 December 2026

A coding agent or engineer asks `bloodpipe api PATH ENDPOINT` for any History Server `/api/v1` read endpoint and gets exactly the JSON the pinned Spark History Server 4.1.4 would return for that log, with no Java and no server.

**Why this priority**: Gate U3 showed agents answer at lowest cost through this API, which they already know. It is now the slice's main agent interface.

**Independent test**: Run the parity harness (`eval/parity/`) against the built binary on every slice-001 input and compare each response with the History Server's capture.

**Acceptance scenarios**:

1. **Given** the FX1 Spark 4.1.4 `plain` capture, **When** I run `bloodpipe api PATH /applications`, **Then** stdout is the History Server's body for the same log, byte for byte after normalisation N1, followed by LF, and the exit code is 0.
2. **Given** any slice-001 input of the parity corpus, **When** the harness sends every request it derives (application list filters, jobs, stages with every variant, task summaries and lists, executors, storage, environment, SQL, `/logs`, thread dumps, streaming and error cases), **Then** every status and body equals the History Server's after only normalisations N1 to N5, and none differs.
3. **Given** a request for a job that does not exist, **When** I run `api`, **Then** stdout is `unknown job: 7` and LF, and the exit code is 2.
4. **Given** a ZIP holding the same log, **When** I run any request, **Then** the answer equals the plain file's, except `lastUpdated`, which follows the archive's modification time, and `/logs` returns a ZIP whose member is the event member with identical bytes.
5. **Given** a log whose application start lacks `User`, **When** I run `api`, **Then** nothing is printed on stdout, stderr names the missing field, and the exit code is 3 (`HISTORY_SERVER_CANNOT_LOAD`).
6. **Given** a task end without `Task Metrics`, **When** I ask for its stage's tasks, **Then** the task shows Spark's all-zero metrics, as the History Server does, while `analyse` on the same log counts it in `unmeasured_attempts`.
7. **Given** a task whose `Executor CPU Time` in nanoseconds is above 2^53, **When** I ask for its stage, **Then** the value appears exactly as the History Server writes it.
8. **Given** the same request run twice, under different time zones and locales, **When** I compare the outputs, **Then** they are byte-identical.

---

### User story 8: serve the History Server API on loopback (priority P2), added by the accepted change of 30 December 2026

An engineer runs `bloodpipe serve PATH...` so existing History Server clients (scripts, notebooks, tools that call `/api/v1`) work unchanged against local logs, for as long as the command runs in the foreground.

**Why this priority**: It reuses `api`'s answers over HTTP for clients that cannot run a command; agents need only `api`.

**Independent test**: Start `serve` on the slice-001 parity inputs, send every harness request over HTTP to `127.0.0.1`, and compare with the History Server's captures and with `api`'s answers.

**Acceptance scenarios**:

1. **Given** two plain logs, **When** I run `bloodpipe serve --port 18081 A B` and request `http://127.0.0.1:18081/api/v1/applications`, **Then** both applications are listed, newest end time first, and every request's status and body equal `api`'s for the same path.
2. **Given** a running `serve`, **When** a client connects to any non-loopback address of the machine, **Then** the connection is refused, and no option exists to bind elsewhere.
3. **Given** a port already in use, **When** I start `serve` on it, **Then** it exits 3 with `PORT_UNAVAILABLE` and serves nothing.
4. **Given** a running `serve`, **When** I press Ctrl-C or send SIGTERM, **Then** it stops listening, removes its scratch directory and exits 130.
5. **Given** one PATH that Bloodpipe refuses (for example a Zstandard file), **When** I start `serve` with it, **Then** startup stops with that PATH's code and exit 3, before any port is bound.
6. **Given** a log changed on disk after startup, **When** I request it again, **Then** the answer is still the snapshot taken at startup.

---

### Edge cases

- `api` and `analyse` disagree by design where Spark's replay and this spec's record rules differ (for example a task end without `Task Metrics`, or a missing `Stage Attempt ID` in a log where others carry it); each follows its own contract.
- A log named `*.json` is read by `api`; the History Server would misread the suffix as a codec, so the parity harness renames such inputs, as U0 and U3 did.
- A `/logs` request on a ZIP input returns a ZIP built as the History Server builds one for a single file, whose member name is the event member's final name component.
- A request path outside `/api/v1` sent to `serve` gets 404, because the UI pages are out of scope.

- A final record with no trailing newline is accepted when it is complete JSON.
- An initial UTF-8 byte order mark is accepted only at byte 0; anywhere else it makes that record invalid.
- CRLF and LF line endings are both accepted, mixed in one file.
- Whitespace-only lines are not records and are not counted, but they advance the line number used in locations.
- A record whose fields appear in any order is projected identically.
- A successful task attempt without a usable index or duration marks the report partial and withholds the stage's `LONG_TASK_TAIL` finding.
- A stage referenced by a job but never submitted creates no stage row and no defect.
- A failed stage attempt that ends without all its planned tasks is not a defect.
- A job end without a job start counts by its result and is not a defect.
- A task start with no matching task end marks the report partial.
- Task records for a stage attempt with no stage events create a row whose outcome is `unresolved`, which marks the report partial.
- A task attempt that ends without a `Task Metrics` object counts towards task outcomes, adds nothing to any metric total or sample count, and is counted in `unmeasured_attempts` (owner decision, 30 December 2026).
- A log written with `spark.eventLog.excludedPatterns` that drops task ends is handled by the ordinary rules: unmatched task starts mark it partial, and with no task records every metric is null with zero samples.
- An application end before its start, or a stage completion before its submission, leaves the duration null and marks the report partial.
- A log from a Spark version other than 3.5.10 or 4.1.4 is analysed with the same rules and carries an informational `UNTESTED_VERSION` warning; this slice claims compatibility only for the tested versions.
- A file whose name ends in `.inprogress`, or whose size, modification time or identity changes while it is read, gives a partial report.
- Arithmetic overflow anywhere in an aggregate ends the run with exit 6, never with a wrapped value or a crash.
- A ZIP's event member named with `.inprogress` gives `IN_PROGRESS_INPUT`, as for a plain file.
- A ZIP whose central directory places the event member's data outside the archive, or whose local header disagrees with the central directory, is `CORRUPT_ARCHIVE`.
- Member names never appear in any output, like file paths.
- A log where some stage or task records carry `Stage Attempt ID` and others do not quarantines the ones without it as invalid records; a log where none carries it reads them all as attempt 0 with `LEGACY_ATTEMPT_ID`.
- A second `SparkListenerEnvironmentUpdate` with the same allowlisted values is used silently; with different ones it is `CONFLICTING_EVENT`.
- An allowlisted setting written as `4 g`, `auto`, `${VAR}` or any other non-plain value is null; no other property is ever read.

## Requirements *(mandatory)*

### Functional requirements

#### Command line (brief section 5)

- **CLI-01**: The binary MUST accept `bloodpipe --version`, `bloodpipe --help`, `bloodpipe analyse --help`, and `bloodpipe analyse PATH [--json] [--top N] [--summary | --fields NAMES] [--strict]`, with options before or after `PATH`, and `--` ending option parsing.
- **CLI-02**: `--top` MUST take an integer from 1 to 100, default 5. It limits returned stage rows only, never totals. A missing, malformed or out-of-range value, a repeated option, a second path, or an unknown option MUST exit 2.
- **CLI-03**: Bloodpipe MUST validate the whole command line before opening any file.
- **CLI-04**: The commands `diff`, `check` and `tui`, which this build does not provide, MUST exit 2 with a stderr message saying the command is not available in this build, and the root help MUST mark them so. The root help MUST list `analyse`, `api` and `serve` as available.
- **CLI-05**: The program MUST NOT expand globs, and MUST reject URLs, `-` for stdin, devices, sockets, FIFOs and directories.
- **CLI-06**: `--help`, `-h`, `--version` and `analyse --help` MUST write to stdout and exit 0; any argument after them MUST exit 2. `analyse --help` MUST list every JSON field of the full and summary views with its path, type, unit and meaning, as `contracts/fields.md` does (accepted change after U0). With `--json` recognised (the command is `analyse` and `--json` precedes any `--`), a usage error MUST print the error envelope with code `USAGE` and exit 2.
- **CLI-07**: `--summary` MUST replace `result` with the summary view defined in `contracts/fields.md`, leave `warnings` empty with `warnings_omitted` counting every group, keep the whole JSON document within 4,096 bytes, and print the summary text layout in text mode. It MUST NOT be combined with `--top` or `--fields` (exit 2).
- **CLI-08**: `--fields NAMES` MUST emit only the named top-level `result` keys, with their full values, in full-report order, in the normal envelope. It MUST require `--json`; with `stages` selected it MUST honour `--top`; and an unknown, repeated, empty or nested name MUST exit 2.

#### Input inventory for one file or one ZIP archive (brief section 10 and the accepted change of 30 December 2026)

- **IN-01**: Bloodpipe MUST accept one plain UTF-8 JSON Lines file with LF or CRLF endings, with or without an extension, ignoring whitespace-only lines (lines holding only spaces, tabs and CR, the JSON whitespace other than LF), accepting a complete final object without a trailing newline, and accepting a UTF-8 byte order mark only at byte 0.
- **IN-02**: Bloodpipe MUST inspect the file name and leading bytes before reading records, and MUST refuse, with exit 3 and a specific code, a compressed file, an archive, a JSON array, a pretty-printed multi-line document, and a file whose name claims a codec its content does not match. A ZIP archive (by signature) MUST be read under IN-08 to IN-13 rather than refused.
- **IN-03**: Bloodpipe MUST open the input read-only, perform every type and identity check on the open descriptor, record its length, modification time and identity at open, read no byte past that length, and re-check them at end of input. Any change, a path that no longer exists at the re-check, a ZIP member whose CRC during replay differs from the verification pass's (IN-12), or a name ending in `.inprogress`, MUST mark the report partial, with `INPUT_CHANGED` or `IN_PROGRESS_INPUT`.
- **IN-04**: Each nonblank physical line MUST be classified as exactly one of used, ignored, unknown or invalid. A line is invalid when it is not valid UTF-8, is not one JSON object, repeats an approved key, nests deeper than 128 levels, lacks a string `Event`, or gives an approved field the wrong type, a negative value, a fraction, an exponent or a value above 2^64 - 1. An invalid line MUST be skipped, counted, located and never coerced.
- **IN-05**: A line longer than 16 MiB MUST be discarded as it streams, without being held whole, counted as invalid, and reported as `OVERSIZED_RECORD`.
- **IN-06**: An unterminated final line that does not parse MUST be reported as `TRUNCATED_RECORD`, distinct from a terminated malformed line (`INVALID_RECORD`).
- **IN-07**: When no stage or task record in the log carries `Stage Attempt ID`, every such record MUST be read as attempt 0 with one informational `LEGACY_ATTEMPT_ID` warning counting them; when any record carries it, the records without it MUST be quarantined as invalid (`INVALID_RECORD`, partial). The decision MUST be taken at end of input, from the whole log (accepted change after U0).
- **IN-08**: Bloodpipe MUST read a ZIP archive without extracting anything to disk and with memory bounded independently of the archive's size and compression ratio, using the central directory (including ZIP64 records and data descriptors) to locate members, and streaming the one event member's Stored or Deflate data into the same line reader as a plain file.
- **IN-09**: The archive MUST hold exactly one candidate event file, at its root or inside one top-level folder, after ignoring directory entries, members under `__MACOSX/`, members whose final name component starts with `.`, and Spark `appstatus_` sidecars. More than one candidate MUST give `AMBIGUOUS_ARCHIVE`; none MUST give `NO_USABLE_EVENTS`; a rolling layout or a candidate deeper than one folder MUST give `UNSUPPORTED_LAYOUT`; a candidate that is an archive MUST give `NESTED_ARCHIVE`; a compressed candidate MUST give `UNSUPPORTED_CODEC`. All exit 3, before any record is replayed.
- **IN-10**: Any member with an unsafe name (absolute, `..`, backslash, empty component, control character, not UTF-8, over 1,024 bytes) or a symbolic-link mode MUST refuse the archive with `UNSAFE_ARCHIVE_MEMBER`, exit 3. Encryption, compression methods other than Stored and Deflate, and split archives MUST give `UNSUPPORTED_ARCHIVE`, exit 3.
- **IN-11**: The event member's decoded bytes MUST count against the 64 GiB decoded-per-application ceiling: a declared size above it MUST give `RESOURCE_LIMIT` before decoding, and reaching it while decoding MUST give `RESOURCE_LIMIT`. Archives with more than 10,000 entries or a central directory above 16 MiB MUST give `RESOURCE_LIMIT`. All exit 6.
- **IN-12**: The event member MUST be verified in a bounded first pass, decoding it with the output discarded and decoding at most one byte past its declared size, before any record is replayed. A CRC or size mismatch on cleanly decoded data MUST end the run with `CORRUPT_ARCHIVE`, exit 3. Structurally damaged or truncated Deflate data MUST limit replay to the complete lines that end at or before the last LF within the bytes the decoder had emitted when it detected the damage; the incomplete text after that LF is dropped, is not counted as a record, and raises no `TRUNCATED_RECORD`, marking the report partial with `CORRUPT_ARCHIVE_DATA` when they hold a useful event, and ending the run with `CORRUPT_ARCHIVE`, exit 3, when they do not. A damaged or inconsistent end record, central directory or local header MUST give `CORRUPT_ARCHIVE`, exit 3.
- **IN-13**: A ZIP holding one plain event file MUST give a JSON report byte-identical to the report for that file read directly, apart from `IN_PROGRESS_INPUT` and `INPUT_CHANGED`, which follow the member's name and the archive file respectively; member names MUST never appear in output.

#### Replay (brief section 10)

- **RP-01**: Bloodpipe MUST dispatch on the complete `Event` value, decode only the approved keys inside their correct parent objects, and give the same projection for any field order.
- **RP-02**: Bloodpipe MUST count `SparkListenerLogStart`, `ApplicationStart`, `ApplicationEnd`, `JobStart`, `JobEnd`, `StageSubmitted`, `StageCompleted`, `TaskStart`, `TaskEnd` and `EnvironmentUpdate` (for settings only) as used; the recognised executor, block manager, resource profile, SQL and adaptive plan events as ignored; and any other event name as unknown. Ignored and unknown events MUST NOT change any total.
- **RP-03**: Bloodpipe MUST key state by application attempt, job ID, (stage ID, stage attempt ID) and (stage ID, stage attempt ID, task ID), and MUST use `Task Info.Index` only as a task index within a stage attempt.
- **RP-04**: An exact repeat of a projected lifecycle or terminal record MUST count once and emit `DUPLICATE_EVENT` without marking the report partial. A conflicting repeat MUST keep the first valid projection, emit `CONFLICTING_EVENT` and mark the report partial.
- **RP-05**: Two application starts with different identities, both with an `App ID`, MUST end the run with `MULTIPLE_APPLICATIONS`; a second, non-identical start where either lacks an `App ID` MUST end it with `AMBIGUOUS_APPLICATION`. Both exit 3. A second start with the same identity (equal `App ID` and `App Attempt ID`, both `App ID`s present) and a different `Timestamp` is a conflicting record: the first is kept and the report is partial with `CONFLICTING_EVENT`.
- **RP-06**: At end of input, a missing application start or end, contradictory endpoints, an unresolved job or stage, an unclassified job result, and an unmatched task start MUST each mark the report partial with its own code.
- **RP-07**: A file with no valid used event other than the metadata events `SparkListenerLogStart` and `SparkListenerEnvironmentUpdate` MUST end the run with `NO_USABLE_EVENTS` and exit 3.
- **RP-08**: `Spark Version` from `SparkListenerLogStart` MUST be reported only when it matches the version grammar in Clarifications; any other value MUST give null and an informational `INVALID_VERSION` warning. Two different valid versions MUST mark the report partial with `CONTRADICTORY_VERSION`.
- **RP-09**: A stage completion earlier than its submission MUST leave `duration_ms` null and mark the report partial with `CONTRADICTORY_ENDPOINTS`. A task attempt is timed only when it has a launch time and a nonzero finish time no earlier than the launch.
- **RP-10**: A valid `spark_version` that is not exactly `3.5.10` or `4.1.4`, the tested matrix, MUST raise one informational `UNTESTED_VERSION` warning located at its `SparkListenerLogStart` record; it MUST NOT make the report partial or trigger `--strict` (owner decision, 30 December 2026).

#### Report contents (FR-01)

- **FR-01**: Bloodpipe MUST report, for one application attempt, the source family, the Spark version when present, coverage, wall time, job outcomes, stage attempts, task-attempt outcomes and resource totals, show the five longest timed stage attempts by default, and label failed attempts visibly (brief FR-01).
- **FR-01.1**: `runtime_ms` MUST equal application end minus start, and MUST be null when either is missing or the end precedes the start.
- **FR-01.2**: Job counts MUST classify `JobSucceeded` as succeeded, `JobFailed` as failed, and every job without a recognised result as unresolved.
- **FR-01.2a**: A job end without a job start MUST count by its result and MUST NOT be a defect.
- **FR-01.3**: Task counts MUST classify `Success` as success, `TaskKilled` as killed, `ExceptionFailure`, `FetchFailed`, `ExecutorLostFailure` and `TaskResultLost` as failed, and `TaskCommitDenied`, `Resubmitted`, `UnknownReason` and any other reason as other. Any other reason MUST also emit `UNKNOWN_TASK_END_REASON` and mark the report partial.
- **FR-01.3a**: `tasks` MUST also carry `speculative`, the distinct terminal attempts whose `Speculative` flag is true, at application and stage scope; it is not part of the outcome partition (accepted change after U0).
- **FR-01.9**: The report MUST carry `settings`, the eleven allowlisted performance settings of `data-model.md` Settings, each as written when it is a plain number, size or boolean and null otherwise; no other environment property MUST be read (accepted change after U0).
- **FR-01.4**: Each metric MUST follow the brief section 11 dictionary at application and stage scope: sums over measured terminal attempts (those with a `Task Metrics` object), except `max_task_peak_execution_bytes`, which is a maximum; `shuffle_read_bytes` needs both `Local Bytes Read` and `Remote Bytes Read` and excludes `Remote Bytes Read To Disk`. A counter absent from any measured attempt in scope MUST make that total null; the sample count MUST equal the number of measured attempts that carried it; no observations MUST give null. A missing counter alone MUST NOT mark the report partial.
- **FR-01.4a**: A terminal attempt without a `Task Metrics` object (absent or `null`) MUST count towards task outcomes, MUST add nothing to any metric total or sample count, and MUST be counted in `unmeasured_attempts`, an integer reported after `samples` at application scope and in every stage row (owner decision, 30 December 2026).
- **FR-01.5**: Task resource totals MUST come only from `SparkListenerTaskEnd`, counting each distinct terminal attempt once however many jobs reference its stage (AC-02).
- **FR-01.6**: Each stage row MUST carry `stage_id`, `attempt_id`, `outcome` (`succeeded`, `failed`, `unresolved`), `duration_ms`, `tasks`, `metrics`, `samples`, `unmeasured_attempts`, `duration_samples`, `median_ms`, `max_ms` and `slowest_tasks`. Rows MUST be ranked by `duration_ms` descending, then stage ID and attempt ascending, with untimed rows after timed rows (brief section 5).

#### Duration evidence (FR-05)

- **FR-05**: Bloodpipe MUST keep workload resource consumption (every distinct terminal attempt) separate from the successful task duration distribution (brief FR-05).
- **FR-05.1**: The duration population of a stage attempt MUST hold one successful timed attempt per task index: the earliest finish, then the lowest task ID. Killed, failed and superseded attempts MUST be excluded.
- **FR-05.2**: `median_ms` MUST be exact, the mean of the two middle values for an even count; `max_ms` MUST come from the same population; both MUST be null when the population is empty.
- **FR-05.3**: `slowest_tasks` MUST list up to five attempts from the duration population, by duration descending then task ID ascending, each with `task_id`, `index`, `attempt`, `duration_ms` and `speculative`, missing optional attributes being null.
- **FR-05.4**: A successful attempt without a usable index or duration MUST mark the report partial with `UNTIMED_SUCCESS` and withhold that stage attempt's `LONG_TASK_TAIL` finding.

#### Findings (FR-04, pulled forward by the section 12 baseline)

- **FR-04**: Bloodpipe MUST attach the brief section 11 findings `LONG_TASK_TAIL`, `DISK_SPILL` and `FAILED_ATTEMPTS`, with exactly the evidence fields that section names, sorted by numeric stage and attempt then code, capped at 50 including findings for rows outside the top N, with `findings_omitted` counting the rest.

#### Classification and strictness (FR-02)

- **FR-02**: Bloodpipe MUST classify incomplete, corrupt, unsupported and ambiguous inputs separately (brief FR-02), each with its own status, code and exit code from the registry in the plan's contracts.
- **FR-02.1**: A report with any detected integrity defect MUST have status `partial` and exit 4; one with none MUST have status `complete` and exit 0.
- **FR-02.2**: With `--strict`, the first defect that would mark the report partial MUST end the run with status `error`, the defect's code, no result, and exit 3. Unknown extension events and informational warnings MUST NOT trigger it.
- **FR-02.3**: Warnings MUST be grouped by side and code with the first location retained and an occurrence count, sorted by side then code, the first 50 groups shown and `warnings_omitted` counting the rest. The side is always `input` in this slice.

#### JSON and exit codes (FR-08)

- **FR-08**: Bloodpipe MUST emit deterministic, versioned JSON and stable exit codes (brief FR-08).
- **FR-08.1**: JSON mode MUST write one compact UTF-8 object with the brief section 6 keys in section 6 order, followed by LF, to stdout, with `schema_version` "1.0" and `tool_version` equal to `--version`, and nothing else on stdout.
- **FR-08.2**: Durations, byte values, identifiers and signed differences MUST be exact base-10 strings; counts MUST be JSON integers; ratios MUST be decimal strings rounded half away from zero to two places; NaN and infinity MUST never appear.
- **FR-08.3**: The project MUST publish, in the repository, a JSON Schema 2020-12 for the `analyse` envelope and its error variants, with a fixture for the report and for every error code in the registry.
- **FR-08.4**: The same input, flags and build MUST produce byte-identical JSON regardless of terminal width, locale, time zone, or whether stdout is a terminal (SC-03).
- **FR-08.5**: Exit codes MUST follow the brief section 5 table: 0 complete, 1 internal or output failure, 2 usage, 3 input unavailable, unsupported, ambiguous, strict rejection or no useful records, 4 partial, 6 resource ceiling or overflow, 130 interrupt. A fatal condition MUST take precedence over an earlier partial condition.
- **FR-08.6**: Once JSON mode is recognised, every error MUST use the envelope with a null result and an error object holding a stable `code` and a safe `message`. No raw parser or system error text may appear.
- **FR-08.7**: The report MUST be buffered until validation ends, so that an error never follows partial output on stdout.

#### Text mode (brief section 5)

- **TXT-01**: Text mode MUST present coverage first, then wall time and outcomes, resource metrics, stage rows, findings and warnings.
- **TXT-02**: Byte values MUST use IEC units with two decimals for scaled values and raw bytes below 1 KiB; durations MUST show in milliseconds below one second and in seconds with two decimals from one second; rounding MUST be half away from zero; missing values MUST show `n/a`; failed stage attempts MUST carry a visible text label.
- **TXT-03**: Text mode MUST emit no colour or other terminal control sequence, and MUST display only allowlisted values: numbers, codes, fixed labels and the Spark version once it has passed the RP-08 grammar. The grammar admits only ASCII letters, digits, `.` and `-`, so a suffix such as `-amzn-0` passes through by design.

#### Resource limits (brief section 13)

- **LIM-01**: Bloodpipe MUST enforce, before each insertion, ceilings of 16 MiB per decoded line, nesting depth 128, 64 GiB decoded per application, 100,000 job IDs, 100,000 stage attempts, 10 million distinct task attempts (counted per stored task-end record and, separately, per task-start record, repeats included, because distinctness is known only after the end-of-input merge; plan item 6), 4 GiB of temporary storage, 10,000 archive entries and a 16 MiB central directory per ZIP, and 50 finding rows and 50 warning groups per result. Reaching the line or depth ceiling marks a record invalid; reaching a count, volume or storage ceiling, or running out of disk, MUST end the run with `RESOURCE_LIMIT` and exit 6.
- **LIM-02**: Every addition, subtraction and multiplication on input values MUST be checked; an overflow MUST end the run with `ARITHMETIC_OVERFLOW` and exit 6, never with the platform's default overflow trap (exit 101).
- **LIM-03**: Bloodpipe MUST hold no unbounded in-memory task table and MUST NOT fall back to unlimited memory.

#### Privacy and offline operation (brief sections 2 and 13)

- **PRV-01**: Output MUST NOT contain SQL text, application names, host names, user names, environment values other than the eleven allowlisted settings in their validated form (FR-01.9), stack traces, failure reason text, literal paths, archive member names, `App ID` values or raw identifiers other than numeric stage and task IDs, task indices and attempt numbers.
- **PRV-02**: Temporary storage MUST be a private directory with a random name, created exclusively with owner-only permissions, holding only projected fields, and removed after success, error and catchable termination. Bloodpipe MUST NOT scan for or remove any other file.
- **PRV-03**: The program MUST NOT open network connections, start processes, write caches, collect usage data or read input from anywhere but the named paths. The one exception is `serve`'s listener on the IPv4 loopback address (SRV-02; constitution 1.1.0, principle I); no command makes an outbound connection.

#### History Server API (`api`; accepted change of 30 December 2026)

- **API-01**: `bloodpipe api [--] PATH ENDPOINT` MUST take exactly one PATH and one ENDPOINT, where ENDPOINT is a path after `/api/v1` starting with `/`, optionally with a query string, or the same path with a leading `/api/v1`; anything else MUST exit 2 before the log is read. `bloodpipe api --help` MUST describe it and point to `docs/shs-compatibility.md`.
- **API-02**: PATH MUST be a plain single file or a ZIP holding one plain event file, checked by the same rules as `analyse` (IN-01 to IN-13); every other input MUST be refused with `analyse`'s code, exit 3.
- **API-03**: For every endpoint marked "Yes" or "Yes, as the same error" in `docs/shs-compatibility.md`, the status and body MUST equal, byte for byte, what the pinned Spark History Server 4.1.4 with the default settings listed there returns for the same log and request, after only normalisations N1 to N5; field derivations, write points, orders and error texts MUST follow that file.
- **API-04**: `api` MUST replay with Spark 4.1.4's `JsonProtocol` and listener semantics as `docs/shs-compatibility.md` records them, independently of `analyse`'s record classification, which MUST NOT change.
- **API-05**: Where the History Server uses its clock or file system (N1, N2), `api` MUST use the input file's, or the ZIP archive's, modification time in milliseconds, so that every answer is repeatable and independent of time zone and locale.
- **API-06**: A log the History Server never lists MUST be refused with `HISTORY_SERVER_CANNOT_LOAD`, exit 3, naming the missing field and printing no body; a log it lists but cannot build MUST answer 500 with a plain-text explanation (N4) and exit 3.
- **API-07**: `api` MUST print the body byte for byte on stdout, followed by LF unless the body is a `/logs` ZIP, and exit 0 for 2xx, 2 for 400 and 404, and 3 for 500 and 503.
- **API-08**: `api` and `serve` MUST return what the History Server returns, including application names, hosts, properties and SQL text, redacted with Spark's default `spark.redaction.regex`; Bloodpipe's own stderr messages MUST still name no path or value (constitution 1.1.0, principle II).
- **API-09**: Section 13's ceilings MUST apply to `api` and `serve`; reaching one MUST give `RESOURCE_LIMIT`, exit 6, with no partial body. The History Server's retention defaults MUST apply as output semantics.
- **API-10**: For a ZIP input, the event member's final name component MUST stand for the log's file name, and the archive's modification time for the log's.

#### History Server API over HTTP (`serve`; accepted change of 30 December 2026)

- **SRV-01**: `bloodpipe serve [--port N] [--] PATH...` MUST take one or more PATHs and an optional port N, a decimal from 1 to 65535, default 18080; anything else MUST exit 2 before any file is read.
- **SRV-02**: `serve` MUST bind `127.0.0.1` only, offer no way to bind another address, make no outbound connection, run only in the foreground, and never write to its inputs (constitution 1.1.0, principle I).
- **SRV-03**: `serve` MUST read and replay every PATH before listening and never re-read them. A PATH Bloodpipe refuses MUST stop startup with its code, exit 3; a PATH the History Server could not list MUST be left out of the listing with a note on stderr; attempts of one application in different PATHs MUST merge as the History Server merges them, and the same application attempt in two PATHs MUST give `DUPLICATE_ATTEMPT`, exit 3.
- **SRV-04**: For every `/api/v1` request, `serve` MUST answer with the status and body `api` gives for the same path and inputs; framing, headers, methods and concurrency MUST follow ADR 0005.
- **SRV-05**: `serve` MUST answer 404 for every path outside `/api/v1`.
- **SRV-06**: `serve` MUST write one line naming its URL on stderr once listening, and MUST stop on SIGINT or SIGTERM by closing the listener, removing its scratch directory and exiting 130.
- **SRV-07**: A port that cannot be bound MUST give `PORT_UNAVAILABLE`, exit 3, with nothing served.
- **SRV-08**: `serve`'s memory and scratch use MUST stay within section 13's ceilings for its inputs while it runs.

#### Task counters (tool-survey decision of 30 December 2026)

- **CNT-01**: The projection MUST decode every counter Spark 4.1.4 writes in `Task Metrics`, as listed in `data-model.md`, nanosecond counters included, as exact integers, for use by `api`; `analyse`'s report MUST keep its eight metrics until slice 003.

### Key entities *(include if feature involves data)*

- **Analysis report**: the section 6 envelope (schema and tool versions, command, status, result, warnings, error) for one application attempt.
- **Source**: the family (`spark` only in this slice), the validated Spark version or null, one segment, not compacted.
- **Coverage**: disjoint counts of records, ignored, invalid and unknown lines.
- **History Server answer**: one `/api/v1` response (status, media type, body) for one log and request, as `docs/shs-compatibility.md` defines it.
- **Served application**: one application attempt loaded by `serve` at startup, with its snapshot replay.
- **Settings**: the eleven allowlisted performance settings, each a validated plain value or null.
- **Summary view**: the compact `--summary` result: totals, the three longest stage attempts with their non-zero standout values, and finding and warning counts.
- **Archive member**: one entry of a ZIP's central directory: its name (internal only), method, flags, sizes, CRC and data offset, and whether it is ignored, a candidate, or refused.
- **Stage attempt row**: one (stage ID, stage attempt ID) with outcome, duration, task counts, metric totals and sample counts, and duration evidence.
- **Task attempt**: one (stage ID, stage attempt ID, task ID) terminal record, with index, attempt number, launch and finish times, speculative flag, outcome and projected metrics. It is never emitted whole.
- **Slow task**: a winning attempt shown as duration evidence.
- **Finding**: a quantified observation about one stage attempt.
- **Warning group**: one code on one side, with its first location and count.
- **Error**: a stable code and a safe message.
- **Registry code**: one entry of the finite code registry shared by the schema and the tests.

## Success criteria *(mandatory)*

### Measurable outcomes

- **SC-02**: Every exact count, sum, median, maximum and ratio in this slice's reports equals the hand-calculated value in `oracle/vectors/` and the reference reducer's value on the FX1 plain captures, for 100% of fields.
- **SC-03**: For every vector, the JSON is byte-identical across at least two locales, two time zones, two terminal widths, and terminal versus redirected stdout.
- **SC-04**: For every damaged-input case, the status is not `complete`, every defect has a code and first location, and `coverage.records` equals the number of nonblank physical lines in the file.
- **SO-01**: Reading only the text report of baseline B, an engineer finds the longest completed stage attempt (stage 7, attempt 0, 9.00 s) and at least one supporting metric on the same screen: the report shows both in its first 40 lines.
- **SO-02**: 100% of reports and error fixtures produced by the test suite validate against the published schema.
- **SO-03**: Every ceiling this slice introduces ends a test run with exit 6 or the documented invalid-record outcome, with no crash and no leftover temporary directory.
- **SO-04**: The full offline test suite passes on Apple Silicon macOS and Linux x86-64.
- **SO-06**: The `--summary` JSON is at most 4,096 bytes for every input, including a constructed worst case at the schema maxima; its median over the non-error summaries of the oracle vectors is at most 1,024 bytes, the FX1 capture and fetched real-log sizes are reported separately, every size is recorded in the test output, and baseline B's is 879 bytes; every field listed by `analyse --help` exists in the schema and every schema field is listed.
- **SO-07**: On the parity harness's `eval` corpus restricted to slice-001 inputs (every plain single-file input, and a single-file ZIP of each), every response of `bloodpipe api` equals the pinned History Server's after only normalisations N1 to N5, none differs, at least 95% are byte-identical without normalisation, and every input the History Server cannot load is refused with a named cause; the `apache` corpus is reported separately as extra coverage.
- **SO-08**: For every request of SO-07, `serve` over HTTP on `127.0.0.1` gives the same status and body as `api`, and a connection to any non-loopback address is refused.
- **SO-05**: For every plain vector and both FX1 plain captures, the report for a ZIP holding the file (Deflate and Stored, at the root and in one folder) is byte-identical to the report for the file, and peak resident memory for a ZIP decoding 4 GiB or more at a ratio above 100 to 1 stays under 32 MiB.

## Assumptions

- ADR 0005 (SP1, HTTP server feasibility) and ADR 0006 (SP2, byte-exact Jackson JSON) decide how `serve` and the History Server JSON are built; the plan waits for both.
- The parity harness `eval/parity/` and its pinned History Server container are the acceptance oracle for `api` and `serve`; captures contain log content and are never committed.

- The pinned Blood toolchain and the M0 decisions (ADRs 0001 to 0004) hold; the plan names them.
- The oracle under `oracle/` is the source of expected values; where this spec's clarifications differ from the oracle's current reading, task OR1 updates the oracle by hand before the affected golden test is trusted.
- Real Spark logs from the tested versions always carry `Stage Attempt ID`; skeletal logs without it (U0's SparkDoctor inputs) take the legacy path of IN-07.
- Users obtain a plain single file by disabling compression and rolling (Spark 3.5 defaults), or download one attempt's log as a ZIP from the History Server (`/applications/<id>/<attempt>/logs`) or Fabric; `docs/research/log-availability.md` records how.
- `/speckit.implement` waits for two things: utility gate U3 (`docs/utility-gate-2.md`), which `docs/plan.md` now requires in place of the failed U0; and the re-specification of this slice for `api`, `serve` and the revised report that `docs/plan.md` schedules after U3.
