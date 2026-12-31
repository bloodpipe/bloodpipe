# Code registry additions, slice 001b

This file adds rows to 001a's registry ([`specs/001-analyse-plain-log/contracts/registry.md`](../../001-analyse-plain-log/contracts/registry.md)), which stays the one finite registry the brief requires (section 10). `report/registry.blood` gains these rows, and `tests/contract/test_registry.py` parses both files and fails if a code is emitted that neither lists, or if the Blood registry and the files disagree (task T019). Every message is fixed text: it names no path, file name, member name or input value.

## Errors

An error ends `api` with nothing on stdout and `bloodpipe: CODE: message` on stderr; an answer failure (below) ends it with a truncated stdout. `serve` (001c) prints the load-time error lines of this table for the codes the engine's `load` returns, and nothing for answers.

| Code | Exit | When | Message |
| --- | --- | --- | --- |
| `HISTORY_SERVER_CANNOT_LOAD` | 3 | The History Server would never list the log: no application start, or one lacking a required field (spec API-06). `api` only; `serve` prints a note instead. | `The Spark History Server cannot list this log: FIELD is missing from the application start.` where FIELD is one of `App Name`, `App ID`, `Timestamp`, `User` or `Event`; with no application start at all: `The Spark History Server cannot list this log: it has no application start event.` |
| `DUPLICATE_ATTEMPT` | 3 | Two PATHs hold the same application and attempt (spec API-16). Reachable through `serve`. | `Two inputs hold the same application attempt; give each attempt once.` |
| `AMBIGUOUS_LOG_NAME` | 3 | Two attempts of one application have logs with the same file name, so their `/logs` ZIP would hold two members of one name (research R10). Reachable through `serve`. | `Two inputs of one application have the same file name; rename one of them.` |
| `UNSAFE_TERMINAL_OUTPUT` | 2 | stdout is a terminal and the answer is a `/logs` ZIP or holds a terminal control (spec API-13). | `The answer contains bytes a terminal would interpret; redirect standard output to a file or a pipe.` |

001a's reading-layer refusals (exit 3), `RESOURCE_LIMIT` and `ARITHMETIC_OVERFLOW` (exit 6) keep their exits and messages when `api` returns them.

## Additional kinds and messages for existing codes

These codes are defined in 001a's registry. When a command other than `analyse` returns one, the row below gives its kind, exit and message for that command and phase. The schema is shared with 001c: every "Additional kinds and messages for existing codes" table, this one and `specs/001c-serve/contracts/registry.md`'s, has the columns below and is keyed by (Code, Command, Phase), where Phase is `load` (before any answer exists) or `answer` (while a body is produced). Each feature owns the rows for its own command only: this table holds `api`'s rows, and 001c's table holds `serve`'s. A table headed "Codes used as defined elsewhere" (001c has one) lists references to codes another registry defines and adds no rows. `tests/contract/test_registry.py` accepts a 001a code as a row only in these tables, requires each (Code, Command, Phase) key to appear once across them, and checks `report/registry.blood`, which keys its rows the same way, so one code can be a warning for `analyse`, an error for `api` at load and an answer failure for `api` while answering.

| Code | Command | Phase | Kind | Exit | Message on stderr |
| --- | --- | --- | --- | --- | --- |
| `INPUT_CHANGED` | `api` | load | Error (a warning for `analyse`) | 3 | `The input changed or disappeared while it was being read; no answer was given.` |
| `INPUT_CHANGED` | `api` | answer | Answer failure | 3 | `The input changed after it was loaded; the archive is incomplete.` |
| `INPUT_UNREADABLE` | `api` | answer | Answer failure | 3 | `The input could not be read again; the archive is incomplete.` |
| `INTERNAL_ERROR` | `api` | answer | Answer failure | 1 | `An unexpected internal error occurred; the answer is incomplete.` |
| `ARITHMETIC_OVERFLOW` | `api` | load | Error | 6 | `A value in the input is outside the exact range Bloodpipe supports, or would be converted with loss; no answer was given.` (Covers JVM wraparound and lossy narrowing of input numbers, research R20.) |
| `OUTPUT_FAILED` | `api` | answer | Error | 1 | `The answer could not be written.` |
| `INTERRUPTED` | `api` | load | Error | 130 | `Interrupted; no answer was written.` (SIGINT and SIGTERM alike, as in 001a.) |
| `INTERRUPTED` | `api` | answer | Error | 130 | `Interrupted; the answer is incomplete.` |

`USAGE` for `api` (load, Error, exit 2) has no row here. Its message, `The command line is not valid. Run 'bloodpipe api --help' for usage.`, is in the `USAGE` message table of `specs/003-findings-and-diff/contracts/registry.md`, the one home of every command's `USAGE` message. One `api` message stays here because it reports a different cause, a request target the History Server's Jetty cannot decode, and its text holds a value: `The endpoint is not a valid request target (REASON). Run 'bloodpipe api --help' for usage.`, where REASON is `Ambiguous URI empty segment` or `Bad Request`.

After an answer failure, `api`'s stdout already holds a truncated body (spec API-14). `serve` writes nothing on stderr for an answer failure: the client's stream is cut with no last chunk, and a remote client can never make `serve` write to its terminal; 001c's table states the same for its rows.

## Notes

Notes are fixed stderr lines that accompany an answer; they carry no code and do not change the exit status:

| Note | When |
| --- | --- |
| `bloodpipe: note: no History Server resource matches this request (Jersey 404).` | `api` printed an empty body for Jersey's own 404 (spec API-12). |

## Explanations for status 500

The body of a 500 answer is one of these texts (research R15). `api` prints it on stdout followed by LF; `serve` sends Jetty's 500 page instead. LINE is a one-based line number.

| Cause | Text |
| --- | --- |
| A line other than the last is not JSON, or the last line is not JSON and the log is not marked in progress. | `The Spark History Server lists this application but cannot build its data: line LINE is not valid JSON, and the log is not marked as in progress.` |

A missing required field is not a 500: replay stops at that line and keeps everything before it, as Spark's `ReplayListenerBus` does. A cause found later that the History Server also answers with 500 gets a row here, written from the golden that shows it.
