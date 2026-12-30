# Command-line contract: `bloodpipe api`

This contract fixes `api`'s synopsis, parsing, streams and exit codes (spec API-01, API-07, API-12 to API-14). It extends 001a's [`contracts/cli.md`](../../001-analyse-plain-log/contracts/cli.md), whose general rules (syntax before I/O, `--` before positional arguments, no glob expansion, fixed stderr messages) apply unchanged.

## Synopsis

```text
bloodpipe api [--] PATH ENDPOINT
bloodpipe api --help
```

- **PATH**: one local regular file, plain or a ZIP holding one plain event file, read through 001a's reading layer.
- **ENDPOINT**: a request target, the path after `/api/v1` starting with `/`, or the same path with a leading `/api/v1`, with an optional query string after `?`. Examples: `/applications`, `/api/v1/applications?status=completed`, `/applications/app-1/stages/3/0/taskList?sortBy=-runtime&length=5`.

## Parsing

| Input | Outcome |
| --- | --- |
| No arguments, one argument, or more than two positional arguments. | `USAGE`, exit 2, nothing read. |
| An option other than `--help` or `--` before the positional arguments. | `USAGE`, exit 2. |
| `--help` anywhere before `--`. | The help text on stdout, exit 0. It names every endpoint family, the exit codes, the stderr notes, and points to `docs/shs-compatibility.md`. |
| ENDPOINT not starting with `/`. | `USAGE`, exit 2. |
| ENDPOINT that `decode_target` refuses. | `USAGE` with Jetty's reason, exit 2, nothing read. |
| ENDPOINT outside `/api/v1` once decoded (for example `/static/x`). | Answered: Jersey's 404 (the History Server has no such resource), exit 2. |

The program never reads stdin, never expands `~` or variables in PATH, and never prints PATH.

## Streams

- **stdout**: the answer's body only, written in steps of 64 KiB, followed by one LF unless the answer kind is `Logs`. Nothing else, ever. On a terminal, `UNSAFE_TERMINAL_OUTPUT` (API-13) applies before the first byte.
- **stderr**: only the fixed lines of [registry.md](./registry.md) and 001a's registry: `bloodpipe: CODE: message`, and the Jersey 404 note.

## Exit codes

| Exit | Meaning |
| --- | --- |
| 0 | A 2xx answer was written in full. |
| 1 | `OUTPUT_FAILED` or `INTERNAL_ERROR`. |
| 2 | A 400 or 404 answer (Spark's text or Jersey's 404), `USAGE`, or `UNSAFE_TERMINAL_OUTPUT`. |
| 3 | A 500 or 503 answer; a reading-layer refusal; `HISTORY_SERVER_CANNOT_LOAD`; `INPUT_CHANGED`; `INPUT_UNREADABLE` during `/logs`. |
| 6 | `RESOURCE_LIMIT` or `ARITHMETIC_OVERFLOW`. |
| 130 | `INTERRUPTED` (SIGINT or SIGTERM; `api` keeps 001a's single interrupt code). |

`goldens/check.py`'s `spec001` exit map (0 for 2xx, 2 for 400 and 404, 3 for 500 and 503) reads these exits.

## Examples

```text
$ bloodpipe api events.log /version
{
  "spark" : "4.1.4"
}
$ echo $?
0

$ bloodpipe api events.log /applications/app-1/jobs/7
unknown job: 7
$ echo $?
2

$ bloodpipe api events.log /applications/app-1/nothing-here

$ echo $?        # stderr: bloodpipe: note: no History Server resource matches this request (Jersey 404).
2
```
