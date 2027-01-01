# Contract: `bloodpipe tui`

## Synopsis

```text
bloodpipe tui [--] PATH
bloodpipe tui --help
```

PATH is any input `analyse` accepts (slices 001a and 002). No other option exists. The root help lists the synopsis after `serve`'s, replacing 001a's "not available in this build" mark for `tui`. `--help` is recognised only before `--`; `-h` is its synonym, as for `analyse`.

## Order of work

1. Parse the arguments. An unknown option, a missing PATH, a second PATH or `--help` combined with anything is `USAGE`, exit 2: `bloodpipe: USAGE: The command line is not valid. Run 'bloodpipe tui --help' for usage.` on stderr, nothing on stdout.
2. `--help`: the usage text below on stdout, exit 0.
3. Check the terminal: standard input and standard output are terminals, and `TERM` is set, non-empty and not `dumb`. Otherwise `bloodpipe: NOT_A_TERMINAL: tui needs an interactive terminal; use 'bloodpipe analyse PATH' for text or JSON.` on stderr, nothing on stdout, exit 2. The log is not opened.
4. Write `bloodpipe: reading the input...` and LF to stderr, then read the log as `analyse` does. A fatal outcome gives `analyse`'s stderr line for the code (`bloodpipe: CODE: message`) and its exit (3, 6, 130 or 1); the terminal is not changed. SIGINT or SIGTERM in this phase is `INTERRUPTED`, exit 130, scratch removed.
5. Close the signal watchers, compute the orderings and column widths; an arithmetic overflow here is `ARITHMETIC_OVERFLOW`, exit 6, before the screen.
6. Run the explorer ([screens.md](./screens.md)).

## Exit status

| Status | When |
| --- | --- |
| 0 | `q` on a complete report; `--help`. |
| 1 | `INTERNAL_ERROR`: the terminal host failed after the screen opened (the terminal is restored first). |
| 2 | `USAGE`, `NOT_A_TERMINAL`. |
| 3 | A reading-layer refusal, as `analyse`. |
| 4 | `q` on a partial report. |
| 6 | `RESOURCE_LIMIT` or `ARITHMETIC_OVERFLOW` before the screen. |
| 130 | `INTERRUPTED` while reading; the Ctrl-C key on screen. |
| by signal | SIGINT, SIGTERM, SIGHUP or SIGQUIT while on screen: the terminal is restored, then the process ends by that signal (a shell reports 128 + N). |

## Output

Stdout: only `--help`'s text. Everything the explorer draws goes to the terminal through standard output while it is on screen, and nothing else is written to stdout. Stderr: only the fixed lines above.

## Usage text (`tui --help`)

```text
Usage: bloodpipe tui [--] PATH

Explore one Spark event log in the terminal: the run's coverage, wall time,
jobs and warnings, then every stage attempt, sortable by duration, shuffle
read or disk spill, with its evidence and its slowest tasks.

PATH is anything 'bloodpipe analyse' reads. Standard input and output must be
a terminal of at least 80 x 24; otherwise use 'bloodpipe analyse PATH'.

Keys: Up/Down or k/j move, Enter opens, Esc returns, s sorts, f shows only
stage attempts with failures, w lists warnings, ? shows help, q quits.

Exit status: 0 complete, 4 partial, 2 not a terminal or invalid command line,
3 input refused, 6 resource ceiling, 130 interrupted.
```
