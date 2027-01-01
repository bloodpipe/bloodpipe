# Command-line contract: `bloodpipe serve` (slice 001c)

## Synopsis

```text
bloodpipe serve [--port N] [--bind ADDR]... [--] PATH...
bloodpipe serve --help
```

`PATH` is one input as `api` accepts it: from slice 002, any form of [its PATH table](../../002-rolling-and-compressed/contracts/cli.md) (a single file, plain or compressed; a Spark rolling directory; a Databricks rollover directory, which the History Server does not list; or a ZIP holding one of these). `serve` loads every PATH at startup and answers until it is stopped.

## Arguments

The table lists how each argument is checked; every check happens before any PATH is opened and before any socket exists:

| Argument | Rule | Failure |
| --- | --- | --- |
| `--port N` | A decimal from 1 to 65535; default 18080; at most once. | `USAGE`, exit 2. |
| `--bind ADDR` | Repeatable. An IPv4 literal in `127.0.0.0/8` or `::1`. | Another IP literal: `NON_LOOPBACK_BIND`, exit 2. A host name (including `localhost`), anything that is not an IP literal, or a repeated address: `USAGE`, exit 2. |
| `--` | Ends options. | None. |
| `PATH` | One or more. | None given: `USAGE`, exit 2. More than the engine's `ShsLimits.max_paths`: `RESOURCE_LIMIT`, exit 6, before any is read. |
| Anything else beginning with `-` before `--` | Unknown option. | `USAGE`, exit 2. |

Without `--bind`, `serve` listens on `127.0.0.1` and `::1` (IPv6 only) at the port.

## Streams and exit codes

`serve` writes nothing on stdout. On stderr it writes only the lines below, each in the form `bloodpipe: ...`; none names a path or a value from a log:

| Outcome | stderr | Exit |
| --- | --- | --- |
| Usage error. | `bloodpipe: USAGE: The command line is not valid. Run 'bloodpipe serve --help' for usage.` | 2 |
| Non-loopback `--bind`. | `bloodpipe: NON_LOOPBACK_BIND: serve listens on loopback addresses only (127.0.0.0 to 127.255.255.255, and ::1).` | 2 |
| A PATH refused by the reading layer or the engine. | `bloodpipe: input N: CODE: message`, with the registry's fixed message (`serve`'s row of `contracts/registry.md` where it has one). N counts PATHs from 1 in command-line order; the engine's `input_index` counts from 0. | 3 |
| The same application attempt in two PATHs, or two attempts with equal log names. | `bloodpipe: DUPLICATE_ATTEMPT: ...` or `bloodpipe: AMBIGUOUS_LOG_NAME: ...` (001b's registry). | 3 |
| A ceiling reached or a counter overflowing while loading. | `bloodpipe: RESOURCE_LIMIT: ...` or `bloodpipe: ARITHMETIC_OVERFLOW: ...` | 6 |
| A port that cannot be bound. | `bloodpipe: PORT_UNAVAILABLE: The port cannot be used on a loopback address.` | 3 |
| A PATH the History Server would not list (every `UnlistedCause`, slice 002's included, and `WrittenName`, for which the History Server lists nothing). | `bloodpipe: note: input N is not listed by the History Server (HISTORY_SERVER_CANNOT_LOAD).`, N from 1. | Startup continues. |
| No IPv6 loopback on the default pair. | `bloodpipe: note: no IPv6 loopback; serving on 127.0.0.1 only.` | Startup continues. |
| Listening. | One line per listener: `bloodpipe: serving http://127.0.0.1:18080/api/v1` or `bloodpipe: serving http://[::1]:18080/api/v1`. | Runs. |
| SIGINT, during startup or after. | `bloodpipe: INTERRUPTED: Interrupted; the server stopped.` | 130 |
| SIGTERM, during startup or after. | `bloodpipe: TERMINATED: Terminated; the server stopped.` | 143 |
| An answer failure on one connection (`INPUT_CHANGED`, `INPUT_UNREADABLE`, `INTERNAL_ERROR` from a producer). | Nothing; the client's stream is cut and `serve` keeps running. | None. |
| An unexpected internal failure (for example the readiness queue cannot be created). | `bloodpipe: INTERNAL_ERROR: An unexpected internal error occurred.` | 1 |

"During startup" begins when `main` opens `serve`'s two signal watchers, its first act; a signal before that, while the process is still being started, ends it by the signal itself (the known limit in the [registry](../../001-analyse-plain-log/contracts/registry.md), measured at under 5.5 ms on macOS and under 0.5 ms on Linux, plus 70 to 80 ms on a binary's first macOS launch).

If every PATH is unlisted, `serve` still listens and `/applications` answers the engine's empty listing, as the History Server does with an empty log directory.

## Help

`bloodpipe serve --help` prints exactly this text on stdout, followed by LF, with exit 0:

```text
Usage: bloodpipe serve [--port N] [--bind ADDR]... [--] PATH...

Answer the Spark History Server REST API (/api/v1) over HTTP on loopback,
for the logs at each PATH, until stopped. The answers are those of
'bloodpipe api'; see docs/shs-compatibility.md for the endpoints and
documented differences.

Options:
  --port N       Port, 1 to 65535 (default 18080).
  --bind ADDR    Listen on ADDR, an IPv4 address in 127.0.0.0/8 or ::1;
                 repeatable. Default: 127.0.0.1 and ::1.
  --help         Show this help.

PATH is one event log: a file (plain, Zstandard, gzip, LZ4, Snappy or LZF),
a Spark rolling directory, a Databricks rollover directory, or a ZIP holding
one of these. Give the directory of one application attempt, not a directory
of many.

Stop with Ctrl-C (exit 130) or SIGTERM (exit 143); open answers get 5 seconds.
Exit codes: 2 invalid command line or non-loopback address, 3 an input or port
that cannot be used, 6 a resource limit, 1 an internal error.
```

The PATH paragraph is slice 002's `path_help()` (`cli/help.blood`), shared with `analyse --help` and `api --help`: a codec whose gate failed is left out of its list by the build that ships without it (slice 002 COD-06). The root help lists `serve` as available once this feature lands (it replaces 001a's "not available in this build" mark for `serve`).
