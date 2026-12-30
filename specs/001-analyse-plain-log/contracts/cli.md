# Command-line contract, slice 001

Brief section 5, as clarified in [spec.md](../spec.md). Codes and messages are in [registry.md](./registry.md); the JSON shape is [report.schema.json](./report.schema.json); text layout is [text-output.md](./text-output.md).

## Synopsis

```text
bloodpipe --version
bloodpipe --help | -h
bloodpipe analyse --help | -h
bloodpipe analyse [--json] [--top N] [--strict] [--] PATH
```

Options and `PATH` may come in any order; `--` ends options, so a path that begins with `-` can follow it. `diff`, `check` and `tui` are listed in the root help as "not available in this build".

## Parsing rules

The table lists how each argument is checked; any failure is a usage error (exit 2):

| Argument | Rule |
| --- | --- |
| `--version`, `--help`, `-h` | Must be the only argument after the program name (or after `analyse` for the command help). |
| `--json`, `--strict` | Flags; each at most once. |
| `--top N` | N is the next argument: `[1-9][0-9]*` with value 1 to 100. At most once. `--top=N` is not accepted. |
| `PATH` | Exactly one. Not glob-expanded. A lone `-` is a `PATH`, not an option, both before and after `--`. A `-` or `scheme://` path is refused only when opened (exit 3, `UNSUPPORTED_INPUT`). |
| Anything else beginning with `-` before `--` | Unknown option (exit 2). |

The whole command line is checked before any file is opened (brief section 5: "evaluate syntax before I/O").

## Streams

The table lists what each outcome writes:

| Outcome | stdout | stderr | Exit |
| --- | --- | --- | --- |
| `--version` | `bloodpipe 0.1.0` and LF. | Nothing. | 0 |
| `--help`, `analyse --help` | Help text. | Nothing. | 0 |
| No arguments | Nothing. | Root help. | 2 |
| Usage error, text mode | Nothing. | `bloodpipe: <reason>` and a pointer to `--help`; the reason names the option, never a path. | 2 |
| Usage error, JSON mode | `USAGE` error envelope and LF. | Nothing. | 2 |
| Unavailable command | Nothing. | `bloodpipe: 'NAME' is not available in this build.` | 2 |
| Complete report | Report (text or JSON). | Nothing. | 0 |
| Partial report | Report (text or JSON). | Nothing. | 4 |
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
| 3 | Input unavailable, unsupported, ambiguous, without usable events, or a strict rejection. |
| 4 | Partial analysis. |
| 6 | `RESOURCE_LIMIT` or `ARITHMETIC_OVERFLOW`. |
| 130 | Interrupted. |

Exit 5 (policy breach) belongs to `check` (slice 005). Exit 101, Blood's default overflow trap, must never occur; a test asserts it.

## Help text

The root help lists, in this order: `bloodpipe --version`, `bloodpipe --help`, the `analyse` synopsis, then `diff`, `check` and `tui` with "(not available in this build)", then the exit-code summary. `analyse --help` gives the synopsis, one line per option, and the exit codes. Neither mentions a path or the environment.
