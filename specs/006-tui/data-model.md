# Data model: terminal explorer (slice 006)

Every entity is in namespace `bloodpipe`, under `explore/`. None is persisted or serialised.

## Analysis (existing, read-only)

`report/model.blood`. The explorer reads `status`, `spark_version`, `coverage`, `runtime`, `jobs`, `stages` (every row, ranked), `findings` (every finding, sorted, before the cap) and `warnings` (every group). It never changes it.

## SortKey

`Duration | ShuffleRead | DiskSpill`, cycled by `s` in that order. Index 0, 1, 2.

## ExploreData

Built once by `ExploreData.of(a: Analysis) -> ExploreData fails { ArithOverflow, std.DivByZero }`.

| Field | Type | Meaning |
| --- | --- | --- |
| `orders` | `[Vec<u32>; 3]` | For each sort key, indices into `a.stages` in that order (research R9). `orders[0]` is `0..n`. |
| `failing` | `[Vec<u32>; 3]` | Each ordering restricted to rows with a failure (outcome `Failed` or `tasks.failed > 0`). |
| `widths` | `Widths` | Column widths of the main view (contracts/screens.md), from every row formatted once. |
| `occurrences` | `Sum` | Sum of every warning group's count. |

Invariants: every ordering of `orders` is a permutation of `0..n`; `failing[k]` is `orders[k]` filtered, in the same order; n ≤ `Limits.max_stage_attempts`, so a `u32` index suffices.

## ViewState

| Field | Type | Meaning |
| --- | --- | --- |
| `view` | `Main | Detail | Warnings | Help` | The open view. |
| `sort` | `SortKey` | Default `Duration`. |
| `failures_only` | `bool` | The filter. Default false. |
| `selected` | `Option<u32>` | The selected row, as an index into `a.stages`; `.None` when the list is empty. |
| `top` | `u64` | Position of the first visible row in the current list. |
| `offset` | `u64` | Scroll offset of the detail, warning or help view. |
| `cols`, `rows` | `u16` | The terminal size at the last frame. |
| `exit` | `Option<u8>` | Set when a key quits: the exit status. |
| `plain_logo` | `bool` | Show the one-line wordmark instead of the logo: the locale's language is Chinese, Japanese or Korean (research R14). Set once at start. |

Invariants: when the current list is non-empty, `selected` is in it; `top ≤ position(selected) < top + B` after every frame (contracts/screens.md, Scrolling).

## Key

`Up | Down | PageUp | PageDown | Home | End | Enter | Esc | Char(u32) | CtrlC | Other`. `host.blood` maps `terminal.Event` to it; release events, pastes, mouse and unknown events are `Other`.

## Line

`{ text: str, style: LineStyle }` with `LineStyle` `Plain | Bold | Reverse`. `text` is printable ASCII of exactly the terminal width.
