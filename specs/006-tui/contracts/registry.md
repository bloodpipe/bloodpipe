# Registry additions: `tui` (slice 006)

This feature adds one row to the one code registry (`specs/001-analyse-plain-log/contracts/registry.md`, with 001b's and 001c's additions), and `tests/contract/test_registry.py` parses this table too. Messages never contain a path or a value from a log.

## Codes added

| Code | Exit | When | Message |
| --- | --- | --- | --- |
| `NOT_A_TERMINAL` | 2 | `tui` with standard input or output not a terminal, or `TERM` unset, empty or `dumb` (spec TRM-01; brief section 8). | `tui needs an interactive terminal; use 'bloodpipe analyse PATH' for text or JSON.` |

`tui`'s `USAGE` message, `The command line is not valid. Run 'bloodpipe tui --help' for usage.`, is not a command row: usage messages have one home, slice 003's `USAGE` table (`specs/003-findings-and-diff/contracts/registry.md`) and `USAGE_MESSAGES` in `report/registry.blood`, which gain a `tui` row.

## Codes used as defined elsewhere

This table is a list of references, not registry rows: each code keeps the kind, exit and message its defining feature gives it.

| Code | Exit | Defined by | Use in `tui` |
| --- | --- | --- | --- |
| `USAGE` | 2 | 001a; slice 003's `USAGE` table for the message. | Any invalid `tui` command line. |
| `INTERRUPTED` | 130 | 001a. | SIGINT or SIGTERM while the log is read. |
| Every reading-layer refusal (`INPUT_NOT_FOUND` to `NO_USABLE_EVENTS`) | 3 | 001a and 002. | The log is refused before the screen opens. |
| `RESOURCE_LIMIT` | 6 | 001a. | A section 13 ceiling while the log is read. |
| `ARITHMETIC_OVERFLOW` | 6 | 001a. | An overflow while the log is read or the orderings are built. |
| `INTERNAL_ERROR` | 1 | 001a. | The terminal host fails after the screen opened. |
