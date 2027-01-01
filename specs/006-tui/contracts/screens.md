# Contract: the explorer's screens

Every screen is a list of exactly H lines for a terminal of W columns and H rows. Each line is printable ASCII padded with spaces, or cut, to exactly W characters, and has one style: plain, bold or reverse. Values use `analyse`'s text forms (`render/text.blood`): `duration_text_u64`, `bytes_text`, `metric_text`, `outcome_label`, `tasks_line`, `coverage_line`, `finding_sentence`, `task_time_text`, `warning_where`, `plural`; `n/a` for missing. Nothing else from the log is drawn except the validated Spark version. Every line passes Blood's terminal sanitiser before it is drawn.

## Size

If W < 80 or H < 24, the screen is the too-small screen, whatever the view:

| Line | Style | Text |
| --- | --- | --- |
| 0 | bold | `Terminal too small: {W} x {H}.` |
| 1 | plain | `bloodpipe tui needs at least 80 x 24.` |
| 2 | plain | `Enlarge the window, or press q to quit.` |
| 3 to H-1 | plain | empty |

The lines are short (at most 39 characters) so that a small window shows them whole.

## The header (every view other than too-small)

| Line | Style | Text |
| --- | --- | --- |
| 0 | bold | `coverage_line` without its LF: `Coverage: {status}, {records} records, {ignored} ignored, {invalid} invalid, {unknown} unknown`. A partial report reads `Coverage: partial, ...`. |
| 1 | plain | `Wall time: {runtime}   Jobs: {succeeded} succeeded, {failed} failed, {unresolved} unresolved` |
| 2 | plain | `Warnings: {plural(occurrences, "occurrence")} of {plural(groups, "code")} (w)   Spark version {version or n/a}` |
| 3 | plain | `Sort: {duration|shuffle read|disk spill} (s)   Filter: {all stage attempts|with failures} (f)   Row {p} of {n}` where p is the selected row's one-based position and n the number of rows the filter keeps; `Row 0 of 0` when none. |
| 4 | plain | W hyphens. |

The last line, H-1, is the footer (plain):

| View | Footer |
| --- | --- |
| Main | `Enter open  s sort  f filter  w warnings  ? help  q quit` |
| Detail, warnings, help | `Up/Down scroll  Esc back  q quit` |

## The main view

Line 5 is the column header (bold); lines 6 to H-2 are rows; B = H - 7 rows are visible.

Columns after a two-character marker (`> ` on the selected row, two spaces otherwise), separated by two spaces, except one space between STAGE and ATT and between OK and FAILED, the pairs that read together; B's column header is then exactly 80 characters:

| Column | Header | Align | Value |
| --- | --- | --- | --- |
| Stage | `STAGE` | right | `stage_id` |
| Attempt | `ATT` | right | `attempt_id` |
| Outcome | `OUTCOME` | left | `outcome_label`: `succeeded`, `FAILED`, `unresolved` |
| Duration | `DURATION` | right | `duration_text_u64` or `n/a` |
| Successful tasks | `OK` | right | `tasks.success` |
| Failed tasks | `FAILED` | right | `tasks.failed` |
| Shuffle read | `SHUFFLE READ` | right | `metric_text(metrics, K_SHUFFLE_READ)` |
| Disk spill | `DISK SPILL` | right | `metric_text(metrics, K_DISK_SPILL)` |
| Findings | `FINDINGS` | left | the stage attempt's finding codes in `Analysis.findings` order, abbreviated and space-separated: `LTT` (`LONG_TASK_TAIL`), `DS` (`DISK_SPILL`), `FA` (`FAILED_ATTEMPTS`), `SRT` (`SHUFFLE_READ_TAIL`); empty if none. |

Each column's width is the larger of its header's length and the longest value in any stage row, computed once at start, except OUTCOME, which is always 10, the length of its longest label (`unresolved`). The selected row's line is in reverse video; the others are plain. Rows past the end of the list are empty plain lines.

With no stage rows: line 6 is `No stage attempts.`. With rows, but none kept by the filter: line 6 is `No stage attempts match the filter "with failures". Press f to show all.`.

### Scrolling

The first visible row `top` keeps the selected position `p` (zero-based) within `top <= p < top + B`: moving below the window scrolls by the least amount. After a resize, `top` is clamped the same way, and to `n - B` when the list is shorter than the window below `top`.

### Worked example: section 12's B at 80 × 24

Widths: STAGE 5, ATT 3, OUTCOME 10, DURATION 8, OK 2, FAILED 6, SHUFFLE READ 12, DISK SPILL 10, FINDINGS 8. Line 5 (bold) and line 6 (selected, reverse):

```text
  STAGE ATT  OUTCOME     DURATION  OK FAILED  SHUFFLE READ  DISK SPILL  FINDINGS
>     7   0  succeeded     9.00 s   8      0         800 B    4.00 KiB  DS LTT
```

