# V07 coverage review

Task T026 (spec SEC-01; brief section 18, V07: "Fake secrets and ANSI controls in every untrusted text field, disk full, symlink change, interrupt"; expected result "No leaks, safe termination and cleanup"). Reviewed on 1 January 2027, on branch `004-evaluation` with slices 001b, 001c and 002 merged (`c13376d`). Tasks T027 and T028 added tests V1 to V4 and named them in every cell.

For each command and input form, each cell names the tests that run that command on that form and check that threat, by the keys under [Tests cited](#tests-cited). Two other marks remain:

| Mark | Meaning |
| --- | --- |
| **Shared** | No test runs that combination; the cell rests on a code path shared with tested combinations, named under [Shared paths](#shared-paths). Only LZ4's disk-full, change and interrupt cells, for the reason given under the tables. |
| **Not applicable** | The command refuses the form by its name, before reading or writing anything: `api` and `serve` on gzip, which the History Server has no codec for. |

The first review (commit `2a44246`) found 14 of the 200 cells covered directly, and no test that retargets a link during a run, fills the disk through a command, reports a change through `analyse` or `diff`, or interrupts a ZIP. Task T027 added tests V1 to V4 to close those gaps; the [results](#results-of-tasks-t027-and-t028) say what they found.

"Symlink change" covers a PATH or set entry that is a symbolic link retargeted while a run reads it, and an input that is appended to or replaced during the run. Symbolic links present before the run starts are a separate, covered case (S1).

## Tests cited

### Secrets and controls

| Key | Test | What it covers |
| --- | --- | --- |
| C1 | `tests/privacy/test_canaries.py` `main` | `analyse`, text and JSON, complete, partial and refused. A canary with ESC, BEL and an OSC sequence planted in event content (`events()`) and in file, ZIP folder and member, rolling set, segment, status and stray file names. Plain files, plain rolling sets, a ZIP of a rolling set and a ZIP archive. Asserts no canary, no control byte, and printable ASCII in text output. |
| C2 | `tests/privacy/test_canaries.py` `analyse_sweep` | `analyse` over every slice 002 vector, set case and FX1 capture, copied under canary names. Names only: the contents are the original files. Covers the Zstandard, LZ4, Snappy, LZF, gzip, Databricks and EMR vectors. |
| C3 | `tests/privacy/test_canaries.py` diff cases | `diff`, text, JSON and summary, complete, inconclusive and error, with a second canary in the candidate. Plain files and ZIPs. |
| C4 | `tests/privacy/test_canaries.py` `api_refusals` | `api`'s stderr on refusals: a plain rolling set with a gap, a gzip file, damaged Zstandard, a Databricks set, a symbolic link in a set, and sets without or with two status files. |
| C5 | `tests/privacy/test_api_canaries.py` | `api` on the plain FX1 4.1.4 log with the canary and ESC, CSI, OSC and U+009B in 30 fields: stderr clean for every golden request, redaction as Spark's default regex, an unlisted refusal, a ZIP member name (canary only), and the terminal refusal. |
| C6 | `tests/api/test_terminal.py` | `api` on a plain log with ESC, DEL or U+009B in App Name, on a terminal: `UNSAFE_TERMINAL_OUTPUT`. |
| C7 | `tests/serve/test_privacy.py` | `serve` on the plain FX1 log with the canary and ESC in App Name, App ID, User and the file name, and in request targets: stderr holds no canary, control or PATH. A refused Zstandard rolling directory with the canary in its names. |
| C8 | `tests/api/test_goldens.py`, `tests/api/test_zip_input.py`, `tests/serve/test_parity.py`, `tests/serve/test_sets.py` | Redaction parity with the History Server goldens (24 or 25 `(redacted)` values per FX1 golden) over every FX1 form. Redaction by key only: no planted secret. |

### Disk full, changes and interrupts

| Key | Test | What it covers |
| --- | --- | --- |
| D1 | `store/spill_tests.blood` ("an ENOSPC write failure is RESOURCE_LIMIT and leaves no run file or directory", "an ENOSPC tail write") | The store used by `analyse` and `diff`, with synthetic records. No command, no input. |
| D2 | `shs/store/kv_tests.blood` ("kv: an injected ENOSPC is RESOURCE_LIMIT, and no file remains") | The store used by `api` and `serve`. No command, no input. |
| I1 | `tests/api/test_streams.py` | `api` on a plain file: `/logs` while the input is replaced gives exit 3 `INPUT_CHANGED`; the input appended during load. |
| I2 | `tests/serve/test_startup.py` | `serve` on a plain file rewritten after startup: JSON answers come from the snapshot, `/logs` is cut short. |
| I3 | `source/open_tests.blood` | The reading layer on a plain file: growth, replacement, removal or renaming. |
| I4 | `source/reading_tests.blood`, `source/zip_tests.blood` | The reading layer on ZIP and rolling inputs: a replaced segment, a renamed entry, a member rewritten in place. |
| I5 | `shs/logs_zip_tests.blood` | The engine's `/logs` for plain, a cut or grown member, a ZIP CRC mismatch, a replaced middle segment. |
| S1 | `tests/inputs/test_rolling.py`, `tests/api/test_sets.py`, `tests/serve/test_sets.py`, `tests/serve/test_startup.py`, `tests/inputs/test_zip.py`, `source/inventory_tests.blood` | Symbolic links present before the run: refused in sets and ZIPs. Not a change during the run. |
| N1 | `tests/cli/test_exit_codes.py` (SIGINT smoke) | `analyse` on a plain file. A smoke test: it also accepts a normal finish, and always checks that no scratch is left. |
| N2 | `tests/cli/test_exit_codes.py` (SIGINT and SIGTERM) | `analyse` on a 200-segment plain rolling set and a Zstandard file. Smoke tests, as N1. |
| N3 | `tests/cli/test_exit_codes.py` (diff SIGINT smoke) | `diff` on plain files. Smoke test, as N1. |
| N4 | `cli/run_tests.blood` | Deterministic, injected signals: `analyse` during a spill merge (plain), `diff` during either side (plain), and the layer on a plain rolling set and the FX1 Zstandard rolling capture. |
| N5 | `tests/api/test_streams.py` | `api` on a plain file, interrupted during load and during writing, no scratch left. |
| N6 | `shs/engine_tests.blood` | The engine's load on a plain log, interrupted between PATHs and during replay. Shared by `api` and `serve`. |
| N7 | `tests/serve/test_signals.py`, `tests/serve/test_startup.py` | `serve` on plain logs, signalled during load and while serving. |

### The T027 tests

| Key | Test | What it covers |
| --- | --- | --- |
| V1 | `tests/privacy/test_v07_forms.py` | C1's and C5's planted logs, with Stage Name and Details, job properties and Databricks metadata added, written as plain, Zstandard, LZ4, Snappy, LZF, gzip, rolling, Databricks, EMR and ZIP, with the canary and ESC in every file and directory name. `analyse` and `diff` (as baseline and candidate, text and JSON): no canary or control byte on stdout or stderr. `api`: the planted text reaches the answers (so a clean stderr means something), stderr is clean for a sample of the FX1 golden requests, `/environment` redacts as Spark's default regex, and a terminal refuses controls. `serve`: stderr holds no canary, control or PATH, and `/environment` redacts as `api` does. |
| V2 | `tests/inputs/test_v07_changes.py` | Each command on a symbolic link retargeted, while it holds the input open, to a byte-identical copy, in every form of `tests/lib/v07_inputs.py`; `analyse` and `diff` on a plain file and a rolling set's last segment appended while a segment or the file is held open. `analyse` and `diff`: exit 4, `INPUT_CHANGED`. `api` and `serve`: exit 3, the load-phase `INPUT_CHANGED` line, no answer. No scratch left. |
| V3 | `tests/limits/test_v07_disk_full.py` | Each command with TMPDIR on a 4 MiB file system (a RAM disk on macOS, tmpfs on Linux), in every form: exit 6, `RESOURCE_LIMIT`, no stdout beyond `analyse --json`'s error envelope, nothing left on the disk. Control runs with room to spare succeed. |
| V4 | `tests/inputs/test_v07_interrupt.py` | Each command interrupted with SIGINT while it holds its input open, in every form (for `serve`, during its load): exit 130, `INTERRUPTED`, no stdout, no scratch left. |

### Shared paths

| Key | Path |
| --- | --- |
| P1 | One reading layer for every form: `source/reading.blood` decodes each segment, splits lines and hands them to the command. `analyse` and `diff` reach it through `cli/run.blood` `side_into` and `read_input`; `api` and `serve` through `shs/replay.blood`. |
| P2 | stderr lines are fixed registry text: `main.blood` and `serve/run.blood` name inputs by position only. |
| P3 | `api`'s terminal check runs on the answer bytes, whatever the form (`cli/api.blood`). |
| P4 | One redaction routine (`shs/status/listener.blood`), reached by `api` and `serve` through `shs_answer`. |
| P5 | Every scratch write goes through `RunWriter.write` (`store/scratch.blood`), which maps ENOSPC and EDQUOT to `RESOURCE_LIMIT`. No scratch is written while decoding. |
| P6 | A failed stdout write becomes `OUTPUT_FAILED` (`main.blood`, `cli/api.blood`). Only EPIPE is tested. |
| P7 | Change detection compares device, inode, size and modification time through the PATH (`source/open.blood`) and relists directories (`source/reading.blood`), whatever the codec. `analyse` and `diff` turn a change into the `INPUT_CHANGED` warning (`cli/run.blood` `read_input`); no command-level test covers that mapping. |
| P8 | The reading layer polls the signal watcher between files, between segments, every 8 MiB of decoded lines, and in the ZIP branch every 64 MiB of stored bytes (`source/reading.blood`); no test reaches the ZIP poll. |

## `analyse`

| Form | Secrets | Controls | Disk full | Symlink change | Interrupt |
| --- | --- | --- | --- | --- | --- |
| Plain | C1, V1. | C1, V1. | V3. | V2 (retarget, append). | N1, N4, V4. |
| Zstandard | V1; names C2. | V1; names C2. | V3. | V2. | N2, N4, V4. |
| LZ4 | V1; names C2. | V1; names C2. | Shared: P5 (see LZ4 below). | Shared: P7. | Shared: P8. |
| Snappy | V1; names C2. | V1; names C2. | V3. | V2. | V4. |
| LZF | V1; names C2. | V1; names C2. | V3. | V2. | V4. |
| gzip | V1; names C2. | V1; names C2. | V3. | V2. | V4. |
| Rolling | C1, V1. | C1, V1. | V3. | V2 (retarget, append). | N2, N4, V4. |
| Databricks | V1 (metadata included); names C2. | V1; names C2. | V3. | V2. | V4. |
| EMR | V1; names C2. | V1; names C2. | V3. | V2. | V4. |
| ZIP | C1, V1. | C1, V1. | V3. | V2. | V4. |

## `diff`

Every `diff` cell of V1 to V4 runs the form as the baseline; V1 also runs it as the candidate.

| Form | Secrets | Controls | Disk full | Symlink change | Interrupt |
| --- | --- | --- | --- | --- | --- |
| Plain | C3, V1. | C3, V1. | V3. | V2 (retarget, append). | N3, N4, V4. |
| Zstandard, Snappy, LZF, gzip | V1. | V1. | V3. | V2. | V4. |
| LZ4 | V1. | V1. | Shared: P5. | Shared: P7. | Shared: P8. |
| Rolling | V1. | V1. | V3. | V2 (retarget, append). | N4, V4. |
| Databricks, EMR | V1. | V1. | V3. | V2. | V4. |
| ZIP | C3, V1. | C3, V1. | V3. | V2. | V4. |

## `api`

| Form | Secrets | Controls | Disk full | Symlink change | Interrupt |
| --- | --- | --- | --- | --- | --- |
| Plain | C5, C8, V1. | C5, C6, V1. | V3. | I1, V2. | N5, N6, V4. |
| Zstandard, Snappy, LZF | V1, C8. | V1. | V3. | V2. | V4. |
| LZ4 | V1, C8. | V1. | Shared: P5. | Shared: P7. | Shared: P8. |
| gzip | C4, V1: refused by name, before reading, with a clean stderr. | C4, V1. | Not applicable: refused before any scratch. | Not applicable: refused by name. | Not applicable: refused before reading. |
| Rolling | V1, C4, C8. | V1, C4. | V3. | I5, V2. | V4. |
| Databricks | V1. | V1. | V3. | V2. | V4. |
| EMR | V1. | V1. | V3. | V2. | V4. |
| ZIP | V1, C5, C8. | V1. | V3. | I5, V2. | V4. |

## `serve`

| Form | Secrets | Controls | Disk full | Symlink change | Interrupt |
| --- | --- | --- | --- | --- | --- |
| Plain | C7, C8, V1. | C7, V1. | V3. | I2, V2. | N7, V4. |
| Zstandard, Snappy, LZF | V1, C8. | V1. | V3. | V2. | V4. |
| LZ4 | V1, C8. | V1. | Shared: P5. | Shared: P7. | Shared: P8. |
| gzip | V1: left unlisted by name, with a clean note. | V1. | Not applicable: unlisted before any scratch. | Not applicable: unlisted by name. | Not applicable: unlisted before reading. |
| Rolling | V1, C7, C8. | V1, C7. | V3. | I5, V2. | V4. |
| Databricks | V1. | V1. | V3. | V2. | V4. |
| EMR | V1. | V1. | V3. | V2. | V4. |
| ZIP | V1, C8. | V1. | V3. | I5, V2. | V4. |

**LZ4 at scale.** LZ4's disk-full, change and interrupt cells stay shared. Those tests need a log of about 95 MB or more, so that a run lasts long enough to change or interrupt, or spills. lz4-java's block format carries an xxHash32 checksum per block, and the only encoder here is `tests/codec/make_vectors.py`'s pure-Python one, too slow at that size. The paths LZ4 shares are the same ones V2 to V4 exercise for every other codec: scratch writes happen after decoding (P5), change detection is by file identity (P7), and the signal poll is in the line loop after any decoder (P8). V1 covers LZ4 directly for secrets and controls.

## Fields

The canary tests plant into these untrusted text fields:

- **`analyse` and `diff` (C1 to C3):** Spark Version (broken), App Name, App ID, App Attempt ID, User, `spark.app.name`, allowlisted settings with non-plain values, `user.name`, Java Home, `spark.job.description`, SQL description and details, Stage Name and Details, Stage Failure Reason, Kill Reason, exception Description, Stack Trace Declaring Class and Full Stack Trace, Job Result exception message, executor ID and host, and every file, directory, segment, status, stray, ZIP folder and member, and Databricks part name.
- **`api` (C5):** App Name, User, executor ID, host, log URLs and attributes, executor removal reason, SQL description, details and physical plan, Spark, system and Hadoop properties (as keys and as values), exception class, description, stack trace (class, method and file), Kill Reason, Stage Failure Reason, accumulable name, update and value, the file name and a ZIP member name.
- **`serve` (C7):** App Name, App ID, User, the file name, a rolling directory name, and request targets.

V1 (task T027) adds Databricks metadata (`Spark Version` and `SparkContext Id`) end to end, and, for `api` and `serve`, Stage Name and Details and job properties (`spark.job.description`, `callSite.short`). Two fields stay unplanted for `api` and `serve`, deliberately:

- **App Attempt ID:** a value moves every request under an attempt, so the fixed request sample would test only `no such app` answers; C1 covers it for `analyse` and `diff`.
- **App ID:** `api`'s answers are addressed by it; C7 covers it for `serve`'s stderr.

## Results of tasks T027 and T028

On 1 January 2027, V1 to V4 ran against a release build of branch `004-evaluation` at `055e7b4` (main at `2649283`, slices 001b, 001c and 002 merged), on the macOS reference host. All four passed then. They pass again, unchanged, with release 0.1.1's frozen macOS binary (`34bd6e61494a`, task T039) on main at `23ca6c6`. One finding came later, from CI (run 53174778830, `macos-26`): the first version of V2 changed the input at 40 per cent of an unchanged run's time, and on that runner some runs had not yet opened their input by then, so they read the new target and, correctly, reported nothing. V2 and V4 now act only while the run holds its input open (`tests/lib/openfiles.py`: the process is stopped at such a moment, changed under or signalled, and resumed). With that, V2 found three defects in the reading layer (`source/reading.blood`), each fixed with a failing-first test in `source/reading_tests.blood`:

1. **A segment that changed between the inventory and `select`'s codec check** was refused with `INPUT_CHANGED` as a fatal error (exit 3, no report), where slice 002's INV-09 and 001a's IN-03 require a partial report. Reading now stops before it: the segments before it are read, none after it, and the report is partial with `INPUT_CHANGED` (tests "a segment changed between the inventory and select is not read, and select does not refuse" and "segment 3 of 5 changed before select"). If it is the first segment, nothing is left to read, and `select` refuses with `INPUT_CHANGED` ("the first segment changed between the inventory and select").
2. **A first segment that changed after `select`, before any of it was read,** ended replay with nothing read, so `analyse` and `diff` reported `NO_USABLE_EVENTS` and hid the cause. Replay now refuses with `INPUT_CHANGED` ("the first segment changed after select"). A later changed segment stops replay there, with nothing after it read ("segment 3 of 5 changed after select").
3. **A directory PATH that is a symbolic link retargeted during the run** was listed, and its segments opened, through the PATH, so one run could list one directory and read another (found on an ubuntu-24.04 runner). `select` now resolves the PATH once and checks that it is the directory opened; the listing, the segments and the end-of-input re-list use that path. A partial report may hold only bytes of the input that was opened, so a retarget before the first replayed byte, at `select` or at the start of replay, is the `INPUT_CHANGED` refusal ("a directory link retargeted between open and select" and "a directory link retargeted after select, before replay", both failing first); a retarget during replay lets replay finish on the opened directory, and `finish` reports the change ("a directory link retargeted during replay"). The pinned toolchain gives no descriptor-relative calls without `ffi` (slice 002 research R2), so this is R2's identity check, not `openat`.

V2 now asserts one outcome per observed phase: it stops the run either before reading (the set's directory held, no file of it seen yet) or while reading (a file held while the process used at least 10 ms of CPU, so replay of it is under way), and expects the one outcome for it: before reading, a retargeted directory link is the `INPUT_CHANGED` refusal (exit 3) for `analyse` and `diff`; while reading, a partial report with `INPUT_CHANGED` (exit 4); `api` and `serve` give the load-phase refusal in both. The `INPUT_CHANGED` error when nothing can be read needs a change after the inventory and before any replay, a moment no outside observer can separate from the inventory itself, so the layer tests above pin it. A five-segment case checks, end to end, that a report stopped at segment 3 holds exactly the records of segments 1 and 2.

One related case is left unchanged, deliberately: while the inventory classifies a directory that is not a Spark rolling set, it reads each candidate file's first record to recognise Databricks parts (`directory_first_records`), and a file that changes then is still refused with `INPUT_CHANGED`. At that point the layout is not yet known, so there is no set whose earlier segments could be read into a partial report; a refusal is the only honest answer, and no test in V2 reaches it.

The checks that keep them from passing vacuously:

- **V1:** every form's `/applications` answer and `analyse` exit status is printed; all forms but gzip are listed by `api`, and the planted text reaches `api`'s answers in every listed form. A ZIP whose member name holds a control is refused with `UNSAFE_ARCHIVE_MEMBER` before its content is read, so V1's ZIP member names carry the canary alone (C1 and C5 cover that refusal).
- **V2 and V4:** each case first runs unchanged or uninterrupted and must succeed; the change or signal comes only while the run holds its input open, and a run never caught holding it fails the test.
- **V3:** control runs with room for scratch succeed on the same inputs.

V1 to V4 are registered in `tests/run.py` (`V07_SUITES`: macOS shard 5, Linux shard 1), so every pull request's CI runs them.
