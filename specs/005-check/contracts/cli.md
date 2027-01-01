# Command-line contract, slice 005

Brief sections 5 and 7 and the accepted change on metric limits, as clarified in [spec.md](../spec.md). Slice 001a's and slice 003's contracts (`specs/001-analyse-plain-log/contracts/cli.md`, `specs/003-findings-and-diff/contracts/cli.md`) stay canonical for `analyse` and `diff`; this file adds `check`. Codes are in [registry.md](./registry.md) and the earlier registries; shapes in [schema-1.3.md](./schema-1.3.md); fields in [fields.md](./fields.md); text in [text-output.md](./text-output.md).

## Synopsis

```text
bloodpipe check --help | -h
bloodpipe check [--json] [--summary | --fields NAME[,NAME...]] [--strict] [--comparable]
                --max-runtime-increase-pct P [LIMIT...] [--] BASELINE CANDIDATE
```

where each optional LIMIT is one of:

```text
--max-stage-covered-increase-pct P
--max-disk-spill-increase-pct P
--max-disk-spill-increase-bytes N
--max-failed-attempts-increase N
```

`BASELINE` and `CANDIDATE` each name what `analyse` accepts for `PATH` in this build. Options and paths may come in any order; the first path is the baseline. `--` ends options. `--max-runtime-increase-pct` is required while escalation E1 stands at its default. `tui` stays "not available in this build" (exit 2).

## Parsing rules for `check`

The table lists how each argument is checked; any failure is a usage error (exit 2):

| Argument | Rule |
| --- | --- |
| `--help`, `-h` | Must be the only argument after `check`. |
| `--json`, `--strict`, `--summary`, `--comparable` | Flags; each at most once. A flag takes no value: `--comparable=yes` is an unknown option. |
| `--max-...-pct P` | P is the next argument: `(0|[1-9][0-9]{0,4})(\.[0-9]{1,2})?`, at most 10000. So `10`, `10.5`, `10.50`, `0`, `0.01` and `10000.00` are accepted; `10.001`, `10001`, `-1`, `+1`, `01`, `1e1`, `.5`, `10.`, an empty string and ` 10` are refused. Each flag at most once. |
| `--max-...-bytes N`, `--max-failed-attempts-increase N` | N is the next argument: `0|[1-9][0-9]*`, at most 18446744073709551615. `-0`, `+1`, `01`, `1.0` and `18446744073709551616` are refused. Each flag at most once. |
| `--fields NAMES` | NAMES is the next argument: one or more of `diff`'s result keys (`baseline`, `candidate`, `comparability`, `reasons`, `settings_changes`, `deltas`, and any key a later slice adds to `diff`) and `policy`, separated by commas, with no spaces, no empty name and no repeat. At most once. Requires `--json`; not allowed with `--summary`. |
| `--top` | Not accepted, as in `diff`. |
| Paths | Exactly two. A lone `-` is a path, refused when opened (exit 3, `UNSUPPORTED_INPUT`, with its side). |
| Anything else beginning with `-` before `--` | Unknown option. |
| After all arguments | `--max-runtime-increase-pct` must have been given (E1 default). |

The whole command line is checked before either file is opened (brief section 5). JSON mode is recognised when the command is `check` and `--json` appears before `--`, even if another argument is invalid. A missing `--comparable` is not a usage error: the check runs and is inconclusive (spec POL-04).

## Views of `check`

The envelope, status, exit code, `--strict` and error handling are the same in every view:

| View | Chosen by | `result` | `warnings` |
| --- | --- | --- | --- |
| Full | Default. | `diff`'s full result for the same pair, then `policy`. | As `diff`'s full view. |
| Summary | `--summary`. | `diff --summary`'s result for the same pair, then `policy`; the whole document at most 8,192 bytes. | Empty; `warnings_omitted` counts every group of both sides. |
| Fields | `--fields NAMES`. | Only the named keys, each with its full-view value, in full-view order. | As in the full view. |

## Streams

The table lists what each `check` outcome writes:

| Outcome | stdout | stderr | Exit |
| --- | --- | --- | --- |
| `check --help` | Command help, including the field dictionary. | Nothing. | 0 |
| Usage error, text mode | Nothing. | `bloodpipe: <reason>` and `Run 'bloodpipe check --help' for usage.`; the reason names the option, never a value or path. | 2 |
| Usage error, JSON mode | `USAGE` error envelope with `command` `check` and `error.side` null, and LF. | Nothing. | 2 |
| Policy passed | Document. | Nothing. | 0 |
| Policy breached | Document. | Nothing. | 5 |
| Inconclusive | Document. | Nothing. | 4 |
| Error, JSON mode | Error envelope with `command` `check` and `error.side`, and LF. | Nothing. | 3, 6 or 1 |
| Error, text mode | Nothing. | `bloodpipe: <side>: CODE: message`. | 3, 6 or 1 |
| Output failure | Whatever was written before the failure. | `OUTPUT_FAILED` line. | 1 |
| Interrupt | Nothing. | `INTERRUPTED` line. | 130 |

The document is built in memory after the policy is evaluated and written in one pass.

## Order of work and precedence

1. Parse and validate the whole command line (exit 2 on failure).
2. to 4. As `diff`: analyse the baseline, freeze it and release its store, then analyse the candidate; a fatal error ends the run with its side; `--strict` applies to each side.
5. Compare as `diff` does.
6. Evaluate the policy: global eligibility, then each given limit in `LIMIT_DEFS` order, then aggregation (spec POL-05 to POL-13). An arithmetic overflow here ends the run with `ARITHMETIC_OVERFLOW`, side null, exit 6.
7. Render and write.

## Exit codes

The exit codes `check` can produce:

| Exit | Meaning for `check` |
| --- | --- |
| 0 | The policy passed: every condition met and no limit breached or inconclusive. |
| 1 | `INTERNAL_ERROR` or `OUTPUT_FAILED`. |
| 2 | Usage error, including an invalid limit. |
| 3 | Either input unavailable, unsupported, unsafe, ambiguous, corrupt or without usable events, or a strict rejection. |
| 4 | Inconclusive: a condition unmet, or a limit without the evidence to judge it. |
| 5 | Breach: at least one limit breached, with every condition met. |
| 6 | `RESOURCE_LIMIT` or `ARITHMETIC_OVERFLOW`. |
| 130 | Interrupted. |

Exit 101 must never occur.

## Help text

The root help lists, in order: `bloodpipe --version`, `bloodpipe --help`, the `analyse`, `diff`, `check`, `api` and `serve` synopses, then `tui` with "(not available in this build)", then the exit-code summary, which gains `5 policy breach (check)`.

`check --help` gives, in order: the synopsis; one line per option, each limit with its figure and kind; the inputs accepted; the rule "Strictly greater than a limit breaches; equality passes; a decrease never breaches"; the conditions that make a check inconclusive; the advisory note of [text-output.md](./text-output.md); the exit codes of the table above; the policy reasons with their meanings from [registry.md](./registry.md); then the heading `JSON fields (path, type, unit, meaning):` followed by every row of [fields.md](./fields.md)'s `check` sections, in order, one per line as `PATH  TYPE  UNIT  MEANING` with two spaces between columns. It mentions no path from the user's system and no environment value.
