# V07 coverage review

Task T026 (spec SEC-01; brief section 18, V07: "Fake secrets and ANSI controls in every untrusted text field, disk full, symlink change, interrupt"; expected result "No leaks, safe termination and cleanup"). Reviewed on 1 January 2027, on branch `004-evaluation` with slices 001b, 001c and 002 merged (`c13376d`).

For each command and input form, each cell names the test that covers the threat, or marks the cell:

| Mark | Meaning |
| --- | --- |
| **Direct** | A named test runs that command on that form and checks that threat. |
| **Shared** | No test runs that combination. The cell rests on a code path shared with a tested combination, named in [Shared paths](#shared-paths). It is a gap for SEC-02. |
| **Gap** | Nothing covers it. |

Tasks T027 and T028 close every Shared and Gap cell with a test that fails first where behaviour is missing ([Gaps and their tests](#gaps-and-their-tests)); T028 then replaces each mark with the test's name.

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
| Plain | Direct: C1. | Direct: C1. | Shared: D1, P5. | Shared: I3, P7. Gap: retarget. | Direct: N1, N4. |
| Zstandard | Shared: names C2, content P1. | Shared: names C2. | Shared. | Gap. | Direct: N2 (smoke), N4 (layer). |
| LZ4 | Shared: names C2. | Shared: names C2. | Shared. | Gap. | Shared: P8. |
| Snappy | Shared: names C2. | Shared: names C2. | Shared. | Gap. | Shared: P8. |
| LZF | Shared: names C2. | Shared: names C2. | Shared. | Gap. | Shared: P8. |
| gzip | Shared: names C2. | Shared: names C2. | Shared. | Gap. | Shared: P8. |
| Rolling | Direct: C1. | Direct: C1. | Shared. | Shared: I4. Gap: retarget. | Direct: N2 (smoke), N4 (layer). |
| Databricks | Shared: names C2; metadata only in a unit test (`spark/project_tests.blood`). | Shared: names C2. | Shared. | Gap. | Shared: P8. |
| EMR | Shared: names C2. | Shared: names C2. | Shared. | Gap. | Shared: P8. |
| ZIP | Direct: C1. | Direct: C1. | Shared. | Shared: I4. Gap: retarget. | Gap: P8's ZIP poll is never reached. |

## `diff`

| Form | Secrets | Controls | Disk full | Symlink change | Interrupt |
| --- | --- | --- | --- | --- | --- |
| Plain | Direct: C3. | Direct: C3. | Shared: D1, P5. | Shared: I3, P7. Gap: retarget. | Direct: N3 (smoke), N4. |
| Zstandard, LZ4, Snappy, LZF, gzip | Shared: P1, C2. | Shared: P1, C2. | Shared. | Gap. | Shared: P8. |
| Rolling | Shared: P1, C1. | Shared: P1, C1. | Shared. | Shared: I4. Gap: retarget. | Shared: N4 (layer). |
| Databricks, EMR | Shared: P1, C2. | Shared: P1, C2. | Shared. | Gap. | Shared: P8. |
| ZIP | Direct: C3. | Direct: C3. | Shared. | Shared: I4. Gap: retarget. | Gap. |

## `api`

| Form | Secrets | Controls | Disk full | Symlink change | Interrupt |
| --- | --- | --- | --- | --- | --- |
| Plain | Direct: C5, C8. | Direct: C5, C6. | Shared: D2, P5. | Direct: I1. Gap: retarget. | Direct: N5, N6. |
| Zstandard | Shared: C8, C4 (damaged, names). | Shared: P3, C4. | Shared. | Gap. | Shared: N6, P8. |
| LZ4, Snappy, LZF | Shared: C8. | Shared: P3. | Shared. | Gap. | Shared: N6, P8. |
| gzip | Direct: C4 (refused with `HISTORY_SERVER_CANNOT_LOAD`). | Direct: C4. | Shared: refused before replay. | Gap. | Shared. |
| Rolling | Shared: C4 on refusals, C8 on answers. | Shared: C4, P3. | Shared. | Shared: I5. Gap: retarget. | Shared: N6. |
| Databricks | Shared: C4 (names only). | Shared: C4. | Shared. | Gap. | Shared. |
| EMR | Shared: P1, P4. | Shared: P3. | Shared. | Gap. | Shared. |
| ZIP | Shared: C5 (member name, canary only), C8. | Shared: P3; controls planted, never asserted. | Shared. | Shared: I5. Gap: retarget. | Gap. |

## `serve`

| Form | Secrets | Controls | Disk full | Symlink change | Interrupt |
| --- | --- | --- | --- | --- | --- |
| Plain | Direct: C7, C8. | Direct: C7. | Shared: D2, P5. | Direct: I2. Gap: retarget. | Direct: N7. |
| Zstandard, LZ4, Snappy, LZF | Shared: C8. | Shared: P2. | Shared. | Gap. | Shared: N6. |
| gzip, Databricks (left unlisted with a note) | Shared: P2. | Shared: P2. | Shared. | Gap. | Shared. |
| Rolling | Shared: C7 (a refused directory), C8. | Shared: P2. | Shared. | Shared: I5. Gap: retarget. | Shared: N6. |
| EMR | Shared: P1, P4. | Shared: P2. | Shared. | Gap. | Shared. |
| ZIP | Shared: C8. | Shared: P2. | Shared. | Shared: I5. Gap: retarget. | Gap. |

## Fields

The canary tests plant into these untrusted text fields:

- **`analyse` and `diff` (C1 to C3):** Spark Version (broken), App Name, App ID, App Attempt ID, User, `spark.app.name`, allowlisted settings with non-plain values, `user.name`, Java Home, `spark.job.description`, SQL description and details, Stage Name and Details, Stage Failure Reason, Kill Reason, exception Description, Stack Trace Declaring Class and Full Stack Trace, Job Result exception message, executor ID and host, and every file, directory, segment, status, stray, ZIP folder and member, and Databricks part name.
- **`api` (C5):** App Name, User, executor ID, host, log URLs and attributes, executor removal reason, SQL description, details and physical plan, Spark, system and Hadoop properties (as keys and as values), exception class, description, stack trace (class, method and file), Kill Reason, Stage Failure Reason, accumulable name, update and value, the file name and a ZIP member name.
- **`serve` (C7):** App Name, App ID, User, the file name, a rolling directory name, and request targets.

Not planted anywhere, and added by T027: Databricks metadata (`Spark Version`, `SparkContext Id`) end to end, an EMR version with a canary suffix, and, for `api` and `serve`, Stage Name and Details, App ID, App Attempt ID and job properties.

## Gaps and their tests

Task T027 writes these tests, registers them in `tests/run.py`, and records which fail before any fix:

| Gap | Test | What it asserts |
| --- | --- | --- |
| Secrets and controls across every form, every command | `tests/privacy/test_v07_forms.py` | C1's and C5's planted logs, with the fields above added, written as plain, Zstandard, LZ4, Snappy, LZF, gzip, rolling, Databricks, EMR and ZIP inputs. `analyse` and `diff` (text and JSON): no canary and no control byte on stdout or stderr. `api` and `serve`: stderr holds no canary, control or PATH; properties are redacted as Spark's default regex; `api` on a terminal refuses an answer holding a control. |
| Symlink retargeted during a run | `tests/inputs/test_v07_changes.py` | Each command on a PATH that is a symbolic link, and on a set whose segment is one, retargeted while it reads: `analyse` and `diff` report `INPUT_CHANGED`; `api` and `serve` do not answer from a mix of the two targets; no scratch is left. |
| Input changed during an `analyse` or `diff` run | `tests/inputs/test_v07_changes.py` | A plain, Zstandard and rolling input appended to while `analyse` and `diff` read it: the `INPUT_CHANGED` warning and a partial result. |
| Disk full at command level | `tests/limits/test_v07_disk_full.py` | Each command with its scratch directory on a small file system: exit 6, `RESOURCE_LIMIT`, nothing on stdout, no scratch left, for a plain, a Zstandard, a rolling and a ZIP input. |
| Interrupt on ZIP | `tests/inputs/test_v07_zip_interrupt.py` | Each command on a ZIP holding a large stored member, interrupted while it reads: exit 130 (`serve`: its signal exit), `INTERRUPTED`, no stdout, no scratch left. |
