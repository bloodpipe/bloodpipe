# Contract: `bloodpipe tui`

## Synopsis

```text
bloodpipe tui [--no-color] [--] PATH
bloodpipe tui --help
```

PATH is any input `analyse` accepts (slices 001a and 002). `--no-color` (at most once, before `--` or PATH) turns colour off, as the `NO_COLOR` environment variable does with any value (spec TUI-17). No other option exists. The root help lists the synopsis after `serve`'s, replacing 001a's "not available in this build" mark for `tui`. `--help` is recognised only before `--`; `-h` is its synonym, as for `analyse`.

## Order of work

1. Parse the arguments. An unknown option, a missing PATH, a second PATH, a second `--no-color` or `--help` combined with anything is `USAGE`, exit 2: `bloodpipe: USAGE: The command line is not valid. Run 'bloodpipe tui --help' for usage.` on stderr, nothing on stdout.
2. `--help`: the usage text below on stdout, exit 0.
3. Check the terminal: standard input and standard output are terminals, and `TERM` is set, non-empty and not `dumb`. Otherwise `bloodpipe: NOT_A_TERMINAL: tui needs an interactive terminal; use 'bloodpipe analyse PATH' for text or JSON.` on stderr, nothing on stdout, exit 2. The log is not opened.
4. Draw the loading screen ([screens.md](./screens.md) "Loading") on the alternate screen, with the terminal left in cooked mode, then read the log as `analyse` does. A fatal outcome leaves the alternate screen, then gives `analyse`'s stderr line for the code (`bloodpipe: CODE: message`) and its exit (3, 6, 130 or 1), so the line is all that remains on the terminal. SIGINT, SIGTERM, SIGHUP or SIGQUIT in this phase is `INTERRUPTED`, exit 130, scratch removed, after the alternate screen is left.
5. Close the signal watchers, compute the orderings and column widths; an arithmetic overflow here is `ARITHMETIC_OVERFLOW`, exit 6, after the loading screen is left and before the explorer opens.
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

Stdout: only `--help`'s text. Everything the loading screen and the explorer draw goes to the terminal through standard output, and nothing else is written to stdout. Stderr: only the fixed lines above.

## Usage text (`tui --help`)

```text
Usage: bloodpipe tui [--no-color] [--] PATH

Explore one Spark event log in the terminal: the run's coverage, wall time,
jobs and warnings, then every stage attempt, sortable by duration, shuffle
read or disk spill, with its evidence and its slowest tasks.

Colour follows the terminal; --no-color or the NO_COLOR environment variable
turns it off. Colour never carries meaning on its own.

PATH is anything 'bloodpipe analyse' reads. Standard input and output must be
a terminal of at least 80 x 24; otherwise use 'bloodpipe analyse PATH'.

Keys: Up/Down or k/j move, Enter opens, Esc returns, s sorts, f shows only
stage attempts with failures, w lists warnings, ? shows help, q quits.

Exit status: 0 complete, 4 partial, 2 not a terminal or invalid command line,
3 input refused, 6 resource ceiling, 130 interrupted.
```
