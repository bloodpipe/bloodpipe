# Command-line contract, slice 001

Brief section 5 and the accepted changes of 30 December 2026, as clarified in [spec.md](../spec.md). Codes and messages are in [registry.md](./registry.md); the JSON shape is [report.schema.json](./report.schema.json); the field dictionary is [fields.md](./fields.md); text layout is [text-output.md](./text-output.md).

## Synopsis

```text
bloodpipe --version
bloodpipe --help | -h
bloodpipe analyse --help | -h
bloodpipe analyse [--json] [--top N] [--summary | --fields NAME[,NAME...]] [--strict] [--] PATH
```

`api` and `serve` arrive with 001b and 001c (`specs/001b-api/`, `specs/001c-serve/`); until then they exit 2 like `diff`, `check` and `tui`. `PATH` names one regular file: a plain JSON Lines event log, or a ZIP archive holding one (spec IN-08 to IN-13). From slice 002 (`specs/002-rolling-and-compressed/contracts/cli.md`), PATH is one event log: a file, plain or compressed (Zstandard, gzip, and LZ4, Snappy or LZF once their gate passes), a Spark v2 rolling directory, a Databricks rollover directory, or a ZIP holding one of these. Options and `PATH` may come in any order; `--` ends options, so a path that begins with `-` can follow it. `diff`, `check` and `tui` are listed in the root help as "not available in this build"; `diff --summary` arrives with `diff` in slice 003.

## Parsing rules

The table lists how each argument is checked; any failure is a usage error (exit 2):

| Argument | Rule |
| --- | --- |
| `--version`, `--help`, `-h` | Must be the only argument after the program name (or after `analyse` for the command help). |
| `--json`, `--strict`, `--summary` | Flags; each at most once. |
| `--top N` | N is the next argument: `[1-9][0-9]*` with value 1 to 100. At most once. `--top=N` is not accepted. Not allowed with `--summary`, which always shows three stage attempts. |
| `--fields NAMES` | NAMES is the next argument: one or more top-level result keys from [fields.md](./fields.md) (`source`, `settings`, `coverage`, `runtime_ms`, `jobs`, `tasks`, `metrics`, `samples`, `unmeasured_attempts`, `stage_count`, `stages_omitted`, `stages`, `findings_omitted`, `findings`), separated by commas, with no spaces, no empty name and no repeat. At most once. Requires `--json`; not allowed with `--summary`. `--fields stages` honours `--top`. |
| `PATH` | Exactly one. Not glob-expanded. A lone `-` is a `PATH`, not an option, both before and after `--`. A `-` or `scheme://` path is refused only when opened (exit 3, `UNSUPPORTED_INPUT`). |
| Anything else beginning with `-` before `--` | Unknown option (exit 2). |

The whole command line is checked before any file is opened (brief section 5: "evaluate syntax before I/O").

## Views

The table lists what each view puts in `result`; the envelope, status, exit code, `--strict` and error handling are the same in every view:

| View | Chosen by | `result` | `warnings` |
| --- | --- | --- | --- |
| Full | Default. | Every key, in [fields.md](./fields.md) order. | Groups as in brief section 6. |
| Summary | `--summary`. | The summary shape in [fields.md](./fields.md): never above 4,096 bytes for the whole document, with a median of at most 1,024 bytes over the non-error summaries of the oracle vectors (the brief's "about 1 KB"; spec SO-06). | Empty; `warnings_omitted` counts every group, and `result.warning_counts` gives occurrences per code. |
| Fields | `--fields NAMES`. | Only the named keys, each with its full-view value, in full-view order whatever order they were named in. | Groups as in the full view. |

In text mode, `--summary` prints the summary layout of [text-output.md](./text-output.md).

## Streams

The table lists what each outcome writes:

| Outcome | stdout | stderr | Exit |
| --- | --- | --- | --- |
| `--version` | `bloodpipe 0.2.1` and LF. | Nothing. | 0 |
| `--help` | Root help text. | Nothing. | 0 |
| `analyse --help` | Command help, including the field dictionary below. | Nothing. | 0 |
| No arguments | Nothing. | Root help. | 2 |
| Usage error, text mode | Nothing. | `bloodpipe: <reason>` and a pointer to `--help`; the reason names the option, never a path. | 2 |
| Usage error, JSON mode | `USAGE` error envelope and LF. | Nothing. | 2 |
| Unavailable command | Nothing. | `bloodpipe: 'NAME' is not available in this build.` | 2 |
| Complete report | Report (text or JSON, in the chosen view). | Nothing. | 0 |
| Partial report | Report (text or JSON, in the chosen view). | Nothing. | 4 |
| Error, JSON mode | Error envelope and LF. | Nothing. | 3, 6 or 1 |
| Error, text mode | Nothing. | `bloodpipe: CODE: message`. | 3, 6 or 1 |
| Output failure | Whatever was written before the failure. | `OUTPUT_FAILED` line. | 1 |
| Interrupt | Nothing. | `INTERRUPTED` line. | 130 |

JSON mode is recognised when the command is `analyse` and `--json` appears before `--`, even if another argument is invalid. The report is built in memory and written in one pass after validation ends, so an error never follows partial report output.

## Exit codes

The exit codes this slice can produce are a subset of the brief section 5 table:

| Exit | Meaning in this slice |
| --- | --- |
| 0 | Complete analysis, help or version. |
| 1 | `INTERNAL_ERROR` or `OUTPUT_FAILED`. |
| 2 | Usage error or unavailable command. |
| 3 | Input unavailable, unsupported, unsafe, ambiguous, corrupt, without usable events, or a strict rejection. |
| 4 | Partial analysis. |
| 6 | `RESOURCE_LIMIT` or `ARITHMETIC_OVERFLOW`. |
| 130 | Interrupted. |

Exit 5 (policy breach) belongs to `check` (slice 005). Exit 101, Blood's default overflow trap, must never occur; a test asserts it.

## Help text

The root help lists, in this order: `bloodpipe --version`, `bloodpipe --help`, the `analyse` synopsis, the `api` synopsis (since slice 001b, `specs/001b-api/contracts/cli.md`), then `serve`, `diff`, `check` and `tui` with "(not available in this build)", then the exit-code summary.

`analyse --help` is self-describing (accepted change of 30 December 2026, after U0). It gives, in this order: the synopsis; one line per option; the inputs accepted (a plain file or a ZIP holding one); the exit codes; then the heading `JSON fields (path, type, unit, meaning):` followed by every row of [fields.md](./fields.md), in its order, one per line as `PATH  TYPE  UNIT  MEANING` with two spaces between columns, so an agent can choose `--fields` or a `jq` path without reading a whole report. It mentions no path from the user's system and no environment value. `tests/contract/test_fields.py` checks it against `fields.md` and the schema.
