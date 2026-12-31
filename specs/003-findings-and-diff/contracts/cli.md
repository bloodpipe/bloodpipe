# Command-line contract, slice 003

Brief sections 5 and 7 and the accepted changes of 30 December 2026, as clarified in [spec.md](../spec.md). Slice 001a's contract (`specs/001-analyse-plain-log/contracts/cli.md`) stays canonical for `analyse`, `--version` and `--help`; this file adds `diff` and lists the changes to the rest. Codes are in [registry.md](./registry.md) and 001a's registry; shapes in [schema-1.1.md](./schema-1.1.md); fields in [fields.md](./fields.md); text in [text-output.md](./text-output.md).

## Synopsis

```text
bloodpipe --version
bloodpipe --help | -h
bloodpipe analyse --help | -h
bloodpipe analyse [--json] [--top N] [--summary | --fields NAME[,NAME...]] [--strict] [--] PATH
bloodpipe diff --help | -h
bloodpipe diff [--json] [--summary | --fields NAME[,NAME...]] [--strict] [--] BASELINE CANDIDATE
```

`BASELINE` and `CANDIDATE` each name what `analyse` accepts for `PATH` in this build: one plain JSON Lines event log, or a ZIP archive holding one (001a spec IN-08 to IN-13). Options and paths may come in any order; the first path is the baseline. `--` ends options. `check` and `tui` stay "not available in this build" (exit 2); `api` and `serve` follow slices 001b and 001c.

## Parsing rules for `diff`

The table lists how each argument is checked; any failure is a usage error (exit 2):

| Argument | Rule |
| --- | --- |
| `--help`, `-h` | Must be the only argument after `diff`. |
| `--json`, `--strict`, `--summary` | Flags; each at most once. |
| `--fields NAMES` | NAMES is the next argument: one or more of `baseline`, `candidate`, `comparability`, `reasons`, `settings_changes`, `deltas`, separated by commas, with no spaces, no empty name and no repeat. At most once. Requires `--json`; not allowed with `--summary`. |
| `--top` | Not accepted: each side's result has five stage rows (brief section 6). |
| Paths | Exactly two. Not glob-expanded. A lone `-` is a path; a `-` or `scheme://` path is refused when opened (exit 3, `UNSUPPORTED_INPUT`, with its side). |
| Anything else beginning with `-` before `--` | Unknown option. |

The whole command line is checked before either file is opened (brief section 5). JSON mode is recognised when the command is `diff` and `--json` appears before `--`, even if another argument is invalid.

## `analyse` changes

- `--fields` also accepts `wall_time`, `task_time`, `counters` and `counter_samples`, the keys this slice appends to the full result.
- The full report gains those keys and each stage row gains `task_time`; `--summary` is unchanged.
- `schema_version` is `"1.1"` (spec FR-08.8).

## Views of `diff`

The envelope, status, exit code, `--strict` and error handling are the same in every view:

| View | Chosen by | `result` | `warnings` |
| --- | --- | --- | --- |
| Full | Default. | `baseline`, `candidate`, `comparability`, `reasons`, `settings_changes`, `deltas` (data-model.md `DiffResult`). | Both sides' groups, sorted by side then code, first 50 shown. |
| Summary | `--summary`. | data-model.md `DiffSummaryResult`; the whole document at most 6,144 bytes. | Empty; `warnings_omitted` counts every group of both sides, and each side summary's `warning_counts` gives occurrences per code. |
| Fields | `--fields NAMES`. | Only the named keys, each with its full-view value, in full-view order. | As in the full view. |

In text mode, `--summary` prints the `diff` summary layout of [text-output.md](./text-output.md).

## Streams

The table lists what each `diff` outcome writes:

| Outcome | stdout | stderr | Exit |
| --- | --- | --- | --- |
| `diff --help` | Command help, including the field dictionary. | Nothing. | 0 |
| Usage error, text mode | Nothing. | `bloodpipe: <reason>` and `Run 'bloodpipe diff --help' for usage.`; the reason names the option, never a path. | 2 |
| Usage error, JSON mode | `USAGE` error envelope with `command` `diff` and `error.side` null, and LF. | Nothing. | 2 |
| Complete comparison | Document (text or JSON, in the chosen view). | Nothing. | 0 |
| Inconclusive comparison | Document (text or JSON, in the chosen view). | Nothing. | 4 |
| Error, JSON mode | Error envelope with `error.side`, and LF. | Nothing. | 3, 6 or 1 |
| Error, text mode | Nothing. | `bloodpipe: <side>: CODE: message`. | 3, 6 or 1 |
| Output failure | Whatever was written before the failure. | `OUTPUT_FAILED` line. | 1 |
| Interrupt | Nothing. | `INTERRUPTED` line. | 130 |

The document is built in memory after both sides finish and written in one pass.

## Order of work and precedence

1. Parse and validate the whole command line (exit 2 on failure).
2. Analyse the baseline to the end. A fatal error ends the run with side `baseline`; the candidate is not opened. With `--strict`, the baseline's first partial-marking defect ends the run the same way.
3. Freeze the baseline's result, then release its store and remove its scratch directory.
4. Analyse the candidate. A fatal error ends the run with side `candidate`, even when the baseline was partial. With `--strict`, its first partial-marking defect ends the run.
5. Compare, render and write.

## Exit codes

The exit codes `diff` can produce are a subset of the brief section 5 table:

| Exit | Meaning for `diff` |
| --- | --- |
| 0 | Both reports complete; the comparison is shown, whatever its direction (brief AC-07). |
| 1 | `INTERNAL_ERROR` or `OUTPUT_FAILED`. |
| 2 | Usage error. |
| 3 | Either input unavailable, unsupported, unsafe, ambiguous, corrupt or without usable events, or a strict rejection. |
| 4 | Inconclusive: at least one report is partial. |
| 6 | `RESOURCE_LIMIT` or `ARITHMETIC_OVERFLOW` on either side. |
| 130 | Interrupted. |

Exit 5 belongs to `check` (slice 005). Exit 101 must never occur.

## Help text

The root help lists, in order: `bloodpipe --version`, `bloodpipe --help`, the `analyse` synopsis, the `diff` synopsis, then the commands this build lacks with "(not available in this build)", then the exit-code summary.

`diff --help` gives, in order: the synopsis; one line per option; the inputs accepted; the order of work above in one sentence; the exit codes; the comparison reasons and delta reasons with their meanings from [registry.md](./registry.md); the note "Stage IDs are local to each run and are never matched across runs."; then the heading `JSON fields (path, type, unit, meaning):` followed by every row of [fields.md](./fields.md)'s `diff` sections, in order, one per line as `PATH  TYPE  UNIT  MEANING` with two spaces between columns. It mentions no path from the user's system and no environment value.

`analyse --help` keeps 001a's layout and lists the new rows of [fields.md](./fields.md) in their place.
