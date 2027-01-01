# Registry additions: `serve` (slice 001c)

This feature adds rows to the one code registry (`specs/001-analyse-plain-log/contracts/registry.md`, with 001b's additions), and `tests/contract/test_registry.py` parses this table too. Messages never contain a path, an address a user typed, or a value from a log.

## Codes added

| Code | Exit | When | Message |
| --- | --- | --- | --- |
| `NON_LOOPBACK_BIND` | 2 | A `--bind` IP literal outside `127.0.0.0/8` and `::1` (spec SRV-02). | `serve listens on loopback addresses only (127.0.0.0 to 127.255.255.255, and ::1).` |
| `PORT_UNAVAILABLE` | 3 | A required loopback address cannot be bound at the port: in use, not permitted, or an explicit address that does not exist (spec SRV-07). | `The port cannot be used on a loopback address.` |
| `TERMINATED` | 143 | SIGTERM stopped `serve`, during startup or after (spec SRV-06; brief section 5). | `Terminated; the server stopped.` |

## Additional kinds and messages for existing codes

These codes are defined in 001a's registry; for `serve` they take the kind, exit and message below. The table uses the schema of 001b's table of the same name (`specs/001b-api/contracts/registry.md`): rows are keyed by code, command and phase (`load` or `answer`, with 001b's meanings; `answer` is while a body is produced). Each feature owns the rows for its own command, and `tests/contract/test_registry.py` accepts a 001a code again only in these two tables.

| Code | Command | Phase | Kind | Exit | Message on stderr |
| --- | --- | --- | --- | --- | --- |
| `CORRUPT_STREAM` | `serve` | load | Error | 3 | `The compressed event data is damaged; no answer was given.` (The same text as `api`'s row, slice 002 `contracts/registry.md`.) |
| `INPUT_CHANGED` | `serve` | load | Error (a warning for `analyse`) | 3 | `The input changed or disappeared while it was being read; no answer was given.` |
| `ARITHMETIC_OVERFLOW` | `serve` | load | Error | 6 | `A value in the input is outside the exact range Bloodpipe supports, or would be converted with loss; no answer was given.` (The same text as `api`'s row, research R20 of 001b.) |
| `INTERRUPTED` | `serve` | load | Error | 130 | `Interrupted; the server stopped.` (SIGINT during startup, or while listening once the drain ends; SIGTERM gives `TERMINATED`.) |

`serve`'s `USAGE` message, `The command line is not valid. Run 'bloodpipe serve --help' for usage.`, is not a command row: usage messages have one home, slice 003's `USAGE` table (`specs/003-findings-and-diff/contracts/registry.md`) and `USAGE_MESSAGES` in `report/registry.blood`, which gain a `serve` row.

001a's `INTERRUPTED` row says "SIGINT or SIGTERM arrived"; for `serve`, SIGTERM gives `TERMINATED` instead. That "When" text is amended by the registry implementation task in [tasks.md](../tasks.md).

A `serve` stop after the drain is recorded in phase `load`, because no answer is open by then. `serve` has no `answer`-phase rows: an answer failure (`INPUT_CHANGED`, `INPUT_UNREADABLE` or `INTERNAL_ERROR` on a producer) writes nothing on `serve`'s stderr and the process does not exit: the client sees the stream cut with no last chunk, and the server keeps running. A remote client cannot make `serve` write to the terminal.

## Codes used as defined elsewhere

This table is a list of references, not registry rows: each code keeps the kind, exit and message its defining feature gives it, and `tests/contract/test_registry.py` checks only that each reference resolves.

| Code | Exit | Defined by | Use in `serve` |
| --- | --- | --- | --- |
| `USAGE` | 2 | 001a; slice 003's `USAGE` table for the message. | Any invalid `serve` command line. |
| `INTERRUPTED` | 130 | 001a; `serve` row above. | SIGINT stopped `serve`, during startup or after the drain. |
| Every reading-layer refusal (`INPUT_NOT_FOUND` to `NO_USABLE_EVENTS`) | 3 | 001a. | A refused PATH stops startup, prefixed `input N:`. |
| `RESOURCE_LIMIT` | 6 | 001a. | A load-time ceiling, including the engine's PATH ceiling. |
| `HISTORY_SERVER_CANNOT_LOAD` | 3 for `api` | 001b. | For `serve`, a note, not an error: the PATH is left out of the listing. |
| `DUPLICATE_ATTEMPT` | 3 | 001b. | The same application attempt in two PATHs. |
| `AMBIGUOUS_LOG_NAME` | 3 | 001b. | Two attempts of one application in different PATHs with equal log names. |
| `INPUT_CHANGED` | 3 | 001a (a warning for `analyse`); `serve` row above. | A PATH changed while it was loaded; at answer time, a `/logs` producer failure with no stderr line. |
| `ARITHMETIC_OVERFLOW` | 6 | 001a; `serve` row above. | A load-time overflow or lossy conversion (001b's documented difference). |
| `INTERNAL_ERROR` | 1 | 001a. | The readiness queue or the signal watcher cannot be opened, or a readiness wait fails. |

## Not codes

HTTP statuses and Jetty pages are answers to clients, not registry codes; [http.md](./http.md) lists them.