Each is 80 characters: the marker (2), `    7` (5), one space, `  0` (3), two spaces, `succeeded ` (10), two spaces, `  9.00 s` (8), two spaces, ` 8` (2), one space, `     0` (6), two spaces, `       800 B` (12), two spaces, `  4.00 KiB` (10), two spaces, `DS LTT  ` (8). A stage attempt with three or four findings needs more than 8 characters, so at exactly 80 columns its FINDINGS cell is cut with the line; the detail view names every finding.

The findings appear in `Analysis.findings` order: `DISK_SPILL` sorts before `LONG_TASK_TAIL` for the same stage attempt (`report/rank.blood` `code_rank`), as in `analyse`'s text.

## The detail view

The header, then lines 5 to H-2 show the detail lines from the scroll offset; B' = H - 6 lines are visible. The detail lines of a stage row r, each then wrapped at W as below:

```text
Stage {stage_id} attempt {attempt_id}: {outcome_label}, {duration or n/a}
Tasks: {tasks_line(r.tasks, r.metrics.unmeasured)}
Durations: median {median or n/a}, p95 {p95 or n/a}, max {max or n/a} ({plural(duration_samples, "sample")})

Metrics:
  {METRIC_LABELS[k] padded to 32}{metric_text right-aligned to 12}  {plural(samples[k], "sample")}     (eight lines, k = 0 to 7)

Task time: {task_time_text(r.extra.task_time)}

Findings: {count or none}
  {CODE}: {finding_sentence}                (one per finding of this stage attempt, in Analysis.findings order)

Slowest retained tasks: {count or none}
  TASK  INDEX  ATTEMPT  DURATION  SPECULATIVE    (only when count > 0)
  {task_id}  {index or n/a}  {attempt or n/a}  {duration}  {yes|no|n/a}
```

The task table's columns are right-aligned to the larger of the header and the longest value, separated by two spaces, with a two-space indent. Wrapping: a line longer than W breaks at the last space at or before column W; continuation lines are indented by four spaces; a word longer than the room is cut at the width. Lines 0 to 4 of the detail lines of B at 80 columns:

```text
Stage 7 attempt 0: succeeded, 9.00 s
Tasks: 8 success, 0 failed, 0 killed, 0 other; 0 speculative; 0 without metrics
Durations: median 1.00 s, p95 8.00 s, max 8.00 s (8 samples)

Metrics:
```

The scroll offset is clamped to `max(0, total - B')`. Up, `k`, Down and `j` scroll by one line; Page Up and Page Down by B'; Home, `g`, End and `G` to the ends.

## The warning view

The header, then from line 5, scrollable as the detail view:

```text
Warnings: {plural(groups, "code")}, {plural(occurrences, "occurrence")}        (or "Warnings: none")
  {CODE}: {plural(count, "occurrence")}{warning_where(line)}                 (one per group, Analysis.warnings order)
```

## The help view

The header, then from line 5, scrollable:

```text
Keys
  Up, k          previous stage attempt (in a text view: scroll up)
  Down, j        next stage attempt (in a text view: scroll down)
  Page Up/Down   one screen
  Home, g        first
  End, G         last
  Enter          open the selected stage attempt
  Esc            back to the stage attempts
  s              sort by duration, shuffle read or disk spill, longest or largest first
  f              show all stage attempts, or only those with failures
  w              warnings
  ?              this help
  q              quit (exit 0 for a complete report, 4 for a partial one)
  Ctrl-C         quit (exit 130)

Findings in the list
  LTT  LONG_TASK_TAIL      DS   DISK_SPILL
  FA   FAILED_ATTEMPTS     SRT  SHUFFLE_READ_TAIL

Values that are missing show n/a and sort last. Findings are observations,
not causes.
```

## Keys

| Key | Main | Detail, warnings, help | Too small |
| --- | --- | --- | --- |
| Up, `k` / Down, `j` | move the selection by one | scroll by one | ignored |
| Page Up / Page Down | move by B | scroll by B' | ignored |
| Home, `g` / End, `G` | first / last | top / bottom | ignored |
| Enter | open the detail of the selected row (nothing if none) | ignored | ignored |
| Esc | nothing | back to main | ignored |
| `s` | next sort; keeps the selected stage attempt | ignored | ignored |
| `f` | toggle the filter; keeps the selected stage attempt if kept, else the first row | ignored | ignored |
| `w` | open warnings (offset 0) | open warnings (offset 0) | ignored |
| `?` | open help (offset 0) | open help (offset 0) | ignored |
| `q` | quit, `exit_for_status` | quit | quit |
| Ctrl-C | quit, 130 | quit, 130 | quit, 130 |
| Any other key, a paste, a mouse event | ignored | ignored | ignored |

Opening the detail view resets its offset to 0. The selected stage attempt, `top`, the sort and the filter are kept across every view change and resize.
