# Contract: the stopping rule for warm repetitions

This contract fixes, before the final session, how many warm repetitions each cell runs (brief, "Accepted changes, 31 December 2026, later (owner decisions on the scope of the published comparison)"; research R53; spec SCL-03, SCL-05, SHC-07). It is implemented in `bench/stopping.py`, applied by `bench/run.py` to every cell, and tested on synthetic timing series by `bench/stopping_tests.py`. Changing it after the final session starts needs an accepted change in the brief.

## Bounds

Every cell has one first run, then at least **5** and at most **10** warm repetitions. A rehearsal may lower the maximum with `--reps N`; the minimum is then `min(5, N)`. Rehearsals are never published.

## When the rule is evaluated

Before each warm repetition after the 5th (so after 5, 6, 7, 8 and 9 validated warm repetitions), `bench/run.py` evaluates the rule on the cell's validated warm repetitions so far. The cell stops as soon as the rule says stop; otherwise it runs the next repetition, up to 10. The rule is never evaluated on a cell whose first run or any warm repetition failed validation or was incomplete: such a cell is not full protocol, and it runs to its maximum so its record is complete.

## Verdicts and statistics

A cell stops early only when every verdict it contributes to is decided, meaning further repetitions cannot change it under the statistic below. The verdicts per arm are:

| Cell | Verdicts | Statistic | Decided `pass` | Decided `miss` |
| --- | --- | --- | --- | --- |
| `bloodpipe-analyse`, `n100k` | Time budget 5 s; peak RSS budget 192 MiB. | Time: 95% percentile bootstrap interval of the median warm wall time. Peak: the largest peak RSS of its validated runs, first run included, as `bench/report.py` judges it. | Time: the interval's upper end at most 5 s. Peak: the largest at most 90% of the budget. | Time: the interval's lower end above 5 s. Peak: the largest above the budget. |
| `bloodpipe-analyse`, `n1m` and `hot1m` | Time budget 60 s; peak RSS budget 256 MiB. | As above. | As above, at 60 s and 256 MiB. | As above. |
| `bloodpipe-analyse` on a real capture under 5 MiB decoded | Time budget 500 ms. | As above, time only. | Upper end at most 500 ms. | Lower end above 500 ms. |
| `bloodpipe-api` | Gate 2's criteria 6 and 7, against the same case, variant and session's History Server memory cell. | 95% percentile bootstrap interval of median(`api` Q04 wall time) ÷ median(History Server first answer), and of median(`api` peak RSS) ÷ median(JVM peak RSS), each sample resampled independently. | Upper end at most 1/10 (criterion 6) and 1/4 (criterion 7). | Lower end above the threshold. |
| `bloodpipe-diff` | Slice 003's SO-23, on every run. | Each run's `diff` peak against its own threshold (the larger `analyse` peak plus 8 MiB). | Every run at most 90% of its threshold. | One run above its threshold. |
| `shs-native`, memory store | None of its own; its figures are the denominators of criteria 6 and 7 for the Bloodpipe cell measured after it. | None (`pending`). | Never. | Never. |
| `shs-native`, disk store; `ref-parser`; `bloodpipe-api` on a capture; a Bloodpipe cell whose History Server memory cell has no validated warm repetition | None. | None. | Not applicable. | Not applicable. |

Every interval uses B = 2,000 resamples and the 2.5th and 97.5th percentiles of the resampled statistic. The resampling generator is seeded with the first 16 hexadecimal digits of the SHA-256 of `R53 v1|<cell key>|<warm repetitions so far>`, so a series always gives the same decision. Peak memory uses a fixed 10% margin rather than an interval, because a maximum only grows with more repetitions: a miss is final at once, and a pass is accepted early only with that margin.

A cell with no verdict of its own stops at 5 warm repetitions, because no further repetition can change a verdict that does not exist. A History Server memory cell runs all 10, because its Bloodpipe partner is measured after it. A cell whose verdicts are never all decided runs all 10.

## Record

Every format-2 `results.json` carries `stopping`:

| Key | Contents |
| --- | --- |
| `rule` | `R53 v1`. |
| `min_warm`, `max_warm` | 5 and 10, or the rehearsal's lower maximum. |
| `bootstrap_resamples`, `level`, `rss_margin` | 2,000, 0.95 and 0.10. |
| `cell_key` | The arm, case, variant and configuration. |
| `warm_used` | Warm repetitions the cell ran. |
| `reason` | Why it stopped: `every verdict decided after K warm repetitions: ...` with each verdict and its result, `no published verdict depends on this cell: stopped at the minimum of 5`, `maximum of 10 warm repetitions reached`, `the first run did not validate`, or `a warm repetition did not validate, ...`. |
| `verdicts`, `last_evaluation` | The verdicts evaluated and, for each, its statistic, interval and decision at the last evaluation. |

## Use in reports

`bench/report.py` counts a cell as full protocol only when its first run and every one of its K warm repetitions validated with accepted idle records on the pinned host, 5 ≤ K ≤ 10, the record's `warm_used` equals K, and either K is 10 or the reason is a decided stop or a cell with no verdict. `bench/results/native.md` prints, for every cell, the warm repetitions used and the reason. The verdicts themselves are always computed from all the cell's summarised repetitions by `bench/report.py`, never from the rule's intervals.
